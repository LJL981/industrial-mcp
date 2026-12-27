using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

static class FilePlan
{
    record Edit(int Line, string Before, string After, int Offset);
    static string Hash(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes));
    static (Encoding Codec,int Skip) EncodingOf(byte[] data)
    {
        if (data.AsSpan().StartsWith(Encoding.Unicode.Preamble)) return (new UnicodeEncoding(false,true,true),2);
        if (data.AsSpan().StartsWith(Encoding.BigEndianUnicode.Preamble)) return (new UnicodeEncoding(true,true,true),2);
        return (new UTF8Encoding(false,true),data.AsSpan().StartsWith(Encoding.UTF8.Preamble) ? 3 : 0);
    }
    public static object Run(string tool, JsonObject args)
    {
        string Get(string k) => args[k]?.GetValue<string>() ?? throw new ArgumentException("缺少 " + k);
        var source = Snapshot.Load(Get("path"));
        string path = source.PathName;
        if(source.Errors.Count>0) throw new IOException(string.Join("；",source.Errors.Take(3)));
        if (source.Ext is not (".st" or ".xml" or ".mnm") || source.Files[0].Bytes > 8388608)
            throw new IOException("只接受预检通过且不超过 8 MiB 的 ST、IEC XML 和助记符");
        if (args["fingerprint"] != null && Get("fingerprint") != source.Fingerprint) throw new IOException("源文件变化");
        using var locked = File.OpenRead(path);
        byte[] bytes = new byte[source.Files[0].Bytes];
        locked.ReadExactly(bytes);
        if (locked.Length != bytes.Length || Hash(bytes)!=source.Files[0].Sha256) throw new IOException("源内容已变化");
        var (codec, skip) = EncodingOf(bytes);
        string text = codec.GetString(bytes,skip,bytes.Length-skip);
        string nl = text.Contains("\r\n") ? "\r\n" : text.Contains('\r') ? "\r" : "\n";
        if (text.ReplaceLineEndings(nl)!=text) throw new IOException("拒绝混合换行");
        int[] lines = text.Split(nl).Select(s => s.Length + nl.Length).ToArray();
        int offset = 0;
        for (int i=0;i<lines.Length;i++) { int n=lines[i]; lines[i]=offset; offset+=n; }
        var list = new List<Edit>();
        foreach (var row in args["edits"]?.AsArray() ?? throw new ArgumentException("缺少 edits"))
        {
            if (row is not JsonObject {Count:3} r || r["line"]?.GetValue<int>() is not int line || line < 1 || line > lines.Length ||
                r["before"]?.GetValue<string>() is not string old || r["after"]?.GetValue<string>() is not string next)
                throw new ArgumentException("每项需要 line、before、after");
            old=old.ReplaceLineEndings(nl); next=next.ReplaceLineEndings(nl);
            if (old.Length==0 || next==old || next.Contains('\0') || old.Length+next.Length>65536)
                throw new ArgumentException("旧值为空、无变化或片段无效");
            int start=lines[line-1], end=line==lines.Length?text.Length:lines[line];
            int at=text.IndexOf(old,start,Math.Min(text.Length-start,end-start+old.Length-1),StringComparison.Ordinal);
            if (at<0 || at>=end || (text.IndexOf(old,at+1,Math.Min(text.Length-at-1,end-at+old.Length-2),StringComparison.Ordinal) is int more && more>=0 && more<end))
                throw new IOException($"第 {line} 行旧值缺失或不唯一");
            if (source.Ext==".mnm" && line<=3) throw new IOException("禁止更改助记符文件头");
            list.Add(new(line,old,next,at));
        }
        var builder=new StringBuilder();
        int cursor=0;
        foreach(var e in list.OrderBy(x=>x.Offset))
        {
            if(e.Offset<cursor) throw new IOException("片段重叠");
            builder.Append(text,cursor,e.Offset-cursor).Append(e.After);
            cursor=e.Offset+e.Before.Length;
        }
        builder.Append(text,cursor,text.Length-cursor);
        byte[] result=[..bytes.AsSpan(0,skip),..codec.GetBytes(builder.ToString())];
        if(result.Length>8388608 || bytes.SequenceEqual(result)) throw new IOException("变更后文件过大或没有变化");
        var draft=Snapshot.Draft(path,result);
        var review=Analysis.Compare(source,draft);
        var digest=Hash(result);
        var token=Hash(Encoding.UTF8.GetBytes(source.Fingerprint+"|"+digest+"|"+JsonSerializer.Serialize(list)+"|"+typeof(FilePlan).Assembly.ManifestModule.ModuleVersionId));
        string? outputPath=null;
        if(tool=="kv_file_apply")
        {
            if(Get("planFingerprint")!=token) throw new IOException("来源或清单变化，请重新预览");
            var dir=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"KeyenceKvMcp","Edits",Guid.NewGuid().ToString("N"));
            for(var part=new DirectoryInfo(dir);part!=null;part=part.Parent)
                if(part.Exists && part.Attributes.HasFlag(FileAttributes.ReparsePoint)) throw new IOException("拒绝链接目录");
            Directory.CreateDirectory(dir);
            outputPath=Path.Combine(dir,Path.GetFileName(path));
            using(var stream=new FileStream(outputPath,FileMode.CreateNew,FileAccess.Write)) stream.Write(result);
            var read=Snapshot.Load(outputPath);
            if(read.Errors.Count!=0 || read.Files[0].Sha256!=digest || Snapshot.Load(path).Fingerprint!=source.Fingerprint)
                throw new IOException("输出回读失败");
        }
        return new {source=source.Source,planFingerprint=token,outputPath,sha256=digest,edits=list,review,
            xsd=draft.Xsd,nativeBuild="not_run",readBack=outputPath!=null,sourceUnchanged=true};
    }
}
