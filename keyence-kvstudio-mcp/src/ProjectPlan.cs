using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using KvStudioMcp.Services;

// Each generation starts from the original, immutable template. Never overwrite a previous project.
sealed class ProjectPlan
{
    static readonly JsonSerializerOptions Json=new(JsonSerializerDefaults.Web);
    static readonly StringComparer Ci=StringComparer.OrdinalIgnoreCase;
    readonly Snapshot template,input;
    readonly string? previous,previousHash;
    readonly string token;
    readonly Item[] modules;
    readonly byte[] xml;
    readonly object[] diff;
    readonly HashSet<string> stations=new(Ci);
    Mnemonic.Inventory? original;
    string? version;
    Entry[]? savedState;
    const string Note="完整 ST 重新导入模板副本。只验证导出正文、原模块助记符及原厂转换。形参、变量属性、任务绑定、外部依赖和运行效果不保证。";
    static string Hash(byte[] bytes)=>Convert.ToHexString(SHA256.HashData(bytes));
    static string Digest(string value)=>Hash(Encoding.UTF8.GetBytes(value));
    static string ObjectKey(Item i)=>i.Kind+"/"+i.Scope+"/"+i.Name;
    static Dictionary<string,string> Contents(Snapshot? st) =>
        (st?.Items??[]).ToDictionary(ObjectKey,i=>Digest(JsonSerializer.Serialize(new{i.Name,i.Origin,i.DataType,i.Detail},Json)),Ci);

