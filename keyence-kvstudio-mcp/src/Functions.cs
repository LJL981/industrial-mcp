using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Text;

sealed partial class Analysis
{
    record FunctionPage(string File,string Hash,string[] Names);
    static readonly FunctionPage[] FunctionPages=[
        new("03_07_FBFUN_Arithmetic.html", "5645004FA6C1AA8883F200FECABE393B12F02BDAE4A3B8228052A5D9E5D97A4E", ["SUB", "ADD"]),
        new("03_11_FBFUN_GetSize.html", "095929316B12B78ECC4A374DEA168CEE18C2B9FEBEB07E0A573244DA668F8286", ["GetAryCount"]),
        new("03_15_FBFUN_CharacterConversion.html", "7D722E33B8C2EAD93200C8A73EF92B93C50265F0E9E9CA36826C6CE1351F5A2C", ["NumToHexString", "HexStringToNum", "NumToDecString", "DecStringToNum", "AsciiToString"]),
        new("03_16_FBFUN_CharacterProcessing.html", "C577FBF32981C4E6254227F6B39DAEC6639AA70A2537A6AF1AA2881E36745442", ["CONCAT", "LEN", "SplitN"])
    ];
    readonly Dictionary<string,Pin[]> functionPorts=new(Ci);
    void LoadFunctions()
    {
        if(manualCpu==null) throw new ArgumentException("funLayout 要求同时指定 manualCpu");
        keys.Add("result_first:v1");
        warnings.Add("FUN 结果在首位由调用方指定，方向取自原厂表。没有签名或参数数目不符时不自动套用。");
        foreach(var page in FunctionPages)
        {
            var file=Path.Combine(ManualRoot,page.File);
            var info=new FileInfo(file);
            if(!info.Exists||info.Length>4194304||info.Attributes.HasFlag(FileAttributes.ReparsePoint)) throw new IOException("缺少系统函数手册");
            var data=File.ReadAllBytes(file);
            if(Convert.ToHexString(SHA256.HashData(data))!=page.Hash)throw new IOException("系统函数手册版本未核对");
            sources.Add(new {path=file,format="kv12_function",fingerprint=page.Hash});
            keys.Add(page.Hash);
            string html=Encoding.UTF8.GetString(data);
            foreach(var name in page.Names)
            {
                var index=html.IndexOf($"id=\"TOC_{name}\"",StringComparison.Ordinal);
                var table=Tags(html.Substring(index,Math.Min(45000,html.Length-index)),"table").ElementAt(2);
                var fields=Tags(table,"tr").Skip(1).Select(Cells).Where(c=>c[0] is not ("EN" or "ENO")).ToArray();
                if(fields[^1][1]!="RETURN"||fields.SkipLast(1).Any(f=>f[1] is not ("IN" or "IN-OUT"))) throw new IOException("函数声明变化");
                functionPorts.Add(name,fields.TakeLast(1).Concat(fields.SkipLast(1)).Select((f,i)=>
                    new Pin(f[0],f[1]=="RETURN"?"write":f[1]=="IN"?"read":"read_write",f[2]=="-"?null:f[2],file,
                        "kv12_function",f[1]=="RETURN"?"return":f[1]=="IN"?"input":"in_out",(uint)i,name)).ToArray());
            }
        }
    }
    Pin[]? FunctionPins(string name,int count,int line)
    {
        if (!functionPorts.TryGetValue(name,out var pins)) return null;
        if ((Ci.Equals(name,"ADD")||Ci.Equals(name,"CONCAT")) && count is >=3 and <=257)
            return Enumerable.Range(0,count).Select(i=>i==0?pins[0]:pins[1] with { Name="In"+i,Order=(uint)i }).ToArray();
        if (count==pins.Length && !pins[1].Name.Contains('～')) return pins;
        IssueAt(line,name+" 函数实参数量不匹配");
        return null;
    }
}
