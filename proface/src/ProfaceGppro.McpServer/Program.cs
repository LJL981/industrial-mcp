using System.Text;
using System.Text.Json;

namespace ProfaceGppro.McpServer;

public static class Program
{
    public static async Task<int> Main(string[] args)
    {
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);

        string? gpDir = null;
        var remaining = new List<string>();
        for (int i = 0; i < args.Length; i++)
        {
            if ((args[i] == "--gp-dir" || args[i] == "-d") && i + 1 < args.Length)
            {
                gpDir = args[++i];
            }
            else if (args[i] == "--version" || args[i] == "-v")
            {
                Console.WriteLine("proface-gpproex-mcp 1.0.0 (Zero-GUI Headless Pro-face GP-Pro EX MCP Server)");
                return 0;
            }
            else if (args[i] == "--help" || args[i] == "-h")
            {
                PrintHelp();
                return 0;
            }
            else
            {
                remaining.Add(args[i]);
            }
        }

        using var worker = new WorkerClient(gpDir);

        // CLI mode: proface-gpproex-mcp cli <tool> [json | @file.json]
        if (remaining.Count > 0 && remaining[0].Equals("cli", StringComparison.OrdinalIgnoreCase))
        {
            if (remaining.Count < 2)
            {
                Console.Error.WriteLine("Usage: proface-gpproex-mcp cli <tool_name> [json_args | @path/to/args.json]");
                Console.Error.WriteLine("Available tools: " + string.Join(", ", ToolCatalog.All.Select(t => t.Name)));
                return 1;
            }

            string tool = remaining[1];
            string jsonArg = "{}";
            if (remaining.Count >= 3)
            {
                string raw = remaining[2];
                if (raw.StartsWith("@", StringComparison.Ordinal))
                {
                    string filePath = raw[1..];
                    jsonArg = await File.ReadAllTextAsync(filePath, Encoding.UTF8);
                }
                else
                {
                    jsonArg = raw;
                }
            }

            try
            {
                using var doc = JsonDocument.Parse(jsonArg);
                var result = await worker.CallAsync(tool, doc.RootElement);
                Console.WriteLine(JsonSerializer.Serialize(result, new JsonSerializerOptions
                {
                    WriteIndented = true,
                    Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
                }));
                return 0;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("ERROR: " + ex.Message);
                return 1;
            }
        }

        // Default: MCP JSON-RPC 2.0 stdio server
        var server = new McpProtocolServer(worker);
        await server.RunStdioLoopAsync();
        return 0;
    }

    private static void PrintHelp()
    {
        Console.WriteLine("""
            proface-gpproex-mcp - Zero-GUI Headless MCP Server for Pro-face GP-Pro EX (.prx / .prxe)

            Modes:
              proface-gpproex-mcp [--gp-dir <dir>]
                  Run as a standard MCP JSON-RPC 2.0 server over stdio.

              proface-gpproex-mcp [--gp-dir <dir>] cli <tool_name> [json | @args.json]
                  Invoke any MCP tool directly from the command line.

            Environment:
              GPPROEX_DIR    Optional explicit path to local GP-Pro EX installation (auto-discovered if unset).
            """);
    }
}
