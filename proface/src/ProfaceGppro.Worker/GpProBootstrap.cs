using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;
using System.Xml.Linq;
using Microsoft.Win32;

namespace ProfaceGppro.Worker
{
    internal sealed class GpProContext
    {
        public static readonly BindingFlags All = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance;

        public string InstallDir { get; set; }
        public string VersionString { get; set; }
        public bool Initialized { get; set; }

        public Assembly FrameAsm { get; set; }
        public Assembly BaseAsm { get; set; }
        public Assembly ModelsAsm { get; set; }
        public Assembly PartsAsm { get; set; }
        public Assembly SysAsm { get; set; }
        public Assembly IfAsm { get; set; }
        public Assembly UblAsm { get; set; }
        public Assembly UefAsm { get; set; }
        public Assembly[] AllAsms { get; set; }

        public object Host { get; set; }
        public object DgObj { get; set; }
        public object FiObj { get; set; }   // HMI Model Catalog (231 models)
        public object Al2Obj { get; set; }  // PLC Driver Catalog (132 drivers)

        // Core Types
        public Type AmgType { get; set; }
        public Type GuType { get; set; }
        public Type Ao4Type { get; set; }
        public Type BjaType { get; set; }
        public Type BckType { get; set; }
        public Type AevType { get; set; }
        public Type A9dType { get; set; }
        public Type AecType { get; set; }
        public Type AipType { get; set; }
        public Type AvdType { get; set; }
        public Type WoType { get; set; }
        public Type AznType { get; set; }
        public Type BeoType { get; set; }
        public Type VoType { get; set; }
        public Type A3eType { get; set; }
        public Type H1Type { get; set; }
        public Type IdType { get; set; }
        public Type N1Type { get; set; }
        public Type Bh1Type { get; set; }
        public Type B0Type { get; set; }
        public Type CvType { get; set; }
        public Type BciType { get; set; }
        public Type AleType { get; set; }
        public Type AlbType { get; set; }
        public Type AdType { get; set; }
        public Type BtType { get; set; }
        public Type FiType { get; set; }
        public Type Al2Type { get; set; }
        public Type BhpType { get; set; }

        // Cached MethodInfos
        public MethodInfo OpenGuM { get; set; }
        public MethodInfo CreateGuM { get; set; }
        public MethodInfo SetCurrentGuM { get; set; }
        public MethodInfo SaveGuM { get; set; }
        public MethodInfo GuSetPrxeM { get; set; }
        public MethodInfo GuInitNewM { get; set; }
        public MethodInfo BpcM { get; set; }
        public MethodInfo BpbM { get; set; }
        public MethodInfo ZtM { get; set; }
        public MethodInfo GetAddrMgrM { get; set; }
        public MethodInfo GetPxM { get; set; }
        public MethodInfo PartGetXtM { get; set; }
        public MethodInfo B0OiM { get; set; }
        public MethodInfo B0HgM { get; set; }
        public MethodInfo B0OaM { get; set; }
        public MethodInfo B0HfM { get; set; }
        public MethodInfo B0HiM { get; set; }
        public MethodInfo BciCvM { get; set; }
        public MethodInfo CreatePartM { get; set; }
        public MethodInfo AddChildM { get; set; }
        public MethodInfo LoadBg3M { get; set; }
        public object AfsInst { get; set; }
        public MethodInfo VoToStringM { get; set; }
        public MethodInfo VoToIntM { get; set; }
        public MethodInfo VoToFloatM { get; set; }
        public MethodInfo VoToDoubleM { get; set; }
        public MethodInfo VoToBoolM { get; set; }
        public MethodInfo VoToColorM { get; set; }

        public object IdZero => Enum.ToObject(IdType, 0);

        public object ToH1(object val)
        {
            if (val == null) return null;
            if (H1Type.IsInstanceOfType(val)) return val;
            if (val is Enum) val = Convert.ToInt32(val);
            var m = VoType.GetMethod("a", BindingFlags.Public | BindingFlags.Static, null, new[] { val.GetType() }, null);
            if (m != null && m.ReturnType == H1Type) return m.Invoke(null, new[] { val });
            if (val is double d)
            {
                var mf = VoType.GetMethod("a", BindingFlags.Public | BindingFlags.Static, null, new[] { typeof(double) }, null);
                if (mf != null && mf.ReturnType == H1Type) return mf.Invoke(null, new object[] { d });
            }
            throw new InvalidOperationException("Unsupported property value type for vo.a(): " + val.GetType().FullName);
        }

