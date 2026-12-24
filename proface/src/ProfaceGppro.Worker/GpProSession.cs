using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Xml.Linq;

namespace ProfaceGppro.Worker
{
    internal sealed class GpProSession
    {
        private readonly GpProContext _ctx;
        private object _activeGu;

        public GpProSession(GpProContext ctx)
        {
            _ctx = ctx;
        }

        private void ActivateGu(object gu)
        {
            if (ReferenceEquals(_activeGu, gu)) return;
            _ctx.SetCurrentGuM.Invoke(null, new object[] { gu });
            _activeGu = gu;
        }

        public object OpenProject(string prxPath)
        {
            if (string.IsNullOrWhiteSpace(prxPath) || !File.Exists(prxPath))
                throw new FileNotFoundException($"Project file not found: '{prxPath}'");

            string fullPath = Path.GetFullPath(prxPath);
            object scObj = Activator.CreateInstance(_ctx.FrameAsm.GetType("sc"));
            object guIA = Enum.ToObject(_ctx.GuType.GetNestedType("i", GpProContext.All), 0);
            object gu = _ctx.OpenGuM.Invoke(null, new object[] { fullPath, guIA, scObj, true, false, false });
            ActivateGu(gu);
            return gu;
        }

        public object CreateProject(string hmiModel, List<Dictionary<string, object>> plcDrivers, string defaultScreenTitle, string defaultScreenBg)
        {
            var All = GpProContext.All;
            object curGu = _ctx.CreateGuM.Invoke(null, new object[] { false, _ctx.DgObj });
            ActivateGu(curGu);
            _ctx.GuInitNewM.Invoke(curGu, null);

            // Resolve HMI model from live catalog (231 models)
            object targetHmi = FindHmiModel(hmiModel);

