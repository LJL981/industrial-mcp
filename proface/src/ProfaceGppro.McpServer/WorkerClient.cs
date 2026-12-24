using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace ProfaceGppro.McpServer;

internal sealed class WorkerClient : IDisposable
{
    private const string ReadyPrefix = "@@GPPRO_READY@@";
    private const string ReqPrefix = "@@GPPRO_REQ@@";
    private const string ResPrefix = "@@GPPRO_RES@@";
    private const string FatalPrefix = "@@GPPRO_FATAL@@";

    private readonly string? _explicitGpDir;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private Process? _proc;
    private bool _disposed;

    public WorkerClient(string? explicitGpDir = null)
    {
        _explicitGpDir = explicitGpDir;
    }

    public async Task<JsonElement> CallAsync(string tool, JsonElement? arguments, CancellationToken ct = default)
    {
        await _gate.WaitAsync(ct);
        try
        {
            await EnsureStartedAsync(ct);
            var normalizedArgs = NormalizePathArguments(arguments);
            var reqObj = new Dictionary<string, object?>
            {
                ["tool"] = tool,
                ["arguments"] = normalizedArgs
            };
            string reqJson = JsonSerializer.Serialize(reqObj);
            string b64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(reqJson));

            await _proc!.StandardInput.WriteLineAsync(ReqPrefix + b64);
            await _proc.StandardInput.FlushAsync();

            using var timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            timeoutCts.CancelAfter(TimeSpan.FromMinutes(3));

            while (true)
            {
                string? line = await _proc.StandardOutput.ReadLineAsync(timeoutCts.Token);
                if (line == null)
                {
                    ResetProcess();
                    throw new IOException("ProfaceGppro.Worker exited unexpectedly before returning a response.");
                }
                if (line.StartsWith(ResPrefix, StringComparison.Ordinal))
                {
                    string resJson = Encoding.UTF8.GetString(Convert.FromBase64String(line[ResPrefix.Length..]));
                    using var doc = JsonDocument.Parse(resJson);
                    var root = doc.RootElement.Clone();
                    if (root.TryGetProperty("ok", out var okProp) && !okProp.GetBoolean())
                    {
                        string errMsg = root.TryGetProperty("error", out var e) ? (e.GetString() ?? "Worker error") : "Worker error";
                        string st = root.TryGetProperty("stack_trace", out var s) ? (s.GetString() ?? "") : "";
                        throw new InvalidOperationException(string.IsNullOrEmpty(st) ? errMsg : $"{errMsg}\n{st}");
                    }
                    return root.TryGetProperty("data", out var dataProp) ? dataProp : root;
                }
                if (line.StartsWith(FatalPrefix, StringComparison.Ordinal))
                {
                    string errJson = Encoding.UTF8.GetString(Convert.FromBase64String(line[FatalPrefix.Length..]));
                    ResetProcess();
                    throw new InvalidOperationException("Worker fatal error: " + errJson);
                }
            }
        }
        finally
        {
            _gate.Release();
        }
    }

    private async Task EnsureStartedAsync(CancellationToken ct)
    {
        if (_proc is { HasExited: false }) return;
        ResetProcess();

        string workerExe = LocateWorkerExe();
        var psi = new ProcessStartInfo
        {
            FileName = workerExe,
            Arguments = string.IsNullOrWhiteSpace(_explicitGpDir) ? "" : $"--gp-dir \"{_explicitGpDir}\"",
            WorkingDirectory = Path.GetDirectoryName(workerExe) ?? AppContext.BaseDirectory,
            UseShellExecute = false,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false),
            StandardOutputEncoding = new UTF8Encoding(false),
            CreateNoWindow = true
        };

        _proc = Process.Start(psi) ?? throw new InvalidOperationException($"Failed to start '{workerExe}'.");
        _ = Task.Run(async () =>
        {
            try
            {
                while (_proc is { HasExited: false })
                {
                    string? errLine = await _proc.StandardError.ReadLineAsync();
                    if (errLine == null) break;
                }
            }
            catch { }
        });

        using var startCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        startCts.CancelAfter(TimeSpan.FromSeconds(45));

        while (true)
        {
            string? line = await _proc.StandardOutput.ReadLineAsync(startCts.Token);
            if (line == null)
            {
                ResetProcess();
                throw new InvalidOperationException("ProfaceGppro.Worker terminated during headless bootstrap.");
            }
            if (line.StartsWith(ReadyPrefix, StringComparison.Ordinal))
            {
                return;
            }
            if (line.StartsWith(FatalPrefix, StringComparison.Ordinal))
            {
                string errJson = Encoding.UTF8.GetString(Convert.FromBase64String(line[FatalPrefix.Length..]));
                ResetProcess();
                try
                {
                    using var doc = JsonDocument.Parse(errJson);
                    string msg = doc.RootElement.TryGetProperty("error", out var ep) ? ep.GetString() ?? errJson : errJson;
                    throw new InvalidOperationException(msg);
                }
                catch (JsonException)
                {
                    throw new InvalidOperationException(errJson);
                }
            }
        }
    }

    private static object NormalizePathArguments(JsonElement? arguments)
    {
        if (!arguments.HasValue || arguments.Value.ValueKind != JsonValueKind.Object)
            return new Dictionary<string, object?>();

        var dict = new Dictionary<string, object?>(StringComparer.Ordinal);
        foreach (var prop in arguments.Value.EnumerateObject())
        {
            if (prop.Value.ValueKind == JsonValueKind.String &&
                (prop.Name.Equals("project_path", StringComparison.OrdinalIgnoreCase) ||
                 prop.Name.Equals("output_path", StringComparison.OrdinalIgnoreCase) ||
                 prop.Name.Equals("input_path", StringComparison.OrdinalIgnoreCase) ||
                 prop.Name.Equals("csv_path", StringComparison.OrdinalIgnoreCase)))
            {
                string? raw = prop.Value.GetString();
                if (!string.IsNullOrWhiteSpace(raw) && !Path.IsPathRooted(raw))
                {
                    dict[prop.Name] = Path.GetFullPath(raw);
                    continue;
                }
            }
            dict[prop.Name] = prop.Value;
        }
        return dict;
    }

    private static string LocateWorkerExe()
    {
        string baseDir = AppContext.BaseDirectory;
        var candidates = new[]
        {
            Path.Combine(baseDir, "worker", "ProfaceGppro.Worker.exe"),
            Path.Combine(baseDir, "ProfaceGppro.Worker.exe"),
            Path.GetFullPath(Path.Combine(baseDir, "..", "..", "..", "..", "ProfaceGppro.Worker", "bin", "Release", "net48", "ProfaceGppro.Worker.exe")),
            Path.GetFullPath(Path.Combine(baseDir, "..", "..", "..", "..", "ProfaceGppro.Worker", "bin", "Debug", "net48", "ProfaceGppro.Worker.exe"))
        };
        foreach (var c in candidates)
        {
            if (File.Exists(c)) return c;
        }
        throw new FileNotFoundException($"ProfaceGppro.Worker.exe not found. Searched: {string.Join("; ", candidates)}");
    }

    private void ResetProcess()
    {
        if (_proc != null)
        {
            try
            {
                if (!_proc.HasExited)
                {
                    try
                    {
                        string bye = Convert.ToBase64String(Encoding.UTF8.GetBytes("{\"tool\":\"__shutdown__\"}"));
                        _proc.StandardInput.WriteLine(ReqPrefix + bye);
                        _proc.StandardInput.Flush();
                        _proc.WaitForExit(1500);
                    }
                    catch { }
                    if (!_proc.HasExited) _proc.Kill(entireProcessTree: true);
                }
            }
            catch { }
            finally
            {
                _proc.Dispose();
                _proc = null;
            }
        }
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        ResetProcess();
        _gate.Dispose();
    }
}
