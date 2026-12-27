using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

sealed partial class Analysis
{
    // Verified against the Simplified Chinese KV-X500/X300 instruction reference shipped locally.
    // An updated chapter requires review of its diagrams before re-enabling automatic binding.
    const string ManualSource = "kv12_manual";
    record ManualBlock(string Name, string LeftRail, string RightRail);
    record Chapter(string File, string Digest, ManualBlock[] Blocks);
    static readonly Chapter[] Chapters =
    [
        new("03_33_FBFUN_Motion.html", "010DA1ACB4EDB4EB2B70DF57F48A82AF76820FE9186C2C712C46FE0041042C48",
            [new("MC_Jog", "JogForward", "Done"), new("MC_Power", "Enable", "Status"),
             new("MC_OperationEnable", "Enable", "Status")]),
        new("03_34_FBFUN_EtherCAT.html", "58218493002C3995EEB265DC3EA9AF43A295EDED767095C6F3FF2BE549DF5AC2",
            [new("EC_CoE_SDORead", "Execute", "Done"), new("EC_CoE_SDOWrite", "Execute", "Done")]),
        new("03_19_FBFUN_Storage.html", "CFBE9187B85BBB7B2B169F50461F14CA2B3ECE4EEA381B76947D84FDB07E36BE",
            [new("StorageDeleteFile", "Execute", "Done"), new("StoragePrint", "Execute", "Done"),
             new("StorageReadLine", "Execute", "Done")]),
        new("03_04_FBFUN_TimerCounter.html", "815F5CF2097B5C16E75D3BFF94D56D408B3DA5D1CC1BE1E8F2281B7EA9576ADC", [new("TON", "In", "Q")])
    ];
    static string ManualRoot => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonDocuments),
        "KEYENCE", "KVS12", "ManualHelp", "2052", "htmlhelp");
    string? observedCpu, manualCpu;
    static string? ArchiveCpu(IEnumerable<EditorProbe.Node> nodes)
    {
        var cpus = nodes.Where(n => n.Depth == 1 && n.Name.StartsWith("[0]", StringComparison.Ordinal))
            .Select(n => n.Name[3..].Trim()).Where(n => n.StartsWith("KV-", StringComparison.Ordinal)).Distinct().ToArray();
        return cpus.Length == 1 ? cpus[0] : null;
    }

    void LoadManual(string cpu)
    {
        if (cpu is not ("KV-X520" or "KV-X310")) throw new ArgumentException("manualCpu 仅支持 KV-X520 或 KV-X310");
        if (observedCpu != null && observedCpu != cpu) throw new IOException("工程 CPU 不符或不唯一：" + observedCpu);
        manualCpu = cpu;
        keys.Add("kv12-layout-v1:" + cpu);
        if (observedCpu == null) warnings.Add("独立文件的 CPU 由调用方指定，未核实工程机型");
        warnings.Add("手册匹配 KV-X500/X300 系列，未检查固件、选件和实际轴配置。隐式端口不生成直接引用。");
        foreach (var chapter in Chapters)
        {
            string file = Path.Combine(ManualRoot, chapter.File);
            var info = new FileInfo(file);
            if (!info.Exists || info.Length > 4194304 || info.Attributes.HasFlag(FileAttributes.ReparsePoint))
                throw new IOException("缺少相符的本机 KV STUDIO 12 简体中文指令手册：" + file);
            for (var dir = info.Directory; dir != null; dir = dir.Parent)
                if (dir.Attributes.HasFlag(FileAttributes.ReparsePoint)) throw new IOException("拒绝手册链接目录");
            using var stream = File.OpenRead(file);
            if (stream.Length > 4194304) throw new IOException("手册章节过大");
            byte[] bytes = new byte[stream.Length];
            stream.ReadExactly(bytes);
            var digest = Convert.ToHexString(SHA256.HashData(bytes));
            if (digest != chapter.Digest) throw new IOException("手册版本未核对，拒绝自动映射：" + file);
            keys.Add(digest);
            sources.Add(new { path = file, fingerprint = digest, format = ManualSource, cpu });
            string html = Encoding.UTF8.GetString(bytes);
            foreach (var block in chapter.Blocks) ReadBlock(block, html, file);
        }
    }

    void ReadBlock(ManualBlock block, string html, string file)
    {
        var name = block.Name;
        if (units.Any(u => Ci.Equals(u.Name, name)) || signatures.ContainsKey(name))
            throw new IOException("工程或补充声明与原厂 FB 同名：" + name);
        int anchor = html.IndexOf($"id=\"TOC_{name}\"", StringComparison.Ordinal);
        if (anchor < 0) throw new IOException("手册条目缺失：" + name);
        var section = html.Substring(anchor, Math.Min(html.Length - anchor, 45000));
        var tables = Tags(section, "table").Take(3).ToArray();
        var header = Cells(Tags(tables[1], "tr").ElementAt(1));
        var sig = new Signature(name, file, ManualSource, new(Ci));
        foreach (var row in Tags(tables[2], "tr").Skip(1))
        {
            var fields = Cells(row);
            var (access, direction) = fields[1] switch
            {
                "IN" => ("read", "input"),
                "OUT" => ("write", "output"),
                "IN-OUT" => ("read_write", "in_out"),
                _ => throw new IOException("未知手册方向：" + name)
            };
            sig.Ports.Add(fields[0], new(fields[0], access, fields[2] == "-" ? null : fields[2],
                file, ManualSource, direction, (uint)sig.Ports.Count, name));
        }
        string prototype = name + "_instance(" + string.Join(",", sig.Ports.Keys) + ");";
        if (header[0] != name || header[2] != "FB" || Regex.Replace(header[^1], @"\s", "") != prototype ||
            sig.Ports[block.LeftRail].Access != "read" || sig.Ports[block.RightRail].Access != "write")
            throw new IOException("手册 ST 原型与接口表不一致：" + name);
        signatures.Add(name, sig);
        layouts.Add(name, sig.Ports.Values.Where(p => p.Name != block.LeftRail && p.Name != block.RightRail).ToArray());
    }
    static IEnumerable<string> Tags(string text, string tag) =>
        Regex.Matches(text, "<" + tag + @"\b[^>]*>(.*?)</" + tag + ">", RegexOptions.Singleline,
            TimeSpan.FromSeconds(1)).Select(m => m.Groups[1].Value);
    static string[] Cells(string row) => Tags(row, "td")
        .Select(c => WebUtility.HtmlDecode(Regex.Replace(c, "<[^>]*>", "")).Trim()).ToArray();
}
