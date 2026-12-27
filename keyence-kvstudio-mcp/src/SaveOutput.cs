using System.Windows.Automation;
using static Mnemonic;

static partial class NativeOps
{
    public static void SaveOutput(int pid, nint main, string path, string dir)
    {
        var tree = Children(pid, main).Single(h => Win.Text(h,true).Contains("SysTreeView32") &&
            AutomationElement.FromHandle(h).Current.AutomationId == "outputTreeControl1");
        if (!Win.Enabled(main) || Win.SendMessage(tree,0x1105,0,0) is < 1 or > 20000)
            throw new IOException("转换输出窗口未就绪");
        bool Clear() => Win.Enabled(main) && !Win.Windows(pid).Any(h => Win.Visible(h) &&
            (Win.Text(h,true)=="#32770" || Win.Text(h,true).StartsWith("WindowsForms10.Window.20808")));
        AutomationElement Locate()
        {
            nint last=0;
            long changed=Environment.TickCount64;
            Wait(() =>
            {
                if (!Clear() || !Children(pid,main).Contains(tree) ||
                    AutomationElement.FromHandle(tree).Current.AutomationId!="outputTreeControl1")
                    throw new IOException("转换输出窗口身份或状态变化");
                var count=Win.SendMessage(tree,0x1105,0,0);
                if (count!=last) { changed=Environment.TickCount64; last=count; }
                return count is >0 and <=20000 && Environment.TickCount64-changed>=500 ? tree : 0;
            }, "转换输出稳定", 3500);
            if (!Win.PostMessage(tree,0x7B,tree,-1)) throw new IOException("转换输出菜单不可用");
            return Popup(pid,"以文本格式保存(K)...","复制(C)");
        }
        AutomationElement save;
        try { save=Locate(); }
        catch(IOException ex) when (ex.Message=="未确认原厂控件：以文本格式保存(K)..." && Clear())
        {
            // Reacquire only a dismissed popup. Never repeat the save operation.
            save=Locate();
        }
        var action = Invoke(save);
        var dlg = Dialog(pid,"另存为");
        var file = Path.Combine(dir,"output.txt");
        if (File.Exists(file) || !Children(pid,dlg).Any(h=>Win.Text(h,true)=="ComboBox" &&
            Win.GetDlgCtrlID(h)==1136 && Win.Value(h)=="文本文件 (*.txt)"))
            throw new IOException("转换报告目标或格式异常");
        FileName(pid,dlg,Path.GetFileNameWithoutExtension(path)+"[转换].txt",file,1148);
        Button(pid,dlg,1,"保存(&S)");
        if (!action.Wait(6000) || !Win.Enabled(main)) throw new IOException("转换输出保存未完成");
        Wait(() => File.Exists(file) && new FileInfo(file).Length>0 ? 1:0, "转换报告写入");
    }
}
