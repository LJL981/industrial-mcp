using System.Runtime.InteropServices;
using System.Text;
using System.ComponentModel;

static class Win
{
    [DllImport("user32")] public static extern int GetDlgCtrlID(nint h);
    [DllImport("user32", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")] public static extern nint GetMsg(nint h, int msg, nint w, StringBuilder l, int flags, int timeout, out nint result);
    [DllImport("user32", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")] public static extern nint SetMsg(nint h, int msg, nint w, string l, int flags, int timeout, out nint result);
    public static string Value(nint h)
    {
        var buf = new StringBuilder(1024);
        if (GetMsg(h, 13, 1024, buf, 2, 800, out _) == 0) return "";
        return buf.ToString();
    }
    [DllImport("user32")] public static extern uint GetClipboardSequenceNumber();
    public delegate bool EnumFn(nint hwnd, nint data);
    [DllImport("user32")] public static extern bool EnumWindows(EnumFn callback, nint state);
    [DllImport("user32")] public static extern bool EnumChildWindows(nint h, EnumFn callback, nint state);
    [DllImport("user32")] public static extern uint GetWindowThreadProcessId(nint h, out int pid);
    [DllImport("user32", CharSet = CharSet.Unicode)] static extern int GetClassName(nint h, StringBuilder s, int n);
    [DllImport("user32", CharSet = CharSet.Unicode)] static extern int GetWindowText(nint h, StringBuilder s, int n);
    [DllImport("user32", CharSet = CharSet.Unicode)] public static extern nint SendMessage(nint h, int msg, nint w, nint l);
    [DllImport("user32", CharSet = CharSet.Unicode)] public static extern bool PostMessage(nint h, int msg, nint w, nint l);
    [DllImport("user32")] public static extern bool PrintWindow(nint h, nint dc, uint flags);
    [DllImport("user32")] public static extern bool GetWindowRect(nint h, out Bounds rect);
    [StructLayout(LayoutKind.Sequential)] public struct Bounds { public int Left, Top, Right, Bottom; }
    public static string Text(nint h, bool cls = false)
    {
        var s = new StringBuilder(1024);
        if (cls) GetClassName(h, s, s.Capacity); else GetWindowText(h, s, s.Capacity);
        return s.ToString();
    }
    public static List<nint> Windows(int pid, nint parent = 0)
    {
        List<nint> list = [];
        bool Callback(nint h, nint _) { GetWindowThreadProcessId(h, out int owner); if (owner == pid) list.Add(h); return true; }
        if (parent == 0) EnumWindows(Callback, 0); else EnumChildWindows(parent, Callback, 0);
        return list;
    }

    [DllImport("user32", CharSet = CharSet.Unicode, SetLastError = true)] static extern nint CreateWindowStation(string name, int flags, uint access, nint security);
    [DllImport("user32", SetLastError = true)] static extern bool SetProcessWindowStation(nint h);
    [DllImport("user32", CharSet = CharSet.Unicode, SetLastError = true)] static extern nint CreateDesktop(string name, nint device, nint mode, int flags, uint access, nint security);
    [DllImport("user32", SetLastError = true)] static extern bool SetThreadDesktop(nint h);
    [DllImport("user32")] static extern nint GetProcessWindowStation();
    [DllImport("user32")] static extern nint GetThreadDesktop(uint id);
    [DllImport("kernel32")] static extern uint GetCurrentThreadId();
    [DllImport("user32", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool GetUserObjectInformation(nint h, int index, StringBuilder s, int size, out int n);
    static void Require(bool ok) { if (!ok) throw new Win32Exception(Marshal.GetLastWin32Error()); }
    static string Name(nint h)
    {
        var s = new StringBuilder(256); Require(GetUserObjectInformation(h, 2, s, 512, out _)); return s.ToString();
    }
    // Only called in the disposable child, before creating windows or initializing UIA.
    [DllImport("user32", EntryPoint = "IsWindowVisible")] static extern bool IsVisible(nint h);
    [DllImport("user32", EntryPoint = "GetWindowLongW")] static extern int Style(nint h,int index);
    [DllImport("user32")] public static extern bool ShowWindowAsync(nint h,int command);
    static bool privateStation;
    public static bool PrivateStation => privateStation;
    public static bool Visible(nint h) => privateStation ? (Style(h,-16) & 0x10000000)!=0 : IsVisible(h);
    [DllImport("user32", EntryPoint = "IsWindowEnabled")] public static extern bool Enabled(nint h);
    public static string Isolate(bool interactive)
    {
        var name = "KVA_" + Guid.NewGuid().ToString("N");
        if (!interactive)
        {
            var station = CreateWindowStation(name, 0, 0x02000000, 0);
            Require(station != 0); Require(SetProcessWindowStation(station));
            var desk = CreateDesktop("Work", 0, 0, 0, 0x02000000, 0);
            Require(desk != 0); Require(SetThreadDesktop(desk));
            if (Name(GetProcessWindowStation()) != name || Name(GetThreadDesktop(GetCurrentThreadId())) != "Work")
                throw new IOException("窗口站核验失败");
            privateStation=true;
            return name + @"\Work";
        }
        if (!Name(GetProcessWindowStation()).Equals("WinSta0", StringComparison.OrdinalIgnoreCase))
            throw new IOException("未找到可用的交互窗口站");
        var desktop = CreateDesktop(name, 0, 0, 0, 0x02000000, 0);
        Require(desktop != 0); Require(SetThreadDesktop(desktop));
        if (Name(GetThreadDesktop(GetCurrentThreadId())) != name) throw new IOException("隔离桌面核验失败");
        return @"WinSta0\" + name;
    }
    [DllImport("kernel32", SetLastError = true)] static extern bool QueryInformationJobObject(nint h, int type, out uint data, int size, out int len);
    [DllImport("kernel32", SetLastError = true)] static extern bool IsProcessInJob(nint proc, nint job, out bool yes);
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct Startup
    {
        public int cb;
        public string? reserved, desktop, title;
        public int x, y, w, h, charsX, charsY, fill, flags;
        public short show, bytes;
        public nint data, input, output, error;
    }
    [StructLayout(LayoutKind.Sequential)] struct Proc { public nint process, thread; public int pid, tid; }
    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CreateProcess(string exe, StringBuilder command, nint pa, nint ta, bool inherit, int flags, nint env, string cwd, ref Startup startup, out Proc proc);
    [DllImport("kernel32", SetLastError = true)] static extern nint CreateJobObject(nint attr, string? name);
    [DllImport("kernel32", SetLastError = true)] static extern bool SetInformationJobObject(nint job, int type, byte[] data, int len);
    [DllImport("kernel32", SetLastError = true)] static extern bool AssignProcessToJobObject(nint job, nint process);
    [DllImport("kernel32", SetLastError = true)] static extern uint ResumeThread(nint thread);
    [DllImport("kernel32")] static extern bool GetExitCodeProcess(nint h, out uint code);
    [DllImport("kernel32")] static extern bool TerminateProcess(nint process, int code);
    [DllImport("kernel32")] static extern bool CloseHandle(nint handle);
    [DllImport("kernel32")] static extern int WaitForSingleObject(nint h, int ms);

    public sealed class Editor : IDisposable
    {
        nint job, process;
        public int Pid { get; }
        const uint deny = 0x46; // READCLIPBOARD | WRITECLIPBOARD | DESKTOP
        public uint Verify()
        {
            Require(IsProcessInJob(process, job, out var inside));
            Require(QueryInformationJobObject(job, 4, out var flags, 4, out var len));
            if (!inside || flags != deny || len != 4) throw new IOException("作业隔离未生效");
            return flags;
        }
        public void VerifyWindow(nint h, string desktop)
        {
            uint thread = GetWindowThreadProcessId(h, out var pid);
            if (thread == 0 || pid != Pid || Name(GetThreadDesktop(thread)) != desktop.Split((char)92)[1])
                throw new IOException("编辑器不在任务桌面");
            Verify();
        }
        public uint ExitCode { get { GetExitCodeProcess(process, out var code); return code; } }
        public bool Done(int ms = 0) => WaitForSingleObject(process, ms) == 0;
        public Editor(string exe, string path, string desktop)
        {
            if (!Environment.Is64BitProcess) throw new PlatformNotSupportedException("需要 x64");
            job = CreateJobObject(0, null); Require(job != 0);
            try
            {
                // JOBOBJECT_EXTENDED_LIMIT_INFORMATION on x64, kill on final handle close.
                var limits = new byte[144]; BitConverter.GetBytes(0x2000).CopyTo(limits, 16);
                Require(SetInformationJobObject(job, 9, limits, limits.Length));
                var si = new Startup { cb = Marshal.SizeOf<Startup>(), desktop = desktop };
                Require(CreateProcess(exe, new StringBuilder($"\"{exe}\" \"{path}\""), 0, 0, false, 4, 0, Path.GetDirectoryName(exe)!, ref si, out var pi));
                process = pi.process; Pid = pi.pid;
                try
                {
                    Require(SetInformationJobObject(job, 4, BitConverter.GetBytes(deny), 4));
                    Require(AssignProcessToJobObject(job, process));
                    Verify();
                    Require(ResumeThread(pi.thread) != uint.MaxValue);
                }
                catch { TerminateProcess(process, 1); throw; }
                finally { CloseHandle(pi.thread); }
            }
            catch { Dispose(); throw; }
        }
        public void Dispose()
        {
            if (job != 0) { CloseHandle(job); job = 0; }
            if (process != 0) { Done(2000); CloseHandle(process); process = 0; }
        }
    }
}
