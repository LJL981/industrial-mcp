using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;

namespace ProfaceGppro.Worker
{
    internal sealed class GpProCommonData
    {
        private readonly GpProContext _ctx;
        private readonly GpProSession _session;

        public GpProCommonData(GpProContext ctx, GpProSession session)
        {
            _ctx = ctx;
            _session = session;
        }

        // ==================== 1. SYMBOL VARIABLES (a9d) ====================

        public List<Dictionary<string, object>> ListSymbols(object gu)
        {
            var All = GpProContext.All;
            var result = new List<Dictionary<string, object>>();
            object a9d = _session.GetManager(gu, _ctx.A9dType);
            if (a9d == null) return result;

            try
            {
                object akc = a9d.GetType().GetMethod("rp", All)?.Invoke(a9d, null);
                var listObj = (akc?.GetType().GetMethod("ut", All)?.Invoke(akc, null) ?? akc?.GetType().GetMethod("uq", All)?.Invoke(akc, null)) as IEnumerable;
                if (listObj == null) return result;
                object acx = a9d.GetType().GetMethod("rw", All)?.Invoke(a9d, null);
                Type aaType = _ctx.BaseAsm.GetType("aa");
                Type axfType = _ctx.BaseAsm.GetType("axf");
                MethodInfo aaAM = aaType?.GetMethods(All).FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == _ctx.AdType);
                MethodInfo axfToStrM = axfType?.GetMethods(All).FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.ReturnType == typeof(string) && m.GetParameters().Length == 3 && m.GetParameters()[2].ParameterType == typeof(byte[]));

