using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;

record Entry(string File, long Bytes, string Sha256);
sealed partial class Snapshot
{
    public required string PathName;
    public string Ext => Path.GetExtension(PathName).ToLowerInvariant();
    public List<Entry> Files = [];
    public List<string> Missing = [], Errors = [], Warnings = [], Unread = [];
    public List<Item> Items = [];
    public string Fingerprint = "", Xsd = "not_applicable";
    public string? Cpu;
    public bool KnownLayout;
    public List<string> CpuEvidence = [];
    public object Source => new
    {
        path = PathName,
        kind = Ext == ".kpr" ? "disk_project" : "standalone_file",
        format = Ext,
        fingerprint = Fingerprint,
        editorState = "unknown",
        cpu = Cpu,
        cpuEvidence = CpuEvidence,
        missing = Missing,
        unread = Unread
    };

    static IEnumerable<string> Inputs(string file)
    {
        yield return file;
        if (!Path.GetExtension(file).Equals(".kpr", StringComparison.OrdinalIgnoreCase)) yield break;
        var stem = Path.GetFileNameWithoutExtension(file);
        foreach (var n in new[]{"All.prgx","All.kstx","UnitSet.ue2",stem+".lbl","WsTreeEnv.xml","DocumentWindowInfo.xml",
                    stem+".ftc",stem+".hxm",stem+".mil",stem+".oua"}.Concat(Enumerable.Range(1, 8).Select(i => stem + ".cm" + i)))
            yield return Path.Combine(Path.GetDirectoryName(file)!, n);
    }

