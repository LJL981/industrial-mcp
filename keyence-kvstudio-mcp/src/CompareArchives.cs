using System.Text;
using System.Text.Json.Nodes;
using System.Security.Cryptography;

sealed partial class Analysis
{
    public static object CompareArchives(JsonObject args)
    {
        var left=new Analysis();
        var right=new Analysis();
        var a=left.ReadArchive(args["path"]?.GetValue<string>() ?? throw new ArgumentException("缺少旧归档"));
        var b=right.ReadArchive(args["inputPath"]?.GetValue<string>() ?? throw new ArgumentException("缺少新归档"));
        string fingerprint=Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(left.keys[0]+"|"+right.keys[0])));
        if(args["fingerprint"]!=null && args["fingerprint"]!.GetValue<string>()!=fingerprint) throw new IOException("归档已变化");
        if (a.Inventory.Status!="matched" || b.Inventory.Status!="matched") throw new IOException("对比要求完整映射");
        if(left.observedCpu!=right.observedCpu || left.observedCpu is null or "unknown" or "ambiguous")
            throw new IOException("归档机型不一致或不确定");
        var rows=new List<object>();
        var first=a.Inventory.Files.ToDictionary(x=>x.Name,Ci);
        var second=b.Inventory.Files.ToDictionary(x=>x.Name,Ci);
        foreach(var name in first.Keys.Union(second.Keys,Ci).Order(Ci))
        {
            var x=first.GetValueOrDefault(name);var y=second.GetValueOrDefault(name);
            if(x?.Sha256!=y?.Sha256) rows.Add(new {kind="module",name,before=x,after=y});
        }
        int changedModules=rows.Count;
        bool compared=a.Variables!=null && b.Variables!=null;
        if(compared && a.Variables!.Sha256!=b.Variables!.Sha256)
        {
            var old=left.symbols.ToDictionary(i=>Key(i.Scope,i.Name),Ci);
            var now=right.symbols.ToDictionary(i=>Key(i.Scope,i.Name),Ci);
            foreach(var key in old.Keys.Union(now.Keys,Ci).Order(Ci))
            {
                var x=old.GetValueOrDefault(key);var y=now.GetValueOrDefault(key);
                if(x==null || y==null || (x with {File="",Origin=""})!=(y with {File="",Origin=""}))
                    rows.Add(new {kind="variable",before=x,after=y});
            }
        }
        int start=args["offset"]?.GetValue<int>()??0,limit=args["limit"]?.GetValue<int>()??50;
        var items=rows.Skip(start).Take(limit).ToArray();
        return new { fingerprint, cpu=left.observedCpu, treeUnchanged=a.Nodes.SequenceEqual(b.Nodes),changedModules,
            oldBuild=a.NativeBuild,newBuild=b.NativeBuild,oldProject=a.SourceFingerprint,newProject=b.SourceFingerprint,
            variableTableCompared=compared,variableTableHashEqual=compared ? a.Variables!.Sha256==b.Variables!.Sha256 : (bool?)null,
            warning="只对比归档。变量逐项比较名称、作用域、类型、地址及首列注释；其他属性请核对表摘要。未比较运行语义。",
            total=rows.Count,items,nextOffset=start+items.Length<rows.Count ? start+items.Length : (int?)null };
    }
}
