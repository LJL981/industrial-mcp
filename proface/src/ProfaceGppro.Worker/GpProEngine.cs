using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace ProfaceGppro.Worker
{
    internal sealed class GpProEngine
    {
        private readonly GpProContext _ctx;
        private readonly GpProSession _session;
        private readonly GpProPartAuthoring _parts;
        private readonly GpProCommonData _common;

        public GpProEngine(GpProContext ctx)
        {
            _ctx = ctx;
            _session = new GpProSession(ctx);
            _parts = new GpProPartAuthoring(ctx, _session);
            _common = new GpProCommonData(ctx, _session);
        }

        public Dictionary<string, object> Dispatch(string tool, Dictionary<string, object> args)
        {
            args = args ?? new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase);
            try
            {
                switch (tool)
                {
                    case "gppro_doctor": return HandleDoctor();
                    case "gppro_list_models": return HandleListModels(args);
                    case "gppro_list_drivers": return HandleListDrivers(args);
                    case "gppro_list_part_types": return HandleListPartTypes();
                    case "gppro_create_project": return HandleCreateProject(args);
                    case "gppro_inspect_project": return HandleInspectProject(args);
                    case "gppro_convert_project": return HandleConvertProject(args);
                    case "gppro_configure_system": return HandleConfigureSystem(args);
                    case "gppro_upsert_screen": return HandleUpsertScreen(args);
                    case "gppro_delete_screen": return HandleDeleteScreen(args);
                    case "gppro_inspect_screen": return HandleInspectScreen(args);
                    case "gppro_add_parts": return HandleAddParts(args);
                    case "gppro_update_part": return HandleUpdatePart(args);
                    case "gppro_delete_parts": return HandleDeleteParts(args);
                    case "gppro_upsert_symbols": return HandleUpsertSymbols(args);
                    case "gppro_delete_symbols": return HandleDeleteSymbols(args);
                    case "gppro_export_symbols_csv": return HandleExportSymbolsCsv(args);
                    case "gppro_upsert_alarms": return HandleUpsertAlarms(args);
                    case "gppro_upsert_text_table": return HandleUpsertTextTable(args);
                    case "gppro_configure_sampling": return HandleConfigureSampling(args);
                    case "gppro_error_check": return HandleErrorCheck(args);
                    case "gppro_build_project": return HandleBuildProject(args);
                    default:
                        throw new ArgumentException($"Unknown tool command: '{tool}'");
                }
            }
            finally
            {
                _session.CloseActiveProject();
            }
        }

        private Dictionary<string, object> HandleDoctor()
        {
            var All = GpProContext.All;
            int hmiCount = (int)_ctx.FiType.GetMethod("ys", All).Invoke(_ctx.FiObj, null);
            int plcCount = (int)_ctx.Al2Type.GetMethod("ais", All).Invoke(_ctx.Al2Obj, null);
            return new Dictionary<string, object>
            {
                ["status"] = "healthy",
                ["mode"] = "headless_zero_gui",
                ["install_dir"] = _ctx.InstallDir,
                ["gpproex_version"] = _ctx.VersionString,
                ["designer_frame_exe"] = Path.Combine(_ctx.InstallDir, "Designer.Frame.exe"),
                ["hmi_models_count"] = hmiCount,
                ["plc_drivers_count"] = plcCount,
                ["stdparts_loaded"] = true,
                ["process_arch"] = IntPtr.Size == 4 ? "x86" : "x64",
                ["runtime"] = Environment.Version.ToString()
            };
        }

        private Dictionary<string, object> HandleListModels(Dictionary<string, object> args)
        {
            string query = JsonUtil.GetString(args, "query");
            string series = JsonUtil.GetString(args, "series");
            int limit = JsonUtil.GetInt(args, "limit", 50);
            var models = GpProBootstrap.LoadHmiCatalog(_ctx, query, series, limit);
            return new Dictionary<string, object>
            {
                ["count"] = models.Count,
                ["models"] = models
            };
        }

        private Dictionary<string, object> HandleListDrivers(Dictionary<string, object> args)
        {
            string query = JsonUtil.GetString(args, "query");
            string maker = JsonUtil.GetString(args, "maker");
            string port = JsonUtil.GetString(args, "port");
            int limit = JsonUtil.GetInt(args, "limit", 60);
            var drivers = GpProBootstrap.LoadDriverCatalog(_ctx, query, maker, port, limit);
            return new Dictionary<string, object>
            {
                ["count"] = drivers.Count,
                ["drivers"] = drivers
            };
        }

        private Dictionary<string, object> HandleListPartTypes()
        {
            var types = GpProPartAuthoring.GetSupportedPartTypesCatalog();
            return new Dictionary<string, object>
            {
                ["count"] = types.Count,
                ["part_types"] = types,
                ["address_examples"] = new[]
                {
                    "[PLC1]D00100 (Mitsubishi / Omron Word)",
                    "[PLC1]M00000 (Mitsubishi Bit)",
                    "[PLC1]400001 (Modbus TCP Holding Register)",
                    "[PLC1]000001 (Modbus TCP Coil Bit)",
                    "[PLC1]DB1.DBW0 (Siemens S7 DataBlock Word)",
                    "[#INTERNAL]LS0100 (HMI Internal Word)",
                    "[#INTERNAL]LS010000 (HMI Internal Bit)",
                    "[#INTERNAL]USR00000 (HMI User Area Word)"
                }
            };
        }

        private Dictionary<string, object> HandleCreateProject(Dictionary<string, object> args)
        {
            string outPath = RequirePath(args, "project_path", "output_path");
            string hmiModel = JsonUtil.GetString(args, "hmi_model") ?? "GP-4501T";
            string comment = JsonUtil.GetString(args, "comment") ?? "";
            string title = JsonUtil.GetString(args, "initial_screen_title") ?? "Main_Overview";
            string bg = JsonUtil.GetString(args, "initial_screen_bg");

            var drivers = JsonUtil.GetDictList(args, "plc_drivers");
            if (drivers.Count == 0)
            {
                string singleDrv = JsonUtil.GetString(args, "plc_driver") ?? JsonUtil.GetString(args, "driver") ?? "MOD_GRE";
                string singlePort = JsonUtil.GetString(args, "port");
                drivers.Add(new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase)
                {
                    ["driver"] = singleDrv,
                    ["port"] = singlePort
                });
            }

            object gu = _session.CreateProject(hmiModel, drivers, title, bg);
            _session.SaveProject(gu, outPath, comment);
            var errCheck = _session.RunErrorCheck(gu);
            var hmiPlc = _session.GetHmiAndPlcInfo(gu);

            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(outPath),
                ["size_bytes"] = new FileInfo(Path.GetFullPath(outPath)).Length,
                ["format"] = Path.GetExtension(outPath).TrimStart('.').ToLowerInvariant(),
                ["hmi_plc"] = hmiPlc,
                ["error_check"] = errCheck
            };
        }

        private Dictionary<string, object> HandleInspectProject(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            bool includeErrorCheck = JsonUtil.GetBool(args, "include_error_check", false);
            bool loadScreenTitles = JsonUtil.GetBool(args, "load_screen_titles", true);

            object gu = _session.OpenProject(prxPath);
            var hmiPlc = _session.GetHmiAndPlcInfo(gu);
            var screens = new List<Dictionary<string, object>>();
            foreach (var entry in _session.ListScreensWithNumbers(gu))
            {
                string stype = entry.Item1;
                int snum = entry.Item2;
                object bg3 = entry.Item3;
                string title = "";
                int partCount = -1;
                if (loadScreenTitles && !stype.Equals("GlobalFunction", StringComparison.OrdinalIgnoreCase))
                {
                    try
                    {
                        object qr = _session.LoadScreenQr(gu, bg3);
                        title = _ctx.ReadStringProp(qr, 2, 23) ?? "";
                        partCount = _parts.EnumerateScreenParts(qr).Count;
                    }
                    catch { }
                }
                screens.Add(new Dictionary<string, object>
                {
                    ["screen_type"] = stype,
                    ["screen_number"] = snum,
                    ["title"] = title,
                    ["part_count"] = partCount
                });
            }

            var symbols = _common.ListSymbols(gu);
            var alarms = _common.InspectAlarms(gu);
            var sampling = _common.ListSamplingGroups(gu);
            var textTable = _common.ListTextTable(gu);

            var result = new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(prxPath),
                ["size_bytes"] = new FileInfo(Path.GetFullPath(prxPath)).Length,
                ["hmi_plc"] = hmiPlc,
                ["screen_count"] = screens.Count,
                ["screens"] = screens,
                ["symbol_count"] = symbols.Count,
                ["symbols"] = symbols.Take(100).ToList(),
                ["alarms"] = alarms,
                ["sampling_groups"] = sampling,
                ["text_table_count"] = textTable.Count
            };
            if (includeErrorCheck) result["error_check"] = _session.RunErrorCheck(gu);
            return result;
        }

        private Dictionary<string, object> HandleConvertProject(Dictionary<string, object> args)
        {
            string inputPath = RequirePath(args, "project_path", "input_path");
            string outputPath = JsonUtil.GetString(args, "output_path");
            return _session.RunNativeConvertCheck(inputPath, outputPath);
        }

        private Dictionary<string, object> HandleConfigureSystem(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            string comment = JsonUtil.GetString(args, "comment");

            object gu = _session.OpenProject(prxPath);
            _session.SaveProject(gu, savePath, comment);
            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(savePath),
                ["hmi_plc"] = _session.GetHmiAndPlcInfo(gu),
                ["comment_updated"] = comment != null
            };
        }

        private Dictionary<string, object> HandleUpsertScreen(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            string screenType = JsonUtil.GetString(args, "screen_type") ?? "Base";
            int screenNumber = JsonUtil.GetInt(args, "screen_number", 1);
            string title = JsonUtil.GetString(args, "title");
            string bgColor = JsonUtil.GetString(args, "bg_color");
            int? width = JsonUtil.GetNullableInt(args, "width");
            int? height = JsonUtil.GetNullableInt(args, "height");

            object gu = _session.OpenProject(prxPath);
            object qr = _session.UpsertScreen(gu, screenType, screenNumber, title, bgColor, width, height);
            _session.SaveProject(gu, savePath);

            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(savePath),
                ["screen_type"] = screenType,
                ["screen_number"] = screenNumber,
                ["title"] = _ctx.ReadStringProp(qr, 2, 23) ?? title ?? "",
                ["part_count"] = _parts.EnumerateScreenParts(qr).Count
            };
        }

        private Dictionary<string, object> HandleDeleteScreen(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            string screenType = JsonUtil.GetString(args, "screen_type") ?? "Base";
            int screenNumber = JsonUtil.GetInt(args, "screen_number", 0);

            object gu = _session.OpenProject(prxPath);
            bool deleted = _session.DeleteScreen(gu, screenType, screenNumber);
            if (deleted) _session.SaveProject(gu, savePath);

            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(savePath),
                ["deleted"] = deleted,
                ["screen_type"] = screenType,
                ["screen_number"] = screenNumber
            };
        }

        private Dictionary<string, object> HandleInspectScreen(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string screenType = JsonUtil.GetString(args, "screen_type") ?? "Base";
            int screenNumber = JsonUtil.GetInt(args, "screen_number", 1);

            object gu = _session.OpenProject(prxPath);
            object bg3 = _session.FindBg3(gu, screenType, screenNumber);
            if (bg3 == null)
                throw new KeyNotFoundException($"Screen {screenType} #{screenNumber} not found in '{prxPath}'.");

            object qr = _session.LoadScreenQr(gu, bg3);
            var parts = _parts.InspectScreenParts(gu, qr);
            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(prxPath),
                ["screen_type"] = screenType,
                ["screen_number"] = screenNumber,
                ["title"] = _ctx.ReadStringProp(qr, 2, 23) ?? "",
                ["part_count"] = parts.Count,
                ["parts"] = parts
            };
        }

        private Dictionary<string, object> HandleAddParts(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            string screenType = JsonUtil.GetString(args, "screen_type") ?? "Base";
            int screenNumber = JsonUtil.GetInt(args, "screen_number", 1);
            bool createIfMissing = JsonUtil.GetBool(args, "create_screen_if_missing", true);
            var partSpecs = JsonUtil.GetDictList(args, "parts");

            object gu = _session.OpenProject(prxPath);
            object bg3 = _session.FindBg3(gu, screenType, screenNumber);
            object qr;
            if (bg3 != null) qr = _session.LoadScreenQr(gu, bg3);
            else if (createIfMissing) qr = _session.UpsertScreen(gu, screenType, screenNumber, $"Screen_{screenNumber}", null, null, null);
            else throw new KeyNotFoundException($"Screen {screenType} #{screenNumber} not found.");

            var added = _parts.AddParts(gu, qr, partSpecs);
            _session.SaveProject(gu, savePath);
            var errCheck = _session.RunErrorCheck(gu);

            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(savePath),
                ["screen_type"] = screenType,
                ["screen_number"] = screenNumber,
                ["added_count"] = added.Count,
                ["parts"] = added,
                ["error_check"] = errCheck
            };
        }

        private Dictionary<string, object> HandleUpdatePart(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            string screenType = JsonUtil.GetString(args, "screen_type") ?? "Base";
            int screenNumber = JsonUtil.GetInt(args, "screen_number", 1);
            string targetId = JsonUtil.GetString(args, "parts_id");
            int? targetIndex = JsonUtil.GetNullableInt(args, "index");
            var updates = JsonUtil.GetDict(args, "updates") ?? args;

            object gu = _session.OpenProject(prxPath);
            object bg3 = _session.FindBg3(gu, screenType, screenNumber) ?? throw new KeyNotFoundException($"Screen {screenType} #{screenNumber} not found.");
            object qr = _session.LoadScreenQr(gu, bg3);
            var parts = _parts.EnumerateScreenParts(qr);

            object target = null;
            if (!string.IsNullOrWhiteSpace(targetId))
                target = parts.FirstOrDefault(p => string.Equals(_parts.ReadPartsId(p), targetId, StringComparison.OrdinalIgnoreCase));
            if (target == null && targetIndex.HasValue && targetIndex.Value >= 0 && targetIndex.Value < parts.Count)
                target = parts[targetIndex.Value];
            if (target == null)
                throw new KeyNotFoundException($"Target part not found (parts_id='{targetId}', index={targetIndex}).");

            var updated = _parts.ConfigurePart(target, JsonUtil.GetString(updates, "type") ?? "", 0, updates);
            _session.SaveProject(gu, savePath);

            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(savePath),
                ["updated_part"] = updated
            };
        }

        private Dictionary<string, object> HandleDeleteParts(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            string screenType = JsonUtil.GetString(args, "screen_type") ?? "Base";
            int screenNumber = JsonUtil.GetInt(args, "screen_number", 1);
            var partsIds = JsonUtil.GetStringList(args, "parts_ids");
            var indices = JsonUtil.GetIntArray(args, "indices").ToList();
            bool clearAll = JsonUtil.GetBool(args, "clear_all", false);

            object gu = _session.OpenProject(prxPath);
            object bg3 = _session.FindBg3(gu, screenType, screenNumber) ?? throw new KeyNotFoundException($"Screen {screenType} #{screenNumber} not found.");
            object qr = _session.LoadScreenQr(gu, bg3);
            int removed = _parts.DeleteParts(qr, partsIds, indices, clearAll);
            _session.SaveProject(gu, savePath);

            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(savePath),
                ["removed_count"] = removed,
                ["remaining_count"] = _parts.EnumerateScreenParts(qr).Count
            };
        }

        private Dictionary<string, object> HandleUpsertSymbols(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            var symbols = JsonUtil.GetDictList(args, "symbols");

            object gu = _session.OpenProject(prxPath);
            var res = _common.UpsertSymbols(gu, symbols);
            _session.SaveProject(gu, savePath);
            res["project_path"] = Path.GetFullPath(savePath);
            return res;
        }

        private Dictionary<string, object> HandleDeleteSymbols(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            var names = JsonUtil.GetStringList(args, "names");

            object gu = _session.OpenProject(prxPath);
            int deleted = _common.DeleteSymbols(gu, names);
            _session.SaveProject(gu, savePath);
            return new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(savePath),
                ["deleted_count"] = deleted
            };
        }

        private Dictionary<string, object> HandleExportSymbolsCsv(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string csvPath = RequirePath(args, "csv_path", "output_path");
            object gu = _session.OpenProject(prxPath);
            string written = _common.ExportSymbolsCsv(gu, csvPath);
            return new Dictionary<string, object>
            {
                ["csv_path"] = written,
                ["symbol_count"] = _common.ListSymbols(gu).Count
            };
        }

        private Dictionary<string, object> HandleUpsertAlarms(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            int block = JsonUtil.GetInt(args, "block", 1);
            bool enableHistory = JsonUtil.GetBool(args, "enable_history", true);
            bool enableLog = JsonUtil.GetBool(args, "enable_log", true);
            var bitAlarms = JsonUtil.GetDictList(args, "bit_alarms");
            var wordAlarms = JsonUtil.GetDictList(args, "word_alarms");

            object gu = _session.OpenProject(prxPath);
            var res = _common.UpsertAlarms(gu, block, enableHistory, enableLog, bitAlarms, wordAlarms);
            _session.SaveProject(gu, savePath);
            res["project_path"] = Path.GetFullPath(savePath);
            res["error_check"] = _session.RunErrorCheck(gu);
            return res;
        }

        private Dictionary<string, object> HandleUpsertTextTable(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            var entries = JsonUtil.GetDictList(args, "entries");

            object gu = _session.OpenProject(prxPath);
            var res = _common.UpsertTextTable(gu, entries);
            _session.SaveProject(gu, savePath);
            res["project_path"] = Path.GetFullPath(savePath);
            return res;
        }

        private Dictionary<string, object> HandleConfigureSampling(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            string savePath = JsonUtil.GetString(args, "output_path") ?? prxPath;
            int group = JsonUtil.GetInt(args, "group", 1);
            string startAddr = JsonUtil.GetString(args, "start_address");
            int wordCount = JsonUtil.GetInt(args, "word_count", 4);
            int? occurrences = JsonUtil.GetNullableInt(args, "occurrences");
            int? blocks = JsonUtil.GetNullableInt(args, "blocks");
            int? cycleSeconds = JsonUtil.GetNullableInt(args, "cycle_seconds");
            int? cycleMs = JsonUtil.GetNullableInt(args, "cycle_ms");
            string comment = JsonUtil.GetString(args, "comment");
            bool? backup = JsonUtil.GetNullableBool(args, "backup");
            string mode = JsonUtil.GetString(args, "mode");

            object gu = _session.OpenProject(prxPath);
            var res = _common.ConfigureSamplingGroup(gu, group, startAddr, wordCount, occurrences, blocks, cycleSeconds, cycleMs, comment, backup, mode);
            _session.SaveProject(gu, savePath);
            res["project_path"] = Path.GetFullPath(savePath);
            return res;
        }

        private Dictionary<string, object> HandleErrorCheck(Dictionary<string, object> args)
        {
            string prxPath = RequirePath(args, "project_path");
            object gu = _session.OpenProject(prxPath);
            var res = _session.RunErrorCheck(gu);
            res["project_path"] = Path.GetFullPath(prxPath);
            return res;
        }

        private Dictionary<string, object> HandleBuildProject(Dictionary<string, object> args)
        {
            string outPath = RequirePath(args, "output_path", "project_path");
            string hmiModel = JsonUtil.GetString(args, "hmi_model") ?? "GP-4501T";
            string comment = JsonUtil.GetString(args, "comment") ?? "Built by proface-gpproex-mcp";
            bool runConvertVerify = JsonUtil.GetBool(args, "verify_convert", true);

            var drivers = JsonUtil.GetDictList(args, "plc_drivers");
            if (drivers.Count == 0)
            {
                string singleDrv = JsonUtil.GetString(args, "plc_driver") ?? JsonUtil.GetString(args, "driver") ?? "MOD_GRE";
                string singlePort = JsonUtil.GetString(args, "port");
                drivers.Add(new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase)
                {
                    ["driver"] = singleDrv,
                    ["port"] = singlePort
                });
            }

            var screensSpec = JsonUtil.GetDictList(args, "screens");
            var firstBase = screensSpec.FirstOrDefault(s =>
                string.Equals(JsonUtil.GetString(s, "screen_type") ?? "Base", "Base", StringComparison.OrdinalIgnoreCase) &&
                JsonUtil.GetInt(s, "screen_number", 1) == 1);

            object gu = _session.CreateProject(
                hmiModel,
                drivers,
                firstBase != null ? JsonUtil.GetString(firstBase, "title") : "Main_Screen",
                firstBase != null ? JsonUtil.GetString(firstBase, "bg_color") : null);

            var report = new Dictionary<string, object>();
            var buildWarnings = new List<string>();

            // 1. Symbols
            var symbols = JsonUtil.GetDictList(args, "symbols");
            if (symbols.Count > 0)
            {
                report["symbols"] = _common.UpsertSymbols(gu, symbols);
            }

            // 2. Text Table
            var textTable = JsonUtil.GetDictList(args, "text_table");
            if (textTable.Count > 0)
            {
                report["text_table"] = _common.UpsertTextTable(gu, textTable);
            }

            // 3. Sampling Groups (configure BEFORE historical trend parts reference them!)
            var samplingGroups = JsonUtil.GetDictList(args, "sampling_groups");
            var configuredSampling = new List<Dictionary<string, object>>();
            foreach (var sg in samplingGroups)
            {
                try
                {
                    configuredSampling.Add(_common.ConfigureSamplingGroup(
                        gu,
                        JsonUtil.GetInt(sg, "group", 1),
                        JsonUtil.GetString(sg, "start_address"),
                        JsonUtil.GetInt(sg, "word_count", 4),
                        JsonUtil.GetNullableInt(sg, "occurrences"),
                        JsonUtil.GetNullableInt(sg, "blocks"),
                        JsonUtil.GetNullableInt(sg, "cycle_seconds"),
                        JsonUtil.GetNullableInt(sg, "cycle_ms"),
                        JsonUtil.GetString(sg, "comment"),
                        JsonUtil.GetNullableBool(sg, "backup"),
                        JsonUtil.GetString(sg, "mode")));
                }
                catch (Exception ex) { buildWarnings.Add($"Sampling group error: {(ex.InnerException ?? ex).Message}"); }
            }
            if (configuredSampling.Count > 0) report["sampling_groups"] = configuredSampling;

            // 4. Alarm Blocks (configure BEFORE alarm display parts reference them!)
            var alarmBlocks = JsonUtil.GetDictList(args, "alarm_blocks");
            var configuredAlarms = new List<Dictionary<string, object>>();
            foreach (var ab in alarmBlocks)
            {
                try
                {
                    configuredAlarms.Add(_common.UpsertAlarms(
                        gu,
                        JsonUtil.GetInt(ab, "block", 1),
                        JsonUtil.GetBool(ab, "enable_history", true),
                        JsonUtil.GetBool(ab, "enable_log", true),
                        JsonUtil.GetDictList(ab, "bit_alarms"),
                        JsonUtil.GetDictList(ab, "word_alarms")));
                }
                catch (Exception ex) { buildWarnings.Add($"Alarm block error: {ex.Message}"); }
            }
            if (configuredAlarms.Count > 0) report["alarm_blocks"] = configuredAlarms;

            // 5. Pass 1: Create all screens FIRST so ScreenChangeSwitch / WindowCall references resolve cleanly!
            var screenQrMap = new List<Tuple<Dictionary<string, object>, object>>();
            foreach (var sc in screensSpec)
            {
                string stype = JsonUtil.GetString(sc, "screen_type") ?? "Base";
                int snum = JsonUtil.GetInt(sc, "screen_number", 1);
                string title = JsonUtil.GetString(sc, "title") ?? $"Screen_{snum}";
                string bg = JsonUtil.GetString(sc, "bg_color");
                int? sw = JsonUtil.GetNullableInt(sc, "width");
                int? sh = JsonUtil.GetNullableInt(sc, "height");
                object qr = _session.UpsertScreen(gu, stype, snum, title, bg, sw, sh);
                screenQrMap.Add(Tuple.Create(sc, qr));
            }

            // 6. Pass 2: Populate all parts on every screen
            var screenSummaries = new List<Dictionary<string, object>>();
            int totalParts = 0;
            foreach (var pair in screenQrMap)
            {
                var sc = pair.Item1;
                var qr = pair.Item2;
                var pSpecs = JsonUtil.GetDictList(sc, "parts");
                var added = pSpecs.Count > 0 ? _parts.AddParts(gu, qr, pSpecs) : new List<Dictionary<string, object>>();
                totalParts += added.Count;
                screenSummaries.Add(new Dictionary<string, object>
                {
                    ["screen_type"] = JsonUtil.GetString(sc, "screen_type") ?? "Base",
                    ["screen_number"] = JsonUtil.GetInt(sc, "screen_number", 1),
                    ["title"] = JsonUtil.GetString(sc, "title") ?? "",
                    ["parts_added"] = added.Count
                });
            }

            // 7. Save & Run Native Error Check, then release file lock BEFORE Designer.Frame --convert!
            _session.SaveProject(gu, outPath, comment);
            var errCheck = _session.RunErrorCheck(gu);
            var hmiPlc = _session.GetHmiAndPlcInfo(gu);
            _session.CloseActiveProject();

            var finalResult = new Dictionary<string, object>
            {
                ["project_path"] = Path.GetFullPath(outPath),
                ["size_bytes"] = new FileInfo(Path.GetFullPath(outPath)).Length,
                ["format"] = Path.GetExtension(outPath).TrimStart('.').ToLowerInvariant(),
                ["hmi_plc"] = hmiPlc,
                ["screen_count"] = screenSummaries.Count,
                ["total_parts_added"] = totalParts,
                ["screens"] = screenSummaries,
                ["common_data"] = report,
                ["error_check"] = errCheck
            };

            if (buildWarnings.Count > 0) finalResult["warnings"] = buildWarnings;
            if (runConvertVerify) finalResult["convert_verify"] = _session.RunNativeConvertCheck(outPath);
            return finalResult;
        }

        private static string RequirePath(Dictionary<string, object> args, params string[] keys)
        {
            foreach (var k in keys)
            {
                string val = JsonUtil.GetString(args, k);
                if (!string.IsNullOrWhiteSpace(val)) return val;
            }
            throw new ArgumentException($"Missing required path parameter ({string.Join(" / ", keys)}).");
        }
    }
}
