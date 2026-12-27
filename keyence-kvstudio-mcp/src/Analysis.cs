using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using KvStudioMcp.Models;

sealed partial class Analysis
{
    public const string Inputs = "path paths jobId declarationPaths systemFbPaths manualCpu funLayout fbPins globalScope fingerprint module query offset limit";
    public static bool Handles(string name) => name is "kv_program_analyze" or "kv_cross_reference" or "kv_call_graph";
    static readonly StringComparer Ci = StringComparer.OrdinalIgnoreCase;
    record Unit(string Name, string Kind, string Language, string File, string[] Lines, int? NodeId = null);
    record Symbol(string Scope, string Name, string? Type, string Origin, string? Address, string? Comment, string File);
    record Use(string Module, int Line, string Language, string Symbol, string Access, string Op, string? Scope, string? Address, string? DeclaredName, string? DataType, string? DeclarationFile, string? Parameter, string? Evidence, string? SuggestedAccess, Pin? Formal);
    record Call(string Module, int Line, string Language, string Target, string? Instance, string Kind, string Resolution, string[] Arguments, Pin[]? Pins, string? SignatureSource, string? SignatureFile);
    record Logic(string Module, int Line, string Op, string Target, string? Condition, string? Bookmark);
    record Code(string Module, int Line, string Language, string Op, string Text, string? Bookmark);
    record Issue(string Module, int Line, string Reason);
    int tableCacheHits;
    readonly List<Unit> units = [];
    readonly List<Symbol> symbols = [];
    readonly List<Use> refs = [];
    readonly List<Call> calls = [];
    record Schedule(string Resource,string Name,string Kind,string? Program,string? Task,ulong? EvaluationOrder,string File);
    readonly List<Schedule> schedules = [];
    readonly List<Logic> logic = [];
    readonly List<Code> code = [];
    readonly List<Issue> issues = [];
    readonly List<string> warnings = [];
    readonly List<object> sources = [];
    readonly List<string> keys = [];
    readonly Dictionary<string, Symbol> declarations = new(Ci);
    readonly HashSet<string> types = new(Ci);
    Unit current = null!;
    string Module => current.Name;
    string language = "";
    static string Key(string scope, string name) => scope + "\0" + name;
    static string Canonical(string s) => s.Replace("[#", "[").Replace(",#", ",");
    static string Root(string s) => s.Split('.', '[')[0];
    static string[] Lines(string s) => s.ReplaceLineEndings("\n").Split('\n');
    void IssueAt(int line, string reason) => issues.Add(new(Module, line, reason));
    Symbol? Find(string s)
    {
        var name = Root(s);
        var exact = Canonical(s);
        var field = declarations.GetValueOrDefault(Key(Module, exact));
        if (field != null && field.Origin.StartsWith("KV16:")) return field;
        if (!declarations.ContainsKey(Key(Module, name)) && declarations.GetValueOrDefault(Key("", exact)) is { } globalField && globalField.Origin.StartsWith("KV16:")) return globalField;
        var local = declarations.GetValueOrDefault(Key(Module, name));
        if (local != null && local.Origin != "GlobalVars") return local;
        return globals.GetValueOrDefault(name) ?? declarations.GetValueOrDefault(Key("", name));
    }
    void Ref(int line, string value, string access, string op, string? parameter = null, string? evidence = null, Pin? pin = null)
    {
        if (refs.Count >= 250000) throw new IOException("引用过多，请缩小分析范围");
        var decl = Find(value);
        var address = decl != null && !string.IsNullOrWhiteSpace(decl.Address) && Ci.Equals(Canonical(value), decl.Name) ? decl.Address : null;
        if (decl == null && byAddress.TryGetValue(value, out var candidates))
        {
            address = value;
            if (candidates.Count == 1 && (candidates[0].Origin == "GlobalVars" ? Ci.Equals(candidates[0].Scope, globalScope) : candidates[0].Scope == "" || Ci.Equals(Module, candidates[0].Scope))) decl = candidates[0];
        }
        else if (decl == null && ((language == "MNM" && Device.IsMatch(value)) || (language == "ST" && value.StartsWith('%')))) address = value;
        if (pin != null && pin.Source!="kv12_function" && decl?.Type is string actual && Ci.Equals(Canonical(value), decl.Name) &&
            pin.Type != null && !Ci.Equals(actual, pin.Type) && !actual.StartsWith('<') && !pin.Type.StartsWith('<') &&
            !(Ci.Equals(pin.Type, "STRING[*]") && System.Text.RegularExpressions.Regex.IsMatch(actual, @"(?i)^STRING(\[[0-9]+\])?$")))
            IssueAt(line, $"实参与形参类型文本不同，需核对兼容性：{value} ({actual}) / {pin.Target}.{pin.Name} ({pin.Type})");
        var suggestion = evidence == "inferred_result_first" ? access : null;
        refs.Add(new(Module, line, language, value, suggestion == null ? access : "unknown", op, decl?.Scope, address, decl?.Name, decl != null && (Ci.Equals(Canonical(value), decl.Name) || Ci.Equals(value, address)) ? decl.Type : null, decl?.File, parameter, evidence, suggestion, pin));
    }
    void AddCall(int line, string type, string? instance, string kind, string[] args, Pin[]? pins = null)
    {
        var signature = kind == "FB" ? signatures.GetValueOrDefault(type) : null;
        calls.Add(new(Module, line, language, type, instance, kind, types.Contains(type) ? "provided" : "external_or_unresolved",
            args, pins, signature?.Source, signature?.File));
    }
    void AddSnapshot(Snapshot s, int? nodeId = null, bool declarationsOnly = false, bool system = false)
    {
        if (s.Errors.Count > 0) throw new InvalidDataException(string.Join("；", s.Errors.Take(4)));
        warnings.AddRange(s.Warnings);
        if (s.CacheHit) tableCacheHits++;
        string path = s.PathName;
        sources.Add(new { path, s.Fingerprint, nodeId, declarationsOnly, system, format = s.Ext });
        IndexSignatures(s, system);
        if (system)
        {
            keys.Add("system:" + s.Fingerprint);
            return;
        }
        keys.Add((declarationsOnly ? "declarations:" : "") + s.Fingerprint);
        if (s.Ext == ".kpr")
            observedCpu = observedCpu != null && observedCpu != s.Cpu ? "ambiguous" : s.Cpu ?? "unknown";
        if (s.Ext == ".kpr") warnings.Add("KPR 只提供标签候选。请另传对应助记符或使用已完成的 all 任务。");
        foreach (var i in s.Items)
        {
            if (i.Kind is "program_instance" or "task")
            {
                var node=JsonSerializer.SerializeToNode(i.Detail)!;
                schedules.Add(new(i.Scope,i.Name,i.Kind,node["typeName"]?.GetValue<string>(),node["associatedTask"]?.GetValue<string>(),
                    node["evaluationOrder"]?.GetValue<ulong>(),path));
            }
            if (i.Kind == "mnemonic" && i.Detail is Snapshot.Mnm m)
            {
                units.Add(new(i.Name, m.ModuleType switch { 0 => "program", 2 => "function_block", _ => "unknown" }, "MNM", path, m.Lines, nodeId));
            }
            if (i.Kind is "variable" or "label_hint")
            {
                var v = i.Detail as IecVarDef;
                var xml = s.Ext == ".xml" ? JsonSerializer.SerializeToNode(i.Detail) : null;
                symbols.Add(new(i.Scope, i.Name, i.DataType, i.Origin, v?.AssignedDevice ?? xml?["address"]?.GetValue<string>(), v?.Comment ?? xml?["comment"]?.GetValue<string>(), path));
            }
            if (declarationsOnly) continue;
            if (i.Kind is not ("program" or "function_block" or "function")) continue;
            var body = i.Detail switch
            {
                IecProgramDef p => p.StCode,
                IecFunctionBlockDef fb => fb.StCode,
                IecFunctionDef f => f.StCode,
                _ => JsonSerializer.SerializeToNode(i.Detail)?["stCode"]?.GetValue<string>()
            };
            if (body == null) { warnings.Add(i.Name + " 未提取到 ST 正文"); continue; }
            string name = string.IsNullOrEmpty(i.Scope) ? i.Name : i.Scope + "/" + i.Name;
            units.Add(new(name, i.Kind, "ST", path, Lines(body)));
        }
    }
    void Analyze(JsonObject? pins)
    {
        if (units.Count > 4096) throw new IOException("模块数量超过 4096");
        if (units.GroupBy(u => u.Name, Ci).Any(g => g.Count() > 1)) throw new IOException("模块同名，请分开传入不同版本或来源");
        foreach (var s in symbols.Where(x => x.Origin != "KPR_LABEL_HINT"))
        {
            if (!declarations.TryAdd(Key(s.Scope, s.Name), s)) throw new IOException($"声明不唯一：{s.Scope}/{s.Name}");
        }
        foreach (var unit in units)
            if (signatures.GetValueOrDefault(unit.Name)?.Source == "system_supplied")
                throw new IOException("系统 FB 与工程模块同名：" + unit.Name);
        IndexBindings(pins);
        foreach (var u in units) types.Add(u.Name);
        foreach (var u in units)
        {
            current = u; language = u.Language;
            if (u.Language == "MNM") Ladder();
            else Structured(string.Join("\n", u.Lines), 1, null);
        }
    }
    public static object Run(string tool, JsonObject args)
    {
        string? Get(string k) => args[k]?.GetValue<string>();
        var a = new Analysis();
        var job = Get("jobId");
        if (new[] { "jobId", "path", "paths" }.Count(args.ContainsKey) != 1)
            throw new ArgumentException("仅指定 path、paths 或 jobId 之一");
        if (Get("path") is { } manifest && Path.GetExtension(manifest).Equals(".json", StringComparison.OrdinalIgnoreCase))
        {
            a.ReadArchive(manifest);
        }
        else if (job != null)
        {
            var input = NativeJobs.AnalysisFiles(job);
            a.observedCpu = input.Cpu ?? "unknown";
            if (input.TableHash != null)
            {
                var table = Snapshot.Load(Path.Combine(Path.GetDirectoryName(input.Folder)!, "variables.txt"));
                if (table.Files[0].Sha256 != input.TableHash) throw new IOException("变量表变化");
                a.AddSnapshot(table, declarationsOnly: true);
            }
            if (input.Files.Length == 0) throw new IOException("任务没有唯一匹配的助记符");
            if (input.Skipped > 0) a.warnings.Add($"跳过 {input.Skipped} 个未匹配的助记符文件");
            long total = 0;
            foreach (var f in input.Files)
            {
                var s = Snapshot.Load(Path.Combine(input.Folder, f.File));
                if (!Ci.Equals(s.Files[0].Sha256, f.Sha256)) throw new IOException("导出文件变化，停止分析");
                if ((total += s.Files[0].Bytes) > 33554432) throw new IOException("请按文件分批分析");
                a.AddSnapshot(s, f.NodeId);
            }
        }
        else
        {
            var paths = Get("path") is { } p ? [p] : args["paths"]!.AsArray().Select(x => x!.GetValue<string>()).ToArray();
            if (paths.Length is < 1 or > 64) throw new ArgumentException("请指定 1 至 64 个输入文件");
            if (paths.Select(Path.GetFullPath).Distinct(Ci).Count() != paths.Length) throw new ArgumentException("路径重复");
            long total = 0;
            foreach (var path in paths)
            {
                var s = Snapshot.Load(path);
                if (s.Ext != ".kpr" && (total += s.Files[0].Bytes) > 33554432) throw new IOException("请分批分析，最多 32 MiB");
                a.AddSnapshot(s);
            }
        }
        if (args["declarationPaths"] is JsonArray extra)
        {
            long total = 0;
            var seen = new HashSet<string>(Ci);
            foreach (var item in extra)
            {
                var file = item!.GetValue<string>();
                if (Path.GetExtension(file).ToLowerInvariant() is not (".tsv" or ".txt" or ".st" or ".xml") || !seen.Add(Path.GetFullPath(file)))
                    throw new ArgumentException("补充声明只接受不重复的 ST、IEC XML 或九列表");
                var s = Snapshot.Load(file);
                if ((total += s.Files[0].Bytes) > 67108864) throw new IOException("补充声明超过 64 MiB");
                a.AddSnapshot(s, declarationsOnly: true);
            }
        }
        if (args["systemFbPaths"] is JsonArray systemFiles)
        {
            long bytes = 0;
            foreach (var file in systemFiles)
            {
                string path = file!.GetValue<string>();
                if (Path.GetExtension(path).ToLowerInvariant() is not (".st" or ".xml"))
                    throw new ArgumentException("系统 FB 仅接受 ST 或 IEC XML");
                var snapshot = Snapshot.Load(path);
                if ((bytes += snapshot.Files[0].Bytes) > 33554432) throw new IOException("系统声明超过 32 MiB");
                a.AddSnapshot(snapshot, declarationsOnly: true, system: true);
            }
            a.warnings.Add("系统 FB 接口由调用方提供，未验证 CPU 或库版本");
        }
        if (Get("manualCpu") is string cpu) a.LoadManual(cpu);
        if(Get("funLayout") is string layout)
        {
            if(layout!="result_first") throw new ArgumentException("仅支持显式 result_first");
            a.LoadFunctions();
        }
        a.globalScope = Get("globalScope");
        if (a.globalScope != null) a.keys.Add("scope:" + a.globalScope);
        var pins = args["fbPins"]?.AsObject();
        if (pins != null) a.keys.Add("fbPins:" + pins.ToJsonString());
        var fp = a.keys.Count == 1 ? a.keys[0] : Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(string.Join("\n", a.keys))));
        if (Get("fingerprint") is { } expected && fp != expected) throw new IOException("分析来源变化，请重新查询");
        a.Analyze(pins);
        if (a.refs.Any(x => x.Evidence == "inferred_result_first")) a.warnings.Add("部分函数给出 suggestedAccess 供核对，仍计入 unknown，见 inferredAccess");
        if (a.refs.Any(x => x.Access == "unknown")) a.warnings.Add("部分函数或 FB 参数无已核对方向，unknown 不计作确定读写");
        if (a.units.Any(x => x.Language == "MNM")) a.warnings.Add("逻辑条件仅表示已识别助记符的静态组合，调用结果按符号保留，不表示原厂网络坐标或在线状态");
        var module = Get("module"); var query = Get("query"); var access = Get("access");
        bool Scope(string m) => module == null || Ci.Equals(m, module);
        bool Match(string? t) => query == null || t?.Contains(query, StringComparison.OrdinalIgnoreCase) == true;
        string view = tool switch { "kv_cross_reference" => "references", "kv_call_graph" => "calls", _ => Get("view") ?? "summary" };
        var countCode = a.code.ToLookup(i => i.Module);
        var countLogic = a.logic.ToLookup(i => i.Module);
        var countCalls = a.calls.ToLookup(i => i.Module);
        var countRefs = a.refs.ToLookup(i => i.Module);
        var countIssues = a.issues.ToLookup(i => i.Module);
        IEnumerable<object> items = view switch
        {
            "summary" => a.units.Where(u => Scope(u.Name) && Match(u.Name)).Select(u => new
            {
                module = u.Name,
                u.Kind,
                u.Language,
                u.File,
                u.NodeId,
                lineBasis = u.Language == "MNM" ? "file" : "ST_body",
                sourceRows = countCode[u.Name].Count(),
                logicRows = countLogic[u.Name].Count(),
                calls = countCalls[u.Name].Count(),
                references = countRefs[u.Name].Count(),
                issues = countIssues[u.Name].Count()
            }),
            "schedule" => a.schedules.Where(i=>Scope(i.Resource) && (Match(i.Name)||Match(i.Program)||Match(i.Task)))
                .OrderBy(i=>i.Resource).ThenBy(i=>i.Task).ThenBy(i=>i.EvaluationOrder),
            "networks" => a.networks.Where(n=>Scope(n.Module) && (Match(n.Module)||Match(n.Bookmark)||n.Instructions.Any(c=>Match(c.Text)))),
            "instructions" => a.code.Where(i => Scope(i.Module) && Match(i.Text)),
            "logic" => a.logic.Where(i => Scope(i.Module) && (Match(i.Target) || Match(i.Condition))),
            "signatures" => a.Signatures(module, query),
            "interfaces" => a.Interfaces(module, query),
            "devices" => a.Devices(module, query),
            "variables" => a.symbols.Where(i => Scope(i.Scope) && (Match(i.Name) || Match(i.Address) || Match(i.Type))),
            "diagnostics" => a.issues.Where(i => Scope(i.Module) && Match(i.Reason)),
            "calls" => a.calls.Where(i => Scope(i.Module) && (Match(i.Target) || Match(i.Instance))),
            "references" => a.refs.Where(i => Scope(i.Module) &&
                (Get("fbType") is not { } fb || Ci.Equals(fb, i.Formal?.Target)) &&
                (Get("parameter") is not { } param || Ci.Equals(param, i.Parameter)) && (Match(i.Symbol) || Match(i.Address) || Match(i.DeclaredName)) &&
                (access == null || Ci.Equals(i.Access, access)) && (Get("symbol") is not { } sym || Ci.Equals(i.Symbol, sym) || Ci.Equals(Canonical(i.Symbol), Canonical(sym)) || Ci.Equals(i.Address, sym) || (Ci.Equals(i.Symbol, i.Address) && Ci.Equals(i.DeclaredName, sym)))),
            _ => throw new ArgumentException("未知分析视图")
        };
        int start = args["offset"]?.GetValue<int>() ?? 0, limit = args["limit"]?.GetValue<int>() ?? 50;
        var rows = items.ToArray(); var page = rows.Skip(start).Take(limit).ToArray();
        return new
        {
            manualCpu = a.manualCpu,
            observedCpu = a.observedCpu,
            view,
            jobId = job,
            fingerprint = fp,
            sources = a.sources,
            modules = a.units.Count,
            tableCacheHits = a.tableCacheHits,
            variables = a.declarations.Count,
            labelHints = a.symbols.Count - a.declarations.Count,
            issueCount = a.issues.Count,
            inferredAccess = a.refs.Count(x => x.Evidence == "inferred_result_first"),
            unknownAccess = a.refs.Count(x => x.Access == "unknown"),
            unresolvedSymbols = a.refs.Count(x => x.Scope == null),
            warnings = a.warnings.Distinct(),
            nativeBuild = "not_run",
            lineBasis = "MNM 按文件行，独立 ST 和 XML 按各模块 ST 正文行，均从 1 起",
            total = rows.Length,
            items = page,
            nextOffset = start + page.Length < rows.Length ? (int?)(start + page.Length) : null
        };
    }
}
