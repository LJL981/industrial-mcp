using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

sealed partial class Analysis
{
    record Pin(string Name, string Access, string? Type, string File, string Source, string Direction, uint Order, string Target);
    string? globalScope;
    readonly Dictionary<string, Symbol> globals = new(Ci);
    readonly Dictionary<string, Pin[]> layouts = new(Ci);
    readonly Dictionary<string, List<Symbol>> byAddress = new(Ci);
    static string? Direction(string? origin) => origin switch
    {
        "VAR_INPUT" or "InputVars" => "read",
        "VAR_OUTPUT" or "OutputVars" => "write",
        "VAR_IN_OUT" or "InoutVars" => "read_write",
        _ => null
    };
    // Only explicit port names establish the order of visible mnemonic operands.
    void IndexBindings(JsonObject? pins)
    {
        foreach (var s in declarations.Values)
        {
            if (s.Origin == "GlobalVars" && Ci.Equals(s.Scope, globalScope))
            {
                if (declarations.ContainsKey(Key("", s.Name))) throw new ArgumentException("全局变量重名：" + s.Name);
                globals.Add(s.Name, s);
            }
            if (string.IsNullOrWhiteSpace(s.Address)) continue;
            if (!byAddress.TryGetValue(s.Address, out var list)) byAddress[s.Address] = list = [];
            list.Add(s);
        }
        if (globalScope != null && globals.Count == 0) throw new ArgumentException("找不到全局声明作用域：" + globalScope);
        if (globalScope == null && symbols.Any(s => s.Origin == "GlobalVars" && s.Scope != ""))
            warnings.Add("请用 globalScope 显式选择 XML 全局变量所属配置或资源");
        if (byAddress.Values.Any(g => g.Count > 1))
            warnings.Add("存在同址声明。按地址可查询全部引用，多个候选不会自动绑定。");
        if (pins == null) return;
        if (pins.Count is 0 or > 256) throw new ArgumentException("fbPins 需要 1 至 256 个 FB");
        foreach (var (type, fields) in pins)
        {
            if (layouts.ContainsKey(type)) throw new ArgumentException("重复指定 FB 可见顺序：" + type);
            if (!signatures.TryGetValue(type, out var signature) || fields is not JsonArray names || names.Count is 0 or > 256)
                throw new ArgumentException("需要已声明的 FB 及可见形参列表：" + type);
            var seen = new HashSet<string>(Ci);
            var layout = new List<Pin>();
            foreach (var field in names)
            {
                var name = field?.GetValue<string>() ?? "";
                if (!seen.Add(name) || !signature.Ports.TryGetValue(name, out var pin))
                    throw new ArgumentException("形参缺失、重复或方向未知：" + type + "." + name);
                layout.Add(pin);
            }
            if (!layouts.TryAdd(type, layout.ToArray())) throw new ArgumentException("重复 FB：" + type);
        }
    }
    Pin[]? Pins(string target, int count, int line)
    {
        if (!layouts.TryGetValue(target, out var pins)) return null;
        if (pins.Length == count) return pins;
        IssueAt(line, target + " 可见参数数量不符，保留未知方向");
        return null;
    }
    static readonly Regex Device = new(@"^(?:DM|EM|FM|W|MR|LR|CR|R|B|CM|TM|Z|T|C)[0-9]+$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
    IEnumerable<object> Interfaces(string? module, string? query)
    {
        var groups = calls.Where(c => c.Kind == "FB" && c.Language == "MNM" &&
            (module == null || Ci.Equals(c.Module, module)) &&
            (query == null || c.Target.Contains(query, StringComparison.OrdinalIgnoreCase)))
            .GroupBy(c => (Target: c.Target.ToUpperInvariant(), Count: c.Arguments.Length));
        foreach (var group in groups)
        {
            var sample = group.First();
            for (int i = 0; i < group.Key.Count; i++)
            {
                var examples = group.Select(c => c.Arguments[i]).Distinct(Ci).Take(3).ToArray();
                yield return new
                {
                    sample.Target,
                    arity = group.Key.Count,
                    position = i + 1,
                    calls = group.Count(),
                    pin = group.All(c => c.Pins != null) ? sample.Pins?[i] : null,
                    boundCalls = group.Count(c => c.Pins != null),
                    examples,
                    placeholders = group.Count(c => c.Arguments[i] == "???"),
                    firstModule = sample.Module,
                    firstLine = sample.Line
                };
            }
        }
    }
    IEnumerable<object> Devices(string? module, string? query)
    {
        var hits = refs.Where(r => r.Address != null && (module == null || Ci.Equals(module, r.Module)))
            .ToLookup(r => r.Address!, Ci);
        var addresses = byAddress.Where(x => module == null || x.Value.Any(s => Ci.Equals(s.Scope, module)))
            .Select(x => x.Key).Concat(hits.Select(g => g.Key)).Distinct(Ci);
        foreach (var address in addresses)
        {
            var labels = byAddress.GetValueOrDefault(address) ?? [];
            if (query != null && !address.Contains(query, StringComparison.OrdinalIgnoreCase) &&
                !labels.Any(s => s.Name.Contains(query, StringComparison.OrdinalIgnoreCase))) continue;
            var rows = hits[address];
            yield return new
            {
                address,
                declarations = labels,
                ambiguous = labels.Count > 1,
                references = rows.Count(),
                read = rows.Count(x => x.Access == "read"),
                write = rows.Count(x => x.Access == "write"),
                readWrite = rows.Count(x => x.Access == "read_write"),
                unknown = rows.Count(x => x.Access == "unknown")
            };
        }
    }
}