            // Build gz = { no (HMI model), y7 (PLC drivers + ports) }
            MethodInfo rvMethod = curGu.GetType().GetMethod("rv", All);
            object rvObj = rvMethod.Invoke(curGu, null);
            MethodInfo rvApplyGz = rvMethod.ReturnType.GetMethods(All)
                .First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.Name == "gz");
            Type gzType = rvApplyGz.GetParameters()[0].ParameterType;
            Type noType = gzType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.Name == "no").GetParameters()[0].ParameterType;
            Type y7Type = gzType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.Name == "y7").GetParameters()[0].ParameterType;

            ConstructorInfo noCtor = noType.GetConstructors(All).First(c => c.GetParameters().Length == 5);
            var noP = noCtor.GetParameters();
            object gzInst = Activator.CreateInstance(gzType);
            object noInst = noCtor.Invoke(new object[]
            {
                targetHmi.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == noP[0].ParameterType).Invoke(targetHmi, null),
                1,
                targetHmi.GetType().GetMethods(All).First(m => m.Name == "h" && m.GetParameters().Length == 0 && m.ReturnType == noP[2].ParameterType).Invoke(targetHmi, null),
                targetHmi.GetType().GetMethods(All).First(m => m.Name == "m" && m.GetParameters().Length == 0 && m.ReturnType == noP[3].ParameterType).Invoke(targetHmi, null),
                Enum.ToObject(noP[4].ParameterType, 0)
            });
            var setDictM = noType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.IsGenericType);
            setDictM.Invoke(noInst, new object[] { Activator.CreateInstance(typeof(Dictionary<,>).MakeGenericType(setDictM.GetParameters()[0].ParameterType.GetGenericArguments()[0], typeof(int))) });
            gzType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == noType).Invoke(gzInst, new object[] { noInst });

            // Resolve 1..N PLC drivers (default MIT_SLMP TCP if omitted)
            if (plcDrivers == null || plcDrivers.Count == 0)
            {
                plcDrivers = new List<Dictionary<string, object>>
                {
                    new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase) { ["driver"] = "MOD_GRE", ["port"] = "TCP" }
                };
            }

            ConstructorInfo y7Ctor = y7Type.GetConstructors(All).First(c => c.GetParameters().Length == 3);
            Type bkmType = y7Ctor.GetParameters()[0].ParameterType.GetElementType();
            Type bsxType = y7Ctor.GetParameters()[1].ParameterType.GetElementType();
            Array bkmArr = Array.CreateInstance(bkmType, plcDrivers.Count);
            Array bsxArr = Array.CreateInstance(bsxType, plcDrivers.Count);

            for (int i = 0; i < plcDrivers.Count; i++)
            {
                var spec = plcDrivers[i];
                string drvQuery = JsonUtil.GetString(spec, "dll_name") ?? JsonUtil.GetString(spec, "driver") ?? "MOD_GRE";
                string portSpec = JsonUtil.GetString(spec, "port");
                var resolved = ResolvePlcDriver(drvQuery, portSpec);
                bkmArr.SetValue(resolved.Item1, i);
                bsxArr.SetValue(Enum.ToObject(bsxType, resolved.Item2), i);
            }

            object y7Inst = y7Ctor.Invoke(new object[] { bkmArr, bsxArr, true });
            gzType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == y7Type).Invoke(gzInst, new object[] { y7Inst });
            rvApplyGz.Invoke(rvObj, new object[] { gzInst });

            // Mirror Designer.Frame new-project init: a9d.aab() + Logic aec.ale().alk() + GlobalFunction 1
            object symMgr = GetManager(curGu, _ctx.A9dType);
            symMgr?.GetType().GetMethod("aab", All)?.Invoke(symMgr, null);
            object logicMgr = GetManager(curGu, _ctx.AecType);
            if (logicMgr != null)
            {
                object logicSub = (logicMgr.GetType().GetMethod("ale", All) ?? _ctx.IfAsm.GetType("aih")?.GetMethod("ale", All))?.Invoke(logicMgr, null);
                logicSub?.GetType().GetMethod("alk", All)?.Invoke(logicSub, null);
            }

            // Create GlobalFunction 1 + Base Screen 1
            UpsertScreen(curGu, "GlobalFunction", 1, "", null, null, null);
            UpsertScreen(curGu, "Base", 1, string.IsNullOrWhiteSpace(defaultScreenTitle) ? "Main_Screen" : defaultScreenTitle, defaultScreenBg, null, null);

            return curGu;
        }

        public void SaveProject(object gu, string outputPath, string comment = null, string password = "")
        {
            string fullPath = Path.GetFullPath(outputPath);
            string dir = Path.GetDirectoryName(fullPath);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);

            // PRX header comment slot (g7.cs:398) enforces a strict 32-byte fixed buffer
            string safeComment = ClampPrxHeaderString(comment ?? "", 30);

            ActivateGu(gu);
            bool isPrxe = Path.GetExtension(fullPath).Equals(".prxe", StringComparison.OrdinalIgnoreCase);
            _ctx.GuSetPrxeM.Invoke(gu, new object[] { isPrxe });

            Type guBEnum = _ctx.GuType.GetNestedType("b", GpProContext.All);
            object[] sArgs = new object[]
            {
                fullPath,
                safeComment,
                password ?? "",
                "",
                Enum.ToObject(guBEnum, 0),
                false,
                null
            };

            var captured = new List<string>();
            EventHandler<System.Runtime.ExceptionServices.FirstChanceExceptionEventArgs> onFc = (s, e) =>
            {
                if (captured.Count < 6)
                {
                    captured.Add($"{e.Exception.GetType().Name}: {e.Exception.Message} @ {e.Exception.TargetSite?.DeclaringType?.Name}.{e.Exception.TargetSite?.Name} | {string.Join(" <- ", Environment.StackTrace.Split('\n').Skip(2).Take(6).Select(x => x.Trim()))}");
                }
            };
            AppDomain.CurrentDomain.FirstChanceException += onFc;
            try
            {
                _ctx.SaveGuM.Invoke(null, sArgs);
            }
            catch (Exception ex)
            {
                var inner = ex is TargetInvocationException tie && tie.InnerException != null ? tie.InnerException : ex;
                string detail = captured.Count > 0 ? "\nFirstChance: " + string.Join("\n  ", captured) : "";
                throw new InvalidOperationException($"SaveProject failed ({inner.GetType().Name}: {inner.Message}){detail}", inner);
            }
            finally
            {
                AppDomain.CurrentDomain.FirstChanceException -= onFc;
            }
        }

        public Dictionary<string, object> RunErrorCheck(object gu)
        {
            var All = GpProContext.All;
            ActivateGu(gu);
            MethodInfo a4hM = _ctx.Ao4Type.GetMethod("a4h", All);
            MethodInfo a4kM = _ctx.Ao4Type.GetMethod("a4k", All);
            Type a58Type = a4hM.GetParameters()[0].ParameterType;
            Type jqType = a4kM.GetParameters()[0].ParameterType;

            object checker = Activator.CreateInstance(_ctx.Ao4Type, new object[] { gu, false });
            a4hM.Invoke(checker, new object[] { Enum.Parse(a58Type, "au") });

            Array errs = (Array)a4kM.Invoke(checker, new object[] { Enum.Parse(jqType, "a") });
            Array warns = (Array)a4kM.Invoke(checker, new object[] { Enum.Parse(jqType, "b") });

            var errorList = errs.Cast<object>().Select(FormatDiag).ToList();
            var warnList = warns.Cast<object>().Select(FormatDiag).ToList();

            return new Dictionary<string, object>
            {
                ["passed"] = errorList.Count == 0,
                ["error_count"] = errorList.Count,
                ["warning_count"] = warnList.Count,
                ["errors"] = errorList,
                ["warnings"] = warnList
            };
        }

        private static string ClampPrxHeaderString(string s, int maxBytes)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var enc = System.Text.Encoding.Default;
            if (enc.GetByteCount(s) <= maxBytes) return s;
            var sb = new System.Text.StringBuilder();
            int used = 0;
            foreach (char ch in s)
            {
                int b = enc.GetByteCount(new[] { ch });
                if (used + b > maxBytes) break;
                sb.Append(ch);
                used += b;
            }
            return sb.ToString();
        }

        private static Dictionary<string, object> FormatDiag(object diag)
        {
            var All = GpProContext.All;
            var t = diag.GetType();
            string sev = t.GetMethod("a0r", All)?.Invoke(diag, null)?.ToString() == "a" ? "Error" : "Warning";
            int code = (int)(t.GetMethod("d", All)?.Invoke(diag, null) ?? 0);
            string loc = t.GetMethod("ll", All)?.Invoke(diag, null) as string ?? "";
            string msg = t.GetMethod("a0s", All)?.Invoke(diag, null) as string ?? "";
            string cat = t.GetMethod("a0t", All)?.Invoke(diag, null)?.ToString() ?? "";
            return new Dictionary<string, object>
            {
                ["severity"] = sev,
                ["code"] = code,
                ["category"] = cat,
                ["location"] = loc,
                ["message"] = msg
            };
        }

        public Dictionary<string, object> RunNativeConvertCheck(string inputPrx, string outputPrx = null)
        {
            string exe = Path.Combine(_ctx.InstallDir, "Designer.Frame.exe");
            string tmpOut = outputPrx;
            bool cleanup = false;
            if (string.IsNullOrWhiteSpace(tmpOut))
            {
                string ext = Path.GetExtension(inputPrx);
                if (string.IsNullOrWhiteSpace(ext)) ext = ".prx";
                tmpOut = Path.Combine(Path.GetTempPath(), $"gppro_rt_{Guid.NewGuid():N}{ext}");
                cleanup = true;
            }
            else
            {
                string d = Path.GetDirectoryName(Path.GetFullPath(tmpOut));
                if (!string.IsNullOrEmpty(d)) Directory.CreateDirectory(d);
            }

            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = exe,
                    Arguments = $"--convert --verbose \"{Path.GetFullPath(inputPrx)}\" \"{Path.GetFullPath(tmpOut)}\"",
                    WorkingDirectory = _ctx.InstallDir,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true
                };
                using (var proc = Process.Start(psi))
                {
                    string stdout = proc.StandardOutput.ReadToEnd();
                    string stderr = proc.StandardError.ReadToEnd();
                    if (!proc.WaitForExit(120000))
                    {
                        try { proc.Kill(); } catch { }
                        throw new TimeoutException("Designer.Frame.exe --convert timed out after 120s.");
                    }
                    return new Dictionary<string, object>
                    {
                        ["exit_code"] = proc.ExitCode,
                        ["passed"] = proc.ExitCode == 0,
                        ["output_exists"] = File.Exists(tmpOut),
                        ["output_size_bytes"] = File.Exists(tmpOut) ? new FileInfo(tmpOut).Length : 0,
                        ["stdout"] = stdout?.Trim() ?? "",
                        ["stderr"] = stderr?.Trim() ?? ""
                    };
                }
            }
            finally
            {
                if (cleanup && File.Exists(tmpOut))
                {
                    try { File.Delete(tmpOut); } catch { }
                }
            }
        }

        public object GetManager(object gu, Type mgrType)
        {
            return ((IList)gu).Cast<object>().FirstOrDefault(x => x != null && mgrType.IsInstanceOfType(x));
        }

        public object GetScreenManager(object gu) => GetManager(gu, _ctx.BjaType);

        public object GetAqn(object screenMgr)
        {
            return _ctx.BjaType.GetMethods(GpProContext.All)
                .First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "aqn")
                .Invoke(screenMgr, null);
        }

        public List<Tuple<string, int, object>> ListScreensWithNumbers(object gu)
        {
            var All = GpProContext.All;
            object screenMgr = GetScreenManager(gu);
            object aqnMgr = GetAqn(screenMgr);
            Type aqnType = _ctx.IfAsm.GetType("aqn");
            Type qrHType = _ctx.BaseAsm.GetType("qr").GetNestedType("h", All);

            // bja.a(qr.h) -> bja.c (section index), then ny.a(int) returns ALL existing screen numbers!
            MethodInfo mapSecM = _ctx.BjaType.GetMethods(All)
                .First(m => !m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == qrHType && m.ReturnType.IsEnum);
            Type nyType = _ctx.BjaType;
            MethodInfo nyKeysM = null;
            while (nyType != null && nyKeysM == null)
            {
                nyKeysM = nyType.GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "a" && m.ReturnType == typeof(int[]) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
                nyType = nyType.BaseType;
            }
            MethodInfo getBg3M = aqnType.GetMethods().First(m => m.Name == "a" && m.ReturnType.Name == "bg3" && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType == qrHType && m.GetParameters()[1].ParameterType == typeof(int));

            var result = new List<Tuple<string, int, object>>();
            foreach (var stName in new[] { "Base", "Window", "Header", "Footer", "Keyboard", "GlobalFunction" })
            {
                object stVal = Enum.Parse(qrHType, stName);
                int secIdx = Convert.ToInt32(mapSecM.Invoke(screenMgr, new[] { stVal }));
                int[] nums = nyKeysM.Invoke(screenMgr, new object[] { secIdx }) as int[];
                if (nums == null) continue;
                foreach (int num in nums)
                {
                    if (num <= 0) continue;
                    object bg3 = getBg3M.Invoke(aqnMgr, new object[] { stVal, num });
                    if (bg3 != null && !IsInvalidBg3(bg3)) result.Add(Tuple.Create(stName, num, bg3));
                }
            }
            return result;
        }

        public List<object> ListScreenHandles(object gu) => ListScreensWithNumbers(gu).Select(t => t.Item3).ToList();

        public object FindBg3(object gu, string screenType, int screenNumber)
        {
            var All = GpProContext.All;
            object screenMgr = GetScreenManager(gu);
            object aqnMgr = GetAqn(screenMgr);
            Type aqnType = _ctx.IfAsm.GetType("aqn");
            Type qrHType = _ctx.BaseAsm.GetType("qr").GetNestedType("h", All);
            object qrHEnum = ParseScreenType(screenType);

            MethodInfo getBg3M = aqnType.GetMethods().First(m => m.Name == "a" && m.ReturnType.Name == "bg3" && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType == qrHType && m.GetParameters()[1].ParameterType == typeof(int));
            object bg3 = getBg3M.Invoke(aqnMgr, new object[] { qrHEnum, screenNumber });
            if (bg3 == null || IsInvalidBg3(bg3)) return null;
            return bg3;
        }

        private static bool IsInvalidBg3(object bg3)
        {
            var All = GpProContext.All;
            try
            {
                var isEmptyM = bg3.GetType().GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(bool));
                if (isEmptyM != null && (bool)isEmptyM.Invoke(bg3, null)) return true;
                return false;
            }
            catch { return true; }
        }

        public Tuple<string, int, bool> ReadBg3Header(object bg3)
        {
            var All = GpProContext.All;
            var t = bg3.GetType();
            object stype = t.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "h").Invoke(bg3, null);
            int num = (int)t.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == typeof(int)).Invoke(bg3, null);
            object qr = t.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "qr").Invoke(bg3, null);
            return Tuple.Create(stype.ToString(), num, qr != null);
        }

        public object LoadScreenQr(object gu, object bg3)
        {
            var All = GpProContext.All;
            object existing = bg3.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "qr").Invoke(bg3, null);
            if (existing != null) return existing;
            object screenMgr = GetScreenManager(gu);
            object qr = _ctx.LoadBg3M.Invoke(screenMgr, new object[] { bg3, _ctx.AfsInst });
            return qr ?? bg3.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "qr").Invoke(bg3, null);
        }

        public object UpsertScreen(object gu, string screenType, int screenNumber, string title, string bgColorHex, int? width, int? height)
        {
            var All = GpProContext.All;
            object screenMgr = GetScreenManager(gu);
            object aqnMgr = GetAqn(screenMgr);
            object existingBg3 = FindBg3(gu, screenType, screenNumber);
            object qr;

            if (existingBg3 != null)
            {
                qr = LoadScreenQr(gu, existingBg3);
                if (title != null)
                    _ctx.SetProp(qr, 2, new[] { 23 }, title); // qr.e.Title = 23
            }
            else
            {
                MethodInfo createQrM = _ctx.BjaType.GetMethods(All)
                    .First(m => m.Name == "a" && m.ReturnType.Name == "qr" && m.GetParameters().Length == 3 && m.GetParameters()[1].ParameterType == typeof(string));
                object qrTypeVal = ParseScreenType(screenType);
                qr = createQrM.Invoke(screenMgr, new object[] { qrTypeVal, title ?? $"Screen_{screenNumber}", _ctx.IdZero });
                MethodInfo addScreenM = aqnMgr.GetType().GetMethods(All)
                    .First(m => m.ReturnType.Name == "bg3" && m.GetParameters().Length == 3 && m.GetParameters()[0].ParameterType == qr.GetType());
                addScreenM.Invoke(aqnMgr, new object[] { qr, screenNumber, _ctx.IdZero });
            }

            if (!string.IsNullOrWhiteSpace(bgColorHex))
            {
                var c = JsonUtil.ParseColor(bgColorHex);
                if (c.HasValue)
                {
                    _ctx.SetProp(qr, 2, new[] { 25, 0 }, c.Value); // qr.e.BgColorFG = 25
                    _ctx.SetProp(qr, 2, new[] { 26, 0 }, c.Value); // qr.e.BgColorBG = 26
                }
            }

            if (width.HasValue && width.Value > 0)
                _ctx.SetProp(qr, 2, new[] { 4 }, (float)width.Value); // beo.e.Width = 4
            if (height.HasValue && height.Value > 0)
                _ctx.SetProp(qr, 2, new[] { 5 }, (float)height.Value); // beo.e.Height = 5

            return qr;
        }

        public bool DeleteScreen(object gu, string screenType, int screenNumber)
        {
            var All = GpProContext.All;
            object bg3 = FindBg3(gu, screenType, screenNumber);
            if (bg3 == null) return false;
            object screenMgr = GetScreenManager(gu);
            object aqnMgr = GetAqn(screenMgr);
            MethodInfo delM = aqnMgr.GetType().GetMethods(All)
                .First(m => m.Name == "a" && m.ReturnType == typeof(void) && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType.Name == "bg3");
            delM.Invoke(aqnMgr, new object[] { bg3, _ctx.IdZero });
            return true;
        }

        public object ParseScreenType(string screenType)
        {
            Type qrType = _ctx.BaseAsm.GetType("qr");
            Type qrHType = qrType.GetNestedType("h", GpProContext.All);
            string s = (screenType ?? "Base").Trim();
            if (s.Equals("Popup", StringComparison.OrdinalIgnoreCase)) s = "Window";
            return Enum.Parse(qrHType, s, true);
        }

        public void CloseActiveProject()
        {
            if (_activeGu != null)
            {
                try { _ctx.SetCurrentGuM.Invoke(null, new object[] { null }); }
                catch { }
                finally { _activeGu = null; }
            }
            ReleaseAllVendorFileLocks();
        }

        private void ReleaseAllVendorFileLocks()
        {
            var All = GpProContext.All;
            // 1) Release GP-Pro EX's cross-process named file Mutexes (amg.a(amg.a.a) & amg.a(amg.a.b))
            try
            {
                Type amgAEnum = _ctx.AmgType.GetNestedType("a", All);
                MethodInfo releaseMutexM = amgAEnum == null ? null : _ctx.AmgType.GetMethods(All)
                    .FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.ReturnType == typeof(void) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == amgAEnum);
                if (releaseMutexM != null)
                {
                    foreach (var val in Enum.GetValues(amgAEnum))
                    {
                        try { releaseMutexM.Invoke(null, new[] { val }); } catch { }
                    }
                }
            }
            catch { }

            // 2) Close and clear any remaining FileStreams cached in auh singleton
            try
            {
                Type auhType = _ctx.FrameAsm.GetType("auh");
                object auhInst = auhType?.GetMethods(All).FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 0)?.Invoke(null, null);
                if (auhInst == null) return;
                var dictField = auhType.GetFields(All).FirstOrDefault(f => !f.IsStatic && typeof(IDictionary).IsAssignableFrom(f.FieldType));
                if (dictField?.GetValue(auhInst) is IDictionary dict && dict.Count > 0)
                {
                    var streams = dict.Values.Cast<object>().OfType<FileStream>().ToList();
                    dict.Clear();
                    foreach (var fs in streams)
                    {
                        try { fs.Close(); fs.Dispose(); } catch { }
                    }
                }
            }
            catch { }
        }

        public Dictionary<string, object> GetHmiAndPlcInfo(object gu)
        {
            var All = GpProContext.All;
            var info = new Dictionary<string, object>();
            try
            {
                object rv = gu.GetType().GetMethod("rv", All).Invoke(gu, null);
                object vo = rv.GetType().GetMethod("vo", All)?.Invoke(rv, null);
                MethodInfo getKyM = vo?.GetType().GetMethods(All).Concat(vo.GetType().GetInterfaces().SelectMany(i => i.GetMethods(All)))
                    .FirstOrDefault(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "ky");
                object ky = getKyM?.Invoke(vo, null);
                if (ky != null)
                {
                    object a8Id = ky.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "a" && m.GetParameters().Length == 0 && m.ReturnType.Name == "a8")?.Invoke(ky, null);
                    var szM = ky.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "a" && m.GetParameters().Length == 0 && m.ReturnType == typeof(Size));
                    if (szM != null)
                    {
                        var sz = (Size)szM.Invoke(ky, null);
                        if (sz.Width > 0 && sz.Height > 0) { info["width"] = sz.Width; info["height"] = sz.Height; }
                    }
                    if (a8Id != null)
                    {
                        object hmiObj = _ctx.FiType.GetMethods(All).FirstOrDefault(m => m.Name == "yy" && m.GetParameters().Length == 1)?.Invoke(_ctx.FiObj, new[] { a8Id });
                        if (hmiObj != null)
                        {
                            string model = hmiObj.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(string))?.Invoke(hmiObj, null) as string ?? hmiObj.ToString();
                            string series = hmiObj.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "c" && m.GetParameters().Length == 0 && m.ReturnType == typeof(string))?.Invoke(hmiObj, null) as string ?? "";
                            info["hmi_model"] = model;
                            info["hmi_series"] = series;
                        }
                    }
                }

                // PLC & Internal Devices via a9d.rw().ho() -> ae5[]
                var plcList = new List<Dictionary<string, object>>();
                object a9d = GetManager(gu, _ctx.A9dType);
                object acx = a9d?.GetType().GetMethod("rw", All)?.Invoke(a9d, null);
                Array ae5Arr = acx?.GetType().GetMethod("ho", All)?.Invoke(acx, null) as Array;
                if (ae5Arr != null)
                {
                    foreach (var ae5 in ae5Arr)
                    {
                        string devName = ae5.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(string))?.Invoke(ae5, null) as string ?? "";
                        int portNum = (int)(ae5.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "a" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int))?.Invoke(ae5, null) ?? -1);
                        int devIdx = (int)(ae5.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int))?.Invoke(ae5, null) ?? -1);
                        if (string.IsNullOrWhiteSpace(devName)) continue;
                        plcList.Add(new Dictionary<string, object>
                        {
                            ["device_name"] = devName,
                            ["is_internal"] = devName.StartsWith("#"),
                            ["port_index"] = portNum,
                            ["device_index"] = devIdx
                        });
                    }
                }
                info["plc_devices"] = plcList;
            }
            catch (Exception ex)
            {
                info["inspect_warning"] = ex.Message;
            }
            return info;
        }

        private object FindHmiModel(string query)
        {
            var All = GpProContext.All;
            var hmiList = ((IEnumerable)_ctx.FiType.GetMethods(All)
                .First(m => m.GetParameters().Length == 0 && m.ReturnType.Name.StartsWith("List"))
                .Invoke(_ctx.FiObj, null)).Cast<object>().ToList();

            string q = string.IsNullOrWhiteSpace(query) ? "GP-4501T" : query.Trim();

            Func<object, string> getModel = hm =>
                hm.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(string))?.Invoke(hm, null) as string ?? hm.ToString();

            // 1) Exact match
            object hit = hmiList.FirstOrDefault(hm => string.Equals(getModel(hm), q, StringComparison.OrdinalIgnoreCase));
            // 2) StartsWith match (e.g. "GP-4501T" -> "GP-4501T (Analog Touch Panel)")
            if (hit == null)
                hit = hmiList.FirstOrDefault(hm => getModel(hm).StartsWith(q + " ", StringComparison.OrdinalIgnoreCase) || getModel(hm).StartsWith(q, StringComparison.OrdinalIgnoreCase));
            // 3) Substring match
            if (hit == null)
                hit = hmiList.FirstOrDefault(hm => getModel(hm).IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0);

            if (hit == null)
                throw new ArgumentException($"HMI model '{q}' not found in local GP-Pro EX HmiInfo catalog ({hmiList.Count} models). Call gppro_list_models to inspect available models.");
            return hit;
        }

        private Tuple<object, int> ResolvePlcDriver(string query, string portSpec)
        {
            var All = GpProContext.All;
            MethodInfo aixMethod = _ctx.Al2Type.GetMethod("aix", All);
            string q = (query ?? "MOD_GRE").Trim();

            // 1) Direct dllName match via al2.aix(dllName)
            object drv = aixMethod.Invoke(_ctx.Al2Obj, new object[] { q });
            string matchedDll = drv != null ? q : null;

            // 2) Look up in PlcInfo.xml by dllName, driver name, or maker+name
            var catalog = GpProBootstrap.LoadDriverCatalog(_ctx, null, null, null, 0);
            Dictionary<string, object> meta = null;
            if (matchedDll != null)
            {
                meta = catalog.FirstOrDefault(c => string.Equals(JsonUtil.GetString(c, "dll_name"), matchedDll, StringComparison.OrdinalIgnoreCase));
            }
            else
            {
                // Alias shortcuts for common industrial PLCs
                string aliasDll = ResolveDriverAlias(q);
                if (aliasDll != null)
                {
                    drv = aixMethod.Invoke(_ctx.Al2Obj, new object[] { aliasDll });
                    if (drv != null)
                    {
                        matchedDll = aliasDll;
                        meta = catalog.FirstOrDefault(c => string.Equals(JsonUtil.GetString(c, "dll_name"), matchedDll, StringComparison.OrdinalIgnoreCase));
                    }
                }
                if (drv == null)
                {
                    meta = catalog.FirstOrDefault(c =>
                        string.Equals(JsonUtil.GetString(c, "dll_name"), q, StringComparison.OrdinalIgnoreCase) ||
                        string.Equals(JsonUtil.GetString(c, "driver"), q, StringComparison.OrdinalIgnoreCase))
                        ?? catalog.FirstOrDefault(c =>
                            (JsonUtil.GetString(c, "driver") ?? "").IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0 ||
                            ((JsonUtil.GetString(c, "maker") ?? "") + " " + (JsonUtil.GetString(c, "driver") ?? "")).IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0);

                    if (meta != null)
                    {
                        matchedDll = JsonUtil.GetString(meta, "dll_name");
                        drv = aixMethod.Invoke(_ctx.Al2Obj, new object[] { matchedDll });
                    }
                }
            }

            if (drv == null)
                throw new ArgumentException($"PLC driver '{q}' not found in local GP-Pro EX PlcInfo catalog ({catalog.Count} drivers). Call gppro_list_drivers to search available dll_name values (e.g. MIT_SLMP, SIES7TCP, MOD_GRE, MOD_TCPM, OMR_ETIP, SIT_MODT).");

            bool hasTcp = meta != null && JsonUtil.GetBool(meta, "supports_tcp");
            bool hasUdp = meta != null && JsonUtil.GetBool(meta, "supports_udp");
            bool hasSio = meta != null && JsonUtil.GetBool(meta, "supports_sio");
            bool hasUsb = meta != null && JsonUtil.GetBool(meta, "supports_usb");
            int portCode = JsonUtil.ResolvePortCode(portSpec, hasTcp, hasUdp, hasSio, hasUsb);
            return Tuple.Create(drv, portCode);
        }

        private static string ResolveDriverAlias(string q)
        {
            string u = q.Trim().ToUpperInvariant().Replace("-", "").Replace("_", "").Replace(" ", "");
            switch (u)
            {
                case "MODBUSTCP": case "MODBUS": case "MODBUSTCPMASTER": return "MOD_GRE";
                case "MODBUSSIO": case "MODBUSRTU": return "MOD_GRS";
                case "SCHNEIDERMODBUSTCP": return "MOD_TCPM";
                case "SIEMENSS7": case "S7ETHERNET": case "S7TCP": case "S71200": case "S71500": return "SIES7TCP";
                case "TIAPORTAL": case "SIEMENSTIA": return "SIE_TIAE";
                case "MITSUBISHISLMP": case "MITSUBISHIIQR": case "IQR": case "IQF": case "SLMP": return "MIT_SLMP";
                case "MITSUBISHIQETHERNET": case "QETHERNET": return "MIT_QETH";
                case "MITSUBISHIQCPU": case "QCPU": return "MIT_QCPU";
                case "MITSUBISHIFX": case "FXETHERNET": return "MITFXETH";
                case "OMRON": case "OMRONETHERNETIP": case "OMRONEIP": return "OMR_ETIP";
                case "OMRONFINS": return "OMR_FINE";
                case "ROCKWELL": case "ALLENBRADLEY": case "ETHERNETIP": return "ROC_ETIP";
                case "INOVANCE": case "INOVANCEMODBUSTCP": return "SIT_MODT";
                case "INOVANCERTU": case "INOVANCEMODBUSRTU": return "SIT_MODS";
                default: return null;
            }
        }
    }
}
