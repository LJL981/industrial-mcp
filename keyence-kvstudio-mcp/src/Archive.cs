using System.Text.Json;

sealed partial class Analysis
{
    sealed record VariableFile(string File, string Sha256, int Rows);
    sealed record Archive(string Origin, bool Closed, string Coverage, string SourceFingerprint, int NodeCount,
        List<EditorProbe.Node> Nodes, Mnemonic.Inventory Inventory, VariableFile? Variables, string? Title, string? NativeBuild, string? Artifacts, Entry[]? Files);

    Snapshot? variableTable;
    string evidence = "unverified";
    Archive ReadArchive(string path)
    {
        var file = Snapshot.Load(path, manifest: true);
        var data = file.Manifest ?? throw new IOException("清单为空");
        var report = JsonSerializer.Deserialize<Archive>(data, new JsonSerializerOptions(JsonSerializerDefaults.Web))
            ?? throw new IOException("无法读取工程树清单");
        if (report is not { Origin: "ProjectTreeView", Closed: true, Coverage: "tree_and_mnemonics", Nodes: not null, Inventory.Files: not null } ||
           report.Nodes.Count != report.NodeCount || report.NodeCount is < 1 or > 20000)
            throw new IOException("需要已正常关闭、包含助记符清单的原厂任务");
        for (int i = 0; i < report.Nodes.Count; i++)
        {
            var n = report.Nodes[i];
            if (n == null || n.Id != i + 1 || string.IsNullOrWhiteSpace(n.Name) || n.Depth is < 0 or > 64 ||
             (n.Parent is int id ? (id < 1 || id >= n.Id || report.Nodes[id - 1].Depth + 1 != n.Depth) : n.Depth != 0))
                throw new IOException("原厂树父子关系无效");
        }
        evidence = PairEvidence.Check(System.Text.Json.Nodes.JsonNode.Parse(data)!.AsObject(),Path.GetDirectoryName(file.PathName)!);
        observedCpu = ArchiveCpu(report.Nodes) ?? "unknown";
        if (report.Title is string title && System.Text.RegularExpressions.Regex.Match(title,
            @"\[编辑器:\s*(KV-[A-Za-z0-9]+)\]") is { Success: true } match && match.Groups[1].Value != observedCpu)
            observedCpu = "ambiguous";
        // Never resolve file names from the manifest. Inspect only the sibling output directory.
        var folder = Path.Combine(Path.GetDirectoryName(file.PathName)!, "mnemonic");
        if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0) throw new IOException("拒绝链接目录");
        var files = Directory.GetFiles(folder);
        if (files.Length > 4096 || files.Sum(p => new FileInfo(p).Length) > 33554432) throw new IOException("归档过大，请按模块分批");
        var observed = Mnemonic.Verify(folder, report.Nodes);
        if (report.Inventory.Status != observed.Status || report.Inventory.UnmatchedTreeNodes == null ||
                !observed.UnmatchedTreeNodes.SequenceEqual(report.Inventory.UnmatchedTreeNodes) ||
                !observed.Files.SequenceEqual(report.Inventory.Files)) throw new IOException("文件摘要、名称或节点映射与清单不一致");
        sources.Add(new { path = file.PathName, file.Fingerprint, report.SourceFingerprint, format = "archive", evidence, mapping = observed.Status });
        keys.Add(file.Fingerprint);
        if (report.Variables is { } vars)
        {
            if (vars.File != "variables.txt") throw new IOException("变量表名称异常");
            var table = Snapshot.Load(Path.Combine(Path.GetDirectoryName(file.PathName)!, vars.File));
            if (table.Files[0].Sha256 != vars.Sha256 || table.Items.Count != vars.Rows || table.Items.Any(i => !i.Origin.StartsWith("KV16:"))) throw new IOException("变量表与清单不一致");
            RequireTable(table);
            variableTable = table;
            AddSnapshot(table, declarationsOnly: true);
        }
        warnings.Add("已核对本地清单与文件一致性，未检查当前 KPR 或编辑器状态");
        if (observed.Status != "matched") warnings.Add("清单存在未匹配项，只分析唯一匹配的文件");
        foreach (var record in observed.Files.Where(r => r.NodeId != null))
        {
            var snapshot = Snapshot.Load(Path.Combine(folder, record.File));
            if (snapshot.Files[0].Sha256 != record.Sha256) throw new IOException("读取期间助记符已变化");
            AddSnapshot(snapshot, record.NodeId);
        }
        if (!observed.Files.Any(r => r.NodeId != null)) throw new IOException("没有匹配的模块");
        return report;
    }
}