        public object MakePath(params int[] segs)
        {
            if (segs == null || segs.Length == 0) return Activator.CreateInstance(A3eType);
            if (segs.Length == 1) return Activator.CreateInstance(A3eType, new object[] { segs[0] });
            return Activator.CreateInstance(A3eType, new object[] { segs });
        }

        public object GetProp(object part, int sec, params int[] segs)
        {
            return BpcM.Invoke(part, new object[] { sec, MakePath(segs) });
        }

        public void SetProp(object part, int sec, int[] segs, object val)
        {
            object[] args = new object[] { sec, MakePath(segs), ToH1(val), IdZero };
            BpbM.Invoke(part, args);
        }

        public string ReadStringProp(object part, int sec, params int[] segs)
        {
            try
            {
                object h1 = GetProp(part, sec, segs);
                if (h1 == null) return null;
                return VoToStringM.Invoke(null, new[] { h1 }) as string;
            }
            catch { return null; }
        }

        public float? ReadFloatProp(object part, int sec, params int[] segs)
        {
            try
            {
                object h1 = GetProp(part, sec, segs);
                if (h1 == null) return null;
                return (float)VoToFloatM.Invoke(null, new[] { h1 });
            }
            catch { return null; }
        }

        public int? ReadIntProp(object part, int sec, params int[] segs)
        {
            try
            {
                object h1 = GetProp(part, sec, segs);
                if (h1 == null) return null;
                return (int)VoToIntM.Invoke(null, new[] { h1 });
            }
            catch { return null; }
        }

        public bool? ReadBoolProp(object part, int sec, params int[] segs)
        {
            try
            {
                object h1 = GetProp(part, sec, segs);
                if (h1 == null) return null;
                return (bool)VoToBoolM.Invoke(null, new[] { h1 });
            }
            catch { return null; }
        }

        public Color? ReadColorProp(object part, int sec, params int[] segs)
        {
            try
            {
                object h1 = GetProp(part, sec, segs);
                if (h1 == null) return null;
                return (Color)VoToColorM.Invoke(null, new[] { h1 });
            }
            catch { return null; }
        }

        public string SetAddressProp(object part, int sec, int[] segs, string addrText)
        {
            object path = MakePath(segs);
            object curAle = BpcM.Invoke(part, new object[] { sec, path });
            if (curAle == null) throw new InvalidOperationException($"Property [{string.Join(",", segs)}] on {part.GetType().Name} has no default address object.");
            object xz = ZtM.Invoke(part, new object[] { sec, path });
            object b0 = GetAddrMgrM.Invoke(part, new object[] { Enum.Parse(Bh1Type, "Address") });
            object px = GetPxM.Invoke(part, null);
            object xt = PartGetXtM.Invoke(part, new object[] { px, xz });
            uint cvVal = Convert.ToUInt32(BciCvM.Invoke(null, new object[] { xz })) & ~8u; // ~cv.e
            object[] hiArgs = new object[]
            {
                addrText,
                B0HgM.Invoke(b0, new[] { curAle }),
                B0OaM.Invoke(b0, new[] { curAle }),
                B0HfM.Invoke(b0, new[] { curAle }),
                Enum.ToObject(CvType, cvVal),
                xt,
                IdZero
            };
            object newAle = B0HiM.Invoke(b0, hiArgs);
            if (newAle == null)
                throw new ArgumentException($"Native GP-Pro EX address parser rejected '{addrText}' at path [{string.Join(",", segs)}]. Check PLC prefix (e.g. [PLC1]D100, [PLC1]M0, [#INTERNAL]LS0100, [#INTERNAL]USR00000) and device syntax for the active PLC driver.");
            BpbM.Invoke(part, new object[] { sec, path, newAle, IdZero });
            return B0OiM.Invoke(b0, new[] { newAle }) as string ?? addrText;
        }

        public string FormatAle(object b0, object aleObj)
        {
            if (b0 == null || aleObj == null) return null;
            try { return B0OiM.Invoke(b0, new[] { aleObj }) as string; }
            catch { return null; }
        }
    }

