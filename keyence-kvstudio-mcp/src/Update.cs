using System.Text;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using KvStudioMcp.Models;

sealed partial class Change
{
    readonly Change? prior;
    JsonNode? beforeNodes;
    public int ReplaceCount => prior == null ? 0 : modules.Length > 0 ? modules.Length : -variables.Length;
    static string StBody(Item i) => Body(i)!.ReplaceLineEndings("\n").Trim();
    static bool Implicit(string name) => name is "_ProgramError" or "_ProgramFirstRun" or "_ModuleFirstScanOn" or "_ModuleFirstScanOff" ||
        Regex.IsMatch(name, @"^_InternalRegister\[[0-3]\]$");

    void ValidateUpdate(Snapshot project)
    {
        if (project.Cpu != "KV-X520") throw new IOException("现有对象更新仅验证 KV-X520");
        if (Math.Abs(ReplaceCount) is < 1 or > 8 || modules.Length != 0 && variables.Any(v => v.Scope == ""))
            throw new ArgumentException("一次只能修改 1 至 8 个模块或 1 至 8 个全局变量，请分开提交");
        if (prior!.input.UnsupportedUpdateSection || input.UnsupportedUpdateSection)
            throw new ArgumentException("更新只接受普通 VAR 或 VAR_GLOBAL 声明");
        var old = prior.input.Items;
        if (!input.Items.Select(i => (i.Kind,i.Scope,i.Name,i.Origin)).SequenceEqual(old.Select(i => (i.Kind,i.Scope,i.Name,i.Origin))))
            throw new ArgumentException("更新要求前后对象、名称、作用域和声明顺序一致，不得新增、删除或重命名");
        foreach (var i in input.Items.Concat(old))
        {
            if (i.Name.StartsWith('_') || i.Detail is IecVarDef v && (i.Origin is not ("VAR_GLOBAL" or "VAR/VAR_TEMP") ||
                !string.IsNullOrEmpty(v.Comment))) throw new ArgumentException("拒绝系统名、形参或带注释的变量：" + i.Name);
            if (i.Kind != "variable" && (StBody(i).Length is 0 or > 32768 || i.Detail is IecProgramDef { Comment: not null }
                or IecFunctionBlockDef { Comment: not null })) throw new ArgumentException("要求无标题注释且非空的完整 ST 正文，最多 32768 字符");
        }
        foreach (var pair in variables.Zip(prior.variables))
            if (pair.First.Scope == "" && Ci.Equals(pair.First.DataType, pair.Second.DataType))
                throw new ArgumentException("全局变量类型未改变：" + pair.First.Name);
        foreach (var (m, previous) in modules.Zip(prior.modules))
            if (StBody(m) == StBody(previous) && !variables.Zip(prior.variables).Any(p =>
                p.First.Scope == m.Name && !Ci.Equals(p.First.DataType, p.Second.DataType)))
                throw new ArgumentException("模块没有实际变更：" + m.Name);
    }
    object Diff() => new
    {
        modules = modules.Zip(prior!.modules, (m, old) => new { m.Kind, m.Name, before = StBody(old), after = StBody(m) }),
        variables = variables.Zip(prior.variables).Where(p => !Ci.Equals(p.First.DataType,p.Second.DataType))
            .Select(p => new { p.First.Scope, p.First.Name, before = p.Second.DataType, after = p.First.DataType })
    };
    object UpdatePreview() => new
    {
        planFingerprint = token, mode = "compare_replace", inputPath = input.PathName,
        inputFingerprint = input.Fingerprint, baselinePath = prior!.input.PathName,
        baselineFingerprint = prior.input.Fingerprint, diff = Diff(), nativeBuild = "not_run",
        baselineVerified = false, warning = "替换整个同名对象。旧值在执行时按原厂导出核对，未导出的注释和属性无法验证。"
    };

