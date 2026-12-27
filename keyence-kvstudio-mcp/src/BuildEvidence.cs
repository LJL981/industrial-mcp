using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Automation;
using System.Drawing.Imaging;
using KvStudioMcp.Services;

// A custom-drawn output tree can expose empty UIA names. OCR is a separate,
// untrusted transcription; only a new, PID-bound native modal decides pass/fail.
static class BuildEvidence
{
    public static object Collect(int pid, nint main, string dir, List<EditorProbe.Node> nodes)
    {
        var files = new List<string>();
        try
        {
            var tree = Win.Windows(pid, main).Single(h => Win.Visible(h) && Win.Text(h, true).Contains("SysTreeView32") &&
                AutomationElement.FromHandle(h).Current.AutomationId == "outputTreeControl1");
            int count = (int)Win.SendMessage(tree, 0x1105, 0, 0);
            if (count is < 1 or > 20000) throw new IOException("输出树数量异常");
            var root = Win.SendMessage(tree, 0x110a, 0, 0);
            Win.SendMessage(tree, 0x1102, 2, root);
            Thread.Sleep(200);
            var rows = AutomationElement.FromHandle(tree).FindAll(TreeScope.Descendants, new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.TreeItem))
                .Cast<AutomationElement>().Take(501).Select(e => e.Current.Name).ToArray();
            if (rows.Length == count && rows.All(x => !string.IsNullOrWhiteSpace(x)))
            {
                var parsed = OutputParser.Parse(string.Join("\n", rows), true);
                return new { origin = "uia", count, parsed };
            }
            if (!Win.GetWindowRect(tree, out var bounds)) throw new IOException("无输出窗口范围");
            int w = bounds.Right - bounds.Left, h = bounds.Bottom - bounds.Top;
            int visible = (int)Win.SendMessage(tree, 0x1110, 0, 0);
            if (w is < 100 or > 4000 || h is < 20 or > 2000 || visible < 1) throw new IOException("输出树尺寸异常");
            var parents = nodes.Where(n => n.Name is "局部变量" or "书签").Select(n => n.Parent).ToHashSet();
            var labels = nodes.Where(n => parents.Contains(n.Id)).Select(n => Regex.Replace(n.Name.Split(':', '：')[0], @"\s*\[\d+\]$", "").Trim());
            var trace = new DiagnosticRows(labels);
            var next = root;
            for (int offset = 0; next != 0 && offset < count && files.Count < 12; offset += visible)
            {
                Win.SendMessage(tree, 0x110b, 5, next);
                Thread.Sleep(150);
                using var image = new Bitmap(w, h, PixelFormat.Format24bppRgb);
                using (var g = Graphics.FromImage(image))
                {
                    var dc = g.GetHdc();
                    try { if (!Win.PrintWindow(tree, dc, 2)) throw new IOException("输出树截图失败"); }
                    finally { g.ReleaseHdc(dc); }
                }
                var scale = Math.Max(1, Math.Min(3, 4000 / Math.Max(w, h)));
                // The last scroll may be clamped, so exclude rows already captured.
                int skip = 0;
                var first = Win.SendMessage(tree, 0x110a, 5, 0);
                while (first != 0 && first != next && skip < visible) { first = Win.SendMessage(tree, 0x110a, 6, first); skip++; }
                int rowHeight = (int)Win.SendMessage(tree, 0x111c, 0, 0);
                if (first != next || rowHeight <= 0 || skip * rowHeight >= h) throw new IOException("输出树分页无法确认");
                int height = Math.Min(h - skip * rowHeight, Math.Min(visible, count - offset) * rowHeight);
                using var page = image.Clone(new Rectangle(0, skip * rowHeight, w, height), image.PixelFormat);
                using var big = new Bitmap(page, new Size(w * scale, height * scale));
                var name = $"output-{files.Count:D2}.png";
                big.Save(Path.Combine(dir, name), ImageFormat.Png);
                files.Add(name);
                trace.Page(page, name, rowHeight, scale);
                for (int i = 0; i < visible && next != 0; i++) next = Win.SendMessage(tree, 0x110a, 6, next);
            }
            return trace.Parse(ReadImages(dir), count, files);
        }
        catch (Exception e) { return new { origin = "unavailable", files, reason = e.Message }; }
    }
    static string ReadImages(string dir)
    {
        using var script = new StreamReader(typeof(BuildEvidence).Assembly.GetManifestResourceStream("output.ps1")!);
        var info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "WindowsPowerShell", "v1.0", "powershell.exe"))
        {
            CreateNoWindow = true,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8
        };
        info.ArgumentList.Add("-NoProfile"); info.ArgumentList.Add("-NonInteractive"); info.ArgumentList.Add("-Command");
        info.ArgumentList.Add(script.ReadToEnd());
        info.Environment["KV_OUTPUT_DIR"] = dir;
        using var worker = Process.Start(info)!;
        var output = worker.StandardOutput.ReadToEndAsync();
        var error = worker.StandardError.ReadToEndAsync();
        if (!worker.WaitForExit(12000)) { worker.Kill(); throw new IOException("本地 OCR 超时"); }
        if (worker.ExitCode != 0) throw new IOException("本机 Windows OCR 不可用");
        return output.Result;
    }
}