    public ProjectPlan(Snapshot project,string path,string? previousPath)
    {
        template=project;
        if(project.Ext!=".kpr" || project.Cpu is not ("KV-X520" or "KV-X310") || !project.KnownLayout ||
           project.Errors.Count!=0 || project.Missing.Count!=0) throw new IOException("需要完整可识别的 KV-X520 或 KV-X310 模板");
        input=Snapshot.Load(path);
        if(input.Ext!=".st" || input.Payload==null || input.Errors.Count!=0 || input.Warnings.Count!=0 ||
           input.Items.Count is 0 or >5000) throw new IOException("需要完整 ST（最多5000个声明） "+string.Join(" ",input.Errors.Concat(input.Warnings).Take(3)));
        if (input.UnsupportedGenerationSection)
            throw new IOException("拒绝将临时、外部或持久化变量转换为普通变量");
        modules=input.Items.Where(i=>i.Kind is "program" or "function_block").ToArray();
        if(modules.Length is 0 or >128 || input.Items.Any(i=>i.Kind=="function" ||
            !Regex.IsMatch(i.Name,@"^[\p{L}][\p{L}\p{N}_]{0,62}$")) ||
            input.Items.Where(i=>i.Scope=="").GroupBy(i=>i.Name,Ci).Any(g=>g.Count()>1))
            throw new IOException("支持1至128个 ST PROGRAM、FB 以及结构体和变量。拒绝同名顶层对象、系统名及 FUNCTION");
        if (input.Items.Any(i=>i.Scope=="" && project.Items.Any(t=>t.Kind=="label_hint" && Ci.Equals(t.Name,i.Name))))
            throw new IOException("声明与模板标签重名");
        using var data=new MemoryStream();
        var doc=IecXmlGenerator.BuildDocument(input.Payload);
        doc.Save(data);
        xml=data.ToArray();
        if(xml.Length>8388608 || Snapshot.Draft("changes.xml",xml).Xsd!="valid") throw new IOException("原厂导入文件未通过 XSD 或超过 8 MiB");
        previous=previousPath;
        Snapshot? old=null;
        if(previous!=null) (previousHash,old)=Previous();
        var a=Contents(old);var b=Contents(input);
        diff=a.Keys.Union(b.Keys,Ci).Where(k=>a.GetValueOrDefault(k)!=b.GetValueOrDefault(k))
            .Order(Ci).Select(k=>(object)new {target=k,operation=!a.ContainsKey(k)?"add":!b.ContainsKey(k)?"remove":"modify",
                before=a.GetValueOrDefault(k),after=b.GetValueOrDefault(k)}).ToArray();
        if(old!=null && diff.Length==0) throw new IOException("未检测到声明或正文变化");
        token=Digest($"ST1|{template.Fingerprint}|{input.Fingerprint}|{previousHash}|{typeof(ProjectPlan).Assembly.ManifestModule.ModuleVersionId}");
    }
    (string,Snapshot) Previous()
    {
        var file=Snapshot.Load(previous!,manifest:true);
        var tree=JsonNode.Parse(file.Manifest!)!.AsObject();
        var root=Path.GetDirectoryName(file.PathName)!;
        var record=tree["change"];
        if(record?["generator"]?.ToString()!="st-template-v1" || tree["sourceFingerprint"]?.ToString()!=template.Fingerprint ||
           tree["nativeBuild"]?.ToString()!="passed" || PairEvidence.Check(tree,root)!="consistent_private_text")
            throw new IOException("上次生成记录与原始模板不匹配");
        var st=Snapshot.Load(Path.Combine(root,"source.st"));
        var kpr=Snapshot.Load(Path.Combine(root,"verified",Path.GetFileName(template.PathName)));
        if(st.Errors.Count!=0 || st.Files[0].Sha256!=record["stSha256"]?.ToString() ||
           !JsonNode.DeepEquals(record["savedFiles"],JsonSerializer.SerializeToNode(kpr.Files,Json)))
            throw new IOException("旧工程或源文件已有外部变化，停止重建");
        return (file.Fingerprint,st);
    }
    public void Confirm(string? value)
    {
        if(token!=value) throw new IOException("预览指纹不符，模板、输入或基线已变更");
    }
    public object Preview()=>new {planFingerprint=token,mode=previous==null?"generate":"regenerate",cpu=template.Cpu,
        project=template.PathName,source=input.PathName,previous,programs=input.Payload!.Programs!.Count,
        functionBlocks=input.Payload.FunctionBlocks!.Count,structures=input.Payload.Structs!.Count,
        variables=input.Items.Count(i=>i.Kind=="variable"),changes=diff.Length,diff,
        nativeBuild="not_run",xsd="valid",compatibility=template.Cpu=="KV-X310"?"experimental: CamRead 模板报 END / ENDH 缺失":"KV-X520 已测模板",warning=Note};
    JsonObject Stage(string folder,string name)
    {
        var report=JsonNode.Parse(File.ReadAllBytes(Path.Combine(folder,name,"report.json")))!.AsObject();
        version??=report["version"]?.ToString();
        if(version!="12.42.0.0" || report["version"]?.ToString()!=version || report["closed"]?.GetValue<bool>()!=true ||
           report["isolation"]?.ToString()!="private_station" || report["uiRestrictions"]?.GetValue<int>()!=70 ||
           !stations.Add(report["desktop"]!.GetValue<string>())) throw new IOException("工作进程身份、版本或退出记录异常");
        return report;
    }
    public FileStream Prepare(string folder)
    {
        var report=Stage(folder,"before");
        var nodes=report["nodes"]!.Deserialize<List<EditorProbe.Node>>(Json)!;
        original=Mnemonic.Verify(Path.Combine(folder,"before","mnemonic"),nodes);
        if(original.Status!="matched" || report["mnemonicExport"]?.ToString()!="confirmed") throw new IOException("无法完整核对模板模块");
        foreach(var item in input.Items.Where(i=>i.Scope==""))
            if(original.Files.Any(f=>Ci.Equals(f.Name,item.Name)) || nodes.Any(n=>Ci.Equals(n.Name.Split(':','：')[0].Trim(),item.Name)))
                throw new IOException("拒绝覆盖模板对象 "+item.Name);
        var source=Path.Combine(folder,"source.st");
        File.Copy(input.PathName,source);
        if(Snapshot.Load(source).Files[0].Sha256!=input.Files[0].Sha256) throw new IOException("ST 复制时发生变化");
        var stage=Directory.CreateDirectory(Path.Combine(folder,"edit")).FullName;
        var target=Path.Combine(stage,"changes.xml");
        using(var f=new FileStream(target,FileMode.CreateNew,FileAccess.Write)) f.Write(xml);
        var locked=File.Open(target,FileMode.Open,FileAccess.Read,FileShare.Read);
        if(Convert.ToHexString(SHA256.HashData(locked))!=Hash(xml)){locked.Dispose();throw new IOException("导入文件已变化");}
        return locked;
    }
    public Snapshot Saved(string folder,string entry)
    {
        var result=Stage(folder,"edit");
        var saved=Snapshot.Load(entry);
        if(result["artifacts"]?.ToString()!="seed" || saved.Cpu!=template.Cpu || saved.Errors.Count>0 ||
           saved.Missing.Count>0 || saved.Files.SequenceEqual(template.Files)) throw new IOException("未确认新副本已保存");
        savedState=saved.Files.Where(f=>f.File is not ("WsTreeEnv.xml" or "DocumentWindowInfo.xml")).ToArray();
        return saved;
    }
    public JsonNode Verify(string folder,JsonObject report,Mnemonic.Inventory inventory,string entry)
    {
        if(report["nativeBuild"]?.ToString()!="passed") throw new IOException("原厂转换未通过，已保留失败证据");
        if(report["version"]?.ToString()!=version || !stations.Add(report["desktop"]!.GetValue<string>()) ||
           !stations.Add(report["conversionDesktop"]!.GetValue<string>()) ||
           inventory.Status!="matched" || inventory.Files.Length!=original!.Files.Length+modules.Length)
            throw new IOException("重开后树或导出范围不完整");
        var all=inventory.Files.ToDictionary(f=>f.Name,Ci);
        foreach(var f in original.Files)
            if(!all.TryGetValue(f.Name,out var old) || old.Sha256!=f.Sha256) throw new IOException("模板模块发生变化 "+f.Name);
        foreach(var m in modules)
        {
            if(!all.TryGetValue(m.Name,out var file)) throw new IOException("重开后缺少 "+m.Name);
            Change.VerifyBody(folder,file,m);
        }
        var nodes=report["nodes"]!.Deserialize<List<EditorProbe.Node>>(Json)!;
        foreach(var s in input.Payload!.Structs!)
            if(!nodes.Any(n=>n.Name.Split(':','：')[0].Trim()==s.Name && n.Parent is int i && nodes[i-1].Name=="数据类型"))
                throw new IOException("未找到结构体 "+s.Name);
        if(Snapshot.Load(input.PathName).Fingerprint!=input.Fingerprint || Snapshot.Load(template.PathName).Fingerprint!=template.Fingerprint ||
           (previous!=null && Previous().Item1!=previousHash)) throw new IOException("交付前来源或基线已变化");
        var saved=Snapshot.Load(entry);
        if(saved.Cpu!=template.Cpu || saved.Errors.Count!=0 || saved.Missing.Count!=0) throw new IOException("交付前工程不完整");
        if(savedState==null || !savedState.SequenceEqual(saved.Files.Where(f=>f.File is not ("WsTreeEnv.xml" or "DocumentWindowInfo.xml"))))
            throw new IOException("转换后工程数据文件改变，拒绝交付");
        var hints=saved.Items.Where(x=>x.Kind=="label_hint").Select(x=>x.Name).ToHashSet(Ci);
        var globals=input.Items.Where(x=>x.Kind=="variable" && x.Scope=="").ToArray();
        int hinted=globals.Count(x=>hints.Contains(x.Name));
        if(globals.Length!=hinted) throw new IOException("未能在已保存的工程标签中确认全部新增全局变量名");
        if(Snapshot.Load(Path.Combine(folder,"source.st")).Files[0].Sha256!=input.Files[0].Sha256 ||
           Snapshot.Load(Path.Combine(folder,"edit","changes.xml")).Files[0].Sha256!=Hash(xml))
            throw new IOException("交付材料摘要已变化");
        return JsonSerializer.SerializeToNode(new {generator="st-template-v1",coldReopen=true,templateModules=original.Files.Length,
            verifiedBodies=modules.Length,structureNames=input.Payload.Structs.Count,stSha256=input.Files[0].Sha256,
            xmlSha256=Hash(xml),savedFiles=saved.Files,planFingerprint=token,previous,changes=diff.Length,
            globalNamesInLabel=hinted,variablesReadBack=false,warning=Note},Json)!;
    }
}
