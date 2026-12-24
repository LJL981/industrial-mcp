using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

namespace ProfaceGppro.Worker
{
    public sealed class WorkerBridge : MarshalByRefObject
    {
        private GpProEngine _engine;

        public override object InitializeLifetimeService() => null;

        public string Initialize(string gpDir)
        {
            // Suppress any noisy Console.WriteLine from vendor assemblies inside child AppDomain
            Console.SetOut(TextWriter.Null);
            var ctx = GpProBootstrap.InitializeHeadless(gpDir);
            _engine = new GpProEngine(ctx);
            var doctor = _engine.Dispatch("gppro_doctor", null);
            return JsonUtil.Serialize(doctor);
        }

        public string Execute(string requestJson)
        {
            try
            {
                var req = JsonUtil.DeserializeDict(requestJson);
                string tool = JsonUtil.GetString(req, "tool") ?? "";
                var args = JsonUtil.GetDict(req, "arguments") ?? new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase);
                var data = _engine.Dispatch(tool, args);
                return JsonUtil.Serialize(new Dictionary<string, object>
                {
                    ["ok"] = true,
                    ["data"] = data
                });
            }
            catch (Exception ex)
            {
                var inner = ex is System.Reflection.TargetInvocationException tie && tie.InnerException != null ? tie.InnerException : ex;
                return JsonUtil.Serialize(new Dictionary<string, object>
                {
                    ["ok"] = false,
                    ["error"] = inner.Message,
                    ["error_type"] = inner.GetType().FullName,
                    ["stack_trace"] = inner.StackTrace
                });
            }
        }
    }

    public static class Program
    {
        private const string ReadyPrefix = "@@GPPRO_READY@@";
        private const string ReqPrefix = "@@GPPRO_REQ@@";
        private const string ResPrefix = "@@GPPRO_RES@@";
        private const string FatalPrefix = "@@GPPRO_FATAL@@";

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern bool SetDllDirectory(string lpPathName);

        [STAThread]
        public static int Main(string[] args)
        {
            Console.InputEncoding = new UTF8Encoding(false);
            Console.OutputEncoding = new UTF8Encoding(false);
            var protocolOut = Console.Out;

            try
            {
                string explicitDir = null;
                for (int i = 0; i < args.Length; i++)
                {
                    if ((args[i] == "--gp-dir" || args[i] == "-d") && i + 1 < args.Length)
                    {
                        explicitDir = args[++i];
                    }
                }

                string gpDir = GpProBootstrap.DiscoverInstallDir(explicitDir);
                if (string.IsNullOrWhiteSpace(gpDir))
                {
                    string errJson = JsonUtil.Serialize(new Dictionary<string, object>
                    {
                        ["ok"] = false,
                        ["error"] = "Pro-face GP-Pro EX installation directory not found. Install GP-Pro EX V4.09+ locally or set environment variable GPPROEX_DIR."
                    });
                    WriteFrame(protocolOut, FatalPrefix, errJson);
                    return 2;
                }

                SetDllDirectory(gpDir);
                Environment.CurrentDirectory = gpDir;

                var setup = new AppDomainSetup
                {
                    ApplicationBase = gpDir.TrimEnd('\\') + "\\",
                    PrivateBinPath = "Protocol;Converter;Logic"
                };

                AppDomain dom = AppDomain.CreateDomain("ProfaceGpproHeadless", null, setup);
                var bridge = (WorkerBridge)dom.CreateInstanceFromAndUnwrap(
                    typeof(WorkerBridge).Assembly.Location,
                    typeof(WorkerBridge).FullName);

                string readyJson = bridge.Initialize(gpDir);
                WriteFrame(protocolOut, ReadyPrefix, readyJson);

                string line;
                while ((line = Console.ReadLine()) != null)
                {
                    if (!line.StartsWith(ReqPrefix, StringComparison.Ordinal)) continue;
                    string payloadB64 = line.Substring(ReqPrefix.Length);
                    string reqJson = Encoding.UTF8.GetString(Convert.FromBase64String(payloadB64));
                    if (reqJson.Contains("\"tool\":\"__shutdown__\""))
                    {
                        WriteFrame(protocolOut, ResPrefix, "{\"ok\":true,\"data\":{\"shutdown\":true}}");
                        break;
                    }
                    string resJson = bridge.Execute(reqJson);
                    WriteFrame(protocolOut, ResPrefix, resJson);
                }

                return 0;
            }
            catch (Exception ex)
            {
                string errJson = JsonUtil.Serialize(new Dictionary<string, object>
                {
                    ["ok"] = false,
                    ["error"] = ex.Message,
                    ["error_type"] = ex.GetType().FullName
                });
                WriteFrame(protocolOut, FatalPrefix, errJson);
                return 1;
            }
        }

        private static void WriteFrame(TextWriter writer, string prefix, string json)
        {
            string b64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(json));
            writer.WriteLine(prefix + b64);
            writer.Flush();
        }
    }
}
