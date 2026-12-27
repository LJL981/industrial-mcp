using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using KvStudioMcp.Models;
using KvStudioMcp.Services;

static class TextEvidence
{
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    static (BuildResult parsed, JsonNode summary) Read(string dir, string modal)
    {
        var file = Snapshot.Output(dir);
        byte[] data = file.Manifest ?? throw new IOException("空转换报告");
        if (data.Length < 4 || data[0]!=255 || data[1]!=254) throw new IOException("原厂输出不是 UTF-16LE BOM");
        var text = new UnicodeEncoding(false,false,true).GetString(data,2,data.Length-2);
        var lines = text.Replace("\r\n","\n").Split('\n',StringSplitOptions.RemoveEmptyEntries|StringSplitOptions.TrimEntries);
        if (lines.Length is 0 or > 20000 || lines.Any(l=>l.Length>8192 || l.Contains('\0') || l.Contains('\r')) ||
            !lines[0].StartsWith("转换结果 ",StringComparison.Ordinal)) throw new IOException("原厂报告格式或大小异常");
        var stats = lines.Where(l=>l.StartsWith("■ ",StringComparison.Ordinal)).ToArray();
        if (stats.Length>32 || stats.Any(l=>!l.Contains('\t') || l.Contains("[错误") || l.Contains("[警告")))
            throw new IOException("无法确认转换统计行");
        var parsed = OutputParser.Parse(string.Join("\n",lines.Where(l=>!l.StartsWith("■ ",StringComparison.Ordinal))),true);
        bool ok = modal=="passed";
        if (modal is not ("passed" or "failed") || !parsed.Success || parsed.Passed!=ok ||
            !lines[0].StartsWith(ok?"转换结果 OK":"转换结果 NG",StringComparison.Ordinal) ||
            (parsed.ErrorCount==0)!=ok ||
            parsed.Diagnostics.Count(x=>x.Severity=="error")!=parsed.ErrorCount ||
            parsed.Diagnostics.Count(x=>x.Severity=="warning")!=parsed.WarningCount)
            throw new IOException("原厂转换弹窗、摘要或明细数量不一致");
        var summary = JsonSerializer.SerializeToNode(new {
            origin="private_native_text",file="output.txt",file.Files[0].Sha256,
            parsed=new {parsed.Success,parsed.Passed,parsed.ErrorCount,parsed.WarningCount},
            statistics=stats, preview=parsed.Diagnostics.Take(10), total=parsed.Diagnostics.Count
        },Json)!;
        return (parsed,summary);
    }

    public static JsonNode Export(int pid,nint main,string path,string dir,string modal)
    {
        NativeOps.SaveOutput(pid,main,path,dir);
        return Read(dir,modal).summary;
    }

    public static BuildResult Verify(JsonObject report,string dir)
    {
        var modal=report["nativeBuild"]!.GetValue<string>();
        var (parsed,summary)=Read(dir,modal);
        var lines=report["dialogText"]!.AsArray().Select(x=>x!.GetValue<string>()).ToArray();
        if (report["closed"]?.GetValue<bool>()!=true || report["isolation"]?.ToString()!="private_station" ||
            report["uiRestrictions"]?.GetValue<int>()!=70 || report["origin"]?.ToString()!="ProjectTreeView" ||
            lines.Contains("转换成功。")!=parsed.Passed || lines.Contains("转换失败。")==parsed.Passed ||
            (parsed.Passed && !lines.Any(s=>s.StartsWith("总步数",StringComparison.Ordinal))) ||
            !JsonNode.DeepEquals(summary,report["diagnostics"])) throw new IOException("原厂输出与归档记录不一致");
        return parsed;
    }

    public static object Page(JsonObject args)
    {
        var tree=Snapshot.Load(args["path"]?.GetValue<string>() ?? throw new ArgumentException("需要 tree.json 路径"),manifest:true);
        var report=JsonNode.Parse(tree.Manifest!)!.AsObject();
        var dir=Path.GetDirectoryName(tree.PathName)!;
        if (args["fingerprint"]!=null && args["fingerprint"]!.GetValue<string>()!=tree.Fingerprint)
            throw new IOException("归档已变化");
        if (report["diagnostics"]?["origin"]?.ToString()!="private_native_text")
            throw new IOException("需要带原厂输出文本的独立站转换归档");
        if (report["artifacts"]?.ToString()=="validate")
        {
            if (PairEvidence.Check(report,dir)!="consistent_private_text") throw new IOException("缺少双副本转换证据");
            dir=Path.Combine(dir,"conversion");
        }
        else if (report["artifacts"]?.ToString()!="build") throw new IOException("不支持的转换归档");
        var parsed=Verify(report,dir);
        int offset=args["offset"]?.GetValue<int>()??0, limit=args["limit"]?.GetValue<int>()??50;
        var items=parsed.Diagnostics.Skip(offset).Take(limit).ToArray();
        int total=parsed.Diagnostics.Count;
        return new {fingerprint=tree.Fingerprint,nativeBuild=report["nativeBuild"],parsed.ErrorCount,parsed.WarningCount,
            outputPath=Path.Combine(dir,"output.txt"),sha256=report["diagnostics"]!["sha256"],total,items,
            nextOffset=offset+items.Length<total?(int?)(offset+items.Length):null};
    }
}