    internal static void VerifyBody(string folder, Mnemonic.FileRecord file, Item m)
    {
        if (file.Name != m.Name || file.ModuleType != (m.Kind == "program" ? 0 : 2))
            throw new IOException("目标模块名称或种类不一致：" + m.Name);
        var lines = File.ReadAllLines(Path.Combine(folder,"mnemonic",file.File),Encoding.Unicode).Skip(3).ToArray();
        if (lines.FirstOrDefault() != "AREA_ST" || lines.Skip(1).Any(l => !l.StartsWith(';')) ||
            string.Join("\n", lines.Skip(1).Select(l => l[1..])).Trim() != StBody(m))
            throw new IOException("目标不是纯 ST 或正文不匹配：" + m.Name);
    }
    void CheckBefore(string folder, JsonObject report, Dictionary<string,string> rows)
    {
        beforeNodes = report["nodes"]!.DeepClone();
        var files = Inventory(folder,report).Files.ToDictionary(f => f.Name,Ci);
        foreach (var m in prior!.modules)
        {
            if (!files.TryGetValue(m.Name,out var file)) throw new IOException("缺少待修改模块：" + m.Name);
            VerifyBody(folder,file,m);
            var locals = rows.Values.Select(r => r.Split('\t')).Where(f => Ci.Equals(f[0],m.Name) && !Implicit(f[1]));
            if (!locals.Select(f => f[1]).Order(Ci).SequenceEqual(prior.variables.Where(v => v.Scope == m.Name).Select(v => v.Name).Order(Ci)))
                throw new IOException("局部变量清单不完整：" + m.Name);
        }
        foreach (var v in prior.variables)
        {
            if (!rows.TryGetValue(Key(v.Scope,v.Name),out var row) || !Matches(v,row)) throw new IOException("变量旧值不符：" + v.Name);
            var f = row.Split('\t');
            if (f[1] != v.Name || f[7] != (v.Scope == "" ? "非公开" : "") || f.Skip(8).Any(x => x != ""))
                throw new IOException("变量名、公开属性或注释超出可替换范围：" + v.Name);
        }
    }
    object CheckUpdate(string baseline, string folder, JsonObject report)
    {
        if (Snapshot.Load(prior!.input.PathName).Fingerprint != prior.input.Fingerprint) throw new IOException("旧 ST 已变化");
        if (!JsonNode.DeepEquals(beforeNodes,report["nodes"])) throw new IOException("更新后工程树变化");
        var after = Inventory(folder, report).Files.ToDictionary(f => f.Name,Ci);
        if (after.Count != beforeFiles.Count) throw new IOException("模块数量变化");
        foreach (var (name,hash) in beforeFiles)
        {
            if (!after.TryGetValue(name,out var file)) throw new IOException("丢失模块：" + name);
            var target = modules.SingleOrDefault(m => m.Name == name);
            if (target != null) VerifyBody(folder,file,target);
            else if (file.Sha256 != hash) throw new IOException("计划外模块变化：" + name);
        }
        if (Snapshot.Load(Path.Combine(baseline,"variables.txt")).Files[0].Sha256 != baselineHash ||
            Snapshot.Load(Path.Combine(folder,"variables.txt")).Files[0].Sha256 != report["variables"]?["sha256"]?.GetValue<string>())
            throw new IOException("回读表已变化");
        var expected = Rows(baseline);
        foreach (var v in variables)
        {
            var key = Key(v.Scope,v.Name);
            var fields = expected[key].Split('\t');
            fields[2] = v.DataType!.ToUpperInvariant();
            expected[key] = string.Join('\t',fields);
        }
        var actual = Rows(folder);
        if (actual.Count != expected.Count) throw new IOException("变量数量变化");
        foreach (var (key,row) in expected)
            if (actual.GetValueOrDefault(key) != row) throw new IOException("变量回读不一致：" + key.Replace('\0','/'));
        return new { mode = "compare_replace", planFingerprint = token, diff = Diff(), baselineVerified = true,
            treeUnchanged = true, checkedModules = after.Count, checkedVariables = actual.Count, coldReopen = true, buildPasses = 2 };
    }
}