    internal static class GpProBootstrap
    {
        public static string DiscoverInstallDir(string explicitDir = null)
        {
            if (!string.IsNullOrWhiteSpace(explicitDir) && IsValidGpDir(explicitDir))
                return Path.GetFullPath(explicitDir);

            foreach (var envName in new[] { "GPPROEX_DIR", "PROFACE_GPPROEX_DIR", "GPPRO_EX_DIR" })
            {
                string val = Environment.GetEnvironmentVariable(envName);
                if (!string.IsNullOrWhiteSpace(val) && IsValidGpDir(val))
                    return Path.GetFullPath(val);
            }

            // Check Windows Registry (Pro-face / Digital Electronics Corporation)
            foreach (var regPath in new[]
            {
                @"SOFTWARE\WOW6432Node\Digital\GP-Pro EX",
                @"SOFTWARE\Digital\GP-Pro EX",
                @"SOFTWARE\WOW6432Node\Pro-face\GP-Pro EX",
                @"SOFTWARE\Pro-face\GP-Pro EX"
            })
            {
                try
                {
                    using (var key = Registry.LocalMachine.OpenSubKey(regPath))
                    {
                        if (key == null) continue;
                        string direct = key.GetValue("InstallDir") as string ?? key.GetValue("Path") as string;
                        if (!string.IsNullOrWhiteSpace(direct) && IsValidGpDir(direct)) return Path.GetFullPath(direct);
                        foreach (var sub in key.GetSubKeyNames().OrderByDescending(x => x))
                        {
                            using (var sk = key.OpenSubKey(sub))
                            {
                                string p = sk?.GetValue("InstallDir") as string ?? sk?.GetValue("Path") as string;
                                if (!string.IsNullOrWhiteSpace(p) && IsValidGpDir(p)) return Path.GetFullPath(p);
                            }
                        }
                    }
                }
                catch { }
            }

            // Probe standard drive letters C..G for Pro-face\GP-Pro_EX_*
            var candidates = new List<string>();
            foreach (var drive in new[] { "C", "D", "E", "F", "G" })
            {
                foreach (var root in new[]
                {
                    $@"{drive}:\Pro-face",
                    $@"{drive}:\Program Files (x86)\Pro-face",
                    $@"{drive}:\Program Files\Pro-face"
                })
                {
                    if (!Directory.Exists(root)) continue;
                    try
                    {
                        foreach (var dir in Directory.GetDirectories(root, "GP-Pro*"))
                        {
                            if (IsValidGpDir(dir)) candidates.Add(dir);
                        }
                    }
                    catch { }
                }
            }

            return candidates.OrderByDescending(x => x, StringComparer.OrdinalIgnoreCase).FirstOrDefault();
        }

        public static bool IsValidGpDir(string dir)
        {
            if (string.IsNullOrWhiteSpace(dir) || !Directory.Exists(dir)) return false;
            return File.Exists(Path.Combine(dir, "Designer.Frame.exe")) &&
                   File.Exists(Path.Combine(dir, "Designer.BaseLibraries.dll")) &&
                   File.Exists(Path.Combine(dir, "Designer.Editors.Models.dll")) &&
                   File.Exists(Path.Combine(dir, "Designer.Parts.dll"));
        }

