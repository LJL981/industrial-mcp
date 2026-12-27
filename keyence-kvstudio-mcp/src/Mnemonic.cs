using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Automation;

static class Mnemonic
{
    public record FileRecord(string File, string Name, int ModuleType, string Device, int? NodeId, string Match,
        int LineCount, int BodyLines, string Sha256);
    public record Inventory(string Status, FileRecord[] Files, int[] UnmatchedTreeNodes);

    public static nint Wait(Func<nint> find, string target, int timeout = 7000)
    {
        long end = Environment.TickCount64 + timeout;
        do
        {
            nint h = find();
            if (h != 0) return h;
            Thread.Sleep(100);
        } while (Environment.TickCount64 < end);
        throw new IOException("未确认原厂控件：" + target);
    }

    // Only named, known menu items in the task PID are eligible. No keyboard or cursor fallback.
    static AutomationElement[] Items(nint handle) => AutomationElement.FromHandle(handle)
        .FindAll(TreeScope.Children, Condition.TrueCondition).Cast<AutomationElement>().ToArray();

    public static AutomationElement Popup(int pid, string name, string sibling)
    {
        AutomationElement? result = null;
        Wait(() =>
        {
            List<AutomationElement> matches = [];
            foreach (var h in Win.Windows(pid).Where(h => Win.Text(h, true).StartsWith("WindowsForms10.Window.20808") && Win.Visible(h)))
            {
                try
                {
                    var items = Items(h);
                    if (items.Any(x => x.Current.Name == sibling))
                        matches.AddRange(items.Where(x => x.Current.Name == name && x.Current.IsEnabled && x.Current.ProcessId == pid));
                }
                catch (ElementNotAvailableException) { }
            }
            if (matches.Count > 1) throw new IOException("候选菜单不唯一");
            result = matches.SingleOrDefault();
            return result == null ? 0 : 1;
        }, name);
        return result!;
    }
    public static void Expand(AutomationElement e)
    {
        ((ExpandCollapsePattern)e.GetCurrentPattern(ExpandCollapsePattern.Pattern)).Expand();
        Thread.Sleep(300);
    }

