using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;

static class Batch
{
    static readonly object Gate = new();
    static readonly Dictionary<string, BatchRun> Jobs = [];
    static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    sealed class BatchRun(string[] paths)
    {
        public readonly string Id = Guid.NewGuid().ToString("N");
        public readonly CancellationTokenSource Stop = new();
        public Task? Worker;
        readonly Stopwatch elapsed = Stopwatch.StartNew();
        readonly List<object> results = [];
        string state = "running";
        int failures;
        public object Result() => new { batchId = Id, state, elapsedMs = elapsed.ElapsedMilliseconds, total = paths.Length, completed = results.Count, failures, items = results.ToArray() };
        public void Execute()
        {
            foreach (var path in paths)
            {
                if (Stop.IsCancellationRequested) break;
                var t = Stopwatch.StartNew();
                object row; bool failed = false;
                try
                {
                    if (Path.GetExtension(path).Equals(".kpr", StringComparison.OrdinalIgnoreCase))
                    {
                        var disk = Snapshot.Load(path);
                        row = new { path, elapsedMs = t.ElapsedMilliseconds, disk.Fingerprint, disk.Cpu, disk.Missing, disk.Warnings, coverage = "metadata" };
                    }
                    else
                    {
                        var a = JsonSerializer.SerializeToNode(Analysis.Run("kv_program_analyze", new JsonObject { ["path"] = path, ["limit"] = 1 }), Json)!;
                        row = new { path, elapsedMs = t.ElapsedMilliseconds, fingerprint = a["fingerprint"], modules = a["modules"], variables = a["variables"], issues = a["issueCount"], unknownAccess = a["unknownAccess"], unresolvedSymbols = a["unresolvedSymbols"], tableCacheHits = a["tableCacheHits"], coverage = "static" };
                    }
                }
                catch (Exception e) { failed = true; row = new { path, elapsedMs = t.ElapsedMilliseconds, error = e.Message }; }
                lock (Gate) { if (failed) failures++; results.Add(row); }
            }
            lock (Gate) { elapsed.Stop(); state = Stop.IsCancellationRequested ? "cancelled" : failures > 0 ? "completed_with_errors" : "completed"; }
        }
    }
    public static object Call(string tool, JsonObject args)
    {
        lock (Gate)
        {
            if (tool == "kv_batch_start")
            {
                var paths = args["paths"]?.AsArray().Select(p => p!.GetValue<string>()).ToArray() ?? throw new ArgumentException("缺少 paths");
                if (paths.Select(Path.GetFullPath).Distinct(StringComparer.OrdinalIgnoreCase).Count() != paths.Length) throw new ArgumentException("批次文件重复");
                if (Jobs.Values.Any(x => x.Worker?.IsCompleted == false)) throw new IOException("请等待上一批次结束");
                if (Jobs.Count >= 8) Jobs.Remove(Jobs.Keys.First());
                var job = new BatchRun(paths);
                Jobs.Add(job.Id, job);
                job.Worker = Task.Run(job.Execute);
                return job.Result();
            }
            if (!Jobs.TryGetValue(args["batchId"]?.GetValue<string>() ?? "", out var found)) throw new ArgumentException("找不到批次");
            if (tool == "kv_batch_cancel") found.Stop.Cancel();
            return found.Result();
        }
    }
    public static void Shutdown() { foreach (var j in Jobs.Values) { j.Stop.Cancel(); j.Worker?.Wait(); } }
}
