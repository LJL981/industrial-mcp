using System.Text;
using System.Text.Json.Nodes;
using System.Security.Cryptography;

sealed partial class Analysis
{
    static readonly string[] Columns = ["module","name","type","address","value","retain","constant","opcUa",
        "comment1","comment2","comment3","comment4","comment5","comment6","comment7","comment8"];

    static void RequireTable(Snapshot table)
    {
        if (table.Errors.Count!=0 || table.KvRows.Count==0 || table.KvRows.Count!=table.Items.Count ||
            table.KvRows.Any(f=>f[0]!=f[0].Trim() || f[1]!=f[1].Trim() || f.Any(x=>x.Length>16384)))
            throw new IOException("需要完整且无重复声明的原厂16列变量表。"+table.Errors.FirstOrDefault());
    }

    sealed record TableInput(Snapshot Table,string Kind,string Fingerprint,Archive? Report);

    static TableInput LoadTable(string path)
    {
        if (Ci.Equals(Path.GetFileName(path),"tree.json"))
        {
            var reader=new Analysis();
            var report=reader.ReadArchive(path);
            return new(reader.variableTable ?? throw new IOException("该归档没有原厂变量表"),
                report.Artifacts??"archive",reader.keys[0],report);
        }
        if (Path.GetExtension(path).ToLowerInvariant() is not (".txt" or ".tsv"))
            throw new ArgumentException("请提供原厂 TXT、TSV 或 tree.json");
        var table=Snapshot.Load(path);
        RequireTable(table);
        return new(table,"standalone",table.Fingerprint,null);
    }

    static bool MatchRow(string[] row,string? module,string? query) =>
        (module==null || Ci.Equals(module,row[0])) && (query==null || row[1].Contains(query,StringComparison.OrdinalIgnoreCase));

    static object? Row(Snapshot source,int? index)
    {
        if(index is not int i) return null;
        var f=source.KvRows[i];
        return new {line=i+2,module=f[0],scope=f[0]=="全局"?"":f[0],name=f[1],type=f[2],address=f[3],value=f[4],
            retain=f[5],constant=f[6],opcUa=f[7],comment=f[8],comments=f[8..],file=source.PathName,origin="KV16:"+(i+2)};
    }

    static IEnumerable<object> TableChanges(Snapshot old,Snapshot now,string? module,string? query)
    {
        Dictionary<string,int> Index(Snapshot s) => Enumerable.Range(0,s.KvRows.Count)
            .Where(i=>MatchRow(s.KvRows[i],module,query))
            .ToDictionary(i=>Key(s.KvRows[i][0],s.KvRows[i][1]),Ci);
        var a=Index(old);
        var b=Index(now);
        foreach(var k in a.Keys.Union(b.Keys,Ci).Order(Ci))
        {
            bool left=a.TryGetValue(k,out int i),right=b.TryGetValue(k,out int j);
            if(left && right && old.KvRows[i].SequenceEqual(now.KvRows[j])) continue;
            var fields=left && right ? Columns.Where((_,n)=>old.KvRows[i][n]!=now.KvRows[j][n]).ToArray() : Columns;
            yield return new {kind="variable",change=!left?"added":!right?"removed":"modified",
                changedFields=fields,before=Row(old,left?i:null),after=Row(now,right?j:null)};
        }
    }

    public static object TablePage(JsonObject args)
    {
        string? Get(string key)=>args[key]?.GetValue<string>();
        var input=Get("path")??throw new ArgumentException("需要 path");
        if(Get("query")?.Length>512 || Get("module")?.Length>512) throw new ArgumentException("筛选条件过长");
        var current=LoadTable(input);
        var table=current.Table;
        var module=Get("module");
        var query=Get("query");
        TableInput? old=Get("baselinePath") is string baseline?LoadTable(baseline):null;
        string? project=null;
        if(Get("projectPath") is string path)
        {
            if(old!=null || current.Kind!="audit" || current.Report?.Files==null || !Ci.Equals(Path.GetExtension(path),".kpr"))
                throw new ArgumentException("projectPath 仅用于未经修改的 audit 归档，不能与对比合用");
            var source=Snapshot.Load(path);
            if(source.Fingerprint!=current.Report.SourceFingerprint || !source.Files.SequenceEqual(current.Report.Files))
                throw new IOException("磁盘工程与导出时的文件或指纹不一致");
            project=source.Fingerprint;
        }
        string fingerprint=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(
            System.Text.Json.JsonSerializer.Serialize(new {current.Fingerprint,old=old?.Fingerprint,module,query,project}))));
        if(Get("fingerprint") is string expected && expected!=fingerprint) throw new IOException("来源或筛选条件已变化");
        int offset=args["offset"]?.GetValue<int>()??0,limit=args["limit"]?.GetValue<int>()??50;
        var rows=table.KvRows;
        int globals=rows.Count(f=>f[0]=="全局"), total=0;
        var items=new List<object>();
        if (old==null)
        {
            // Keep the full count but materialize only the requested rows.
            for (int i=0;i<rows.Count;i++)
            {
                if (!MatchRow(rows[i],module,query)) continue;
                if (total++>=offset && items.Count<limit) items.Add(Row(table,i)!);
            }
        }
        else
        {
            foreach(var row in TableChanges(old.Table,table,module,query))
                if(total++>=offset && items.Count<limit) items.Add(row);
        }
        return new {fingerprint,mode=old==null?"read":"compare",source=current.Kind,baselineSource=old?.Kind,
            sha256=table.Files[0].Sha256,baselineSha256=old?.Table.Files[0].Sha256,projectFingerprint=project,
            projectCheck=project==null?"not_checked":"tracked_files_match",editorState="unknown",
            columns=Columns,rows=rows.Count,globals,locals=rows.Count-globals,total,items,
            nextOffset=offset+items.Count<total?(int?)(offset+items.Count):null,
            warning="仅核对导出数据，未导出属性未知。按模块及变量名匹配，忽略行顺序。"};
    }
}