    public static void Export(int pid, nint main, string dir, Action<string> stage)
    {
        var folder = Path.Combine(dir, "mnemonic");
        if (Directory.Exists(folder) || File.Exists(folder)) throw new IOException("助记符目录冲突");
        Directory.CreateDirectory(folder);
        nint[] Children(nint parent) => Win.Windows(pid, parent).ToArray();
        nint Dialog(string title) => Wait(() => Win.Windows(pid).SingleOrDefault(h => Win.Visible(h) && Win.Text(h, true) == "#32770" && Win.Text(h) == title), title, 12000);
        nint Field(nint w, string cls, int id) => Children(w).Single(h => Win.Text(h, true) == cls && Win.GetDlgCtrlID(h) == id);
        void Confirm(nint w, int id, string label)
        {
            var button = Field(w, "Button", id);
            if (!Win.Visible(w) || !Win.Visible(button) || !Win.Enabled(button) || Win.Value(button) != label ||
                !Win.PostMessage(button, 0xf5, 0, 0)) throw new IOException("对话框按钮未通过核对：" + label);
        }
        stage("mnemonic_menu");
        var bars = Children(main).Where(h => Win.Text(h, true).StartsWith("WindowsForms10.Window.8") && Win.Visible(h))
            .Select(AutomationElement.FromHandle).Where(e => e.Current.ControlType == ControlType.MenuBar);
        var bar = bars.Single();
        InvokePattern Lookup()
        {
            Expand(bar.FindAll(TreeScope.Children, Condition.TrueCondition).Cast<AutomationElement>()
                .Single(x => x.Current.Name == "文件(F)" && x.Current.ProcessId == pid));
            var list = Popup(pid, "助记符列表(R)", "保存项目(S)");
            if (!Win.PrivateStation) Expand(list);
            else
            {
                // Only address the verified private File menu, never send global input.
                var menu = TreeWalker.ControlViewWalker.GetParent(list);
                var h = (nint)menu.Current.NativeWindowHandle;
                if (menu.Current.ProcessId != pid || !Win.Windows(pid).Contains(h) || !Win.Visible(h) ||
                    !Win.Text(h,true).StartsWith("WindowsForms10.Window.20808") ||
                    !list.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out _) ||
                    Items(h).Count(x => x.Current.Name.Contains("(R)",StringComparison.OrdinalIgnoreCase)) != 1 ||
                    !Win.PostMessage(h, 0x102, 'r', 1))
                    throw new IOException("未确认任务专用助记符子菜单");
            }
            return (InvokePattern)Popup(pid, "保存(S)...", "读取(R)...").GetCurrentPattern(InvokePattern.Pattern);
        }
        // If the editor dismissed the popup during startup, re-resolve it once.
        // Never replay the command itself, or retry ambiguous/disabled controls.
        Thread.Sleep(1200);
        InvokePattern save;
        try { save = Lookup(); }
        catch (IOException ex) when (ex.Message.StartsWith("未确认原厂控件：") && Win.Enabled(main) &&
            !Win.Windows(pid).Any(h => Win.Visible(h) && (Win.Text(h, true) == "#32770" || Win.Text(h, true).StartsWith("WindowsForms10.Window.20808"))))
        {
            stage("mnemonic_menu_reacquire");
            Thread.Sleep(700);
            save = Lookup();
        }
        // Native modal UI can block this COM call. Inspect its child dialogs via Win32 only.
        var invoke = Task.Run(() => save.Invoke());
        stage("mnemonic_comment");
        var choice = Dialog("选择注释类型");
        if (Win.Value(Field(choice, "ComboBox", 2263)) != "无注释")
            throw new IOException("注释选项与已验证设置不一致");
        Confirm(choice, 1, "OK");
        stage("mnemonic_folder");
        var browse = Dialog("浏览文件夹");
        if (Win.Value(Field(browse, "Static", 14146)) != "请选择助记符文件的输出文件夹。")
            throw new IOException("文件夹对话框用途不匹配");
        var edit = Field(browse, "Edit", 14148);
        // Shell tree initialization can reset the edit after the dialog becomes visible.
        Thread.Sleep(1100);
        Wait(() => Win.Visible(browse) && Win.Enabled(browse) && Field(browse, "Edit", 14148) == edit ? 1 : 0, "目录窗口就绪", 6000);
        // The shell path edit may be hidden. Validate the path and the files in the task directory.
        if (Win.SetMsg(edit, 12, 0, folder, 2, 1500, out var accepted) == 0 || accepted == 0)
            throw new IOException("输出路径设置失败");
        Thread.Sleep(800);
        if (Win.Value(edit) != folder || Directory.EnumerateFileSystemEntries(folder).Any() ||
            (File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("输出目录核验失败");
        Confirm(browse, 1, "确定");
        stage("mnemonic_verify");
        var done = Dialog("KV STUDIO");
        if (!Children(done).Any(h => Win.Text(h, true) == "Static" && Win.Value(h) == "保存了助记符表。"))
            throw new IOException("原厂未确认助记符导出成功");
        Confirm(done, 2, "确定");
        Wait(() => !Win.Visible(done) && Win.Enabled(main) ? 1 : 0, "完成对话框关闭");
        if (!invoke.Wait(3000)) throw new IOException("保存操作未返回");
        Wait(() => Directory.EnumerateFiles(folder, "*.mnm").Any() ? 1 : 0, "本任务目录中的助记符文件", 4000);
    }

    static readonly UnicodeEncoding Utf16 = new(false, true, true);
    static (string[] Lines, string Hash) Load(string path)
    {
        var info = new FileInfo(path);
        if ((info.Attributes & FileAttributes.ReparsePoint) != 0 || info.Length is < 4 or > 16777216)
            throw new IOException("助记符文件大小或类型异常");
        var raw = File.ReadAllBytes(path);
        if (raw[0] != 255 || raw[1] != 254) throw new IOException("助记符不是 UTF-16LE BOM 格式");
        var lines = Utf16.GetString(raw, 2, raw.Length - 2).ReplaceLineEndings("\n").Split('\n');
        if (lines.Length > 0 && lines[^1] == "") lines = lines[..^1];
        return (lines, Convert.ToHexString(SHA256.HashData(raw)));
    }
    public static Inventory Verify(string folder, List<EditorProbe.Node> nodes)
    {
        if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0) throw new IOException("拒绝链接目录");
        var byId = nodes.ToDictionary(n => n.Id);
        var parents = nodes.Where(n => n.Name is "局部变量" or "书签").Select(n => n.Parent).ToHashSet();
        var candidates = new Dictionary<int, (int Kind, string Name)>();
        foreach (var n in nodes.Where(n => parents.Contains(n.Id)))
        {
            var root = n;
            while (root.Parent is int key) root = byId[key];
            if (root.Name == "功能块") candidates[n.Id] = (2, n.Name.Split(':', '：')[0].Trim());
            if (root.Name.StartsWith("程序(")) candidates[n.Id] = (0, Regex.Replace(n.Name, @"\s+\[\d+\]$", "").Trim());
        }
        List<FileRecord> records = [];
        var mapped = new HashSet<int>();
        var paths = Directory.GetFileSystemEntries(folder);
        if (paths.Length is 0 or > 4096) throw new IOException("助记符文件数量异常");
        foreach (var path in paths.Order(StringComparer.OrdinalIgnoreCase))
        {
            if (!Path.GetExtension(path).Equals(".mnm", StringComparison.OrdinalIgnoreCase)) throw new IOException("输出含非 mnm 文件");
            var (lines, hash) = Load(path);
            if (lines.Length < 3 || !Regex.IsMatch(lines[0], @"^DEVICE:\d+$") || !lines[1].StartsWith(";MODULE:") ||
               !Regex.IsMatch(lines[2], @"^;MODULE_TYPE:\d+$")) throw new IOException("助记符文件头不完整");
            var name = lines[1][8..].Trim();
            var kind = int.Parse(lines[2][13..]);
            var ids = candidates.Where(pair => pair.Value.Kind == kind && pair.Value.Name.Equals(name, StringComparison.OrdinalIgnoreCase))
                .Select(pair => pair.Key).ToArray();
            string status = !Path.GetFileNameWithoutExtension(path).Equals(name, StringComparison.OrdinalIgnoreCase) ? "name_mismatch" :
                ids.Length == 0 ? "unmatched" : ids.Length != 1 ? "ambiguous" : "matched";
            int? id = status == "matched" ? ids[0] : null;
            if (id.HasValue && !mapped.Add(id.Value)) throw new IOException("同一节点存在多个输出文件");
            var body = lines.Skip(3).Count(x => x.Trim().Length != 0 && !x.TrimStart().StartsWith(';'));
            records.Add(new(Path.GetFileName(path), name, kind, lines[0][7..], id, status, lines.Length, body, hash));
        }
        var missing = candidates.Keys.Except(mapped).ToArray();
        return new(mapped.Count == records.Count && missing.Length == 0 ? "matched" : "partial", records.ToArray(), missing);
    }

    public static object Read(string folder, FileRecord record, int offset, int limit)
    {
        if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0) throw new IOException("拒绝链接目录");
        var (lines, hash) = Load(Path.Combine(folder, record.File));
        if (hash != record.Sha256) throw new IOException("助记符文件已变化，请重新导出");
        var page = lines.Skip(offset).Take(limit).ToArray();
        return new { record, offset, lines = page, nextOffset = offset + page.Length < lines.Length ? (int?)(offset + page.Length) : null };
    }
}
