using System.Security.Cryptography;
using System.Text.Json;

static class Install
{
    static void Verify(string root, Dictionary<string,string> manifest, string? destination)
    {
        foreach(var (relative,expected) in manifest)
        {
            if(relative.Contains(':') || relative.Contains('\\') || relative.Split('/').Any(part=>part is "" or "." or ".."))
                throw new IOException("安装清单含无效路径");
            var path=Path.Combine(root,relative);
            if(File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint)) throw new IOException("安装包包含链接");
            using var input=File.OpenRead(path);
            if(Convert.ToHexString(SHA256.HashData(input))!=expected) throw new IOException("校验失败：" + relative);
            if(destination==null) continue;
            var target=Path.Combine(destination,relative);
            Directory.CreateDirectory(Path.GetDirectoryName(target)!);
            input.Position=0;
            using var output=new FileStream(target, FileMode.CreateNew,FileAccess.Write);
            input.CopyTo(output);
        }
    }
    public static int Run(bool verifyOnly)
    {
        try
        {
            var root=AppContext.BaseDirectory;
            var manifest=File.ReadAllBytes(Path.Combine(root,"files.json"));
            var files=JsonSerializer.Deserialize<Dictionary<string,string>>(manifest)!;
            if(!files.ContainsKey("KeyenceKv.exe") || !files.ContainsKey("KeyenceKv.dll") || !files.ContainsKey("coreclr.dll"))
                throw new IOException("需要完整的 Windows x64 自包含安装包");
            Verify(root,files,null);
            if(verifyOnly){Console.WriteLine($"Verified {files.Count} files");return 0;}
            var home=Directory.CreateDirectory(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "KeyenceKvMcp","Versions")).FullName;
            for(var d=new DirectoryInfo(home);d!=null;d=d.Parent)
                if(d.Attributes.HasFlag(FileAttributes.ReparsePoint))throw new IOException("拒绝安装至链接目录");
            var version=typeof(Install).Assembly.GetName().Version!.ToString(3);
            string final=Path.Combine(home,version+"-preview-"+Convert.ToHexString(SHA256.HashData(manifest))[..12]);
            if(Directory.Exists(final)) throw new IOException("此版本目录已经存在，未覆盖："+final);
            var staging=Directory.CreateDirectory(Path.Combine(home,"pending-"+Guid.NewGuid().ToString("N"))).FullName;
            Verify(root,files,staging);
            Verify(staging,files,null);
            File.WriteAllBytes(Path.Combine(staging,"files.json"),manifest);
            var config=new { mcpServers = new { kvstudio = new {command=Path.Combine(final,"KeyenceKv.exe"),args=Array.Empty<string>(),
                env=new {KV_REQUIRE_PRIVATE_STATION="1"}} }};
            File.WriteAllText(Path.Combine(staging,"client.json"),JsonSerializer.Serialize(config,new JsonSerializerOptions{WriteIndented=true}));
            Directory.Move(staging,final);
            Console.WriteLine(final);
            return 0;
        }
        catch(Exception e) { Console.Error.WriteLine(e.Message);return 1; }
    }
}
