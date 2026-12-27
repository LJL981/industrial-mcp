using static Mnemonic;

static partial class NativeOps
{
    // Only for a prechecked XML containing exactly the objects in the replacement plan.
    // Directed messages go to the task-owned grid on its hidden desktop.
    static void ResolveDuplicates(int pid, nint main, string dir, int signedCount)
    {
        int count = Math.Abs(signedCount);
        if (count is < 1 or > 8) throw new IOException("替换数量超限");
        var dialog = Wait(() => Win.Windows(pid).SingleOrDefault(w => Win.Visible(w) &&
            Win.Text(w) == "解决重复" && Win.Text(w,true).StartsWith("WindowsForms10.Window.8")), "同名对象确认", 20000);
        string expected = (signedCount > 0 ? "结构体/程序名" : "变量名") +
            "重复。请输入不重复的名称，或者选择“覆盖”、“排除”两个选项其中之一。";
        var controls = Children(pid, dialog);
        if (Win.Enabled(main) || !controls.Any(h => Win.Value(h) == expected)) throw new IOException("重复项类别不符");
        var grid = controls.Single(h => Win.Text(h,true).StartsWith("WindowsForms10.Window.8"));
        var ok = controls.Single(h => Win.Text(h,true).StartsWith("WindowsForms10.Button") && Win.Value(h) == "延续(&N)");
        void Verify(bool selected)
        {
            Thread.Sleep(350);
            var folder = Directory.CreateDirectory(Path.Combine(dir, selected ? "selected" : "duplicates")).FullName;
            if (EditorProbe.Capture(dialog,folder) != "captured" || Win.Enabled(ok) != selected)
                throw new IOException("覆盖选择状态不符");
            using var bitmap = new Bitmap(Path.Combine(folder,"editor.png"));
            if (bitmap.Width != 950 || bitmap.Height != 393) throw new IOException("重复窗口布局未验证");
            for (int row = 0; row < count; row++)
            {
                int y = 98 + 18 * row;
                bool Box(int x, bool check) => bitmap.GetPixel(x-5,y).R == 170 && bitmap.GetPixel(x+5,y).R == 170 &&
                    (check ? bitmap.GetPixel(x,y).R < 140 : bitmap.GetPixel(x,y).R == 255);
                if (!Box(268,selected) || !Box(343,false) || (!selected && bitmap.GetPixel(200,y).G != 150))
                    throw new IOException("未确认重复项或覆盖列：" + (row+1));
            }
            if (bitmap.GetPixel(268,98 + 18 * count).R != 128) throw new IOException("重复项数量不符");
        }
        Verify(false);
        void Key(int key)
        {
            if (!Win.Visible(dialog) || !Children(pid,dialog).Contains(grid) || !Win.PostMessage(grid,0x100,key,1))
                throw new IOException("副本窗口已变化");
            Thread.Sleep(90);
            if (!Win.PostMessage(grid,0x101,key,1)) throw new IOException("表格操作失败");
            Thread.Sleep(130);
        }
        for (int row=0; row<count; row++) { Key(row == 0 ? 39 : 40); Key(32); }
        Verify(true);
        if (!Children(pid,dialog).Contains(ok) || !Win.PostMessage(ok,0xf5,0,0))
            throw new IOException("无法确认替换");
        Wait(() => Win.Visible(dialog) ? 0 : 1, "结束同名确认");
    }
}
