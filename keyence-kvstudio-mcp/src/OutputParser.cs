using System.Text.RegularExpressions;
using KvStudioMcp.Models;

namespace KvStudioMcp.Services;

public static partial class OutputParser
{
    // Example:
    // 转换结果 NG (错误数量:5  警告数量:0)
    //   PRG_AiDemo(行:00001)(ST行: 0004)[错误 1320]:"ENO := FALSE": 不能使用 := 指定OUT参数。务必使用 =>。
    [GeneratedRegex(@"转换结果\s+(?<status>OK|NG)\s*\(\s*错误数量\s*:\s*(?<err>\d+)\s+警告数量\s*:\s*(?<warn>\d+)\s*\)", RegexOptions.Compiled)]
    private static partial Regex SummaryRegex();

    [GeneratedRegex(@"^\s*(?<module>[^(\r\n]+?)\(行:(?<rung>\d+)\)(?:\(列:\s*(?<column>\d+)\))?(?:\(ST行:\s*(?<st>\d+)\))?\[(?<sev>错误|警告)\s*(?<code>\d+)\][:：](?<msg>.+)$", RegexOptions.Compiled)]
    private static partial Regex DiagRegex();

    [GeneratedRegex(@"^\s*(?<module>[^(\r\n]*?)\[(?<sev>错误|警告)\s*(?<code>\d+)\][:：](?<msg>.+)$", RegexOptions.Compiled)]
    private static partial Regex DiagFallbackRegex();

    public static BuildResult Parse(string rawOutput, bool currentRun = false)
    {
        var diagnostics = new List<BuildDiagnostic>();
        bool? passed = null;
        int summaries = 0;
        bool unknown = false;
        int errorCount = 0;
        int warningCount = 0;

        var lines = (rawOutput ?? string.Empty).Split(new[] { "\r\n", "\n" }, StringSplitOptions.None);
        foreach (var line in lines)
        {
            if (string.IsNullOrWhiteSpace(line)) continue;

            var sm = SummaryRegex().Match(line);
            if (sm.Success && sm.Value == line.Trim())
            {
                summaries++;
                passed = string.Equals(sm.Groups["status"].Value, "OK", StringComparison.OrdinalIgnoreCase);
                if (!int.TryParse(sm.Groups["err"].Value, out errorCount)) unknown = true;
                if (!int.TryParse(sm.Groups["warn"].Value, out warningCount)) unknown = true;
                continue;
            }

            var dm = DiagRegex().Match(line);
            if (dm.Success)
            {
                diagnostics.Add(new BuildDiagnostic(
                    Module: dm.Groups["module"].Value.Trim(),
                    RungLine: int.TryParse(dm.Groups["rung"].Value, out var r) ? r : 0,
                    StLine: int.TryParse(dm.Groups["st"].Value, out var s) ? s : 0,
                    Severity: dm.Groups["sev"].Value == "错误" ? "error" : "warning",
                    Code: dm.Groups["code"].Value,
                    Message: dm.Groups["msg"].Value.Trim(),
                    Column: int.TryParse(dm.Groups["column"].Value,out var col)?col:null
                ));
                continue;
            }

            var fm = DiagFallbackRegex().Match(line);
            if (!fm.Success) unknown = true;
            if (fm.Success)
            {
                diagnostics.Add(new BuildDiagnostic(
                    Module: fm.Groups["module"].Value.Trim(),
                    RungLine: 0,
                    StLine: 0,
                    Severity: fm.Groups["sev"].Value == "错误" ? "error" : "warning",
                    Code: fm.Groups["code"].Value,
                    Message: fm.Groups["msg"].Value.Trim()
                ));
            }
        }

        if (passed is null)
        {
            errorCount = diagnostics.Count(d => d.Severity == "error");
            warningCount = diagnostics.Count(d => d.Severity == "warning");
            passed = false;
        }

        return new BuildResult(
            Success: currentRun && summaries == 1 && !unknown,
            Passed: currentRun && summaries == 1 && !unknown && passed.Value && errorCount == 0
                && diagnostics.All(d => d.Severity != "error") && diagnostics.Count == warningCount,
            ErrorCount: errorCount,
            WarningCount: warningCount,
            Diagnostics: diagnostics,
            RawOutput: rawOutput ?? string.Empty
        );
    }
}