    public byte[]? Manifest;
    // Cache validated stand-alone declarations only. Always hash the actual bytes under a read lock.
    static readonly object CacheLock = new();
    static Snapshot? lastTable;
    public bool CacheHit;
    static string RuntimeKey() => typeof(Snapshot).Assembly.ManifestModule.ModuleVersionId + "|" + (File.Exists(EditorProbe.Exe) ? File.GetLastWriteTimeUtc(EditorProbe.Exe).Ticks : 0);
    static string? cachedRuntime;
    public static Snapshot Load(string path, bool manifest = false) => LoadCore(path,manifest,"tree.json");
    public static Snapshot Output(string folder) => LoadCore(Path.Combine(folder,"output.txt"),true,"output.txt");
    public static Snapshot Conversion(string folder) => LoadCore(Path.Combine(folder,"conversion","report.json"),true,"report.json");
    static Snapshot LoadCore(string path, bool manifest, string expected)
    {
        if (!Path.IsPathFullyQualified(path) || path.StartsWith(@"\\") || path.StartsWith("//") ||
            path.Skip(2).Contains(':')) throw new ArgumentException("请指定本地文件绝对路径");
        var s = new Snapshot { PathName = Path.GetFullPath(path) };
        if (OperatingSystem.IsWindows() && new DriveInfo(Path.GetPathRoot(s.PathName)!).DriveType == DriveType.Network)
            throw new ArgumentException("请使用本地工程副本");
        if (manifest && !Path.GetFileName(s.PathName).Equals(expected, StringComparison.OrdinalIgnoreCase)) throw new ArgumentException("只支持 tree.json 清单");
        if (!manifest && s.Ext is not (".kpr" or ".mnm" or ".xml" or ".st" or ".tsv" or ".txt"))
            throw new ArgumentException("仅支持 .kpr、.mnm、.st、IEC .xml 和九列 .tsv/.txt");
        var inputs = Inputs(s.PathName).ToArray();
        for (var dir = new DirectoryInfo(Path.GetDirectoryName(s.PathName)!); dir != null; dir = dir.Parent)
            if (dir.Exists && (dir.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("请直接指定原始本地目录，避免链接导致来源混淆");
        var streams = new List<FileStream>();
        var buffers = new Dictionary<string, byte[]>(StringComparer.OrdinalIgnoreCase);
        try
        {
            foreach (var name in inputs)
            {
                if (!File.Exists(name))
                {
                    if (name == s.PathName) throw new FileNotFoundException("指定文件不存在或不可读");
                    if (Path.GetFileName(name) is "All.prgx" or "UnitSet.ue2" || name.EndsWith(".lbl"))
                        s.Missing.Add(Path.GetFileName(name));
                    continue;
                }
                if ((File.GetAttributes(name) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("不跟随工程文件链接");
                var h = new FileStream(name, FileMode.Open, FileAccess.Read, FileShare.Read);
                streams.Add(h);
                if ((manifest && h.Length > 8388608) || h.Length > 128L * 1024 * 1024 || (s.Ext != ".kpr" && h.Length > (s.Ext == ".txt" ? 64 : s.Ext == ".mnm" ? 16 : 8) * 1024 * 1024))
                    throw new IOException("文件超过读取上限");
                var n = Path.GetFileName(name);
                byte[] hash;
                if (name == s.PathName || n.EndsWith(".lbl", StringComparison.OrdinalIgnoreCase) || n is "WsTreeEnv.xml" or "DocumentWindowInfo.xml" or "UnitSet.ue2")
                {
                    var data = new byte[h.Length];
                    h.ReadExactly(data);
                    buffers[n] = data;
                    hash = SHA256.HashData(data);
                }
                else hash = SHA256.HashData(h);
                s.Files.Add(new(n, h.Length, Convert.ToHexString(hash)));
            }
            var key = s.PathName.ToUpperInvariant() + "\n" + string.Join("\n", s.Files.Select(e => e.File + "|" + e.Sha256));
            s.Fingerprint = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(key)));
            var main = buffers[Path.GetFileName(s.PathName)];
            bool table = !manifest && s.Ext is (".tsv" or ".txt");
            if (table) lock (CacheLock)
            {
                if (lastTable?.Fingerprint == s.Fingerprint && cachedRuntime == RuntimeKey())
                {
                    s.KvRows = lastTable.KvRows; s.Items = lastTable.Items; s.Warnings = lastTable.Warnings; s.Unread = lastTable.Unread; s.CacheHit = true;
                    return s;
                }
            }
            if (main.Length == 0) s.Errors.Add("空文件");
            else if (manifest) s.Manifest = main;
            else if (s.Ext == ".kpr") s.Native(main, buffers);
            else s.Standalone(main);
            if (inputs.Any(f => File.Exists(f) != s.Files.Any(x => x.File == Path.GetFileName(f))))
                throw new IOException("读取期间关联文件集合发生变化");
            if (table && s.Errors.Count == 0) lock (CacheLock) { lastTable = s; cachedRuntime = RuntimeKey(); }
            return s;
        }
        finally { foreach (var h in streams) h.Dispose(); }
    }

    static XDocument Xml(byte[] data)
    {
        using var reader = XmlReader.Create(new MemoryStream(data), new XmlReaderSettings
        {
            DtdProcessing = DtdProcessing.Prohibit,
            XmlResolver = null,
            MaxCharactersInDocument = 12_000_000
        });
        while (reader.Read()) if (reader.Depth > 96) throw new FormatException("XML 层级超限");
        return XDocument.Load(new MemoryStream(data), LoadOptions.SetLineInfo);
    }

    void Native(byte[] data, Dictionary<string, byte[]> files)
    {
        if (data.Length < 40 || !data.AsSpan().StartsWith("PROJECT\0"u8))
            throw new FormatException("不支持或损坏的 KPR 文件头");
        KnownLayout = BitConverter.ToUInt32(data, 24) == data.Length - 40;
        if (!KnownLayout)
            Warnings.Add("入口长度字段与已测 KPR 布局不一致，无法排除截断或不同版本");
        Unread.AddRange(["原生程序正文与梯形图网络", "原生变量声明及地址", "编辑器未保存内容"]);
        Warnings.Add("只核对已知同目录文件。工作区和窗口记录可能过期，不代表当前工程完整对象表");
        if (Missing.Count > 0) Warnings.Add("缺少常见配套文件，无法确认工程完整性");
        if (Directory.EnumerateFiles(Path.GetDirectoryName(PathName)!, "*.kpr").Take(2).Count() > 1)
        {
            Warnings.Add("同目录有多个工程，无法归属共享文件，已跳过 CPU 与缓存索引");
            return;
        }
        var label = Path.GetFileNameWithoutExtension(PathName) + ".lbl";
        if (files.TryGetValue(label, out var labels)) LabelHints(labels, label);
        var cpuRegex = new Regex(@"(?<![A-Z0-9])KV-(?:X\d{3,4}[A-Z]*|[3578]\d{3}[A-Z]*)(?![A-Z0-9])");
        if (files.TryGetValue("UnitSet.ue2", out var units) && units.AsSpan().StartsWith("UNITEDT"u8))
            foreach (var m in cpuRegex.Matches(Encoding.ASCII.GetString(units)).Select(m => m.Value).Distinct())
                CpuEvidence.Add("UnitSet.ue2:" + m);
        foreach (var file in new[] { "WsTreeEnv.xml", "DocumentWindowInfo.xml" })
        {
            if (!files.TryGetValue(file, out var raw)) continue;
            try
            {
                var doc = Xml(raw);
                if (file == "WsTreeEnv.xml")
                {
                    foreach (var el in doc.Descendants("value.first"))
                    {
                        var name = el.Value.Trim();
                        if (name.Length == 0) continue;
                        var scope = string.Join("/", el.Ancestors("Child").Skip(1).Reverse()
                            .Select(x => x.Element("value.first")?.Value).Where(x => !string.IsNullOrWhiteSpace(x)));
                        Add("tree_hint", name, scope, file, null);
                        if (Regex.IsMatch(name, @"^\[0\]\s+KV-") && cpuRegex.Match(name) is { Success: true } m)
                            CpuEvidence.Add(file + ":" + m.Value);
                    }
                }
                else foreach (var el in doc.Descendants("SaveKey"))
                    Add("window_hint", el.Value, "", file, null);
            }
            catch (Exception ex) when (ex is XmlException or FormatException) { Warnings.Add(file + " 无法读取：" + ex.Message); }
        }
        var cpus = CpuEvidence.Select(x => x.Split(':')[1]).Distinct().ToArray();
        if (cpus.Length == 1 && CpuEvidence.Any(x => x.StartsWith("UnitSet"))) Cpu = cpus[0];
        else Warnings.Add("CPU 型号证据不足或不一致");
    }
}
