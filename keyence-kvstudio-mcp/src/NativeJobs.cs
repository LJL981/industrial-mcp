using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Security.Cryptography;

static class NativeJobs
{
    public static bool PrivateOnly => Environment.GetEnvironmentVariable("KV_REQUIRE_PRIVATE_STATION")?.Trim() != "0";
    public static bool IsPrivate(string mode) => mode is "generate" or "private_seed" or "tree" or "validate" or "private_build" or "private_all";
    static readonly object Gate = new();
    static readonly Dictionary<string, Run> Runs = new();
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    static string Root => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "KeyenceKvMcp", "Runs");
    sealed class Run(Snapshot source, int seconds, string artifacts, Change? plan, ProjectPlan? pack)
    {
        public string? Cpu => source.Cpu;
        public readonly string Id = Guid.NewGuid().ToString("N");
        public readonly CancellationTokenSource Cancel = new();
        public readonly Stopwatch Timer = Stopwatch.StartNew();
        public string Folder => Path.Combine(Root, Id);
        public string Phase = "queued", State = "running";
        public string? Error, Export, Image, FailurePath;
        public JsonObject? LastBuild;
        public bool? Unchanged;
        public JsonObject? Report;
        public Mnemonic.Inventory? Inventory;
        public Task? Work;
        public object Result(int offset = 0, int limit = 50, string? query = null)
        {
            var all = Report?["nodes"]?.AsArray().Where(n => query == null || n!["name"]!.GetValue<string>()
                .Contains(query, StringComparison.OrdinalIgnoreCase)).ToArray() ?? [];
            var page = all.Skip(offset).Take(limit).ToArray();
            return new
            {
                jobId = Id,
                state = State,
                phase = Phase,
                elapsedMs = Timer.ElapsedMilliseconds,
                timeoutSeconds = seconds,
                path = source.PathName,
                fingerprint = source.Fingerprint,
                sourceUnchanged = Unchanged,
                error = Error,
                pid = Report?["pid"],
                desktop = Report?["desktop"],
                title = Report?["title"],
                version = Report?["version"],
                nodeCount = Report?["nodeCount"],
                origin = Report?["origin"],
                conversionSha256 = Report?["conversionSha256"],
                screenshot = Report?["screenshot"],
                screenshotPath = Image,
                treeExportPath = Export,
                artifacts = artifacts.Replace("private_", ""),
                isolation = Report?["isolation"],
                uiRestrictions = Report?["uiRestrictions"],
                clipboardSequenceChanged = Report?["clipboardSequenceChanged"] ?? LastBuild?["clipboardSequenceChanged"],
                clipboardBoundary = IsPrivate(artifacts) ? "private_station" : "shared_station_job_limits",
                clipboardReadRestricted = Report?["clipboardReadRestricted"],
                clipboardWriteRestricted = Report?["clipboardWriteRestricted"],
                mnemonicExport = Report?["mnemonicExport"],
                mnemonicDirectory = Inventory == null ? null : Path.Combine(Folder, "mnemonic"),
                mapping = Inventory?.Status,
                fileCount = Inventory?.Files.Length,
                mnemonicFiles = Inventory?.Files.Take(200),
                mnemonicFilesTruncated = Inventory?.Files.Length > 200,
                unmatchedTreeNodes = Inventory?.UnmatchedTreeNodes,
                diagnostics = Report?["diagnostics"] ?? LastBuild?["diagnostics"],
                dialogText = Report?["dialogText"] ?? LastBuild?["dialogText"],
                failureEvidencePath = FailurePath,
                lastBuildStage = LastBuild?["artifacts"],
                change = Report?["change"],
                projectCopy = State == "completed" && (plan != null || pack != null) ? Path.Combine(Folder, "verified", Path.GetFileName(source.PathName)) : null,
                nativeBuild = Report?["nativeBuild"]?.GetValue<string>() ?? LastBuild?["nativeBuild"]?.GetValue<string>() ?? "not_run",
                variables = Report?["variables"],
                variablePath = Report?["variables"] == null ? null : Path.Combine(Folder, "variables.txt"),
                total = all.Length,
                nodes = page,
                nextOffset = offset + page.Length < all.Length ? (int?)(offset + page.Length) : null
            };
        }

        void Copy(string destination, CancellationToken ct, Snapshot? saved = null)
        {
            Directory.CreateDirectory(destination);
            var fromProject=saved??source;
            foreach (var f in fromProject.Files)
            {
                ct.ThrowIfCancellationRequested();
                var from = Path.Combine(Path.GetDirectoryName(fromProject.PathName)!, f.File);
                if ((File.GetAttributes(from) & FileAttributes.ReparsePoint) != 0) throw new IOException("配套文件变为链接");
                using var input = new FileStream(from, FileMode.Open, FileAccess.Read, FileShare.Read);
                using var output = new FileStream(Path.Combine(destination, f.File), FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None);
                input.CopyTo(output); output.Position = 0;
                if (Convert.ToHexString(SHA256.HashData(output)) != f.Sha256) throw new IOException("复制时文件变化");
            }
            // No editor preferences or external storage data are imported from the source.
            foreach (var d in new[] { "0_CARD", "1_CPUMEM" }) Directory.CreateDirectory(Path.Combine(destination, d, "UserDoc"));
        }

        async Task ExecuteWorker(string project, CancellationToken ct, string mode, string stage)
        {
            var host = Environment.ProcessPath!;
            var start = new ProcessStartInfo(host)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                RedirectStandardInput = true
            };
            if (Path.GetFileNameWithoutExtension(host).Equals("dotnet", StringComparison.OrdinalIgnoreCase))
                start.ArgumentList.Add(typeof(Program).Assembly.Location);
            start.ArgumentList.Add("--isolated");
            start.ArgumentList.Add(Id);
            using var p = Process.Start(start) ?? throw new IOException("无法启动隔离工作进程");
            var err = p.StandardError.ReadToEndAsync();
            try
            {
                await p.StandardInput.WriteLineAsync(JsonSerializer.Serialize(new { path = project, cpu = source.Cpu, artifacts = mode, stage, replaceCount = mode == "import" ? plan?.ReplaceCount ?? 0 : 0 }, Json));
                await p.StandardInput.FlushAsync();
                while (await p.StandardOutput.ReadLineAsync(ct) is { } msg)
                {
                    lock (Gate) Phase = stage == "" ? msg : stage + "/" + msg;
                }
                await p.WaitForExitAsync(ct);
                if (p.ExitCode != 0) throw new IOException((await err).Split('\n')[0].Trim());
            }
            finally
            {
                if (!p.HasExited)
                {
                    try { p.Kill(); } catch (InvalidOperationException) when (p.HasExited) { }
                    await p.WaitForExitAsync();
                }
            }
        }
        // Only fixed names from the latest conversion are retained, never the working copy.
        void Preserve(string failure, string state, bool? unchanged)
        {
            var dir = new[] { Folder, Path.Combine(Folder, "edit"), Path.Combine(Folder,"conversion") }.FirstOrDefault(d => File.Exists(Path.Combine(d, "build.json")) || File.Exists(Path.Combine(d,"output.txt")));
            if (dir == null && plan == null && pack == null && artifacts is not ("build" or "private_build" or "validate")) return;
            var root = Path.Combine(Path.GetDirectoryName(Root)!, "Failures", Id);
            if (Directory.Exists(root)) throw new IOException("诊断目录冲突");
            Directory.CreateDirectory(root);
            var images = new List<object>();
            foreach (var name in Enumerable.Range(0, 12).Select(i => $"output-{i:D2}.png").Prepend("editor.png").Prepend("build.json").Prepend("output.txt"))
            {
                if (dir == null) break;
                var from = Path.Combine(dir, name);
                if (!File.Exists(from)) continue;
                if ((File.GetAttributes(from) & FileAttributes.ReparsePoint) != 0 || new FileInfo(from).Length > 64 * 1024 * 1024)
                    throw new IOException("诊断文件异常");
                var target = Path.Combine(root, name);
                File.Copy(from, target);
                using var stream = File.OpenRead(target);
                images.Add(new { file = name, sha256 = Convert.ToHexString(SHA256.HashData(stream)) });
            }
            var data = dir == null || !File.Exists(Path.Combine(root,"build.json")) ? null : JsonNode.Parse(File.ReadAllText(Path.Combine(root, "build.json")))!.AsObject();
            var manifest = Path.Combine(root, "failure.json");
            File.WriteAllText(manifest, JsonSerializer.Serialize(new
            {
                jobId = Id,
                state,
                phase = Phase,
                error = failure,
                sourceUnchanged = unchanged,
                sourceFingerprint = source.Fingerprint,
                build = data,
                files = images
            }, Json));
            lock (Gate) { LastBuild = data; FailurePath = manifest; }
        }
        public async Task Execute()
        {
            string state = "failed";
            string? error = null;
            bool owned = false;
            FileStream? lease = null;
            string privateRoot = Path.Combine(Folder, "copy");
            using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(seconds));
            using var linked = CancellationTokenSource.CreateLinkedTokenSource(Cancel.Token, deadline.Token);
            var ct = linked.Token;
            Mnemonic.Inventory? inventory = null;
            JsonObject? report = null;
            bool? unchanged = null;
            try
            {
                lock (Gate) Phase = "copying";
                if (Directory.Exists(Folder) || File.Exists(Folder)) throw new IOException("任务目录冲突");
                Directory.CreateDirectory(Folder);
                owned = true;
                if (IsPrivate(artifacts) && Process.GetProcessesByName("Kvs") is var running)
                {
                    using var self=Process.GetCurrentProcess();
                    try
                    {
                        if (running.Any(p=>p.SessionId==self.SessionId && p.MainWindowHandle!=0))
                            throw new IOException("检测到当前会话已有可见 KV STUDIO，保持原窗口不变，请改用离线归档");
                    }
                    finally { foreach(var proc in running) proc.Dispose(); }
                }
                if (!IsPrivate(artifacts))
                {
                    if (PrivateOnly) throw new IOException("严格隔离禁止共享窗口站");
                    try { lease = new FileStream(Path.Combine(Root, "shared-desktop.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
                    catch (IOException) { throw new IOException("其他服务实例正在执行共享窗口站任务，未启动编辑器"); }
                }
                Copy(privateRoot, ct);
                var entry = Path.Combine(privateRoot, Path.GetFileName(source.PathName));
                ct.ThrowIfCancellationRequested();
                if (plan != null)
                {
                    async Task<JsonObject> PhaseReport(string mode, string stage)
                    {
                        var dir = Directory.CreateDirectory(Path.Combine(Folder, stage)).FullName;
                        await ExecuteWorker(entry, ct, mode, stage);
                        var data = JsonNode.Parse(await File.ReadAllTextAsync(Path.Combine(dir, "report.json"), ct))!.AsObject();
                        if (data["closed"]!.GetValue<bool>() != true || data["uiRestrictions"]!.GetValue<int>() != 0x46) throw new IOException("子任务未正常退出或隔离不足");
                        return data;
                    }
                    var baseline = await PhaseReport("audit", "before");
                    var stage = Directory.CreateDirectory(Path.Combine(Folder, "edit")).FullName;
                    var xmlHash = plan.Prepare(Path.Combine(Folder, "before"), stage, baseline);
                    using var validatedXml = new FileStream(Path.Combine(stage, "changes.xml"), FileMode.Open, FileAccess.Read, FileShare.Read);
                    if (Convert.ToHexString(SHA256.HashData(validatedXml)) != xmlHash) throw new IOException("导入清单被替换");
                    var imported = await PhaseReport("import", "edit");
                    if (baseline["version"]?.ToString() != imported["version"]?.ToString()) throw new IOException("编辑器版本已变化");
                    if (imported["nativeBuild"]!.GetValue<string>() != "passed") throw new IOException("导入后未通过原厂转换");
                    lock (Gate) Phase = "cold_reopen";
                }
                JsonObject? buildReport=null;
                Snapshot? saved=null;
                if (pack!=null)
                {
                    Directory.CreateDirectory(Path.Combine(Folder,"before"));
                    await ExecuteWorker(entry,ct,"private_all","before");
                    using(var locked=pack.Prepare(Folder))
                        await ExecuteWorker(entry,ct,"private_seed","edit");
                    saved=pack.Saved(Folder,entry);
                    lock(Gate) Phase="cold_reopen";
                }
                if (artifacts=="validate" || pack!=null)
                {
                    string separate=Path.Combine(Folder,"conversion");
                    Directory.CreateDirectory(separate);
                    var copy=Path.Combine(Folder,"buildcopy");
                    Copy(copy,ct,saved);
                    await ExecuteWorker(Path.Combine(copy,Path.GetFileName(source.PathName)),ct,"private_build","conversion");
                    buildReport=JsonNode.Parse(await File.ReadAllTextAsync(Path.Combine(separate,"report.json"),ct))!.AsObject();
                    if (buildReport["closed"]?.GetValue<bool>()!=true || buildReport["isolation"]?.ToString()!="private_station" ||
                        buildReport["uiRestrictions"]?.GetValue<int>()!=0x46 || buildReport["nativeBuild"]?.ToString() is not ("passed" or "failed"))
                        throw new IOException("独立转换记录不完整");
                    Directory.Delete(copy,true);
                    if(pack!=null && buildReport["nativeBuild"]?.ToString()!="passed")
                        throw new IOException("重开转换失败，请按原厂明细修订 ST 并重新预览");
                }
                await ExecuteWorker(entry, ct, artifacts=="validate" || pack!=null ? "private_all" : plan == null ? artifacts : "verify", "");
                report = JsonNode.Parse(await File.ReadAllTextAsync(Path.Combine(Folder, "report.json"), ct))!.AsObject();
                if (report["closed"]?.GetValue<bool>() != true || report["nodeCount"]!.GetValue<int>() != report["nodes"]!.AsArray().Count)
                    throw new IOException("副本未正常关闭或树节点数量不一致");
                if (buildReport!=null)
                {
                    if (report["version"]?.ToString()!=buildReport["version"]?.ToString() ||
                        !JsonNode.DeepEquals(report["nodes"],buildReport["nodes"]) || report["isolation"]?.ToString()!="private_station")
                        throw new IOException("两次原厂核对的工程树或版本不一致");
                    foreach(var key in new[]{"nativeBuild","dialogText","diagnostics"})
                        report[key]=buildReport[key]?.DeepClone();
                    report["artifacts"]="validate";
                    report["conversionPid"]=buildReport["pid"]?.DeepClone();
                    report["conversionDesktop"]=buildReport["desktop"]?.DeepClone();
                    PairEvidence.Check(report, Folder, creating: true);
                }
                ct.ThrowIfCancellationRequested();
                state = "completed";
            }
            catch (OperationCanceledException) { state = Cancel.IsCancellationRequested ? "cancelled" : "timed_out"; }
            catch (Exception e) { error = e.Message; }
            try
            {
                if (pack == null && plan == null && owned && Directory.Exists(privateRoot)) Directory.Delete(privateRoot, true);
                unchanged = Snapshot.Load(source.PathName).Fingerprint == source.Fingerprint;
                if (!unchanged.Value) throw new IOException("源工程已变化，结果作废");
                if (ct.IsCancellationRequested) state = Cancel.IsCancellationRequested ? "cancelled" : "timed_out";
                if (state == "completed")
                {
                    report!["sourceFingerprint"] = source.Fingerprint;
                    report["sourceName"] = Path.GetFileName(source.PathName);
                    report["jobId"] = Id;
                    report["files"] = JsonSerializer.SerializeToNode(source.Files, Json);
                    report["capturedUtc"] = DateTimeOffset.UtcNow;
                    report["coverage"] = artifacts is "generate" or "all" or "validate" or "private_all" or "audit" or "change" ? "tree_and_mnemonics" : "editor_tree_only";
                    if (report["uiRestrictions"]?.GetValue<int>() != 0x46) throw new IOException("缺少剪贴板隔离证据");
                    if (artifacts is "generate" or "all" or "validate" or "private_all" or "audit" or "change")
                    {
                        if (report["mnemonicExport"]?.GetValue<string>() != "confirmed") throw new IOException("未确认导出");
                        var nodes = report["nodes"]!.Deserialize<List<EditorProbe.Node>>(Json)!;
                        inventory = Mnemonic.Verify(Path.Combine(Folder, "mnemonic"), nodes);
                        report["inventory"] = JsonSerializer.SerializeToNode(inventory, Json);
                    }
                    if (plan != null)
                    {
                        if (report["nativeBuild"]?.GetValue<string>() != "passed") throw new IOException("冷重开转换未通过");
                        report["importBuild"] = JsonNode.Parse(File.ReadAllText(Path.Combine(Folder, "edit", "build.json")));
                        var baseline = JsonNode.Parse(File.ReadAllText(Path.Combine(Folder, "before", "report.json")))!;
                        report["clipboardSequenceChanged"] = new[] { baseline["clipboardSequenceChanged"], report["importBuild"]?["clipboardSequenceChanged"], report["clipboardSequenceChanged"] }.Any(x => x?.GetValue<bool>() == true);
                        report["change"] = JsonSerializer.SerializeToNode(plan.Check(Path.Combine(Folder, "before"), Folder, report), Json);
                        if (Snapshot.Load(source.PathName).Fingerprint != source.Fingerprint) { unchanged = false; throw new IOException("原工程指纹发生变化"); }
                        ct.ThrowIfCancellationRequested();
                        Directory.Move(privateRoot, Path.Combine(Folder, "verified"));
                    }
                    if(pack!=null)
                    {
                        report["change"]=pack.Verify(Folder,report,inventory!,Path.Combine(privateRoot,Path.GetFileName(source.PathName)));
                        ct.ThrowIfCancellationRequested();
                        Directory.Move(privateRoot,Path.Combine(Folder,"verified"));
                    }
                    report["cachedTreeHints"] = source.Items.Count(i => i.Kind == "tree_hint");
                    if (ct.IsCancellationRequested) throw new OperationCanceledException(ct);
                    var json = Path.Combine(Folder, "tree.json");
                    File.WriteAllText(json + ".tmp", report.ToJsonString(Json));
                    File.Move(json + ".tmp", json);
                    File.Delete(Path.Combine(Folder, "report.json"));
                }
            }
            catch (OperationCanceledException) { state = Cancel.IsCancellationRequested ? "cancelled" : "timed_out"; }
            catch (Exception e) { state = "failed"; error = e.Message; }
            lease?.Dispose();
            if (state != "completed")
            {
                if (owned && state == "failed")
                {
                    try { Preserve(error ?? "任务失败", state, unchanged); }
                    catch (Exception e) { error += "；诊断保存失败：" + e.Message; }
                }
                try { if (owned && Directory.Exists(Folder)) Directory.Delete(Folder, true); }
                catch (Exception e) { error = "清理失败：" + e.Message; }
            }
            lock (Gate)
            {
                Timer.Stop(); State = state; Error = error; Unchanged = unchanged;
                if (state == "completed")
                {
                    Inventory = inventory;
                    Report = report; Export = Path.Combine(Folder, "tree.json");
                    if (report!["screenshot"]!.GetValue<string>() == "captured") Image = Path.Combine(Folder, "editor.png");
                }
            }
        }
    }
    public static (string Folder, Mnemonic.FileRecord[] Files, int Skipped, string? TableHash, string? Cpu) AnalysisFiles(string id)
    {
        lock (Gate)
        {
            if (!Runs.TryGetValue(id, out var r) || r.State != "completed" || r.Inventory == null)
                throw new IOException("该任务没有可分析的助记符");
            var valid = r.Inventory.Files.Where(f => f.Match == "matched" && f.NodeId != null).ToArray();
            return (Path.Combine(r.Folder, "mnemonic"), valid, r.Inventory.Files.Length - valid.Length, r.Report?["variables"]?["sha256"]?.GetValue<string>(), r.Cpu);
        }
    }
    public static object Read(string id, int nodeId, int offset, int limit)
    {
        lock (Gate)
        {
            if (!Runs.TryGetValue(id, out var r) || r.State != "completed" || r.Inventory == null)
                throw new IOException("没有本会话已完成的助记符导出");
            var file = r.Inventory.Files.SingleOrDefault(f => f.NodeId == nodeId && f.Match == "matched")
                ?? throw new IOException("该节点没有唯一匹配的助记符文件");
            return Mnemonic.Read(Path.Combine(r.Folder, "mnemonic"), file, offset, limit);
        }
    }
    public static object Start(Snapshot source, int seconds, string artifacts, Change? plan = null, ProjectPlan? pack = null)
    {
        if (!OperatingSystem.IsWindows() || !File.Exists(EditorProbe.Exe)) throw new IOException("未找到 KV STUDIO 12G");
        if (source.Ext != ".kpr" || source.Cpu == null || !source.Cpu.StartsWith("KV-X") || source.Missing.Count > 0 ||
            source.Errors.Count != 0 || !source.KnownLayout || source.Files.Sum(f => f.Bytes) > 256L * 1024 * 1024)
            throw new IOException("仅支持布局、CPU 和配套文件可确认的 KV-X 工程，合计上限 256 MiB");
        lock (Gate)
        {
            if (Runs.Values.Any(r => r.State == "running")) throw new IOException("已有隔离任务正在执行");
            if (Runs.Count >= 16) Runs.Remove(Runs.Keys.First());
            var run = new Run(source, seconds, artifacts, plan, pack);
            Runs.Add(run.Id, run);
            run.Work = Task.Run(run.Execute);
            return run.Result();
        }
    }
    public static object Query(string id, bool cancel, int offset, int limit, string? query)
    {
        lock (Gate)
        {
            if (!Runs.TryGetValue(id, out var r)) throw new ArgumentException("本会话未找到任务");
            if (cancel && r.State == "running") r.Cancel.Cancel();
            return r.Result(offset, limit, query);
        }
    }
    public static void Stop()
    {
        Run[] jobs;
        lock (Gate) { jobs = Runs.Values.Where(r => r.State == "running").ToArray(); foreach (var r in jobs) r.Cancel.Cancel(); }
        foreach (var r in jobs) r.Work?.Wait();
    }
    public static int Worker(string id)
    {
        if (!Guid.TryParseExact(id, "N", out _)) return 2;
        var folder = Path.Combine(Root, id);
        var payload = JsonNode.Parse(Console.ReadLine()!)!;
        var file = Path.GetFullPath(payload["path"]!.GetValue<string>());
        var conversion=payload["stage"]?.ToString()=="conversion" && payload["artifacts"]?.ToString()=="private_build";
        if (Path.GetDirectoryName(file) != Path.Combine(folder, conversion ? "buildcopy" : "copy") || !file.EndsWith(".kpr", StringComparison.OrdinalIgnoreCase)) return 2;
        // Loss of the server pipe must also tear down the editor job.
        _ = Task.Run(() => { if (Console.ReadLine() == null) Environment.Exit(3); });
        Environment.SetEnvironmentVariable("DOTNET_ROOT", null);
        var artifacts = payload["artifacts"]!.GetValue<string>();
        var stage = payload["stage"]!.GetValue<string>();
        if (conversion || stage == "edit" && artifacts is ("import" or "private_seed") || stage == "before" && artifacts is ("audit" or "private_all")) folder = Path.Combine(folder, stage);
        else if (stage != "" || artifacts is not ("tree" or "screenshot" or "all" or "audit" or "build" or "private_build" or "private_all" or "verify")) return 2;
        if (PrivateOnly && !IsPrivate(artifacts)) return 2;
        return EditorProbe.Run(file, payload["cpu"]!.GetValue<string>(), folder, artifacts, payload["replaceCount"]?.GetValue<int>() ?? 0);
    }
}