                foreach (var w4 in listObj)
                {
                    var t = w4.GetType();
                    string name = t.GetProperty("Name", All)?.GetValue(w4) as string ?? "";
                    string comment = t.GetMethod("kw", All)?.Invoke(w4, null) as string ?? "";
                    string addr = t.GetMethod("k5", All)?.Invoke(w4, null) as string ?? "";
                    object dtype = t.GetMethod("kk", All)?.Invoke(w4, null);
                    int arrCount = (int)(t.GetMethod("km", All)?.Invoke(w4, null) ?? 0);
                    bool retentive = (bool)(t.GetMethod("ko", All)?.Invoke(w4, null) ?? false);
                    // Format PLC address cleanly from (kq, ks, ku) if k5() is empty
                    if (string.IsNullOrWhiteSpace(addr) && acx != null && aaAM != null && axfToStrM != null)
                    {
                        try
                        {
                            byte[] rawBytes = t.GetMethod("ku", All)?.Invoke(w4, null) as byte[];
                            if (rawBytes != null && rawBytes.Length > 0)
                            {
                                int kq = (int)t.GetMethod("kq", All).Invoke(w4, null);
                                int ks = (int)t.GetMethod("ks", All).Invoke(w4, null);
                                object ae5 = acx.GetType().GetMethod("hr", All).Invoke(acx, new object[] { kq, ks });
                                if (ae5 != null)
                                {
                                    object acq = acx.GetType().GetMethod("hp", All).Invoke(acx, new[] { ae5 });
                                    object avs = aaAM.Invoke(null, new[] { dtype });
                                    string devOnly = axfToStrM.Invoke(null, new[] { acq, avs, rawBytes }) as string;
                                    string devPrefix = ae5.GetType().GetProperty("Name", All)?.GetValue(ae5) as string ?? "";
                                    if (!string.IsNullOrWhiteSpace(devOnly)) addr = devPrefix + devOnly;
                                }
                            }
                        }
                        catch { }
                    }
                    result.Add(new Dictionary<string, object>
                    {
                        ["name"] = name,
                        ["data_type"] = FormatSymbolDataType(dtype),
                        ["address"] = addr,
                        ["array_length"] = arrCount,
                        ["retentive"] = retentive,
                        ["comment"] = comment
                    });
                }
            }
            catch { }
            return result;
        }

        public Dictionary<string, object> UpsertSymbols(object gu, List<Dictionary<string, object>> symbols)
        {
            var All = GpProContext.All;
            object a9d = _session.GetManager(gu, _ctx.A9dType);
            object akc = a9d.GetType().GetMethod("rp", All).Invoke(a9d, null);
            object abObj = a9d.GetType().GetMethod("rq", All).Invoke(a9d, null);
            object ai0 = a9d.GetType().GetMethod("ru", All).Invoke(a9d, null);
            object acx = a9d.GetType().GetMethod("rw", All).Invoke(a9d, null);

            MethodInfo ujM = akc.GetType().GetMethod("uj", All); // find by name
            MethodInfo bmM = abObj.GetType().GetMethod("bm", All); // create (name, bt, ad, ref id)
            MethodInfo bpM = abObj.GetType().GetMethod("bp", All); // update (w4, ref id)
            MethodInfo f4M = ai0.GetType().GetMethod("f4", All); // set comment (returns false on success!)
            MethodInfo f7M = ai0.GetType().GetMethod("f7", All); // set retentive

            Type aaType = _ctx.BaseAsm.GetType("aa");
            Type axfType = _ctx.BaseAsm.GetType("axf");
            MethodInfo aaAM = aaType?.GetMethods(All).FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == _ctx.AdType);
            MethodInfo axfParseM = axfType?.GetMethods(All).FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.ReturnType == typeof(byte[]) && m.GetParameters().Length == 3 && m.GetParameters()[2].ParameterType == typeof(string));
            Array ae5Arr = acx.GetType().GetMethod("ho", All).Invoke(acx, null) as Array;

            int created = 0, updated = 0;
            var warnings = new List<string>();

            foreach (var sym in symbols)
            {
                string name = (JsonUtil.GetString(sym, "name") ?? "").Trim();
                if (string.IsNullOrWhiteSpace(name)) continue;
                string dtypeStr = (JsonUtil.GetString(sym, "data_type") ?? "int").Trim().ToLowerInvariant();
                string addr = JsonUtil.GetString(sym, "address");
                string comment = JsonUtil.GetString(sym, "comment");
                bool retentive = JsonUtil.GetBool(sym, "retentive", false);

                object adVal = ParseSymbolAdEnum(dtypeStr);
                bool hasAddr = !string.IsNullOrWhiteSpace(addr);
                object btVal = Enum.ToObject(_ctx.BtType, hasAddr ? 4 : 1); // bt.d=4 (Address-mapped Symbol), bt.b=1 (Internal)

                object existing = ujM.Invoke(akc, new object[] { name });
                object w4;
                if (existing != null)
                {
                    w4 = existing;
                    updated++;
                }
                else
                {
                    object[] bmArgs = new object[] { name, btVal, adVal, _ctx.IdZero };
                    w4 = bmM.Invoke(abObj, bmArgs);
                    if (w4 == null)
                    {
                        warnings.Add($"Failed to create symbol '{name}' (may violate naming rules or duplicate).");
                        continue;
                    }
                    created++;
                }

                if (hasAddr && ae5Arr != null && aaAM != null && axfParseM != null)
                {
                    try
                    {
                        string devName = "PLC1";
                        string devAddr = addr.Trim();
                        if (devAddr.StartsWith("["))
                        {
                            int endB = devAddr.IndexOf(']');
                            if (endB > 1)
                            {
                                devName = devAddr.Substring(1, endB - 1);
                                devAddr = devAddr.Substring(endB + 1);
                            }
                        }
                        object targetAe5 = null;
                        foreach (var candidate in ae5Arr)
                        {
                            string cn = candidate.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(string))?.Invoke(candidate, null) as string;
                            if (string.Equals(cn, devName, StringComparison.OrdinalIgnoreCase)) { targetAe5 = candidate; break; }
                        }
                        if (targetAe5 != null)
                        {
                            int portIdx = (int)targetAe5.GetType().GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int)).Invoke(targetAe5, null);
                            int devIdx = (int)targetAe5.GetType().GetMethods(All).First(m => m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int)).Invoke(targetAe5, null);
                            object acq = acx.GetType().GetMethod("hp", All).Invoke(acx, new[] { targetAe5 });
                            object avs = aaAM.Invoke(null, new[] { adVal });
                            byte[] rawBytes = axfParseM.Invoke(null, new[] { acq, avs, devAddr }) as byte[];
                            if (rawBytes != null && rawBytes.Length > 0)
                            {
                                w4.GetType().GetMethod("kp", All).Invoke(w4, new object[] { portIdx });
                                w4.GetType().GetMethod("kr", All).Invoke(w4, new object[] { devIdx });
                                w4.GetType().GetMethod("kt", All).Invoke(w4, new object[] { rawBytes });
                            }
                            else
                            {
                                warnings.Add($"Symbol '{name}': driver rejected device address '{addr}'.");
                            }
                        }
                        else
                        {
                            warnings.Add($"Symbol '{name}': PLC device '[{devName}]' not found in project.");
                        }
                    }
                    catch (Exception ex)
                    {
                        warnings.Add($"Symbol '{name}': address bind error ({ex.Message}).");
                    }
                }
                if (comment != null)
                {
                    try { f4M.Invoke(ai0, new object[] { w4, comment }); } catch { }
                }
                try { f7M?.Invoke(ai0, new object[] { w4, retentive }); } catch { }
                try { bpM?.Invoke(abObj, new object[] { w4, _ctx.IdZero }); } catch { }
            }

            return new Dictionary<string, object>
            {
                ["created"] = created,
                ["updated"] = updated,
                ["total_symbols"] = ListSymbols(gu).Count,
                ["warnings"] = warnings
            };
        }

        public int DeleteSymbols(object gu, List<string> names)
        {
            var All = GpProContext.All;
            object a9d = _session.GetManager(gu, _ctx.A9dType);
            object abObj = a9d.GetType().GetMethod("rq", All).Invoke(a9d, null);
            MethodInfo boM = abObj.GetType().GetMethod("bo", All);
            int deleted = 0;
            foreach (var n in names ?? new List<string>())
            {
                if (string.IsNullOrWhiteSpace(n)) continue;
                try { boM.Invoke(abObj, new object[] { n.Trim(), _ctx.IdZero }); deleted++; } catch { }
            }
            return deleted;
        }

        public string ExportSymbolsCsv(object gu, string outputPath)
        {
            var syms = ListSymbols(gu);
            var sb = new StringBuilder();
            sb.AppendLine("Name,DataType,Address,ArrayLength,Retentive,Comment");
            foreach (var s in syms)
            {
                sb.AppendLine($"{CsvEsc(JsonUtil.GetString(s, "name"))},{CsvEsc(JsonUtil.GetString(s, "data_type"))},{CsvEsc(JsonUtil.GetString(s, "address"))},{JsonUtil.GetInt(s, "array_length")},{JsonUtil.GetBool(s, "retentive")},{CsvEsc(JsonUtil.GetString(s, "comment"))}");
            }
            string full = Path.GetFullPath(outputPath);
            string dir = Path.GetDirectoryName(full);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            File.WriteAllText(full, sb.ToString(), new UTF8Encoding(true));
            return full;
        }

        private object ParseSymbolAdEnum(string s)
        {
            // Designer.BaseLibraries!ad: b=1 (Bit), d=4 (Int16/Word), e=8 (DInt/32bit), f=16 (Float/Real), g=32 (String)
            switch (s)
            {
                case "bit": case "bool": return Enum.ToObject(_ctx.AdType, 1);
                case "int": case "int16": case "word": case "short": return Enum.ToObject(_ctx.AdType, 4);
                case "dint": case "int32": case "dword": case "long": return Enum.ToObject(_ctx.AdType, 8);
                case "float": case "real": case "float32": return Enum.ToObject(_ctx.AdType, 0x10);
                case "string": case "str": return Enum.ToObject(_ctx.AdType, 0x20);
                default: return Enum.ToObject(_ctx.AdType, 4);
            }
        }

        private static string FormatSymbolDataType(object adVal)
        {
            if (adVal == null) return "unknown";
            int v = Convert.ToInt32(adVal);
            if ((v & 1) != 0) return "bit";
            if ((v & 4) != 0) return "int16";
            if ((v & 8) != 0) return "int32";
            if ((v & 0x10) != 0) return "float32";
            if ((v & 0x20) != 0) return "string";
            return $"ad(0x{v:X})";
        }

        private static string CsvEsc(string v)
        {
            if (v == null) return "";
            if (v.Contains(",") || v.Contains("\"") || v.Contains("\n"))
                return "\"" + v.Replace("\"", "\"\"") + "\"";
            return v;
        }

        // ==================== 2. ALARM SETTINGS BLOCKS (aip) ====================

        private void EnsureAlarmLoaded(object aip)
        {
            if (aip == null) return;
            var All = GpProContext.All;
            try
            {
                var t = aip.GetType();
                // aip.i() returns internal loaded flag (aip::b); if false, lazy-load full alarm rows via avf.gl(afs.a())
                var isLoadedM = t.GetMethods(All).FirstOrDefault(m =>
                    !m.IsStatic && m.Name == "i" && m.GetParameters().Length == 0 && m.ReturnType == typeof(bool));
                bool loaded = isLoadedM != null && (bool)isLoadedM.Invoke(aip, null);
                if (!loaded && _ctx.AfsInst != null)
                {
                    var glM = t.GetMethods(All).FirstOrDefault(m =>
                        !m.IsStatic && m.Name == "gl" && m.GetParameters().Length == 1 &&
                        m.GetParameters()[0].ParameterType.IsInstanceOfType(_ctx.AfsInst));
                    glM?.Invoke(aip, new[] { _ctx.AfsInst });
                }
            }
            catch { }
        }

        public Dictionary<string, object> InspectAlarms(object gu)
        {
            var All = GpProContext.All;
            object aip = _session.GetManager(gu, _ctx.AipType);
            object b0 = _session.GetManager(gu, _ctx.A9dType);
            var blocks = new List<Dictionary<string, object>>();
            if (aip == null) return new Dictionary<string, object> { ["blocks"] = blocks };

            EnsureAlarmLoaded(aip);

            var aipT = aip.GetType();
            Func<string, int, MethodInfo> findAipM = (name, argc) =>
                aipT.GetMethods(All).FirstOrDefault(m => m.Name == name && m.GetParameters().Length == argc && m.GetParameters().All(p => p.ParameterType == typeof(int)));

            MethodInfo cqM = findAipM("cq", 2);
            MethodInfo l8M = findAipM("l8", 2);
            MethodInfo o6M = findAipM("o6", 2); // bit trigger condition: 1=ON, 0=OFF
            MethodInfo o7M = findAipM("o7", 2); // bit message
            MethodInfo o8M = findAipM("o8", 2); // bit level (0..7)
            MethodInfo o9M = findAipM("o9", 2); // bit text_table (0..6096)
            MethodInfo paM = findAipM("pa", 2); // bit sub_display (0..9999)
            MethodInfo ctM = findAipM("ct", 2);
            MethodInfo m5M = findAipM("m5", 2);
            MethodInfo piM = findAipM("pi", 2); // word low
            MethodInfo pjM = findAipM("pj", 2); // word high
            MethodInfo pnM = findAipM("pn", 2); // word message
            MethodInfo poM = findAipM("po", 2); // word level (0..7)
            MethodInfo ppM = findAipM("pp", 2); // word text_table (0..6096)
            MethodInfo pqM = findAipM("pq", 2); // word sub_display (0..9999)
            MethodInfo jM = findAipM("j", 1);
            MethodInfo lM = findAipM("l", 1);

            for (int blk = 0; blk < 8; blk++)
            {
                int maxBit = Math.Max(0, (int)(jM?.Invoke(aip, new object[] { blk }) ?? 0));
                int maxWord = Math.Max(0, (int)(lM?.Invoke(aip, new object[] { blk }) ?? 0));
                var bitItems = new List<Dictionary<string, object>>();
                for (int row = 0; row <= Math.Min(maxBit + 1, 512); row++)
                {
                    if ((bool)cqM.Invoke(aip, new object[] { blk, row }))
                    {
                        object addr = l8M.Invoke(aip, new object[] { blk, row });
                        string msg = o7M.Invoke(aip, new object[] { blk, row }) as string ?? "";
                        int cond = (int)(o6M.Invoke(aip, new object[] { blk, row }) ?? 0);
                        int level = o8M != null ? (int)(o8M.Invoke(aip, new object[] { blk, row }) ?? 0) : 0;
                        int textTable = o9M != null ? (int)(o9M.Invoke(aip, new object[] { blk, row }) ?? 0) : 0;
                        int subDisp = paM != null ? (int)(paM.Invoke(aip, new object[] { blk, row }) ?? 0) : 0;
                        bitItems.Add(new Dictionary<string, object>
                        {
                            ["row"] = row + 1,
                            ["address"] = _ctx.FormatAle(b0, addr) ?? "",
                            ["trigger"] = cond == 0 ? "off" : "on",
                            ["level"] = level,
                            ["text_table"] = textTable,
                            ["sub_display"] = subDisp,
                            ["message"] = msg
                        });
                    }
                }
                var wordItems = new List<Dictionary<string, object>>();
                for (int row = 0; row <= Math.Min(maxWord + 1, 512); row++)
                {
                    if ((bool)ctM.Invoke(aip, new object[] { blk, row }))
                    {
                        object addr = m5M.Invoke(aip, new object[] { blk, row });
                        string msg = pnM.Invoke(aip, new object[] { blk, row }) as string ?? "";
                        double low = piM != null ? Convert.ToDouble(piM.Invoke(aip, new object[] { blk, row }) ?? 0.0) : 0.0;
                        double high = pjM != null ? Convert.ToDouble(pjM.Invoke(aip, new object[] { blk, row }) ?? 0.0) : 0.0;
                        int level = poM != null ? (int)(poM.Invoke(aip, new object[] { blk, row }) ?? 0) : 0;
                        int textTable = ppM != null ? (int)(ppM.Invoke(aip, new object[] { blk, row }) ?? 0) : 0;
                        int subDisp = pqM != null ? (int)(pqM.Invoke(aip, new object[] { blk, row }) ?? 0) : 0;
                        wordItems.Add(new Dictionary<string, object>
                        {
                            ["row"] = row + 1,
                            ["address"] = _ctx.FormatAle(b0, addr) ?? "",
                            ["low"] = low,
                            ["high"] = high,
                            ["level"] = level,
                            ["text_table"] = textTable,
                            ["sub_display"] = subDisp,
                            ["message"] = msg
                        });
                    }
                }

                if (bitItems.Count > 0 || wordItems.Count > 0)
                {
                    blocks.Add(new Dictionary<string, object>
                    {
                        ["block"] = blk + 1,
                        ["bit_alarms"] = bitItems,
                        ["word_alarms"] = wordItems
                    });
                }
            }

            bool useTextTable = false;
            try
            {
                var l7M = aipT.GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "l7" && m.GetParameters().Length == 0 && m.ReturnType == typeof(bool));
                if (l7M != null) useTextTable = (bool)l7M.Invoke(aip, null);
            }
            catch { }

            return new Dictionary<string, object> { ["use_text_table"] = useTextTable, ["blocks"] = blocks };
        }

        public Dictionary<string, object> UpsertAlarms(object gu, int blockNumber, bool enableHistory, bool enableLog, List<Dictionary<string, object>> bitAlarms, List<Dictionary<string, object>> wordAlarms)
        {
            var All = GpProContext.All;
            if (blockNumber < 1 || blockNumber > 8)
                throw new ArgumentOutOfRangeException(nameof(blockNumber), "Alarm block must be between 1 and 8.");

            int blk = blockNumber - 1;
            object aip = _session.GetManager(gu, _ctx.AipType);
            object b0 = _session.GetManager(gu, _ctx.A9dType);

            EnsureAlarmLoaded(aip);

            // Enable Active/History/Log flags on aip block
            try
            {
                var adM = aip.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "ad" && m.GetParameters().Length == 3 && m.GetParameters()[0].ParameterType == typeof(int) && m.GetParameters()[1].ParameterType == typeof(bool));
                var aeM = aip.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "ae" && m.GetParameters().Length == 3 && m.GetParameters()[0].ParameterType == typeof(int) && m.GetParameters()[1].ParameterType == typeof(bool));
                var afM = aip.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "af" && m.GetParameters().Length == 3 && m.GetParameters()[0].ParameterType == typeof(int) && m.GetParameters()[1].ParameterType == typeof(bool));
                adM?.Invoke(aip, new object[] { blk, true, _ctx.IdZero });
                aeM?.Invoke(aip, new object[] { blk, enableHistory, _ctx.IdZero });
                afM?.Invoke(aip, new object[] { blk, enableLog, _ctx.IdZero });
            }
            catch { }

            int bitCount = 0, wordCount = 0;
            var warnings = new List<string>();
            var aipT = aip.GetType();
            Func<string, Type, MethodInfo> findRowSetter = (name, valType) =>
                aipT.GetMethods(All).FirstOrDefault(m =>
                    m.Name == name && m.GetParameters().Length == 4 &&
                    m.GetParameters()[0].ParameterType == typeof(int) &&
                    m.GetParameters()[1].ParameterType == typeof(int) &&
                    m.GetParameters()[2].ParameterType == valType);

            MethodInfo csM = aipT.GetMethod("cs", All); // bit trigger address (blk, row, 0, alb, ref id)
            MethodInfo etM = findRowSetter("et", typeof(int));    // bit trigger cond (1=ON, 0=OFF)
            MethodInfo euM = findRowSetter("eu", typeof(string)); // bit message
            MethodInfo evM = findRowSetter("ev", typeof(int));    // bit level (0..7)
            MethodInfo ewM = findRowSetter("ew", typeof(int));    // bit text_table (0..6096)
            MethodInfo exM = findRowSetter("ex", typeof(int));    // bit sub_display (0..9999)
            bool anyTextTable = false;

            if (bitAlarms != null)
            {
                for (int i = 0; i < bitAlarms.Count; i++)
                {
                    var item = bitAlarms[i];
                    int row = JsonUtil.GetInt(item, "row", i + 1) - 1;
                    if (row < 0) row = i;
                    string addrStr = JsonUtil.GetString(item, "address");
                    string msg = JsonUtil.GetString(item, "message") ?? $"Alarm {row + 1}";
                    string trig = (JsonUtil.GetString(item, "trigger") ?? "on").Trim().ToLowerInvariant();
                    int level = Math.Max(0, Math.Min(7, JsonUtil.GetInt(item, "level", 1)));
                    int? textTable = JsonUtil.GetNullableInt(item, "text_table");
                    int? subDisplay = JsonUtil.GetNullableInt(item, "sub_display");

                    object albAddr = ParseStandaloneAddress(b0, addrStr, isBit: true);
                    if (albAddr == null)
                    {
                        warnings.Add($"Bit alarm row {row + 1}: invalid address '{addrStr}'.");
                        continue;
                    }
                    csM.Invoke(aip, new object[] { blk, row, 0, albAddr, _ctx.IdZero });
                    etM.Invoke(aip, new object[] { blk, row, trig == "off" ? 0 : 1, _ctx.IdZero });
                    euM.Invoke(aip, new object[] { blk, row, msg, _ctx.IdZero });
                    evM?.Invoke(aip, new object[] { blk, row, level, _ctx.IdZero });
                    if (textTable.HasValue)
                    {
                        int ttVal = Math.Max(0, Math.Min(6096, textTable.Value));
                        if (ttVal > 0) anyTextTable = true;
                        ewM?.Invoke(aip, new object[] { blk, row, ttVal, _ctx.IdZero });
                    }
                    if (subDisplay.HasValue)
                        exM?.Invoke(aip, new object[] { blk, row, Math.Max(0, Math.Min(9999, subDisplay.Value)), _ctx.IdZero });
                    bitCount++;
                }
            }

            MethodInfo cvM = aipT.GetMethod("cv", All); // word address
            MethodInfo ezM = findRowSetter("ez", typeof(double)); // word low value
            MethodInfo e0M = findRowSetter("e0", typeof(double)); // word high value
            MethodInfo e4M = findRowSetter("e4", typeof(string)); // word message
            MethodInfo e5M = findRowSetter("e5", typeof(int));    // word level (0..7)
            MethodInfo e6M = findRowSetter("e6", typeof(int));    // word text_table (0..6096)
            MethodInfo e7M = findRowSetter("e7", typeof(int));    // word sub_display (0..9999)

            if (wordAlarms != null)
            {
                for (int i = 0; i < wordAlarms.Count; i++)
                {
                    var item = wordAlarms[i];
                    int row = JsonUtil.GetInt(item, "row", i + 1) - 1;
                    if (row < 0) row = i;
                    string addrStr = JsonUtil.GetString(item, "address");
                    string msg = JsonUtil.GetString(item, "message") ?? $"Word Alarm {row + 1}";
                    double low = JsonUtil.GetDouble(item, "low", 0);
                    double high = JsonUtil.GetDouble(item, "high", 100);
                    int? level = JsonUtil.GetNullableInt(item, "level");
                    int? textTable = JsonUtil.GetNullableInt(item, "text_table");
                    int? subDisplay = JsonUtil.GetNullableInt(item, "sub_display");

                    object albAddr = ParseStandaloneAddress(b0, addrStr, isBit: false);
                    if (albAddr == null)
                    {
                        warnings.Add($"Word alarm row {row + 1}: invalid address '{addrStr}'.");
                        continue;
                    }
                    cvM.Invoke(aip, new object[] { blk, row, 0, albAddr, _ctx.IdZero });
                    ezM.Invoke(aip, new object[] { blk, row, low, _ctx.IdZero });
                    e0M.Invoke(aip, new object[] { blk, row, high, _ctx.IdZero });
                    e4M.Invoke(aip, new object[] { blk, row, msg, _ctx.IdZero });
                    if (level.HasValue)
                        e5M?.Invoke(aip, new object[] { blk, row, Math.Max(0, Math.Min(7, level.Value)), _ctx.IdZero });
                    if (textTable.HasValue)
                    {
                        int ttVal = Math.Max(0, Math.Min(6096, textTable.Value));
                        if (ttVal > 0) anyTextTable = true;
                        e6M?.Invoke(aip, new object[] { blk, row, ttVal, _ctx.IdZero });
                    }
                    if (subDisplay.HasValue)
                        e7M?.Invoke(aip, new object[] { blk, row, Math.Max(0, Math.Min(9999, subDisplay.Value)), _ctx.IdZero });
                    wordCount++;
                }
            }

            // GP-Pro EX only serializes row text_table indices (o9/pp) into .prx when global Use Text Table flag (aip.l7/di) is enabled.
            if (anyTextTable)
            {
                try
                {
                    var diM = aipT.GetMethods(All).FirstOrDefault(m =>
                        !m.IsStatic && m.Name == "di" && m.GetParameters().Length == 2 &&
                        m.GetParameters()[0].ParameterType == typeof(bool));
                    diM?.Invoke(aip, new object[] { true, _ctx.IdZero });
                }
                catch { }
            }

            // Recalculate active block row bounds (aip.n(blk, ref id))
            try
            {
                var nM = aip.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "n" && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType == typeof(int));
                nM?.Invoke(aip, new object[] { blk, _ctx.IdZero });
            }
            catch { }

            return new Dictionary<string, object>
            {
                ["block"] = blockNumber,
                ["bit_alarms_configured"] = bitCount,
                ["word_alarms_configured"] = wordCount,
                ["warnings"] = warnings
            };
        }

        public object ParseStandaloneAddress(object b0, string addrText, bool isBit)
        {
            if (b0 == null || string.IsNullOrWhiteSpace(addrText)) return null;
            var All = GpProContext.All;
            try
            {
                // b0.hi(string addr, ad type, int length, i7 flags, cv filter, xt context, ref id)
                object adVal = Enum.ToObject(_ctx.AdType, isBit ? 1 : 4); // ad.b=1(bit), ad.d=4(16-bit word)
                Type i7Type = _ctx.B0HiM.GetParameters()[3].ParameterType;
                Type xtType = _ctx.B0HiM.GetParameters()[5].ParameterType;
                object i7Val = Enum.ToObject(i7Type, 0);
                object cvVal = Enum.ToObject(_ctx.CvType, 0x3041B70Fu & ~8u); // cv.u & ~cv.e
                object xtVal = null;
                try { xtVal = xtType.GetField("a", All)?.GetValue(null); } catch { }
                object[] args = new object[] { addrText.Trim(), adVal, 1, i7Val, cvVal, xtVal, _ctx.IdZero };
                return _ctx.B0HiM.Invoke(b0, args);
            }
            catch
            {
                return null;
            }
        }

        // ==================== 3. TEXT TABLE (wo) ====================

        public List<Dictionary<string, object>> ListTextTable(object gu)
        {
            var All = GpProContext.All;
            var list = new List<Dictionary<string, object>>();
            object wo = _session.GetManager(gu, _ctx.WoType);
            if (wo == null) return list;

            try
            {
                Array entries = wo.GetType().GetMethod("ag0", All)?.Invoke(wo, null) as Array;
                if (entries == null) return list;
                foreach (var adn in entries)
                {
                    int idx = ReadAdnInt(adn, 5);
                    string comment = ReadAdnString(adn, 0);
                    var langs = new Dictionary<string, string>();
                    for (int lang = 0; lang < 16; lang++)
                    {
                        string t = ReadAdnString(adn, 6 + lang);
                        if (!string.IsNullOrEmpty(t)) langs[$"table_{lang + 1}"] = t;
                    }
                    list.Add(new Dictionary<string, object>
                    {
                        ["index"] = idx,
                        ["comment"] = comment,
                        ["texts"] = langs
                    });
                }
            }
            catch { }
            return list;
        }

        public Dictionary<string, object> UpsertTextTable(object gu, List<Dictionary<string, object>> entries)
        {
            var All = GpProContext.All;
            object wo = _session.GetManager(gu, _ctx.WoType);
            if (wo == null) return new Dictionary<string, object> { ["upserted"] = 0, ["warning"] = "TextTable manager (wo) not present in project." };
            MethodInfo agwM = wo.GetType().GetMethod("agw", All); // create new adn
            MethodInfo ag8M = wo.GetType().GetMethod("ag8", All); // register (index, adn, ref id)

            int count = 0;
            foreach (var e in entries ?? new List<Dictionary<string, object>>())
            {
                int idx = JsonUtil.GetInt(e, "index", 0);
                if (idx <= 0) continue;
                object adn = agwM.Invoke(wo, new object[] { _ctx.IdZero });
                MethodInfo k2M = adn.GetType().GetMethods(All).First(m => m.Name == "k2" && m.GetParameters().Length == 4);

                string comment = JsonUtil.GetString(e, "comment");
                if (comment != null)
                    k2M.Invoke(adn, new object[] { 0, 0, _ctx.ToH1(comment), _ctx.IdZero }); // key 0 = Title/Comment (leave key 2 empty for native encoding!)

                string defaultText = JsonUtil.GetString(e, "text") ?? JsonUtil.GetString(e, "zh") ?? JsonUtil.GetString(e, "table_1");
                if (defaultText != null)
                    k2M.Invoke(adn, new object[] { 0, 6, _ctx.ToH1(defaultText), _ctx.IdZero });

                string enText = JsonUtil.GetString(e, "en") ?? JsonUtil.GetString(e, "table_2");
                if (enText != null)
                {
                    k2M.Invoke(adn, new object[] { 0, 1, _ctx.ToH1(1), _ctx.IdZero }); // enable multi-table mode
                    k2M.Invoke(adn, new object[] { 0, 4, _ctx.ToH1(16), _ctx.IdZero }); // 16 language tables
                    k2M.Invoke(adn, new object[] { 0, 7, _ctx.ToH1(enText), _ctx.IdZero });
                }

                var textsDict = JsonUtil.GetDict(e, "texts");
                if (textsDict != null)
                {
                    foreach (var kv in textsDict)
                    {
                        if (kv.Key.StartsWith("table_", StringComparison.OrdinalIgnoreCase) && int.TryParse(kv.Key.Substring(6), out int tIdx) && tIdx >= 1 && tIdx <= 16)
                        {
                            k2M.Invoke(adn, new object[] { 0, 5 + tIdx, _ctx.ToH1(kv.Value?.ToString() ?? ""), _ctx.IdZero });
                        }
                    }
                }

                ag8M.Invoke(wo, new object[] { idx, adn, _ctx.IdZero });
                count++;
            }

            return new Dictionary<string, object> { ["upserted"] = count, ["total_entries"] = ListTextTable(gu).Count };
        }

        private string ReadAdnString(object adn, int key)
        {
            try
            {
                var jtM = adn.GetType().GetMethod("jt", GpProContext.All);
                object h1 = jtM?.Invoke(adn, new object[] { 0, key });
                return h1 != null ? _ctx.VoToStringM.Invoke(null, new[] { h1 }) as string ?? "" : "";
            }
            catch { return ""; }
        }

        private int ReadAdnInt(object adn, int key)
        {
            try
            {
                var jtM = adn.GetType().GetMethod("jt", GpProContext.All);
                object h1 = jtM?.Invoke(adn, new object[] { 0, key });
                return h1 != null ? (int)_ctx.VoToIntM.Invoke(null, new[] { h1 }) : 0;
            }
            catch { return 0; }
        }

        // ==================== 4. SAMPLING GROUPS (avd) ====================

        private void EnsureSamplingLoaded(object avd)
        {
            if (avd == null) return;
            var All = GpProContext.All;
            try
            {
                var t = avd.GetType();
                // avf.sz() returns whether sampling details have been deserialized; lazy-load via avf.gl(afs.a())
                var isLoadedM = t.GetMethods(All).FirstOrDefault(m =>
                    !m.IsStatic && m.Name == "sz" && m.GetParameters().Length == 0 && m.ReturnType == typeof(bool));
                bool loaded = isLoadedM != null && (bool)isLoadedM.Invoke(avd, null);
                if (!loaded && _ctx.AfsInst != null)
                {
                    var glM = t.GetMethods(All).FirstOrDefault(m =>
                        !m.IsStatic && m.Name == "gl" && m.GetParameters().Length == 1 &&
                        m.GetParameters()[0].ParameterType.IsInstanceOfType(_ctx.AfsInst));
                    glM?.Invoke(avd, new[] { _ctx.AfsInst });
                }
            }
            catch { }
        }

        private static string FormatSamplingMode(int modeCode)
        {
            switch (modeCode)
            {
                case 0: return "designated_time";
                case 1: return "constant_cycle";
                case 2: return "bit_on_cycle";
                case 3: return "bit_change";
                case 4: return "bit_on";
                default: return $"mode_{modeCode}";
            }
        }

        private static int? ParseSamplingMode(string mode)
        {
            if (string.IsNullOrWhiteSpace(mode)) return null;
            switch (mode.Trim().ToLowerInvariant())
            {
                case "designated_time": case "time": case "0": return 0;
                case "constant_cycle": case "cycle": case "periodic": case "1": return 1;
                case "bit_on_cycle": case "2": return 2;
                case "bit_change": case "3": return 3;
                case "bit_on": case "4": return 4;
                default: return null;
            }
        }

        private static Dictionary<string, object> ReadSamplingGroupSummary(GpProContext ctx, object b0, int groupNo, object bdd)
        {
            var All = GpProContext.All;
            var bt = bdd?.GetType();
            Func<string, MethodInfo> get0 = name =>
                bt?.GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == name && m.GetParameters().Length == 0);

            var bxM = bt?.GetMethods(All).FirstOrDefault(m => m.Name == "bx" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
            object addr = bxM?.Invoke(bdd, new object[] { 0 });
            int wordCnt = (int)(get0("a5")?.Invoke(bdd, null) ?? 0);
            string comment = get0("a8")?.Invoke(bdd, null) as string ?? "";
            int modeCode = (int)(get0("ba")?.Invoke(bdd, null) ?? 0);
            int occurrences = (int)(get0("bb")?.Invoke(bdd, null) ?? 1);
            int blocks = (int)(get0("bc")?.Invoke(bdd, null) ?? 1);
            bool backup = (bool)(get0("bd")?.Invoke(bdd, null) ?? false);
            int cycleVal = (int)(get0("bg")?.Invoke(bdd, null) ?? 0);
            int cycleUnitCode = (int)(get0("bh")?.Invoke(bdd, null) ?? 0); // 0=s, 1=ms (100ms steps)

            return new Dictionary<string, object>
            {
                ["group"] = groupNo,
                ["start_address"] = ctx.FormatAle(b0, addr) ?? "",
                ["word_count"] = wordCnt,
                ["mode"] = FormatSamplingMode(modeCode),
                ["occurrences"] = occurrences,
                ["blocks"] = blocks,
                ["cycle_unit"] = cycleUnitCode == 1 ? "ms" : "s",
                ["cycle_value"] = cycleVal,
                ["cycle_ms"] = cycleUnitCode == 1 ? cycleVal : cycleVal * 1000,
                ["backup"] = backup,
                ["comment"] = comment
            };
        }

        public List<Dictionary<string, object>> ListSamplingGroups(object gu)
        {
            var All = GpProContext.All;
            var list = new List<Dictionary<string, object>>();
            object avd = _session.GetManager(gu, _ctx.AvdType);
            object b0 = _session.GetManager(gu, _ctx.A9dType);
            if (avd == null) return list;

            EnsureSamplingLoaded(avd);

            try
            {
                object acObj = avd.GetType().GetMethod("ac", All)?.Invoke(avd, null);
                object hsEnum = acObj?.GetType().GetMethod("am", All)?.Invoke(acObj, null);
                if (hsEnum == null) return list;
                MethodInfo a1M = avd.GetType().GetMethods(All).First(m => m.Name == "a1" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.Name == "ey");
                MethodInfo bM = hsEnum.GetType().GetMethods(All).Concat(hsEnum.GetType().GetInterfaces().SelectMany(i => i.GetMethods(All)))
                    .First(m => m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType.Name == "ey");
                var en = (IEnumerator)hsEnum;
                while (en.MoveNext())
                {
                    object ey = bM.Invoke(hsEnum, null);
                    var eyAM = ey.GetType().GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "a" && m.GetParameters().Length == 0 && (m.ReturnType == typeof(int) || m.ReturnType == typeof(uint) || m.ReturnType.IsEnum));
                    int groupNo = Convert.ToInt32(eyAM?.Invoke(ey, null) ?? 0);
                    object bdd = a1M.Invoke(avd, new[] { ey });
                    list.Add(ReadSamplingGroupSummary(_ctx, b0, groupNo, bdd));
                }
            }
            catch { }
            return list;
        }

        public Dictionary<string, object> ConfigureSamplingGroup(
            object gu,
            int groupNo,
            string startAddress,
            int wordCount,
            int? occurrences = null,
            int? blocks = null,
            int? cycleSeconds = null,
            int? cycleMs = null,
            string comment = null,
            bool? backup = null,
            string mode = null)
        {
            var All = GpProContext.All;
            if (groupNo < 1 || groupNo > 64)
                throw new ArgumentOutOfRangeException(nameof(groupNo), "Sampling group must be between 1 and 64.");

            object avd = _session.GetManager(gu, _ctx.AvdType);
            object b0 = _session.GetManager(gu, _ctx.A9dType);
            EnsureSamplingLoaded(avd);

            var avdT = avd.GetType();
            MethodInfo apM = avdT.GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "ap" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
            MethodInfo anM = avdT.GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "an" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
            MethodInfo alM = avdT.GetMethods(All).First(m => m.Name == "al" && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType == typeof(int));
            MethodInfo a1M = avdT.GetMethods(All).First(m => m.Name == "a1" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.Name == "ey");

            bool exists = apM != null && (bool)apM.Invoke(avd, new object[] { groupNo });
            object ey = (exists && anM != null)
                ? anM.Invoke(avd, new object[] { groupNo })
                : alM.Invoke(avd, new object[] { groupNo, _ctx.IdZero });
            object bdd = a1M.Invoke(avd, new[] { ey });
            var bddT = bdd.GetType();
            Func<string, Type, MethodInfo> findBddSetter = (name, valType) =>
                bddT.GetMethods(All).FirstOrDefault(m =>
                    !m.IsStatic && m.Name == name && m.GetParameters().Length == 2 &&
                    m.GetParameters()[0].ParameterType == valType);

            if (!string.IsNullOrWhiteSpace(startAddress))
            {
                // Preserve sampling group's native xt (a2k) context from the default address at bdd.bx(0)!
                var bxM = bddT.GetMethods(All).First(m => m.Name == "bx" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
                object curAlb = bxM.Invoke(bdd, new object[] { 0 });
                object alb = null;
                if (curAlb != null)
                {
                    MethodInfo b0EM = _ctx.B0Type.GetMethods(All).First(m => m.Name == "e" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == _ctx.AleType);
                    object curXt = b0EM.Invoke(b0, new[] { curAlb });
                    object[] hiArgs = new object[]
                    {
                        startAddress.Trim(),
                        _ctx.B0HgM.Invoke(b0, new[] { curAlb }),
                        wordCount > 0 ? wordCount : (int)_ctx.B0OaM.Invoke(b0, new[] { curAlb }),
                        _ctx.B0HfM.Invoke(b0, new[] { curAlb }),
                        Enum.ToObject(_ctx.CvType, 0x3041B70Fu & ~8u),
                        curXt,
                        _ctx.IdZero
                    };
                    alb = _ctx.B0HiM.Invoke(b0, hiArgs);
                }
                if (alb == null) throw new ArgumentException($"Invalid sampling start address: '{startAddress}'.");
                var byM = bddT.GetMethods(All).First(m => m.Name == "by" && m.GetParameters().Length == 3 && m.GetParameters()[0].ParameterType == typeof(int));
                byM.Invoke(bdd, new object[] { 0, alb, _ctx.IdZero });
            }
            else if (wordCount > 0)
            {
                var a6M = bddT.GetMethods(All).First(m => m.Name == "a6" && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType == typeof(int));
                a6M.Invoke(bdd, new object[] { wordCount, _ctx.IdZero });
            }

            // Optional sampling schedule & buffer settings (verified from Designer.Editors.Views c4/bib/pu & Models avd):
            // dl=comment(string), dm=mode(0=designated_time, 1=constant_cycle, 2=bit_on_cycle, 3=bit_change, 4=bit_on),
            // dn=occurrences(int), do=blocks(int), dp=backup(bool), ds=cycle_value(int), dt=cycle_unit(0=s, 1=ms)
            if (comment != null)
                findBddSetter("dl", typeof(string))?.Invoke(bdd, new object[] { comment, _ctx.IdZero });
            if (occurrences.HasValue && occurrences.Value > 0)
                findBddSetter("dn", typeof(int))?.Invoke(bdd, new object[] { Math.Max(1, Math.Min(65535, occurrences.Value)), _ctx.IdZero });
            if (blocks.HasValue && blocks.Value > 0)
                findBddSetter("do", typeof(int))?.Invoke(bdd, new object[] { Math.Max(1, Math.Min(2048, blocks.Value)), _ctx.IdZero });
            if (backup.HasValue)
                findBddSetter("dp", typeof(bool))?.Invoke(bdd, new object[] { backup.Value, _ctx.IdZero });

            int? parsedMode = ParseSamplingMode(mode);
            bool hasCycle = (cycleSeconds.HasValue && cycleSeconds.Value > 0) || (cycleMs.HasValue && cycleMs.Value > 0);
            if (parsedMode.HasValue)
                findBddSetter("dm", typeof(int))?.Invoke(bdd, new object[] { parsedMode.Value, _ctx.IdZero });
            else if (hasCycle)
                findBddSetter("dm", typeof(int))?.Invoke(bdd, new object[] { 1, _ctx.IdZero }); // 1 = Constant Cycle (required to serialize bg/bh)

            if (cycleSeconds.HasValue && cycleSeconds.Value > 0)
            {
                int sec = Math.Max(1, Math.Min(43200, cycleSeconds.Value));
                findBddSetter("dt", typeof(int))?.Invoke(bdd, new object[] { 0, _ctx.IdZero }); // 0 = seconds
                findBddSetter("ds", typeof(int))?.Invoke(bdd, new object[] { sec, _ctx.IdZero });
            }
            else if (cycleMs.HasValue && cycleMs.Value > 0)
            {
                if (cycleMs.Value < 1000)
                {
                    int stepMs = Math.Max(100, Math.Min(900, ((cycleMs.Value + 50) / 100) * 100));
                    findBddSetter("dt", typeof(int))?.Invoke(bdd, new object[] { 1, _ctx.IdZero }); // 1 = 100ms unit
                    findBddSetter("ds", typeof(int))?.Invoke(bdd, new object[] { stepMs, _ctx.IdZero });
                }
                else
                {
                    int sec = Math.Max(1, Math.Min(43200, (int)Math.Round(cycleMs.Value / 1000.0)));
                    findBddSetter("dt", typeof(int))?.Invoke(bdd, new object[] { 0, _ctx.IdZero });
                    findBddSetter("ds", typeof(int))?.Invoke(bdd, new object[] { sec, _ctx.IdZero });
                }
            }

            return ReadSamplingGroupSummary(_ctx, b0, groupNo, bdd);
        }
    }
}
