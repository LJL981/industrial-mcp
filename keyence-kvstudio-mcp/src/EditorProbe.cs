using System.Windows.Automation;
using System.Diagnostics;
using System.Text.Json;
using System.Drawing.Imaging;

static class EditorProbe
{
    public static string Exe => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
            @"KEYENCE\KVS12G\KVS12\KVS\Kvs.exe");
    public record Node(int Id, int? Parent, int Depth, string Name);
    static nint Next(nint tree, int relation, nint node) => Win.SendMessage(tree, 0x110a, relation, node);
    static void Expand(nint tree, nint item, int depth, HashSet<nint> seen)
    {
        while (item != 0)
        {
            if (depth > 64 || seen.Count > 20000 || !seen.Add(item)) throw new IOException("原厂树结构异常");
            var child = Next(tree, 4, item);
            if (child != 0)
            {
                Win.SendMessage(tree, 0x1102, 2, item);
                Expand(tree, child, depth + 1, seen);
            }
            item = Next(tree, 1, item);
        }
    }
    static List<Node> Read(nint tree, int count)
    {
        Expand(tree, Next(tree, 0, 0), 0, []);
        var root = AutomationElement.FromHandle(tree);
        if (root.Current.AutomationId != "ProjectTreeView") throw new IOException("非工程树控件");
        List<Node> nodes = [];
        void Visit(AutomationElement e, int? parent, int depth)
        {
            if (depth > 64 || nodes.Count > 20000) throw new IOException("UIA 树超限");
            foreach (AutomationElement child in e.FindAll(TreeScope.Children, Condition.TrueCondition))
            {
                if (child.Current.ControlType != ControlType.TreeItem) continue;
                var node = new Node(nodes.Count + 1, parent, depth, child.Current.Name);
                nodes.Add(node);
                Visit(child, node.Id, depth + 1);
            }
        }
        Visit(root, null, 0);
        if (nodes.Count != count || count != (int)Win.SendMessage(tree, 0x1105, 0, 0) || nodes.Any(n => string.IsNullOrWhiteSpace(n.Name)))
            throw new IOException($"工程树不完整，UIA {nodes.Count}，控件 {count}，空名 {nodes.Count(n => n.Name.Length == 0)}");
        return nodes;
    }
    public static string Capture(nint h, string dir)
    {
        if (!Win.GetWindowRect(h, out var rect)) return "no_bounds";
        int w = rect.Right - rect.Left, height = rect.Bottom - rect.Top;
        if (w < 200 || height < 150 || w > 6000 || height > 4000) return "invalid_bounds";
        using var image = new Bitmap(w, height, PixelFormat.Format24bppRgb);
        using (var g = Graphics.FromImage(image))
        {
            var dc = g.GetHdc();
            try { if (!Win.PrintWindow(h, dc, 2)) return "print_failed"; }
            finally { g.ReleaseHdc(dc); }
        }
        HashSet<int> colors = [];
        int varied = 0;
        for (int y = 0; y < height; y += 4)
        {
            var line = new HashSet<int>();
            for (int x = 0; x < w; x += 4) { int c = image.GetPixel(x, y).ToArgb(); line.Add(c); colors.Add(c); }
            if (line.Count > 6) varied++;
        }
        if (colors.Count < 24 || varied < height / 40) return "blank_rejected";
        image.Save(Path.Combine(dir, "editor.png"), ImageFormat.Png); return "captured";
    }
    static void Stage(string text) { Console.WriteLine(text); Console.Out.Flush(); }
    public static int Run(string path, string cpu, string dir, string artifacts, int replaceCount)
    {
        try
        {
            bool interactive = !NativeJobs.IsPrivate(artifacts);
            artifacts = artifacts.Replace("private_", "");
            string desktop = Win.Isolate(interactive);
            if (!File.Exists(path) || FileVersionInfo.GetVersionInfo(Exe).FileMajorPart != 12)
                throw new IOException("副本或 12G 安装身份不匹配");
            Stage("isolated");
            var name = Path.GetFileNameWithoutExtension(path);
            uint before = Win.GetClipboardSequenceNumber();
            using var editor = new Win.Editor(Exe, path, desktop);
            Stage("opening:" + editor.Pid);
            var timer = Stopwatch.StartNew();
            nint main = 0, tree = 0;
            int count = 0;
            string title = "";
            long stable = 0;
            while (timer.Elapsed.TotalSeconds < 35)
            {
                if (editor.Done(250)) throw new IOException($"隔离进程提前退出 {editor.ExitCode:X}");
                var hits = Win.Windows(editor.Pid).Where(h => Win.Text(h).StartsWith("KV STUDIO -") && Win.Text(h, true).StartsWith("WindowsForms")).ToArray();
                if (hits.Length > 1) throw new IOException("多个候选主窗口");
                if (hits.Length == 0) { tree = 0; continue; }
                main = hits[0]; if (title != Win.Text(main)) Stage("window:" + Win.Text(main)); title = Win.Text(main);
                if (!title.EndsWith("[" + name + "]", StringComparison.OrdinalIgnoreCase) || !title.Contains(cpu + "]")) { tree = 0; continue; }
                var candidates = Win.Windows(editor.Pid, main).Where(h => Win.Text(h, true).Contains("SysTreeView32") &&
                    AutomationElement.FromHandle(h).Current.AutomationId == "ProjectTreeView").ToArray();
                if (candidates.Length != 1) { tree = 0; continue; }
                var total = (int)Win.SendMessage(candidates[0], 0x1105, 0, 0);
                if (total <= 0) { tree = 0; continue; }
                if (tree != candidates[0] || total != count)
                {
                    tree = candidates[0]; count = total; stable = timer.ElapsedMilliseconds; Stage("loading:" + total);
                }
                if (timer.ElapsedMilliseconds - stable >= 1700) break;
            }
            if (tree == 0 || timer.ElapsedMilliseconds - stable < 1700 || timer.Elapsed.TotalSeconds >= 35)
                throw new IOException("未确认副本标题、型号及工程树：" + title);
            editor.VerifyWindow(main, desktop);
            if (!interactive && artifacts != "tree")
            {
                Win.ShowWindowAsync(main,5);
                Thread.Sleep(450);
                editor.VerifyWindow(main,desktop);
            }
            Stage("reading");
            string screenshot;
            try { screenshot = interactive ? Capture(main, dir) : "not_requested"; }
            catch (Exception e) when (e is ArgumentException or System.Runtime.InteropServices.ExternalException or IOException)
            {
                screenshot = "capture_failed";
            }
            var rows = Read(tree, count);
            if (Win.Text(main) != title || editor.Done() || !Win.Windows(editor.Pid, main).Contains(tree))
                throw new IOException("工程身份已变化");

            object? variables = null, diagnostics = null;
            string nativeBuild = "not_run";
            string[] dialogText = [];
            if (artifacts == "seed")
            {
                if(interactive || replaceCount!=0) throw new IOException("只允许独立站新建");
                Win.PostMessage(main,0x112,0xf030,0); Thread.Sleep(400);
                Stage("import_xml");
                NativeOps.Import(editor.Pid,main,Path.Combine(dir,"changes.xml"),title,0);
                Thread.Sleep(1800);
                editor.VerifyWindow(main,desktop);
                Stage("save_copy");
                NativeOps.Save(editor.Pid,main,title);
            }
            if (artifacts == "import")
            {
                Stage("import_xml");
                NativeOps.Import(editor.Pid, main, Path.Combine(dir, "changes.xml"), title, replaceCount);
            }
            if (artifacts is "build" or "import" or "verify")
            {
                if (artifacts == "build") { Win.PostMessage(main, 0x112, 0xf030, 0); Thread.Sleep(400); }
                Stage("converting");
                nativeBuild = NativeOps.Build(editor.Pid, main, out dialogText);
                editor.VerifyWindow(main, desktop);
                Stage("diagnostics");
                if (interactive) { try { screenshot = Capture(main, dir); } catch (Exception) { screenshot = "capture_failed"; } }
                diagnostics = interactive ? BuildEvidence.Collect(editor.Pid, main, dir, rows) :
                    TextEvidence.Export(editor.Pid, main, path, dir, nativeBuild);
                var result = JsonSerializer.SerializeToNode(diagnostics, new JsonSerializerOptions(JsonSerializerDefaults.Web))!;
                var parsed = result["parsed"];
                if (parsed != null && (parsed["success"]?.GetValue<bool>() != true ||
                    parsed["passed"]?.GetValue<bool>() != (nativeBuild == "passed"))) nativeBuild = "conflict";
                File.WriteAllText(Path.Combine(dir, "build.json"), JsonSerializer.Serialize(new
                {
                    nativeBuild,
                    dialogText,
                    diagnostics,
                    artifacts,
                    pid = editor.Pid,
                    desktop,
                    screenshot,
                    clipboardSequenceChanged = before != Win.GetClipboardSequenceNumber(),
                    capturedUtc = DateTimeOffset.UtcNow
                }, new JsonSerializerOptions(JsonSerializerDefaults.Web)));
                if (artifacts is "import" or "verify" && nativeBuild != "passed") throw new IOException("副本转换失败，不发布");
                if (artifacts == "import")
                {
                    Stage("save_copy"); NativeOps.Save(editor.Pid, main, title);
                }
            }
            if (artifacts is "all" or "audit" or "verify")
            {
                Mnemonic.Export(editor.Pid, main, dir, Stage);
                if (editor.Done() || Win.Text(main) != title || !Win.Windows(editor.Pid, main).Contains(tree))
                    throw new IOException("导出后工程身份变化");
            }
            editor.VerifyWindow(main, desktop);
            if (artifacts is "audit" or "verify")
            {
                Stage("export_variables");
                variables = NativeOps.Variables(editor.Pid, main, dir);
            }
            bool dirty = Win.Text(main) == title[..^1] + " *]";
            if (Win.Text(main) != title && !dirty) throw new IOException("任务结束前工程身份变化");
            var uiRestrictions = editor.Verify();
            Stage("closing");
            Win.PostMessage(main, 0x10, 0, 0);
            if (dirty) NativeOps.Discard(editor.Pid, path);
            bool closed = editor.Done(6500);
            File.WriteAllText(Path.Combine(dir, "report.json"), JsonSerializer.Serialize(new
            {
                pid = editor.Pid,
                desktop,
                title,
                version = FileVersionInfo.GetVersionInfo(Exe).ProductVersion,
                nodeCount = count,
                screenshot,
                closed,
                origin = "ProjectTreeView",
                nodes = rows,
                artifacts,
                variables,
                diagnostics,
                dialogText,
                mnemonicExport = artifacts is "all" or "audit" or "verify" ? "confirmed" : "not_requested",
                isolation = interactive ? "protected_desktop" : "private_station",
                uiRestrictions,
                clipboardSequenceChanged = before != Win.GetClipboardSequenceNumber(),
                clipboardReadRestricted = (uiRestrictions & 2) != 0,
                clipboardWriteRestricted = (uiRestrictions & 4) != 0,
                nativeBuild
            }, new JsonSerializerOptions(JsonSerializerDefaults.Web)));
            return 0;
        }
        catch (Exception e) { Console.Error.WriteLine(e.ToString()); return 1; }
    }
}
