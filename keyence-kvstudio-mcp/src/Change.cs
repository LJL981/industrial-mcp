using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using KvStudioMcp.Models;
using KvStudioMcp.Services;

// No client-provided UI commands or output locations.
sealed partial class Change
{
    readonly Snapshot input;
    string? baselineHash;
    readonly string token;
    readonly Item[] modules, variables;
    readonly Dictionary<string, string> beforeFiles = new(StringComparer.OrdinalIgnoreCase);
    static readonly StringComparer Ci = StringComparer.OrdinalIgnoreCase;
    static string Key(string scope, string name) => scope + "\0" + name;
    public Change(Snapshot project, string file, string? baselinePath = null)
    {
        if (project.Ext != ".kpr" || project.Missing.Count != 0 || !project.KnownLayout || project.Cpu?.StartsWith("KV-X") != true) throw new IOException("需要完整的 KV-X 工程");
        input = Snapshot.Load(file);
        if (input.Payload == null || input.Errors.Count != 0 || input.Warnings.Count != 0 || input.Items.Count is < 1 or > 256)
            throw new ArgumentException("需要通过预检的独立 ST 文件，最多 256 个对象");
        if (input.Items.Any(x => x.Kind is not ("variable" or "program" or "function_block") || !Regex.IsMatch(x.Name, @"^[\p{L}_][\p{L}\p{N}_]{0,62}$")))
            throw new ArgumentException("仅支持 ST 程序、FB 和基本变量");
        modules = input.Items.Where(i => i.Kind != "variable").ToArray();
        variables = input.Items.Where(i => i.Kind == "variable").ToArray();
        foreach (var i in variables)
        {
            if (i.Detail is not IecVarDef v || !string.IsNullOrEmpty(v.AssignedDevice) || v.Retain || v.Constant || !string.IsNullOrEmpty(v.InitialValue) ||
               !Regex.IsMatch(v.DataType, @"^(BOOL|BYTE|WORD|DWORD|SINT|INT|DINT|LINT|USINT|UINT|UDINT|ULINT|REAL|LREAL|TIME)$", RegexOptions.IgnoreCase))
                throw new ArgumentException("仅支持无初值、无固定地址、非保持的基本变量：" + i.Name);
        }
        if (baselinePath != null)
        {
            prior = new Change(project, baselinePath);
            ValidateUpdate(project);
        }
        token = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes((prior == null ? "add-v1|" : "replace-v1|" + prior.input.Fingerprint + "|") + project.Fingerprint + "|" + input.Fingerprint + "|" + typeof(Change).Assembly.ManifestModule.ModuleVersionId)));
    }
    public object Preview() => prior != null ? UpdatePreview() : new
    {
        planFingerprint = token,
        inputPath = input.PathName,
        inputFingerprint = input.Fingerprint,
        mode = "create_only",
        requiresAbsence = true,
        additions = input.Items.Select(i => new { i.Kind, i.Scope, i.Name, i.DataType, i.Origin, body = Body(i) }),
        nativeBuild = "not_run"
    };
    static string? Body(Item i) => i.Detail switch { IecProgramDef p => p.StCode, IecFunctionBlockDef b => b.StCode, _ => null };
    public void Confirm(string expected) { if (token != expected) throw new IOException("变更清单或来源变化，请重新预览"); }
    static Dictionary<string, string> Rows(string folder)
    {
        var rows = new Dictionary<string, string>(Ci);
        foreach (var text in File.ReadLines(Path.Combine(folder, "variables.txt")).Skip(1))
        {
            var f = text.Split('\t');
            if (f.Length != 16) throw new IOException("回读表列数不一致");
            rows.Add(Key(f[0] == "全局" ? "" : f[0], f[1]), text);
        }
        return rows;
    }
    static Mnemonic.Inventory Inventory(string folder, JsonObject report)
    {
        var nodes = report["nodes"]!.Deserialize<List<EditorProbe.Node>>(new JsonSerializerOptions(JsonSerializerDefaults.Web))!;
        var result = Mnemonic.Verify(Path.Combine(folder, "mnemonic"), nodes);
        if (result.Status != "matched") throw new IOException("助记符与节点未完整匹配");
        return result;
    }
    public string Prepare(string folder, string stage, JsonObject report)
    {
        baselineHash = Snapshot.Load(Path.Combine(folder, "variables.txt")).Files[0].Sha256;
        if (baselineHash != report["variables"]?["sha256"]?.GetValue<string>()) throw new IOException("基准变量表已变化");
        var rows = Rows(folder);
        foreach (var f in Inventory(folder, report).Files) beforeFiles.Add(f.Name, f.Sha256);
        if (prior != null) CheckBefore(folder, report, rows);
        else foreach (var item in input.Items.Where(x => x.Scope == ""))
        {
            if (beforeFiles.ContainsKey(item.Name) || rows.ContainsKey(Key("", item.Name)) ||
                rows.Keys.Any(k => k.StartsWith("\0" + item.Name + ".", StringComparison.OrdinalIgnoreCase) || k.StartsWith("\0" + item.Name + "[", StringComparison.OrdinalIgnoreCase)))
                throw new IOException("对象已存在，不能覆盖：" + item.Name);
        }
        var path = Path.Combine(stage, "changes.xml");
        using var data = new MemoryStream();
        IecXmlGenerator.BuildDocument(input.Payload!).Save(data);
        var bytes = data.ToArray();
        using (var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write)) file.Write(bytes);
        var xml = Snapshot.Load(path);
        if (xml.Errors.Count != 0 || xml.Xsd != "valid") throw new IOException("生成 XML 未通过 XSD 核对：" + string.Join(" ", xml.Errors.Take(2)));
        return Convert.ToHexString(SHA256.HashData(bytes));
    }
    static bool Matches(Item v, string row)
    {
        var fields = row.Split('\t');
        return Ci.Equals(fields[2], v.DataType) && fields[3] == "" && fields[4] == "" && fields[5] == "FALSE" && fields[6] == "FALSE";
    }
    public object Check(string baseline, string folder, JsonObject report)
    {
        if (Snapshot.Load(input.PathName).Fingerprint != input.Fingerprint) throw new IOException("变更源已变化");
        if (prior != null) return CheckUpdate(baseline, folder, report);
        var after = Inventory(folder, report).Files.ToDictionary(f => f.Name, Ci);
        foreach (var (name, hash) in beforeFiles)
            if (!after.TryGetValue(name, out var found) || found.Sha256 != hash) throw new IOException("旧模块发生变化：" + name);
        if (after.Count != beforeFiles.Count + modules.Length) throw new IOException("新增模块数不符");
        foreach (var module in modules)
        {
            if (!after.TryGetValue(module.Name, out var found) || found.ModuleType != (module.Kind == "program" ? 0 : 2)) throw new IOException("新增模块类型不符：" + module.Name);
            var lines = File.ReadAllLines(Path.Combine(folder, "mnemonic", found.File), Encoding.Unicode).Skip(3).ToArray();
            if (lines.FirstOrDefault() != "AREA_ST" || lines.Skip(1).Any(l => !l.StartsWith(';')) ||
                string.Join("\n", lines.Skip(1).Select(l => l[1..])).Trim() != Body(module)!.ReplaceLineEndings("\n").Trim())
                throw new IOException("ST 回读不符：" + module.Name);
        }
        if (Snapshot.Load(Path.Combine(baseline, "variables.txt")).Files[0].Sha256 != baselineHash ||
           Snapshot.Load(Path.Combine(folder, "variables.txt")).Files[0].Sha256 != report["variables"]?["sha256"]?.GetValue<string>())
            throw new IOException("核对前变量表已变化");
        var remaining = Rows(folder);
        foreach (var (key, row) in Rows(baseline)) if (!remaining.Remove(key, out var other) || row != other)
            throw new IOException("原有变量回读不一致：" + key.Replace('\0', '/'));
        foreach (var v in variables)
        {
            if (!remaining.Remove(Key(v.Scope, v.Name), out var row) || !Matches(v, row)) throw new IOException("变量缺失或类型不符：" + v.Scope + "/" + v.Name);
        }
        foreach (var extra in remaining.Values)
        {
            var f = extra.Split('\t');
            if (f[0] == "全局" && f[2] == "BOOL" && f[3] == "" && modules.Any(m => m.Kind == "program" && Ci.Equals("_MD_" + m.Name, f[1]))) continue;
            if (!modules.Any(m => Ci.Equals(m.Name, f[0])) || !(f[1] is "EN" or "ENO" or "_ProgramError" or "_ProgramFirstRun" or "_ModuleFirstScanOn" or "_ModuleFirstScanOff" || Regex.IsMatch(f[1], @"^_InternalRegister\[[0-3]\]$")))
                throw new IOException("计划外变量：" + f[0] + "/" + f[1]);
        }
        return new { planFingerprint = token, addedModules = modules.Select(x => x.Name), addedVariables = variables.Select(x => new { x.Name, x.Scope, x.DataType }), implicitVariables = remaining.Values.Select(x => x.Split('\t').Take(3).ToArray()), previousModules = beforeFiles.Count, coldReopen = true, buildPasses = 2 };
    }
}