        public static GpProContext InitializeHeadless(string gpDir)
        {
            if (!IsValidGpDir(gpDir))
                throw new DirectoryNotFoundException($"Pro-face GP-Pro EX installation not found or incomplete at '{gpDir}'. Set GPPROEX_DIR environment variable to your GP-Pro EX installation directory.");

            var ctx = new GpProContext { InstallDir = gpDir };
            var All = GpProContext.All;

            Environment.CurrentDirectory = gpDir;
            AppDomain.CurrentDomain.AssemblyResolve += (s, e) =>
            {
                string shortName = e.Name.Split(',')[0];
                foreach (var sub in new[] { "", "Protocol", "Converter", "Logic" })
                {
                    string basePath = string.IsNullOrEmpty(sub) ? gpDir : Path.Combine(gpDir, sub);
                    string dll = Path.Combine(basePath, shortName + ".dll");
                    if (File.Exists(dll)) return Assembly.LoadFrom(dll);
                    string exe = Path.Combine(basePath, shortName + ".exe");
                    if (File.Exists(exe)) return Assembly.LoadFrom(exe);
                }
                return null;
            };

            // Point WinForms Application paths and EntryAssembly to Designer.Frame.exe
            var appType = typeof(Application);
            appType.GetField("startupPath", BindingFlags.NonPublic | BindingFlags.Static)?.SetValue(null, gpDir);
            appType.GetField("executablePath", BindingFlags.NonPublic | BindingFlags.Static)?.SetValue(null, Path.Combine(gpDir, "Designer.Frame.exe"));

            ctx.FrameAsm = Assembly.LoadFrom(Path.Combine(gpDir, "Designer.Frame.exe"));
            SetEntryAssembly(ctx.FrameAsm);

            var fvi = FileVersionInfo.GetVersionInfo(Path.Combine(gpDir, "Designer.Frame.exe"));
            ctx.VersionString = fvi.ProductVersion ?? fvi.FileVersion ?? "4.09.600";

            ctx.BaseAsm = Assembly.LoadFrom(Path.Combine(gpDir, "Designer.BaseLibraries.dll"));
            ctx.ModelsAsm = Assembly.LoadFrom(Path.Combine(gpDir, "Designer.Editors.Models.dll"));
            ctx.PartsAsm = Assembly.LoadFrom(Path.Combine(gpDir, "Designer.Parts.dll"));
            ctx.SysAsm = Assembly.LoadFrom(Path.Combine(gpDir, "Designer.Frame.Systems.dll"));
            ctx.IfAsm = Assembly.LoadFrom(Path.Combine(gpDir, "Designer.Frame.Interfaces.dll"));
            ctx.UblAsm = Assembly.LoadFrom(Path.Combine(gpDir, "UBL.dll"));
            ctx.UefAsm = Assembly.LoadFrom(Path.Combine(gpDir, "UEF.dll"));
            ctx.AllAsms = new[] { ctx.FrameAsm, ctx.IfAsm, ctx.BaseAsm, ctx.ModelsAsm, ctx.PartsAsm, ctx.SysAsm, ctx.UblAsm, ctx.UefAsm };

            // Mirror Designer.Frame.exe native headless mode (n4.m_b = false, no GUI)
            Type n4Type = ctx.FrameAsm.GetType("n4");
            foreach (var f in n4Type.GetFields(All))
            {
                if (f.Name == "m_b" && f.FieldType == typeof(bool)) f.SetValue(null, false);
                if (f.Name == "m_c" && f.FieldType == typeof(bool)) f.SetValue(null, false);
                if (f.Name == "a" && f.FieldType == typeof(DateTime)) f.SetValue(null, DateTime.Now);
            }

            Type agzType = ctx.FrameAsm.GetType("agz");
            object agzInst = Activator.CreateInstance(agzType);
            Type hType = ctx.FrameAsm.GetType("h");
            object host = Activator.CreateInstance(hType, new object[] { agzInst });
            ctx.Host = host;
            foreach (var f in n4Type.GetFields(All))
                if (f.FieldType == hType) f.SetValue(null, host);

            Type gType = ctx.FrameAsm.GetType("g");
            Type dgType = ctx.IfAsm.GetType("dg") ?? ctx.BaseAsm.GetType("dg");
            ctx.DgObj = hType.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == dgType).Invoke(host, null);
            gType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 3).Invoke(null, new object[] { host, host, ctx.DgObj });

            // Execute native startup pipeline
            foreach (var mn in new[] { "c", "b", "h", "k", "e" })
            {
                n4Type.GetMethods(All).FirstOrDefault(x => x.IsStatic && x.Name == mn && x.GetParameters().Length == 0 && x.ReturnType == typeof(void))?.Invoke(null, null);
            }

