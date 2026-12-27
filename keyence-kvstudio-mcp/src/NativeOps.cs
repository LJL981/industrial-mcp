using System.Windows.Automation;
using static Mnemonic;
static partial class NativeOps
{
    static nint[] Children(int pid, nint w) => Win.Windows(pid, w).Where(Win.Visible).ToArray();
    static nint Dialog(int pid, string title, int timeout = 10000) => Wait(() => Win.Windows(pid).SingleOrDefault(w => Win.Visible(w) && Win.Text(w, true) == "#32770" && Win.Text(w) == title), title, timeout);
    static void Button(int pid, nint dlg, int id, string text)
    {
        var h = Children(pid, dlg).Single(h => Win.GetDlgCtrlID(h) == id && Win.Text(h, true) == "Button" && Win.Value(h) == text);
        if (!Win.Enabled(h) || !Win.PostMessage(h, 0xf5, 0, 0)) throw new IOException("原厂按钮不可用 " + text);
        Wait(() => Win.Visible(dlg) ? 0 : 1, "对话框关闭");
    }
    static void Menu(int pid, nint main, string name)
    {
        if (!Win.Enabled(main)) throw new IOException("主窗口未就绪");
        var bar = Children(pid, main).Where(h => Win.Text(h, true).StartsWith("WindowsForms10.Window.8"))
            .Select(AutomationElement.FromHandle).Single(e => e.Current.ControlType == ControlType.MenuBar);
        Expand(bar.FindAll(TreeScope.Children, Condition.TrueCondition).Cast<AutomationElement>()
            .Single(e => e.Current.Name == name && e.Current.ProcessId == pid));
    }
    static Task Invoke(AutomationElement item)
    {
        if (!item.Current.IsEnabled) throw new IOException("菜单不可用");
        var inv = (InvokePattern)item.GetCurrentPattern(InvokePattern.Pattern);
        return Task.Run(() => inv.Invoke());
    }
    public static void Discard(int pid, string path)
    {
        var w = Dialog(pid, "KV STUDIO", 5000);
        if (!Children(pid, w).Any(h => Win.Value(h) == "是否保存对 " + path + " 的更改?")) throw new IOException("副本退出身份不符");
        Button(pid, w, 7, "否(&N)");
    }
    static void FileName(int pid, nint dlg, string initial, string path, int control = 1001)
    {
        var edit = Children(pid, dlg).Single(h => Win.Text(h, true) == "Edit" && Win.GetDlgCtrlID(h) == control && Win.Value(h) == initial);
        if (Win.SetMsg(edit, 12, 0, path, 2, 1500, out var accepted) == 0 || accepted == 0) throw new IOException("设置文件名失败");
        Thread.Sleep(250);
        if (Win.Value(edit) != path) throw new IOException("文件路径核对失败");
    }
    public static void Import(int pid, nint main, string file, string title, int replaceCount)
    {
        Menu(pid, main, "文件(F)");
        var item=Popup(pid, "导入(I)", "保存项目(S)");
        if (!Win.PrivateStation) Expand(item);
        else
        {
            var menu=TreeWalker.ControlViewWalker.GetParent(item);
            var h=(nint)menu.Current.NativeWindowHandle;
            if(menu.Current.ProcessId!=pid || !Win.Windows(pid).Contains(h) || !Win.Visible(h) ||
               !Win.Text(h,true).StartsWith("WindowsForms10.Window.20808") ||
               !item.TryGetCurrentPattern(ExpandCollapsePattern.Pattern,out _) ||
               menu.FindAll(TreeScope.Children,Condition.TrueCondition).Cast<AutomationElement>()
                    .Count(x=>x.Current.Name.Contains("(I)",StringComparison.OrdinalIgnoreCase))!=1 ||
               !Win.PostMessage(h,0x102,'i',1)) throw new IOException("无法确认隔离导入菜单");
        }
        var action = Invoke(Popup(pid, "导入 IEC 61131-10 XML(I)...", "导入程序(M)..."));
        var dlg = Dialog(pid, "IEC 61131-10 XML 导入");
        FileName(pid, dlg, "*.xml", file, 1148);
        Button(pid, dlg, 1, "打开(&O)");
        if (replaceCount != 0) ResolveDuplicates(pid, main, Path.GetDirectoryName(file)!, replaceCount);
        var done = Dialog(pid, "KV STUDIO", 25000);
        if (!Children(pid, done).Any(h => Win.Value(h).ReplaceLineEndings("\n").Trim() == "导入已完成。\n请转换项目以确认导入结果，并确认转换结果。"))
            throw new IOException("未确认导入，拒绝覆盖或其他提示");
        Button(pid, done, 2, "确定");
        if (!action.Wait(5000) || Win.Text(main) != title[..^1] + " *]") throw new IOException("导入状态异常");
        Thread.Sleep(800);
    }
    public static void Save(int pid, nint main, string title)
    {
        if (Win.Text(main) != title[..^1] + " *]") throw new IOException("保存前副本标题不匹配");
        AutomationElement LocateSave()
        {
            if (Win.Text(main)!=title[..^1]+" *]" || !Win.Enabled(main))
                throw new IOException("保存前副本状态变化");
            Menu(pid,main,"文件(F)");
            return Popup(pid,"保存项目(S)","导入(I)");
        }
        AutomationElement save;
        try { save=LocateSave(); }
        catch (IOException ex) when (Win.PrivateStation && ex.Message=="未确认原厂控件：保存项目(S)" &&
            !Win.Windows(pid).Any(h=>Win.Visible(h) && (Win.Text(h,true)=="#32770" || Win.Text(h,true).StartsWith("WindowsForms10.Window.20808"))))
        {
            Thread.Sleep(650);
            save=LocateSave();
        }
        var action = Invoke(save);
        Wait(() => Win.Text(main) == title && Win.Enabled(main) ? 1 : 0, "保存副本", 18000);
        if (!action.Wait(5000)) throw new IOException("保存未返回");
    }
    public static object Variables(int pid, nint main, string dir)
    {
        Menu(pid, main, "文件(F)");
        Expand(Popup(pid, "TXT 文件导出(U)", "保存项目(S)"));
        Expand(Popup(pid, "变量信息(V)", "数据类型信息(S)..."));
        var invoke = Invoke(Popup(pid, "全部变量(A)...", "仅限文件导出对象(I)..."));
        var dlg = Dialog(pid, "另存为");
        var f = Path.Combine(dir, "variables.txt");
        if (File.Exists(f) || !Children(pid, dlg).Any(h => Win.Text(h, true) == "ComboBox" && Win.Value(h) == "文本文件(Unicode) (*.txt)"))
            throw new IOException("变量导出格式或目标异常");
        FileName(pid, dlg, "Variable.txt", f);
        Button(pid, dlg, 1, "保存(&S)");
        Wait(() =>
        {
            if (!File.Exists(f) || !Win.Enabled(main)) return 0;
            try { using var file = File.Open(f, FileMode.Open, FileAccess.Read, FileShare.None); return file.Length > 0 ? 1 : 0; }
            catch (IOException) { return 0; }
        }, "变量写入", 50000);
        if (!invoke.Wait(4000)) throw new IOException("变量菜单未结束");
        var s = Snapshot.Load(f);
        if (s.Errors.Count > 0 || s.Items.Count == 0 || !s.Items.All(i => i.Origin.StartsWith("KV16:"))) throw new IOException("原厂变量表核对失败 " + s.Errors.FirstOrDefault());
        return new { file = "variables.txt", s.Files[0].Sha256, rows = s.Items.Count, globals = s.Items.Count(i => i.Scope == ""), assigned = s.Items.Count(i => i.Detail is KvStudioMcp.Models.IecVarDef v && !string.IsNullOrEmpty(v.AssignedDevice)) };
    }
    public static string Build(int pid, nint main, out string[] dialogText)
    {
        if (Win.Windows(pid).Any(w => Win.Visible(w) && Win.Text(w, true) == "#32770")) throw new IOException("转换前存在弹窗");
        Menu(pid, main, "转换(A)");
        var action = Invoke(Popup(pid, "转换(C)", "检查双线圈(D)"));
        var dlg = Wait(() => Win.Windows(pid).SingleOrDefault(w => Win.Visible(w) && Win.Text(w, true) == "#32770" && Win.Text(w) is "转换结果" or "KV STUDIO"), "本次转换结果", 50000);
        Thread.Sleep(250);
        var fields = Children(pid, dlg).Where(h => Win.Text(h, true) == "Static").Select(Win.Value).ToArray();
        dialogText = fields;
        if (fields.Contains("转换失败。") && fields.Contains("转换成功。")) throw new IOException("转换结果相互冲突");
        bool passed = Win.Text(dlg) == "转换结果" && fields.Contains("转换成功。") && fields.Any(s => s.StartsWith("总步数"));
        if (passed) Button(pid, dlg, 1, "OK");
        else if (Win.Text(dlg) == "KV STUDIO" && fields.Contains("转换失败。")) Button(pid, dlg, 2, "确定");
        else throw new IOException("未确认转换结果：" + string.Join(" ", fields).Substring(0, Math.Min(230, string.Join(" ", fields).Length)));
        if (!action.Wait(5000)) throw new IOException("转换未返回");
        Thread.Sleep(650);
        return passed ? "passed" : "failed";
    }
}
