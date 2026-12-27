using System.Text.RegularExpressions;
using System.Windows.Forms;

// Only match rendered names from this project's tree. This is not native text.
// Require a unique prefix including the opening parenthesis; otherwise leave it unresolved.
sealed class DiagnosticRows
{
    record Template(string Name, int Width, bool[] Ink, int Count);
    readonly List<Template> templates = [];
    public readonly List<(string File, int Index, int Height, string? Name)> Rows = [];
    public DiagnosticRows(IEnumerable<string> names)
    {
        using var font = new Font("Microsoft YaHei", 12, GraphicsUnit.Pixel);
        using var bmp = new Bitmap(900, 20);
        using var g = Graphics.FromImage(bmp);
        const TextFormatFlags flags = TextFormatFlags.SingleLine | TextFormatFlags.NoPadding | TextFormatFlags.NoPrefix;
        foreach (var name in names.Distinct(StringComparer.OrdinalIgnoreCase).Take(256))
        {
            if (name.Length is < 2 or > 80) continue;
            var prefix = name + "(";
            g.Clear(Color.White);
            TextRenderer.DrawText(g, prefix, font, Point.Empty, Color.Black, Color.White, flags);
            int width = TextRenderer.MeasureText(g, prefix, font, new Size(900, 20), flags).Width;
            if (width < 12 || width >= 900) continue;
            var ink = new bool[width * 20];
            for (int i = 0; i < ink.Length; i++) ink[i] = bmp.GetPixel(i % width, i / width).G < 150;
            templates.Add(new(name, width, ink, ink.Count(x => x)));
        }
    }
    string? Match(Bitmap page, int y)
    {
        if (templates.Count == 0 || page.Width < 80) return null;
        int width = Math.Min(page.Width - 43, templates.Max(t => t.Width));
        var pixels = new bool[width * 20];
        for (int i = 0; i < pixels.Length; i++) pixels[i] = page.GetPixel(43 + i % width, y + i / width).G < 145;
        string? hit = null;
        foreach (var t in templates)
        {
            if (t.Width > width || t.Count < 30) continue;
            int diff = 0;
            for (int i = 0; i < t.Ink.Length && diff <= t.Count * .32; i++)
                if (t.Ink[i] != pixels[i / t.Width * width + i % t.Width]) diff++;
            if (diff > t.Count * .32) continue;
            if (hit != null) return null;
            hit = t.Name;
        }
        return hit;
    }
    public void Page(Bitmap page, string file, int height, int scale)
    {
        for (int i = 0; i < page.Height / height; i++)
            Rows.Add((file, i, height * scale, height == 20 && Rows.Count < 500 ? Match(page, i * height) : null));
    }
    static readonly Regex Location = new(@"行:(?<line>\d{1,6})\D{0,4}(?:ST行:(?<st>\d+)\D{0,4})?(?<severity>错误|警告)(?<code>\d{1,6})");
    public object Parse(string output, int count, List<string> files)
    {
        var grouped = new Dictionary<(string, int), List<string>>();
        var height = Rows.GroupBy(r => r.File).ToDictionary(g => g.Key, g => g.First().Height);
        foreach (var line in output.Split('\n', StringSplitOptions.RemoveEmptyEntries).Take(2000))
        {
            var parts = line.Split('\t', 3);
            if (parts.Length != 3 || !height.TryGetValue(parts[0], out int h) || !int.TryParse(parts[1], out int y) || y < 0) continue;
            var key = (parts[0], y / h);
            if (!grouped.TryGetValue(key, out var list)) grouped[key] = list = [];
            list.Add(Regex.Replace(parts[2], @"\s+", "").Replace('（', '(').Replace('）', ')').Replace('：', ':'));
        }
        var lines = Rows.Take(500).Select(r => string.Concat(grouped.GetValueOrDefault((r.File, r.Index)) ?? [])).ToArray();
        var candidates = new List<object>();
        for (int i = 0; i < lines.Length; i++)
        {
            var m = Location.Match(lines[i]);
            if (!m.Success) continue;
            var r = Rows[i];
            candidates.Add(new
            {
                module = r.Name,
                moduleSource = r.Name == null ? "unresolved" : "rendered_tree_candidate",
                line = m.Groups["line"].Value,
                stLine = m.Groups["st"].Value,
                severity = m.Groups["severity"].Value,
                code = m.Groups["code"].Value,
                page = r.File,
                pageRow = r.Index + 1,
                raw = lines[i]
            });
        }
        var header = Regex.Match(lines.FirstOrDefault() ?? "", @"(?<status>NG|OK)[(〔].{0,10}数量:(?<errors>\d{1,6}).{1,6}数量:(?<warnings>\d{1,6})(?:[)〕]|$)");
        var summaryCandidate = header.Success ? new { status = header.Groups["status"].Value, errors = int.Parse(header.Groups["errors"].Value), warnings = int.Parse(header.Groups["warnings"].Value) } : null;
        // Some diagnostics have no module or source line. Never invent either.
        var unlocated = lines.Select((line, i) => (match: Regex.Match(line, @"^\[?(?<severity>错误|警告|[^\d\[\]]{0,3})(?<code>[0-9]{2,6})\]:"), i))
            .Where(x => x.match.Success && !Location.IsMatch(lines[x.i])).ToArray();
        int locatedCount = candidates.Count;
        foreach (var (m, i) in unlocated)
        {
            var severity = m.Groups["severity"].Value;
            bool explicitLabel = severity is "错误" or "警告";
            if (!explicitLabel)
            {
                if (summaryCandidate is not { status: "OK", errors: 0 } || summaryCandidate.warnings != unlocated.Length || locatedCount != 0) continue;
                severity = "警告";
            }
            var r = Rows[i];
            candidates.Add(new
            {
                module = (string?)null,
                moduleSource = "unlocated",
                line = "",
                stLine = "",
                severity,
                severitySource = explicitLabel ? "ocr_label" : "ocr_summary_candidate",
                code = m.Groups["code"].Value,
                page = r.File,
                pageRow = r.Index + 1,
                raw = lines[i]
            });
        }
        return new
        {
            origin = "ocr_unverified",
            count,
            files,
            lines,
            candidates,
            summaryCandidate,
            truncated = lines.Length < count,
            warning = "OCR 与工程树字形比对仅供定位，需核对对应截图。转换状态依据本次原厂对话框。"
        };
    }
}
