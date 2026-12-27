using System.Text.Json;
using KvStudioMcp.Models;

sealed partial class Analysis
{
    record Signature(string Target, string File, string Source, Dictionary<string, Pin> Ports);
    readonly Dictionary<string, Signature> signatures = new(Ci);

    void IndexSignatures(Snapshot snapshot, bool system)
    {
        if (snapshot.Ext is not (".st" or ".xml")) return;
        var ports = snapshot.Items.Where(i => i.Kind == "variable" && Direction(i.Origin) != null)
            .ToLookup(i => i.Scope, Ci);
        var blocks = snapshot.Items.Where(i => i.Kind == "function_block").ToArray();
        if (system && blocks.Length == 0) throw new ArgumentException("系统文件中未发现 FB");
        foreach (var block in blocks)
        {
            var target = block.Scope == "" ? block.Name : block.Scope + "/" + block.Name;
            var signature = new Signature(target, snapshot.PathName, system ? "system_supplied" : "project", new(Ci));
            if (!signatures.TryAdd(target, signature)) throw new IOException("FB 签名来源不唯一：" + target);
            var orders = new HashSet<uint>();
            foreach (var item in ports[target])
            {
                var order = item.Detail is IecVarDef v ? v.ParameterOrder :
                    JsonSerializer.SerializeToNode(item.Detail)?["parameterOrder"]?.GetValue<uint>();
                if (order == null || !orders.Add(order.Value) || string.IsNullOrWhiteSpace(item.DataType))
                    throw new IOException("FB 参数序号重复或缺少序号、类型：" + target + "." + item.Name);
                var access = Direction(item.Origin)!;
                var direction = access switch { "read" => "input", "write" => "output", _ => "in_out" };
                if (!signature.Ports.TryAdd(item.Name, new(item.Name, access, item.DataType, signature.File,
                    signature.Source, direction, order.Value, target)))
                    throw new IOException("FB 形参重复：" + target + "." + item.Name);
            }
        }
    }

    IEnumerable<object> Signatures(string? module, string? query)
    {
        var counts = calls.Where(c => c.Kind == "FB").ToLookup(c => c.Target, Ci);
        bool Match(string value) => query == null || value.Contains(query, StringComparison.OrdinalIgnoreCase);
        foreach (var target in signatures.Keys.Concat(counts.Select(g => g.Key)).Distinct(Ci))
        {
            if (module != null && !Ci.Equals(module, target)) continue;
            var signature = signatures.GetValueOrDefault(target);
            var layout = layouts.GetValueOrDefault(target);
            var callsForType = counts[target].Count();
            if (signature == null || signature.Ports.Count == 0)
            {
                if (Match(target)) yield return new { target, calls = callsForType,
                    source = signature?.Source ?? "unresolved", file = signature?.File, portCount = signature?.Ports.Count, pin = (Pin?)null };
                continue;
            }
            foreach (var pin in signature.Ports.Values.OrderBy(p => p.Order))
            {
                if (!Match(target) && !Match(pin.Name)) continue;
                int index = layout == null ? -1 : Array.IndexOf(layout, pin);
                yield return new { target, calls = callsForType, signature.Source, signature.File,
                    manualAnchor = pin.Source == ManualSource ? "TOC_" + target : null,
                    portCount = signature.Ports.Count,
                    pin, orderBasis = pin.Source == ManualSource ? "manual_st" : Path.GetExtension(pin.File).Equals(".xml", StringComparison.OrdinalIgnoreCase)
                        ? "orderWithinParamSet" : "st_declaration", visiblePosition = index < 0 ? (int?)null : index + 1 };
            }
        }
    }
}