            // Wire UBL!nv.a(Designer.Frame.Interfaces!a01.a())
            foreach (var asm in ctx.AllAsms)
            {
                var a01M = asm.GetType("a01")?.GetMethods(All).FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 0);
                if (a01M != null)
                {
                    var retT = a01M.ReturnType;
                    var nvM = ctx.AllAsms.Select(x => x.GetType("nv")).Where(t => t != null).SelectMany(t => t.GetMethods(All))
                        .FirstOrDefault(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.IsAssignableFrom(retT));
                    if (nvM != null) { nvM.Invoke(null, new object[] { a01M.Invoke(null, null) }); break; }
                }
            }
            n4Type.GetMethods(All).FirstOrDefault(x => x.IsStatic && x.Name == "g" && x.GetParameters().Length == 0 && x.ReturnType == typeof(void))?.Invoke(null, null);

            // Initialize UBL!g3 diagnostics logger (disable auto-save timer in headless mode)
            Type g3Type = ctx.UblAsm.GetType("g3");
            Type g3AType = g3Type.GetNestedType("a", All);
            object cur = agzInst, g3Cfg = null;
            for (int depth = 0; depth < 4 && g3Cfg == null && cur != null; depth++)
            {
                foreach (var m in cur.GetType().GetMethods(All).Where(x => !x.IsStatic && x.Name == "a" && x.GetParameters().Length == 0))
                    if (g3AType.IsAssignableFrom(m.ReturnType)) { g3Cfg = m.Invoke(cur, null); break; }
                if (g3Cfg != null) break;
                cur = cur.GetType().GetMethods(All).FirstOrDefault(x => !x.IsStatic && x.Name == "a" && x.GetParameters().Length == 0 && x.ReturnType != typeof(void) && x.ReturnType != typeof(string) && !x.ReturnType.IsPrimitive && !x.ReturnType.IsValueType)?.Invoke(cur, null);
            }
            if (g3Cfg != null)
            {
                g3Cfg.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "b" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(bool))?.Invoke(g3Cfg, new object[] { false });
                g3AType.GetMethods(All).FirstOrDefault(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(DateTime))?.Invoke(g3Cfg, new object[] { DateTime.Now });
                g3Cfg.GetType().GetMethods(All).FirstOrDefault(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(string))?.Invoke(g3Cfg, new object[] { ctx.VersionString });
                g3Type.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.IsInstanceOfType(g3Cfg)).Invoke(null, new object[] { g3Cfg });
            }

            // Initialize document manager, HMI/PLC catalogs, AND STDPARTS.PDX shape library synchronously
            ctx.AmgType = ctx.FrameAsm.GetType("amg");
            ctx.AmgType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == dgType)
                .Invoke(null, new object[] { ctx.DgObj });

            hType.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == typeof(int[])).Invoke(host, null);
            FieldInfo hQField = hType.GetFields(All).First(f => f.FieldType.Name == "q");
            object qObj = hQField.GetValue(host);
            Type qType = hQField.FieldType;
            Type ceType = ctx.FrameAsm.GetType("ce");
            Type cbType = ceType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1).GetParameters()[0].ParameterType;
            MethodInfo ceGetM = ceType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == cbType);
            MethodInfo qRegW = qType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.Name == "w");
            var extraIds = new List<int>();
            foreach (var cbName in new[] { "a", "b", "d" })
                extraIds.Add((int)qRegW.Invoke(qObj, new object[] { ceGetM.Invoke(null, new object[] { Enum.Parse(cbType, cbName) }) }));

            hType.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == typeof(void) && m.Name == "a").Invoke(host, null);
            qType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int[])).Invoke(qObj, new object[] { extraIds.ToArray() });

            // Cache all core types & methods
            ctx.FiType = ctx.FrameAsm.GetType("fi");
            ctx.Al2Type = ctx.FrameAsm.GetType("al2");
            ctx.FiObj = ctx.AmgType.GetMethods(All).First(m => m.IsStatic && m.GetParameters().Length == 0 && m.ReturnType == ctx.FiType).Invoke(null, null);
            ctx.Al2Obj = ctx.AmgType.GetMethods(All).First(m => m.IsStatic && m.GetParameters().Length == 0 && m.ReturnType == ctx.Al2Type).Invoke(null, null);

            ctx.GuType = ctx.FrameAsm.GetType("gu");
            ctx.Ao4Type = ctx.FrameAsm.GetType("ao4");
            ctx.BjaType = ctx.ModelsAsm.GetType("bja");
            ctx.BckType = ctx.ModelsAsm.GetType("bck");
            ctx.AevType = ctx.IfAsm.GetType("aev");
            ctx.A9dType = ctx.ModelsAsm.GetType("a9d");
            ctx.AecType = ctx.ModelsAsm.GetType("aec");
            ctx.AipType = ctx.ModelsAsm.GetType("aip");
            ctx.AvdType = ctx.ModelsAsm.GetType("avd");
            ctx.WoType = ctx.ModelsAsm.GetType("wo");
            ctx.AznType = ctx.ModelsAsm.GetType("azn");
            ctx.BeoType = ctx.BaseAsm.GetType("beo");
            ctx.VoType = ctx.BaseAsm.GetType("vo");
            ctx.A3eType = ctx.BaseAsm.GetType("a3e");
            ctx.N1Type = ctx.BaseAsm.GetType("n1");
            ctx.Bh1Type = ctx.BaseAsm.GetType("bh1");
            ctx.B0Type = ctx.BaseAsm.GetType("b0");
            ctx.CvType = ctx.BaseAsm.GetType("cv");
            ctx.BciType = ctx.BaseAsm.GetType("bci");
            ctx.AleType = ctx.BaseAsm.GetType("ale");
            ctx.AlbType = ctx.BaseAsm.GetType("alb");
            ctx.AdType = ctx.BaseAsm.GetType("ad");
            ctx.BtType = ctx.BaseAsm.GetType("bt");
            ctx.BhpType = ctx.UefAsm.GetType("bhp") ?? ctx.BaseAsm.GetType("bhp");

            ctx.OpenGuM = ctx.AmgType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.ReturnType == ctx.GuType && m.GetParameters().Length == 6);
            ctx.CreateGuM = ctx.GuType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.ReturnType == ctx.GuType && m.GetParameters().Length == 2);
            ctx.SetCurrentGuM = ctx.AmgType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.ReturnType == typeof(void) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.GuType);
            ctx.SaveGuM = ctx.AmgType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 7 && m.GetParameters()[0].ParameterType == typeof(string));
            ctx.GuSetPrxeM = ctx.GuType.GetMethods(All).First(m => !m.IsStatic && m.Name == "k" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(bool));
            ctx.GuInitNewM = ctx.GuType.GetMethods(All).First(m => !m.IsStatic && m.Name == "c" && m.GetParameters().Length == 0 && m.ReturnType == typeof(void));

            ctx.BpcM = ctx.BeoType.GetMethods(All).First(m => m.Name == "bpc" && m.GetParameters().Length == 2 && m.GetParameters()[1].ParameterType == ctx.A3eType);
            ctx.H1Type = ctx.BpcM.ReturnType;
            ctx.BpbM = ctx.BeoType.GetMethods(All).First(m => m.Name == "bpb" && m.GetParameters().Length == 4 && m.GetParameters()[1].ParameterType == ctx.A3eType);
            ctx.IdType = ctx.BpbM.GetParameters()[3].ParameterType.GetElementType();
            ctx.ZtM = ctx.BeoType.GetMethods(All).First(m => m.Name == "zt" && m.GetParameters().Length == 2 && m.GetParameters()[1].ParameterType == ctx.A3eType);
            ctx.GetAddrMgrM = ctx.BeoType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.Bh1Type);
            ctx.GetPxM = ctx.BeoType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 0 && m.ReturnType.Name == "px");
            ctx.PartGetXtM = ctx.BeoType.GetMethods(All).First(m => m.Name == "a" && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType.Name == "px" && m.GetParameters()[1].ParameterType.Name == "xz");

            ctx.B0OiM = ctx.B0Type.GetMethod("oi", new[] { ctx.AleType });
            ctx.B0HgM = ctx.B0Type.GetMethod("hg", new[] { ctx.AleType });
            ctx.B0OaM = ctx.B0Type.GetMethod("oa", new[] { ctx.AleType });
            ctx.B0HfM = ctx.B0Type.GetMethod("hf", new[] { ctx.AleType });
            ctx.B0HiM = ctx.B0Type.GetMethod("hi");
            ctx.BciCvM = ctx.BciType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.ReturnType == ctx.CvType && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType.Name == "xz");

            ctx.CreatePartM = ctx.AevType.GetMethod("a", new[] { typeof(int), ctx.IdType.MakeByRefType() });
            ctx.AddChildM = ctx.N1Type.GetMethod("ae6");

            ctx.LoadBg3M = ctx.BjaType.GetMethods(All).First(m => !m.IsStatic && m.Name == "a" && m.ReturnType.Name == "qr" && m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType.Name == "bg3");
            Type ylType = ctx.LoadBg3M.GetParameters()[1].ParameterType;
            Type afsRealType = ctx.AllAsms.Select(a => a.GetType("afs")).First(t => t != null && ylType.IsAssignableFrom(t));
            ctx.AfsInst = afsRealType.GetMethods(All).First(m => m.IsStatic && m.Name == "a" && m.GetParameters().Length == 0).Invoke(null, null);

            var voStatic = ctx.VoType.GetMethods(BindingFlags.Public | BindingFlags.Static);
            ctx.VoToStringM = voStatic.First(m => m.Name == "a" && m.ReturnType == typeof(string) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.H1Type);
            ctx.VoToIntM = voStatic.First(m => m.Name == "c" && m.ReturnType == typeof(int) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.H1Type);
            ctx.VoToFloatM = voStatic.First(m => m.Name == "a" && m.ReturnType == typeof(float) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.H1Type);
            ctx.VoToDoubleM = voStatic.First(m => m.Name == "a" && m.ReturnType == typeof(double) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.H1Type);
            ctx.VoToBoolM = voStatic.First(m => m.Name == "d" && m.ReturnType == typeof(bool) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.H1Type);
            ctx.VoToColorM = voStatic.First(m => m.Name == "a" && m.ReturnType == typeof(Color) && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == ctx.H1Type);

            ctx.Initialized = true;
            return ctx;
        }

        public static List<Dictionary<string, object>> LoadHmiCatalog(GpProContext ctx, string query = null, string series = null, int limit = 50)
        {
            var list = new List<Dictionary<string, object>>();
            var hmiEnum = (IEnumerable)ctx.FiType.GetMethods(GpProContext.All)
                .First(m => m.GetParameters().Length == 0 && m.ReturnType.Name.StartsWith("List"))
                .Invoke(ctx.FiObj, null);

            // Enrich with HmiInfo.xml resolution data if present
            var xmlRes = ReadHmiXmlResolutions(ctx.InstallDir);

            foreach (var hm in hmiEnum)
            {
                var t = hm.GetType();
                string modelName = TryCallString(hm, "b") ?? TryCallString(hm, "f") ?? hm.ToString();
                string seriesName = TryCallString(hm, "c") ?? "";
                string groupName = TryCallString(hm, "e") ?? "";
                int width = 0, height = 0;

                // Try reading Size property from a0k
                foreach (var m in t.GetMethods(GpProContext.All).Where(x => x.GetParameters().Length == 0 && x.ReturnType == typeof(Size)))
                {
                    try
                    {
                        var sz = (Size)m.Invoke(hm, null);
                        if (sz.Width > 0 && sz.Height > 0) { width = sz.Width; height = sz.Height; break; }
                    }
                    catch { }
                }

                if (width == 0 || height == 0)
                {
                    if (xmlRes.TryGetValue(modelName, out var wh)) { width = wh.Item1; height = wh.Item2; }
                    else
                    {
                        string baseModel = modelName.Split(' ')[0];
                        if (xmlRes.TryGetValue(baseModel, out var wh2)) { width = wh2.Item1; height = wh2.Item2; }
                    }
                }

                if (!string.IsNullOrWhiteSpace(series) && seriesName.IndexOf(series, StringComparison.OrdinalIgnoreCase) < 0 && groupName.IndexOf(series, StringComparison.OrdinalIgnoreCase) < 0)
                    continue;
                if (!string.IsNullOrWhiteSpace(query) &&
                    modelName.IndexOf(query, StringComparison.OrdinalIgnoreCase) < 0 &&
                    seriesName.IndexOf(query, StringComparison.OrdinalIgnoreCase) < 0 &&
                    groupName.IndexOf(query, StringComparison.OrdinalIgnoreCase) < 0)
                    continue;

                list.Add(new Dictionary<string, object>
                {
                    ["model"] = modelName,
                    ["series"] = seriesName,
                    ["group"] = groupName,
                    ["width"] = width,
                    ["height"] = height
                });
                if (limit > 0 && list.Count >= limit) break;
            }
            return list;
        }

        public static Dictionary<string, Tuple<int, int>> ReadHmiXmlResolutions(string gpDir)
        {
            var map = new Dictionary<string, Tuple<int, int>>(StringComparer.OrdinalIgnoreCase);
            string xmlPath = Path.Combine(gpDir, "HmiInfo.xml");
            if (!File.Exists(xmlPath)) return map;
            try
            {
                var doc = XDocument.Load(xmlPath);
                foreach (var modelEl in doc.Descendants("Model"))
                {
                    string name = (string)modelEl.Attribute("name");
                    if (string.IsNullOrWhiteSpace(name)) continue;
                    string resToken = modelEl.Descendants("Property")
                        .FirstOrDefault(p => string.Equals((string)p.Attribute("name"), "Resolution", StringComparison.OrdinalIgnoreCase))?.Value;
                    var wh = ParseResolutionToken(resToken);
                    if (wh != null) map[name] = wh;
                }
            }
            catch { }
            return map;
        }

        private static Tuple<int, int> ParseResolutionToken(string token)
        {
            if (string.IsNullOrWhiteSpace(token)) return null;
            string t = token.Trim().ToUpperInvariant();
            switch (t)
            {
                case "QVGA": return Tuple.Create(320, 240);
                case "WQVGA": return Tuple.Create(480, 272);
                case "VGA": return Tuple.Create(640, 480);
                case "WVGA": return Tuple.Create(800, 480);
                case "SVGA": return Tuple.Create(800, 600);
                case "WSVGA": return Tuple.Create(1024, 600);
                case "XGA": return Tuple.Create(1024, 768);
                case "WXGA": return Tuple.Create(1280, 800);
                case "SXGA": return Tuple.Create(1280, 1024);
                case "FWXGA": case "HD": return Tuple.Create(1366, 768);
                case "FHD": return Tuple.Create(1920, 1080);
                default:
                    if (t.Contains("X"))
                    {
                        var p = t.Split('X');
                        if (p.Length == 2 && int.TryParse(p[0], out int w) && int.TryParse(p[1], out int h))
                            return Tuple.Create(w, h);
                    }
                    return null;
            }
        }

        public static List<Dictionary<string, object>> LoadDriverCatalog(GpProContext ctx, string query = null, string maker = null, string portFilter = null, int limit = 60)
        {
            var list = new List<Dictionary<string, object>>();
            string xmlPath = Path.Combine(ctx.InstallDir, "Protocol", "DB", "PlcInfo.xml");
            if (!File.Exists(xmlPath)) return list;

            var doc = XDocument.Load(xmlPath);
            foreach (var makerEl in doc.Descendants("Maker"))
            {
                string makerName = (string)makerEl.Attribute("name") ?? "";
                if (!string.IsNullOrWhiteSpace(maker) && makerName.IndexOf(maker, StringComparison.OrdinalIgnoreCase) < 0)
                    continue;

                foreach (var drvEl in makerEl.Elements("Driver"))
                {
                    string drvName = (string)drvEl.Attribute("name") ?? "";
                    string dllName = (string)drvEl.Attribute("dllName") ?? "";
                    string version = (string)drvEl.Attribute("version") ?? "";

                    int sio = ParseXmlPropInt(drvEl, "PortSIO");
                    int tcp = ParseXmlPropInt(drvEl, "PortTCP");
                    int udp = ParseXmlPropInt(drvEl, "PortUDP");
                    int usb = ParseXmlPropInt(drvEl, "PortUSB");

                    var ports = new List<string>();
                    if (tcp > 0) ports.Add("TCP");
                    if (udp > 0) ports.Add("UDP");
                    if (sio > 0) ports.Add("COM1");
                    if (usb > 0) ports.Add("USB");

                    if (!string.IsNullOrWhiteSpace(portFilter))
                    {
                        string pf = portFilter.Trim().ToUpperInvariant();
                        bool matchPort = (pf == "TCP" && tcp > 0) || (pf == "UDP" && udp > 0) ||
                                         ((pf == "SIO" || pf == "SERIAL" || pf == "COM1") && sio > 0) ||
                                         (pf == "USB" && usb > 0) ||
                                         ((pf == "ETHERNET" || pf == "ETH") && (tcp > 0 || udp > 0));
                        if (!matchPort) continue;
                    }

                    if (!string.IsNullOrWhiteSpace(query) &&
                        makerName.IndexOf(query, StringComparison.OrdinalIgnoreCase) < 0 &&
                        drvName.IndexOf(query, StringComparison.OrdinalIgnoreCase) < 0 &&
                        dllName.IndexOf(query, StringComparison.OrdinalIgnoreCase) < 0)
                        continue;

                    int recPort = JsonUtil.ResolvePortCode(null, tcp > 0, udp > 0, sio > 0, usb > 0);
                    list.Add(new Dictionary<string, object>
                    {
                        ["maker"] = makerName,
                        ["driver"] = drvName,
                        ["dll_name"] = dllName,
                        ["version"] = version,
                        ["ports"] = ports,
                        ["recommended_port"] = JsonUtil.FormatPortName(recPort),
                        ["recommended_port_code"] = recPort,
                        ["supports_tcp"] = tcp > 0,
                        ["supports_udp"] = udp > 0,
                        ["supports_sio"] = sio > 0,
                        ["supports_usb"] = usb > 0
                    });
                    if (limit > 0 && list.Count >= limit) return list;
                }
            }
            return list;
        }

        private static int ParseXmlPropInt(XElement drvEl, string propName)
        {
            var prop = drvEl.Elements("Property").FirstOrDefault(e => string.Equals((string)e.Attribute("name"), propName, StringComparison.OrdinalIgnoreCase));
            return prop != null && int.TryParse(prop.Value, out int n) ? n : 0;
        }

        private static string TryCallString(object obj, string methodName)
        {
            try
            {
                var m = obj.GetType().GetMethods(GpProContext.All)
                    .FirstOrDefault(x => !x.IsStatic && x.Name == methodName && x.GetParameters().Length == 0 && x.ReturnType == typeof(string));
                return m?.Invoke(obj, null) as string;
            }
            catch { return null; }
        }

        private static void SetEntryAssembly(Assembly asm)
        {
            var manager = new AppDomainManager();
            typeof(AppDomainManager).GetField("m_entryAssembly", BindingFlags.Instance | BindingFlags.NonPublic)?.SetValue(manager, asm);
            AppDomain.CurrentDomain.GetType().GetField("_domainManager", BindingFlags.Instance | BindingFlags.NonPublic)?.SetValue(AppDomain.CurrentDomain, manager);
        }
    }
}
