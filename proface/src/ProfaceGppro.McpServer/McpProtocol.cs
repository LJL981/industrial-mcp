using System.Text;
using System.Text.Json;

namespace ProfaceGppro.McpServer;

internal sealed class McpProtocolServer
{
    private const string ServerName = "proface-gpproex-mcp";
    private const string ServerVersion = "1.0.0";
    private const string ProtocolVersion = "2024-11-05";

    private readonly WorkerClient _worker;
    private readonly JsonSerializerOptions _jsonOpts = new()
    {
        WriteIndented = false,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
    };

    public McpProtocolServer(WorkerClient worker)
    {
        _worker = worker;
    }

    public async Task RunStdioLoopAsync(CancellationToken ct = default)
    {
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);

        string? line;
        while (!ct.IsCancellationRequested && (line = await Console.In.ReadLineAsync(ct)) != null)
        {
            if (string.IsNullOrWhiteSpace(line)) continue;
            string? response = await HandleLineAsync(line, ct);
            if (response != null)
            {
                await Console.Out.WriteLineAsync(response);
                await Console.Out.FlushAsync();
            }
        }
    }

    public async Task<string?> HandleLineAsync(string rawJson, CancellationToken ct = default)
    {
        JsonElement id = default;
        bool hasId = false;
        try
        {
            using var doc = JsonDocument.Parse(rawJson);
            var root = doc.RootElement;
            if (root.TryGetProperty("id", out var idProp))
            {
                id = idProp.Clone();
                hasId = true;
            }
            string method = root.TryGetProperty("method", out var mProp) ? (mProp.GetString() ?? "") : "";
            JsonElement? paramsEl = root.TryGetProperty("params", out var pProp) ? pProp.Clone() : null;

            // Notifications (no id) do not receive a JSON-RPC response
            if (!hasId && method.StartsWith("notifications/", StringComparison.Ordinal))
                return null;

            object? result = method switch
            {
                "initialize" => HandleInitialize(),
                "ping" => new Dictionary<string, object>(),
                "tools/list" => HandleToolsList(),
                "tools/call" => await HandleToolsCallAsync(paramsEl, ct),
                "resources/list" => HandleResourcesList(),
                "resources/read" => HandleResourcesRead(paramsEl),
                "prompts/list" => HandlePromptsList(),
                "prompts/get" => HandlePromptsGet(paramsEl),
                _ => throw new KeyNotFoundException($"Method not found: '{method}'")
            };

            if (!hasId) return null;
            return SerializeOk(id, result);
        }
        catch (KeyNotFoundException knf)
        {
            return hasId ? SerializeError(id, -32601, knf.Message) : null;
        }
        catch (ArgumentException ae)
        {
            return hasId ? SerializeError(id, -32602, ae.Message) : null;
        }
        catch (Exception ex)
        {
            return hasId ? SerializeError(id, -32603, ex.Message) : null;
        }
    }

    private static object HandleInitialize() => new Dictionary<string, object>
    {
        ["protocolVersion"] = ProtocolVersion,
        ["capabilities"] = new Dictionary<string, object>
        {
            ["tools"] = new Dictionary<string, object> { ["listChanged"] = false },
            ["resources"] = new Dictionary<string, object> { ["subscribe"] = false, ["listChanged"] = false },
            ["prompts"] = new Dictionary<string, object> { ["listChanged"] = false }
        },
        ["serverInfo"] = new Dictionary<string, object>
        {
            ["name"] = ServerName,
            ["version"] = ServerVersion
        },
        ["instructions"] = "Zero-GUI headless MCP server for Pro-face GP-Pro EX (.prx/.prxe). Call gppro_doctor first to confirm the local GP-Pro EX installation, gppro_list_models / gppro_list_drivers to inspect live HMI and PLC catalogs, and gppro_build_project for one-shot multi-screen industrial HMI project generation."
    };

    private static object HandleToolsList() => new Dictionary<string, object>
    {
        ["tools"] = ToolCatalog.All.Select(ToolCatalog.ToMcpToolObject).ToList()
    };

    private async Task<object> HandleToolsCallAsync(JsonElement? paramsEl, CancellationToken ct)
    {
        if (!paramsEl.HasValue || !paramsEl.Value.TryGetProperty("name", out var nameProp))
            throw new ArgumentException("Missing tool 'name' in tools/call.");

        string toolName = nameProp.GetString() ?? "";
        JsonElement? argsEl = paramsEl.Value.TryGetProperty("arguments", out var aProp) ? aProp : null;

        try
        {
            var data = await _worker.CallAsync(toolName, argsEl, ct);
            string pretty = JsonSerializer.Serialize(data, new JsonSerializerOptions
            {
                WriteIndented = true,
                Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
            });
            return new Dictionary<string, object>
            {
                ["content"] = new[]
                {
                    new Dictionary<string, object> { ["type"] = "text", ["text"] = pretty }
                },
                ["isError"] = false
            };
        }
        catch (Exception ex)
        {
            return new Dictionary<string, object>
            {
                ["content"] = new[]
                {
                    new Dictionary<string, object>
                    {
                        ["type"] = "text",
                        ["text"] = JsonSerializer.Serialize(new Dictionary<string, object>
                        {
                            ["error"] = ex.Message,
                            ["tool"] = toolName
                        }, new JsonSerializerOptions { WriteIndented = true })
                    }
                },
                ["isError"] = true
            };
        }
    }

    private static object HandleResourcesList() => new Dictionary<string, object>
    {
        ["resources"] = KnowledgeBase.Resources.Select(r => new Dictionary<string, object>
        {
            ["uri"] = r.Uri,
            ["name"] = r.Name,
            ["description"] = r.Description,
            ["mimeType"] = r.MimeType
        }).ToList()
    };

    private static object HandleResourcesRead(JsonElement? paramsEl)
    {
        string uri = paramsEl.HasValue && paramsEl.Value.TryGetProperty("uri", out var u) ? (u.GetString() ?? "") : "";
        var res = KnowledgeBase.Resources.FirstOrDefault(r => string.Equals(r.Uri, uri, StringComparison.OrdinalIgnoreCase))
            ?? throw new ArgumentException($"Resource not found: '{uri}'");
        return new Dictionary<string, object>
        {
            ["contents"] = new[]
            {
                new Dictionary<string, object>
                {
                    ["uri"] = res.Uri,
                    ["mimeType"] = res.MimeType,
                    ["text"] = res.Content
                }
            }
        };
    }

    private static object HandlePromptsList() => new Dictionary<string, object>
    {
        ["prompts"] = KnowledgeBase.Prompts.Select(p => new Dictionary<string, object>
        {
            ["name"] = p.Name,
            ["description"] = p.Description,
            ["arguments"] = p.Arguments.Select(a => new Dictionary<string, object>
            {
                ["name"] = a.Name,
                ["description"] = a.Description,
                ["required"] = a.Required
            }).ToList()
        }).ToList()
    };

    private static object HandlePromptsGet(JsonElement? paramsEl)
    {
        string name = paramsEl.HasValue && paramsEl.Value.TryGetProperty("name", out var n) ? (n.GetString() ?? "") : "";
        var prompt = KnowledgeBase.Prompts.FirstOrDefault(p => string.Equals(p.Name, name, StringComparison.OrdinalIgnoreCase))
            ?? throw new ArgumentException($"Prompt not found: '{name}'");

        var argMap = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (paramsEl.HasValue && paramsEl.Value.TryGetProperty("arguments", out var aProp) && aProp.ValueKind == JsonValueKind.Object)
        {
            foreach (var p in aProp.EnumerateObject())
                argMap[p.Name] = p.Value.ValueKind == JsonValueKind.String ? (p.Value.GetString() ?? "") : p.Value.ToString();
        }

        return new Dictionary<string, object>
        {
            ["description"] = prompt.Description,
            ["messages"] = new[]
            {
                new Dictionary<string, object>
                {
                    ["role"] = "user",
                    ["content"] = new Dictionary<string, object>
                    {
                        ["type"] = "text",
                        ["text"] = prompt.BuildText(argMap)
                    }
                }
            }
        };
    }

    private string SerializeOk(JsonElement id, object? result) =>
        JsonSerializer.Serialize(new Dictionary<string, object?>
        {
            ["jsonrpc"] = "2.0",
            ["id"] = id,
            ["result"] = result
        }, _jsonOpts);

    private string SerializeError(JsonElement id, int code, string message) =>
        JsonSerializer.Serialize(new Dictionary<string, object?>
        {
            ["jsonrpc"] = "2.0",
            ["id"] = id,
            ["error"] = new Dictionary<string, object>
            {
                ["code"] = code,
                ["message"] = message
            }
        }, _jsonOpts);
}
