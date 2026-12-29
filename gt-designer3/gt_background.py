"""Run one GT Designer task on a private Windows station and desktop.

The MCP host never changes its own station. A short-lived launcher creates
the window station, whose clipboard is separate from the user's WinSta0.
"""
from contextlib import contextmanager
import ctypes
import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

import win32api as api
import win32con as wc
import win32event as event
import win32job as job
import win32process as proc
import win32service as ws

VERSION = '0.10.28'
HERE = Path(__file__).resolve()
TIMEOUT = 180
JOB_LOCK = r'Local\GTDesigner3_MCP_061'
# Every worker uses a private station. Only the following operations and
# explicit copy stages may use that station's own clipboard.
STATION_TASKS = frozenset({'gt_convert','gt_gtx_comments','gt_gtx_compare','gt_gtx_edit','gt_gtx_duplicate',
                           'gt_gtx_batch_layout','gt_gtx_patch','gt_design_preview','gt_visual_edit'})
UI_LIMITS = job.JOB_OBJECT_UILIMIT_READCLIPBOARD | job.JOB_OBJECT_UILIMIT_WRITECLIPBOARD
# Restrict use of windows belonging to other processes and changing desktop-wide settings.
# The child must still be able to create its own station and desktop.
UI_SHIELD = (job.JOB_OBJECT_UILIMIT_HANDLES | job.JOB_OBJECT_UILIMIT_SYSTEMPARAMETERS |
             job.JOB_OBJECT_UILIMIT_DISPLAYSETTINGS | job.JOB_OBJECT_UILIMIT_EXITWINDOWS)
POLICY = 'private_station_only'
OFFLINE_REVIEW = HERE.with_name('OFFLINE_ONLY').exists()
# This supervisor cannot dispatch another editor after an unexplained interaction.
_suspension = None


def isolation_suspension():
    return _suspension


def _record_stop(monitor):
    global _suspension
    if not _suspension and monitor is not None:
        if monitor.stop:
            _suspension=monitor.stop["reason"]
        elif monitor.drained is False:
            _suspension="job_not_drained"


class IsolationError(RuntimeError):
    """Isolation could not be established. Never retry on the interactive station."""


class BackgroundBusy(RuntimeError):
    """The worker did not acquire the semaphore and never dispatched a job."""


class EditorStartTimeout(TimeoutError):
    """Only the two startup waits may signal this error, never editing or saving."""
    phases = {"window": "工程窗口", "report_panel": "检查面板"}

    waits = frozenset(("file_owner", "main_window", "project_title", "window_enabled", "active_page"))

    def __init__(self, phase, wait=None, elapsed_ms=None, polls=None):
        self.startup_stats={k:v for k,v in dict(elapsed_ms=elapsed_ms,polls=polls).items() if type(v) is int and v>=0}
        self.editor_start_phase = phase
        self.startup_wait = wait if phase == "window" and wait in self.waits else None
        super().__init__(f"隔离编辑器启动超时，未等到{self.phases[phase]}就绪")


class IsolationCleanupError(RuntimeError):
    def __init__(self, count):
        self.remaining = count
        super().__init__(f"隔离任务仍报告 {count} 个进程未退出，停止发布和恢复")


def location():
    return (ws.GetUserObjectInformation(ws.GetProcessWindowStation(), 2),
            ws.GetUserObjectInformation(ws.GetThreadDesktop(api.GetCurrentThreadId()), 2))


def _job_limits(tag, process=None):
    handle = job.OpenJobObject(job.JOB_OBJECT_QUERY,False,tag+'_job')
    try:
        if not job.IsProcessInJob(api.GetCurrentProcess() if process is None else process,handle):
            raise IsolationError("进程不属于本次隔离作业")
        flags=job.QueryInformationJobObject(handle,job.JobObjectBasicUIRestrictions)['UIRestrictionsClass']
        if flags & UI_SHIELD != UI_SHIELD:
            raise IsolationError("作业缺少跨窗口句柄或系统设置保护")
        return flags
    finally:
        handle.Close()


def station_visible():
    # UOI_FLAGS -> USEROBJECTFLAGS: BOOL, BOOL, DWORD. WSF_VISIBLE is bit 0.
    flags=(ctypes.c_uint32 * 3)()
    length=ctypes.c_ulong()
    station=ws.GetProcessWindowStation()
    if not ctypes.windll.user32.GetUserObjectInformationW(ctypes.c_void_p(int(station)),
            1,ctypes.byref(flags),ctypes.sizeof(flags),ctypes.byref(length)) or length.value!=ctypes.sizeof(flags):
        raise IsolationError("无法确认窗口站是否交互可见")
    return bool(flags[2] & 1)


def receives_input():
    desktop=ws.GetThreadDesktop(api.GetCurrentThreadId())
    active=ctypes.c_int()
    length=ctypes.c_ulong()
    if not ctypes.windll.user32.GetUserObjectInformationW(ctypes.c_void_p(int(desktop)),
            6,ctypes.byref(active),ctypes.sizeof(active),ctypes.byref(length)) or length.value!=ctypes.sizeof(active):
        raise IsolationError("无法确认桌面输入状态")
    return bool(active.value)


def non_input_desktop():
    if receives_input():
        raise IsolationError("隔离桌面正在接收交互输入，已停止")
    return True


def session_state():
    import win32ts
    return tuple(win32ts.WTSQuerySessionInformation(None,win32ts.WTS_CURRENT_SESSION,k)
                 for k in (win32ts.WTSConnectState,win32ts.WTSClientProtocolType))


def offline_only():
    return OFFLINE_REVIEW or os.environ.get("GT_MCP_OFFLINE_ONLY","").strip().lower() not in ("","0","false","no","off")


def supervisor_session(previous=None):
    """A locked or secure desktop can still report WTSActive on the parent."""
    if isolation_suspension():
        raise IsolationError("当前服务已因交互监测异常或回收失败暂停原厂任务，保留现场，禁止重试")
    if offline_only():
        raise IsolationError("纯离线模式已启用，禁止启动原厂任务")
    current=session_state()
    if current[0]!=0 or (station_visible() and not receives_input()):
        raise IsolationError("当前会话或输入桌面不可用，已停止原厂任务，不切换桌面")
    if previous is not None and previous!=current:
        raise IsolationError("会话状态或远程协议发生变化，已停止且不发布")
    return current


def session_readiness():
    try:
        supervisor_session()
        _sample_input()
        return True
    except (IsolationError,api.error,OSError):
        return False


class _ThreadInfo(ctypes.Structure):
    from ctypes import wintypes as wt
    _fields_=[("size",wt.DWORD),("flags",wt.DWORD),("active",wt.HWND),("focus",wt.HWND),
              ("capture",wt.HWND),("menu",wt.HWND),("move",wt.HWND),("caret",wt.HWND),("rect",wt.RECT)]


class _ProcessList(ctypes.Structure):
    _fields_=[("assigned",ctypes.c_uint32),("count",ctypes.c_uint32),
              ("pids",ctypes.c_size_t*256)]


def _members(handle):
    # JobObjectBasicProcessIdList. Query only this job, never open another application.
    info=_ProcessList()
    ok=ctypes.windll.kernel32.QueryInformationJobObject(
        ctypes.c_void_p(int(handle)),3,ctypes.byref(info),ctypes.sizeof(info),None)
    if not ok or info.count>len(info.pids) or info.assigned!=info.count:
        raise IsolationError("无法完整核验隔离作业成员")
    return set(info.pids[:info.count])


def _sample_input():
    """Observe the supervisor's own desktop. Never save user content, coordinates or handles."""
    import win32gui,win32clipboard
    from ctypes import wintypes as wt
    tick=api.GetLastInputInfo()
    clip=wt.RECT()
    info=_ThreadInfo()
    info.size=ctypes.sizeof(info)
    if (not ctypes.windll.user32.GetGUIThreadInfo(0,ctypes.byref(info)) or
            not ctypes.windll.user32.GetClipCursor(ctypes.byref(clip))):
        raise IsolationError("无法监测用户输入桌面，已停止原厂任务")
    def owner(h):
        if not h:return 0
        try:
            return proc.GetWindowThreadProcessId(h)[1]
        except api.error as exc:
            raise IsolationError("输入窗口归属未确认，已停止") from exc
    fg=win32gui.GetForegroundWindow()
    return (tick,dict(foreground=fg,capture=info.capture,cursor=api.GetCursorPos(),
                      clip=(clip.left,clip.top,clip.right,clip.bottom),
                      clipboard=win32clipboard.GetClipboardSequenceNumber()),
            (owner(fg),owner(info.capture)),api.GetLastInputInfo())


class InputGuard:
    """Fail closed if a child reaches foreground/capture, even during user input."""
    def __init__(self):
        self.samples=0
        self.handle=None
        self.previous=None
        self.started=time.monotonic()
        self.last_ms=None
        self.first_ms=None
        self.max_gap_ms=0
        self.last_input_interval_ms=None
        self.input_intervals=0
        self.split_samples=0
        self.stop=None
        self.shield_verified=False
        self.launcher_started=False
        self.drained=None

    def report(self):
        coverage="no_samples" if not self.samples else "baseline_only" if self.samples==1 else (
            "input_observed" if self.input_intervals or self.split_samples else "no_input_observed")
        return dict(input_samples=self.samples,coverage=coverage,first_sample_ms=self.first_ms,
                    last_sample_ms=self.last_ms,max_gap_ms=self.max_gap_ms,input_intervals=self.input_intervals,
                    split_samples=self.split_samples,first_anomaly=self.stop,
                    window_guard_verified=self.shield_verified,launcher_started=self.launcher_started,
                    job_drained=self.drained)

    def _fail(self,reason,now_ms,**details):
        if self.stop is None:
            self.stop=dict(reason=reason,at_ms=now_ms,**details)

    def attach(self,handle):
        self.handle=handle
        self.sample()

    def sample(self):
        if self.handle is None:raise IsolationError("隔离作业未绑定输入监测")
        ms=round((time.monotonic()-self.started)*1000)
        try:
            now=_sample_input()
            members=_members(self.handle)
        except (IsolationError,api.error,OSError) as exc:
            self._fail("sample_unavailable",ms)
            raise IsolationError("输入或作业归属采样不可用，已停止") from exc
        previous=self.previous
        if self.first_ms is None:
            self.first_ms=ms
        if self.last_ms is not None:
            self.max_gap_ms=max(self.max_gap_ms,ms-self.last_ms)
        self.last_ms=ms
        self.samples+=1
        self.split_samples+=int(now[0]!=now[3])
        observed=previous is not None and previous[0]!=now[3]
        self.input_intervals+=int(observed)
        if observed:self.last_input_interval_ms=ms
        owners=[name for name,pid in zip(("foreground","capture"),now[2]) if pid in members]
        if owners:
            self._fail("job_window",ms,owned=owners,concurrent_input=observed or now[0]!=now[3])
            raise IsolationError("隔离进程触及前台或捕获鼠标，未发布")
        if previous and not observed:
            changed=[key for key,value in now[1].items() if previous[1][key]!=value]
            if changed:
                detail=dict(last_input_interval_age_ms=None if self.last_input_interval_ms is None
                            else ms-self.last_input_interval_ms)
                if "cursor" in changed:
                    detail["cursor_delta"]=[a-b for a,b in zip(now[1]["cursor"],previous[1]["cursor"])]
                self._fail("unattributed_change",ms,changed=changed,concurrent_input=False,**detail)
                raise IsolationError("未记录同期输入，桌面状态改变，来源未确定，已停止："+",".join(changed))
        self.previous=now


def require_private(clipboard=False, *, blocked=False):
    station, desktop = location()
    tag = os.environ.get('GT_MCP_STATION','')
    if (not re.fullmatch(r'GTMCP_[0-9a-f]{32}',tag)
            or (station,desktop)!=(tag,'Work') or station_visible() or not non_input_desktop()):
        raise IsolationError('需要不可见的独立窗口站和非输入桌面，禁止 WinSta0')
    limits = _job_limits(tag)
    if (clipboard and limits & UI_LIMITS) or (blocked and limits & UI_LIMITS != UI_LIMITS):
        raise IsolationError('隔离作业剪贴板权限不匹配')
    return tag


class _Child:
    def __init__(self, handle, pid, args):
        self.handle, self.pid, self.args = handle, pid, args

    def poll(self):
        if event.WaitForSingleObject(self.handle,0)==wc.WAIT_TIMEOUT:
            return None
        return proc.GetExitCodeProcess(self.handle)

    def wait(self, timeout):
        if event.WaitForSingleObject(self.handle,int(timeout*1000))!=wc.WAIT_OBJECT_0:
            raise subprocess.TimeoutExpired(self.args,timeout)
        return proc.GetExitCodeProcess(self.handle)


def start_editor(executable, *params):
    """Pin even the vendor startup program to the verified private desktop."""
    tag = require_private()
    if offline_only() and not (str(executable)==sys.executable and
            tuple(params[:5])==('-B','-X','utf8',HERE,'probe_child')):
        raise IsolationError("纯离线模式禁止启动编辑器")
    args = [str(executable), *map(str, params)]
    si = proc.STARTUPINFO()
    si.dwFlags |= 0x80  # STARTF_FORCEOFFFEEDBACK: never request the system busy cursor.
    si.lpDesktop = tag + r'\Work'
    handle,thread,pid,_ = proc.CreateProcess(args[0],subprocess.list2cmdline(args),
        None,None,False,wc.CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW,
        None,str(Path(executable).parent),si)
    try:
        _job_limits(tag,handle)
        require_private()
        proc.ResumeThread(thread)
        from gt_build_trace import editor_started
        editor_started()
        return _Child(handle,pid,args)
    except BaseException:
        api.TerminateProcess(handle,1)
        handle.Close()
        raise
    finally:
        thread.Close()


def check_editor_window(hwnd, pid):
    # The GOT2000 launcher may spawn another process. Never trust only a title,
    # main window handle or file lock for the eventual editor.
    tag=require_private()
    tid,owner=proc.GetWindowThreadProcessId(hwnd)
    if owner!=pid or ws.GetUserObjectInformation(ws.GetThreadDesktop(tid),2)!='Work':
        raise IsolationError('编辑器窗口不在隔离桌面内')
    process=api.OpenProcess(wc.PROCESS_QUERY_INFORMATION,False,owner)
    try:
        _job_limits(tag,process)
    finally:
        process.Close()


def _spawn(folder, mode, tag, desktop=None, suspended=False):
    si = proc.STARTUPINFO()
    si.dwFlags |= 0x80  # STARTF_FORCEOFFFEEDBACK: never request the system busy cursor.
    if desktop:
        si.lpDesktop = desktop
    args = [sys.executable, '-B', '-X', 'utf8', str(HERE), mode, str(folder), tag]
    flags = subprocess.CREATE_NO_WINDOW | (wc.CREATE_SUSPENDED if suspended else 0)
    return proc.CreateProcess(sys.executable, subprocess.list2cmdline(args), None, None,
                              False, flags, None, None, si)[:2]


def _launch(folder, tag):
    original = ws.GetProcessWindowStation()
    station = ws.CreateWindowStation(tag, 0, wc.MAXIMUM_ALLOWED, None)
    try:
        station.SetProcessWindowStation()
        try:
            desktop = ws.CreateDesktop('Work', 0, wc.MAXIMUM_ALLOWED, None)
        finally:
            original.SetProcessWindowStation()
        try:
            handle, thread = _spawn(folder, 'work', tag, tag + r'\Work')
            thread.Close()
            try:
                event.WaitForSingleObject(handle, event.INFINITE)
                if proc.GetExitCodeProcess(handle):
                    raise RuntimeError('独立桌面进程异常退出')
            finally:
                handle.Close()
        finally:
            desktop.CloseDesktop()
    finally:
        station.CloseWindowStation()


@contextmanager
def desktop_marker():
    """Keep a hidden top-level window on an otherwise empty station for EnumWindows."""
    import win32gui
    require_private()
    marker=win32gui.CreateWindow('STATIC','GT Designer MCP',0,0,0,1,1,0,0,0,None)
    try:
        check_editor_window(marker,api.GetCurrentProcessId())
        seen=[]
        def inspect(hwnd,_):
            if hwnd==marker:seen.append(hwnd)
            return True
        win32gui.EnumWindows(inspect,None)
        if seen!=[marker] or win32gui.IsWindowVisible(marker):
            raise IsolationError("未确认独立窗口站的隐藏标记窗口")
        yield
    finally:
        win32gui.DestroyWindow(marker)


def _worker(folder, tag):
    if location() != (tag,'Work'):
        raise IsolationError('独立窗口站初始化失败，未启动编辑器')
    os.environ['GT_MCP_STATION'] = tag
    os.environ['GT_MCP_JOURNAL'] = str(folder/'mru.jsonl')
    os.environ['TEMP'] = os.environ['TMP'] = str(folder)
    import tempfile
    tempfile.tempdir = str(folder)
    require_private()
    call = json.loads((folder/'in.json').read_text('utf8'))
    require_private(clipboard=call["clipboard"],blocked=not call["clipboard"])
    with desktop_marker():
        if call.get("tool")=="isolation_probe":
            _probe_worker(folder,tag,call["clipboard"])
            return
        if call["tool"]=="gt_build":
            import gt_build_trace
            gt_build_trace.begin()
        from pydantic import validate_call
        from server import _handlers
        if call.get("asset_check"):
            from gt_native87 import read_build_assets as action
        elif call.get("build_stage")=="prepare":
            from gt_builder import prepare_pages as action
        elif call.get("build_stage")=="copy":
            from gt_builder import duplicate_pages as action
        elif call['tool']=='gt_build':
            from gt_builder import build as action
        elif call['tool']=='gt_network_read':
            from gt_native87 import inspect_network as action
        elif call['tool']=='gt_convert':
            from gt_migration import convert as action
        elif call['tool']=='gt_visual_edit':
            from gt_visual import apply as action
        elif call['tool']=='gt_gty_patch':
            if call.get("capture"):
                from gt_gty import capture_candidate as action
            else:
                from gt_gty import apply as action
        else:
            action = _handlers[call['tool']]
        if call.get("editing") and call["tool"] in ("gt_gtx_patch","gt_visual_edit"):
            if call["tool"]=="gt_visual_edit" and "width" in call["params"]:
                from gt_maintenance import edit as action
            else:
                from gt_inplace import edit as action
        else:
            require_private(clipboard=call['tool'] in STATION_TASKS or call.get('capture',False))
        station,desktop=location()
        before=session_state()
        result = validate_call(action)(**call['params'])
        require_private()
        if (station,desktop)!=location() or before!=session_state():
            raise RuntimeError('隔离会话发生变化，未发布输出')
        if call["tool"]=="gt_build":
            gt_build_trace.phase("worker_done")
        result["isolation"]=dict(station=station,desktop=desktop,session_state=before[0],
                policy=POLICY,station_visible=False,input_desktop=False,job_verified=True,
                private_clipboard=call["clipboard"],
                protocol=before[1],non_interactive=True,foreground_fallback=False)
        (folder/'out.json').write_text(json.dumps({'result':result},ensure_ascii=False),encoding='utf8')


def _drain_job(handle):
    """Check only processes in this private job, never a user's editor."""
    def active():
        return job.QueryInformationJobObject(handle, job.JobObjectBasicAccountingInformation)["ActiveProcesses"]
    if active():
        job.TerminateJobObject(handle, 1)
        deadline = time.monotonic() + 3
        while count := active():
            if time.monotonic() >= deadline:
                raise IsolationCleanupError(count)
            time.sleep(.04)


@contextmanager
def _job(folder, allow_private_clipboard, *, monitor=None):
    if isolation_suspension():
        raise IsolationError("当前服务的原厂操作已暂停")
    tag = 'GTMCP_' + uuid4().hex
    handle = job.CreateJobObject(None,tag+'_job')
    try:
        info = job.QueryInformationJobObject(handle,job.JobObjectExtendedLimitInformation)
        info['BasicLimitInformation']['LimitFlags'] |= job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        job.SetInformationJobObject(handle,job.JobObjectExtendedLimitInformation,info)
        flags = ctypes.c_ulong(UI_SHIELD | (0 if allow_private_clipboard else UI_LIMITS))
        if not ctypes.windll.kernel32.SetInformationJobObject(
                ctypes.c_void_p(int(handle)),job.JobObjectBasicUIRestrictions,ctypes.byref(flags),4):
            raise IsolationError("无法设置隔离作业的窗口与系统限制")
        if job.QueryInformationJobObject(handle,job.JobObjectBasicUIRestrictions)['UIRestrictionsClass']!=flags.value:
            raise IsolationError("隔离作业的窗口保护回读不一致")
        if monitor is not None:
            monitor.shield_verified=True
        process, thread = _spawn(folder,'launch',tag,suspended=True)
        try:
            try:
                job.AssignProcessToJobObject(handle,process)
                if monitor is not None:
                    monitor.attach(handle)
                proc.ResumeThread(thread)
                if monitor is not None:
                    monitor.launcher_started=True
            except BaseException:
                api.TerminateProcess(process,1)
                raise
            finally:
                thread.Close()
            yield process
        finally:
            process.Close()
    finally:
        # Wait for private file locks to drain before removing the staging area.
        try:
            if monitor is not None:
                monitor.drained=False
            _drain_job(handle)
            if monitor is not None:
                monitor.drained=True
                # Include cleanup in the observation period. Never mask an earlier input stop.
                if monitor.handle is not None and monitor.stop is None and sys.exc_info()[0] is None:
                    monitor.sample()
        finally:
            _record_stop(monitor)
            handle.Close()


@contextmanager
def _workspace(**kwargs):
    # Some GT builds release their project lock just after process exit.
    with TemporaryDirectory(ignore_cleanup_errors=True,**kwargs) as name:
        root = Path(name)
        try:
            yield root
        finally:
            for delay in (0,.1,.3,.6):
                if not root.exists():
                    break
                time.sleep(delay)
                try:
                    shutil.rmtree(root)
                except OSError:
                    continue
                break


def _probe_worker(folder,tag,clipboard):
    """Use a Python interpreter in place of Designer. No clipboard or input access."""
    require_private(clipboard=clipboard,blocked=not clipboard)
    import active_gt
    if active_gt.windows(folder):
        raise IsolationError("新隔离窗口站发现意外编辑器")
    child=start_editor(sys.executable,'-B','-X','utf8',HERE,'probe_child',folder,tag)
    if child.wait(8)!=0:
        raise IsolationError("隔离探针子进程异常退出")
    detail=json.loads((folder/'child.json').read_bytes())
    if not detail.get("ok") or detail.get("location")!=[tag,"Work"]:
        raise IsolationError("隔离探针子进程所在窗口站不符")
    require_private()
    (folder/'out.json').write_text(json.dumps(dict(ok=True,policy=POLICY,
        station=tag,desktop="Work",station_visible=False,input_desktop=False,
        private_clipboard=clipboard,child_verified=True,window_enumeration=True,editor_started=False)),encoding="utf8")


def isolation_probe():
    """Exercise the OS boundaries without starting an editor or creating a visible window."""
    checks=[]
    for clipboard in (False,True):
        with _workspace(prefix="GTprobe_") as folder:
            (folder/'in.json').write_text(json.dumps(dict(tool="isolation_probe",clipboard=clipboard)),"utf8")
            monitor=InputGuard()
            with _job(folder,clipboard,monitor=monitor) as process:
                deadline=time.monotonic()+15
                while event.WaitForSingleObject(process,50)==wc.WAIT_TIMEOUT:
                    monitor.sample()
                    if time.monotonic()>=deadline:
                        raise IsolationError("隔离探针超时")
                monitor.sample()
                if proc.GetExitCodeProcess(process):
                    raise IsolationError("隔离探针未完成")
            result=json.loads((folder/'out.json').read_bytes())
            if not result.get("ok"):
                raise IsolationError(result.get("error","隔离验证失败"))
            result.update(job_drained=True,input_samples=monitor.samples,monitor=monitor.report())
            checks.append(result)
    return dict(ok=True,checks=checks,editor_started=False)


def check_proof(proof,clipboard):
    if (not isinstance(proof,dict) or proof.get("policy")!=POLICY
            or not re.fullmatch("GTMCP_[0-9a-f]{32}",proof.get("station",""))
            or proof.get("desktop")!="Work" or proof.get("station_visible") is not False
            or proof.get("input_desktop") is not False or proof.get("job_verified") is not True
            or proof.get("foreground_fallback") is not False or proof.get("private_clipboard") is not clipboard):
        raise IsolationError("缺少本次独立窗口站的隔离证据，未发布")


def _repair_recent(folder):
    from gt_recent import restore
    journal = folder/'mru.jsonl'
    if journal.exists():
        for line in reversed(journal.read_text('utf8').splitlines()):
            try:
                path,series,previous = json.loads(line)
                restore(path,series,{key:tuple(value) for key,value in previous.items()})
            except (OSError,ValueError):
                continue


def _publish(data, temporary, final):
    if not temporary.exists():
        raise RuntimeError('后台任务未生成预期文件')
    for key in ('output','check','export'):
        if isinstance(data.get(key),str) and data[key]:
            path = Path(data[key])
            if path.is_relative_to(temporary):
                data[key] = str(final/path.relative_to(temporary))
    # On Windows rename is atomic and refuses an existing destination.
    temporary.rename(final)


def _publish_blocked_check(folder, result, params, call_id):
    """Publish a host-owned report only after the isolated job has exited."""
    import csv
    import re
    from gt_context import Store, digest
    from gt_preflight import check_summary
    from pydantic_core import to_jsonable_python

    expected = result.pop("_blocked_check_sha256", None)
    if (result.get("ready") is not False or result.get("dry_run") is not True
            or not any(b.get("code") == "CHECK_BLOCKED" for b in result.get("blockers", []))):
        return
    source = result["source_sha256"]
    if source != params["expected_sha256"].lower() or digest(Path(params["path"])) != source:
        raise RuntimeError("预检期间源工程版本已变化，未发布检查表")
    result["check_evidence"] = dict(available=False, reason="原厂检查表不完整或未能保存，保持阻断")
    if not expected or not re.fullmatch("[0-9a-f]{32}", call_id):
        return
    try:
        handoff = folder/"preflight_check.csv"
        if (handoff.is_symlink() or not handoff.is_file()
                or not 0 < handoff.stat().st_size <= 48*1024**2):
            return
        root = Store().root/"preflight"
        if any(p.is_symlink() or p.is_junction() for p in (root.parent.parent,root.parent,root)):
            return
        root.mkdir(parents=True, exist_ok=True)
        final = root/call_id
        if final.exists() or final.is_symlink() or final.is_junction():
            return
        targets = {c["screen"] for c in to_jsonable_python(params["changes"])}
        with _workspace(dir=root, prefix=".GTcheck_") as stage:
            bundle = stage/"report"
            bundle.mkdir()
            report = bundle/"check.csv"
            report.write_bytes(handoff.read_bytes())
            if digest(report) != expected:
                return
            summary = check_summary(report, result["checks"], targets)
            summary.update(source_sha256=source, sha256=expected)
            manifest = dict(summary, call_id=call_id, csv=report.name, targets=sorted(targets))
            (bundle/"summary.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf8")
            _publish({}, bundle, final)
        result["check_evidence"] = dict(summary, available=True, csv=str(final/"check.csv"),
                                         summary_file=str(final/"summary.json"))
    except (OSError, ValueError, IndexError, csv.Error):
        # Keep the original CHECK_BLOCKED verdict even when report storage is unavailable.
        return


def register_output(result, final):
    """Return a verified reference for either a standalone project or a directory bundle."""
    from gt_context import Store
    output = final / result["project"] if final.is_dir() else final
    if final.is_dir() and output.parent != final:
        raise ValueError("输出工程须位于发布目录")
    result["project_file"] = str(output)
    try:
        info = Store().info(output)
    except (OSError, ValueError):
        # Publication already succeeded. Do not ask an agent to repeat a write.
        result.update(registration_pending=True, next_tool="gt_project_info",
                      next_args={"path": str(output)}, hint="工程文件已发布，按路径取副本标识，勿重复写入")
        return
    if info["sha256"] != result["sha256"]:
        raise ValueError("已发布的副本版本发生变化，停止复核")
    result["output_project_id"] = info["project_id"]


async def execute(tool, params, timeout=None, progress=None, cancelled=None):
    if tool=="gt_build":
        trace=dict(stage="preflight",workers=[],published=False)
        try:
            return await _execute(tool,params,timeout,progress,cancelled,trace)
        except Exception as exc:
            dirs=trace.pop("_dirs",[])
            trace["temporary_cleanup"]="not_created" if not dirs else (
                "residual" if any(d.exists() for d in dirs) else "removed")
            exc.build_trace=trace
            raise
    if tool != "gt_gtx_patch":
        return await _execute(tool, params, timeout, progress, cancelled, None)
    trace = dict(call_id=uuid4().hex, stage="preflight")
    start = time.monotonic()
    try:
        result = await _execute(tool, params, timeout, progress, cancelled, trace)
    except Exception as exc:
        trace["elapsed_ms"] = round((time.monotonic()-start)*1000)
        exc.patch_trace = trace
        raise
    result.update(call_id=trace["call_id"], ok=True)
    return result


@contextmanager
def _observe(folder, trace):
    trace["stage"] = "worker"
    try:
        yield
    except Exception:
        if trace["stage"] == "worker":
            try:
                from gt_diagnostics import PATCH_STAGES
                data = json.loads((folder/"phase.json").read_text("utf8"))
                if isinstance(data, dict) and data.get("stage") in PATCH_STAGES:
                    trace["stage"] = data["stage"]
                    times = data.get("phase_ms")
                    if isinstance(times, dict):
                        trace["phase_ms"] = {k:v for k,v in times.items()
                                             if k in PATCH_STAGES and type(v) is int and v >= 0}
            except (OSError, ValueError, TypeError):
                pass
        raise


async def _execute(tool, params, timeout, progress, cancelled, trace):
    import anyio
    from contextlib import ExitStack
    from pydantic_core import to_jsonable_python
    from native_gt import digest
    import active_gt
    params = dict(params)
    if tool=="gt_build":
        # Background route must reject an uncompiled/unsupported plan before
        # allocating a stage or opening an editor, even for internal callers.
        from gt_builder import Plan,compile_plan,requires_fresh_build
        from gt_contracts import native_constraints
        if {"comparison","samples","before_save_export","object_export","screen_export","evidence_receipt"} & params.keys():
            raise ValueError("只读对照参数不能传给构建后台")
        plan=compile_plan(Plan.model_validate(params["plan"]))
        if requires_fresh_build(plan) and (params.get("resume") or params.get("seed")):
            raise ValueError("建页、模板、控制字或格式构建不允许恢复或导入阶段文件")
        limits=native_constraints(plan)
        if limits:
            raise ValueError(f"当前隔离适配未通过 {limits[0]}")
        params["plan"]=plan
    if timeout is None:
        timeout = TIMEOUT
        if tool in ('gt_gtx_batch_layout','gt_visual_edit'):
            timeout += 10+(6 if tool=="gt_visual_edit" else 2)*min(len(params.get('changes',[])),160)
            if params.get("previews"):
                timeout += 6*min(len(params.get("changes",[])),64)
        if tool in ('gt_gtx_patch','gt_gty_patch'):
            timeout += 6*min(len(params.get("changes",[])),64)
        if tool=='gt_design_preview':
            timeout += 6*min(len(params.get('screens') or []) or 64,64)
    if tool not in ('gt_gtx_compare','gt_build'):
        params['path'] = active_gt.resolve(params.get('path',''),params.get('pid',0))
        params['pid'] = 0
    if tool in ('gt_project_audit','gt_project_export','gt_gtx_export') and not params.get('output'):
        reports = HERE.parent/'outputs'
        reports.mkdir(exist_ok=True)
        suffix = '' if tool=='gt_project_audit' else '.csv'
        params['output'] = str(reports/('GT-'+uuid4().hex[:12]+suffix))
    if tool=='gt_project_export' and Path(params['path']).suffix.lower()=='.gtw':
        from server import _gs_export
        return dict(_gs_export(params['path'],params['output'],params.get('mode','objects')),execution='offline')
    clipboard = tool in STATION_TASKS
    start = time.monotonic()
    with ExitStack() as stack:
        # A named semaphore also serializes separate MCP clients sharing the MRU.
        lock = event.CreateSemaphore(None,1,1,JOB_LOCK)
        stack.callback(lock.Close)
        if event.WaitForSingleObject(lock,0)!=wc.WAIT_OBJECT_0:
            raise BackgroundBusy('另一个 GT 后台任务正在运行，请等待该任务结束')
        stack.callback(event.ReleaseSemaphore,lock,1)
        if tool == "gt_gtx_patch" and not params.get("dry_run"):
            # Same fast rejection for legacy and compact entry points. Native verification remains mandatory.
            from gt_context import Store, key
            from gt_patch_native import prepare, PropertyChange
            from gtd_export import records
            sha = params["expected_sha256"].lower()
            pid = key("P", str(Path(params["path"]).resolve()).casefold(), sha)
            table = Store().cached(pid)
            from gt_palette import PaletteChange, preflight
            from pydantic import TypeAdapter
            changes = TypeAdapter(list[PropertyChange | PaletteChange]).validate_python(params["changes"])
            if any(isinstance(c,PaletteChange) for c in changes):
                if len(changes)!=1:
                    raise ValueError("图形库配色每次限一个对象")
                if table:
                    preflight(records(table),changes[0])
            elif table:
                prepare(records(table),changes,multi=params.get("in_place",False))
            if not params.get("output"):
                raise ValueError("正式修改须指定新输出目录")
        folder = stack.enter_context(_workspace(prefix='GTjob_'))
        building=tool=="gt_build" and trace is not None
        if building:
            trace.update(stage="workspace",_dirs=[folder])
        final = None
        if tool=="gt_gtx_patch" and params.get("dry_run") and params.get("output"):
            raise ValueError("dry_run 不接受输出路径")
        if params.get('output'):
            final = Path(params['output']).resolve()
            if final.exists() or not final.parent.is_dir():
                raise ValueError('输出已存在或父目录无效，请指定新路径')
            staging = stack.enter_context(_workspace(dir=final.parent,prefix='.GTstage_'))
            if building:
                trace["_dirs"].append(staging)
            temporary = staging/final.name
            params['output'] = str(temporary)
        if trace and not building:
            stack.enter_context(_observe(folder, trace))
        baseline=supervisor_session()
        async def dispatch(folder, clipboard, params, *, editing=False, capture=False, asset_check=False, build_stage=""):
            if cancelled and cancelled():
                raise InterruptedError("已取消，未启动下一隔离阶段")
            payload = to_jsonable_python(dict(tool=tool,params=params,editing=editing,capture=capture,asset_check=asset_check,build_stage=build_stage,clipboard=clipboard))
            (folder/'in.json').write_text(json.dumps(payload,ensure_ascii=False),encoding='utf8')
            monitor=InputGuard()
            if building:
                trace["stage"]="worker"
            try:
                supervisor_session(baseline)
                with _job(folder,clipboard,monitor=monitor) as process:
                    last_update = None
                    next_check = 0
                    while event.WaitForSingleObject(process,0)==wc.WAIT_TIMEOUT:
                        monitor.sample()
                        if time.monotonic()>=next_check:
                            supervisor_session(baseline)
                            next_check=time.monotonic()+.25
                        if cancelled and cancelled():
                            raise InterruptedError('已取消隔离任务，未发布输出')
                        if time.monotonic()-start >= timeout:
                            raise TimeoutError(f'{tool} 超过 {timeout} 秒，已停止后台任务，未发布输出')
                        if progress and (folder/'progress.json').exists():
                            try:
                                update = json.loads((folder/'progress.json').read_text('utf8'))
                            except (OSError,ValueError):
                                update = None
                            if update and update!=last_update:
                                await progress(**update)
                                last_update = update
                        await anyio.sleep(.02)
                    monitor.sample()
                    if proc.GetExitCodeProcess(process) or not (folder/'out.json').is_file():
                        raise RuntimeError('后台任务未完成，未转到用户桌面')
            finally:
                if building:
                    from gt_build_trace import read_stage
                    trace["workers"].append(dict(phase=build_stage or ("assets" if asset_check else "build"),
                        private_clipboard=clipboard,monitor=monitor.report(),**read_stage(folder)))
                _repair_recent(folder)
            supervisor_session(baseline)
            response = json.loads((folder/'out.json').read_text('utf8'))
            if 'error' in response:
                if response.get('isolation_blocked'):
                    raise IsolationError(response['error'])
                if response.get('editor_start_phase') in EditorStartTimeout.phases:
                    raise EditorStartTimeout(response['editor_start_phase'], response.get('startup_wait'), **response.get('startup_stats',{}))
                if response.get('timeout'):
                    raise TimeoutError(response['error'])
                raise RuntimeError(response['error'])
            check_proof(response["result"].get("isolation"),clipboard)
            response["result"]["isolation"]["job_drained"]=True
            response["result"]["isolation"]["input_samples"]=monitor.samples
            response["result"]["isolation"]["monitor"]=monitor.report()
            if building:
                response["result"]["isolation"]["worker"]={k:v for k,v in trace["workers"][-1].items()
                                                          if k!="monitor"}
            return response['result']

        inplace = tool=="gt_gtx_patch" and params.get("in_place") and not params.get("dry_run")
        if tool=="gt_visual_edit":
            from gt_patch_native import PropertyChange
            from gt_visual import Drawing, Maintenance
            from gt_batch import Placement
            from gt_layers import Layer
            from pydantic import TypeAdapter
            batch=TypeAdapter(list[Maintenance|Drawing|Layer|Placement|PropertyChange]).validate_python(params["changes"])
            props=[c for c in batch if isinstance(c,PropertyChange)]
            from gt_maintenance import STYLE
            style=[c for c in batch if isinstance(c,Maintenance) and c.op in STYLE]
            if style and len(style)!=len(batch):
                raise ValueError("外观与结构操作分批")
            if props or style:
                edit_dir=folder/"edit"
                edit_dir.mkdir()
                args={k:params[k] for k in ("path","expected_sha256","allow_existing") if k in params}
                if style:
                    args.update(width=params["width"],height=params["height"])
                edited=await dispatch(edit_dir,False,dict(args,changes=props or style),editing=True)
                (folder/"candidate.json").write_text(json.dumps(edited),"utf8")
        if inplace:
            from gt_inplace import validate
            validate(changes)
            if params.get("allow_unrelated") and not params.get("allow_existing"):
                raise ValueError("allow_unrelated 还需 allow_existing=true")
            from gt_prepared import consume
            consume(folder/"prepared",params)
            edit_dir = folder/"edit"
            edit_dir.mkdir()
            args = {k:params[k] for k in ("path","expected_sha256","changes","allow_existing","allow_unrelated") if k in params}
            trace["stage"] = "edit"
            edited = await dispatch(edit_dir,False,args,editing=True)
            trace["stage"] = "worker"
            if digest((edit_dir/"candidate.GTX").read_bytes()) != edited["sha256"]:
                raise RuntimeError("原位配色临时副本已变化")
            (folder/"candidate.json").write_text(json.dumps(edited),"utf8")
        if cancelled and cancelled():
            raise InterruptedError("已取消隔离任务，未发布输出")
        paired_gty = tool=="gt_gty_patch" and params.get("previews")
        if paired_gty:
            baseline=params.pop("_baseline")
            params.pop("previews")
        stages=[]
        if tool=="gt_build":
            from gt_builder import copy_map,MODELS,needs_private_clipboard
            clipboard=needs_private_clipboard(params["plan"])
            if copy_map(params["plan"]):
                setup=folder/"setup"
                setup.mkdir()
                seed=setup/("G3"+uuid4().hex[:9]+MODELS[params["plan"].series][3])
                initial=await dispatch(setup,clipboard,dict(plan=params["plan"],output=str(seed),job_dir=params.get("job_dir",""),resume=params.get("resume",False)),build_stage="prepare")
                clone=folder/"clone"
                clone.mkdir()
                copied=await dispatch(clone,True,dict(plan=params["plan"],path=str(seed),expected=initial["sha256"]),build_stage="copy")
                stages=[initial,copied]
                params.update(seed=str(seed),seed_sha=copied["sha256"])
                clipboard=False
        result = await dispatch(folder,clipboard,params)
        if stages:
            result.update(steps={k:v for step in [*stages,result] for k,v in step["steps"].items()},
                          seconds=round(time.monotonic()-start,3),
                          stage_isolation=[step["isolation"] for step in stages])
        if tool=="gt_build" and any(x["field"]=="native_bitmap_digest" for x in result["unresolved"]):
            from gt_acceptance import confirm_assets
            checks=folder/"bitmaps"
            checks.mkdir()
            native=await dispatch(checks,True,dict(path=str(temporary/result["project"]),expected_sha256=result["sha256"],
                                  table=str(temporary/"objects.csv")),asset_check=True)
            confirm_assets(result,native["assets"])
            result["asset_isolation"]=native["isolation"]
        if paired_gty:
            params["previews"]=True
            if baseline["source_sha256"]!=result["source_sha256"] or baseline["display"]!=result["display"]:
                raise ValueError("原图版本或显示信息不匹配")
            before=temporary/"before_preview"
            before.mkdir()
            for page,item in baseline["images"].items():
                raw=Path(item["path"]).read_bytes()
                if digest(raw)!=item["sha256"]:
                    raise ValueError("原图在修改期间变化")
                (before/(page+".png")).write_bytes(raw)
            images=folder/"images"
            images.mkdir()
            timing=await dispatch(images,True,dict(path=str(temporary/result["project"]),
                expected_sha256=result["sha256"],output=str(temporary/"preview"),
                pages=list(baseline["images"]),display=result["display"]),capture=True)
            result.update(preview_execution="private_window_station",preview_steps=timing["steps"],
                          before_preview_task=baseline["task_id"])
        if tool=="gt_gtx_patch" and params.get("in_place") and params.get("dry_run"):
            from gt_prepared import remember, TTL
            try:
                result["prepared"] = remember(folder/"prepared",params)
            except OSError:
                result["prepared"] = False
            if result["prepared"]:
                result["prepared_ttl_seconds"] = TTL
        if trace:
            trace["stage"] = "publish"
        await anyio.lowlevel.checkpoint()
        if cancelled and cancelled():
            raise InterruptedError('已取消隔离任务，未发布输出')
        if tool == "gt_gtx_patch" and params.get("dry_run"):
            _publish_blocked_check(folder, result, params, trace["call_id"])
        if final:
            expected = result.get('source_sha256') or result.get('sha256')
            if tool=="gt_build":
                target=temporary/result["project"]
                if params["plan"].screen_switch:
                    from gt_switching import verify
                    proof=result.get("screen_switch") or {}
                    if not proof.get("configuration_verified") or proof!=verify(params["plan"].screen_switch,proof,proof["cold"]):
                        raise ValueError("控制字证据不完整")
                from gt_numeric_input import verify_receipt as check_inputs
                check_inputs(params["plan"],result)
                if params["plan"].overlays or "overlay_configuration" in result:
                    from gt_overlay import verify_receipt
                    verify_receipt(params["plan"],result)
                if params["plan"].empty_template:
                    from gt_blank import read as read_template
                    read_template(params["plan"].empty_template)
                    if not (result.get("template_checked") and result.get("source_unchanged")
                            and result.get("created_pages") is False and (temporary/"screens.csv").is_file()
                            and (temporary/"before_save.csv").is_file()):
                        raise ValueError("缺少空白模板来源或画面核验证据")
                if params["plan"].page_creation:
                    from gt_page_creation import verify_creation
                    from gt_blank import read as read_source
                    from gtd_export import load_export
                    spec=params["plan"].page_creation.window_source
                    if spec:
                        read_source(spec)
                    verify_creation(params["plan"],result,load_export(temporary/"created_screens.csv"),
                                    load_export(temporary/"screens.csv"))
                    if not (temporary/"receipt.json").is_file():
                        raise ValueError("缺少建页回执")
                if (not result.get("cold_reopen") or target.parent!=temporary or target.is_symlink()
                        or not target.is_file() or digest(target.read_bytes())!=expected):
                    raise ValueError("新工程证据不匹配")
            elif tool=="gt_convert":
                candidate=temporary/"project.GTY"
                if (not result.get("cold_reopen") or result["project"]!="project.GTY"
                        or candidate.is_symlink() or digest(candidate.read_bytes())!=result.get("sha256")
                        or digest(Path(params['path']).read_bytes())!=expected):
                    raise ValueError("跨系列工程版本不匹配")
            elif expected and digest(Path(params['path']).read_bytes()) != expected:
                raise RuntimeError('发布前源工程已变化，未输出')
            from gt_verification import WRITES, status
            if tool in WRITES:
                project = temporary / result.get("project","") if temporary.is_dir() else temporary
                if (not result.get("source_sha256") or not project.is_file() or project.is_symlink()
                        or (temporary.is_dir() and project.parent!=temporary)
                        or digest(project.read_bytes())!=result.get("sha256")):
                    raise ValueError("发布前副本文件或版本不匹配，未输出")
                result.update(status(result),source_unchanged=True)
                if temporary.is_dir() and result.get("project") and tool!="gt_visual_edit":
                    from gt_verification import evidence
                    evidence(temporary,result,params.get("changes",[]), previews=params.get("previews",False))
            if tool in ("gt_build","gt_convert") and (temporary/"receipt.json").is_file():
                receipt=temporary/"receipt.json"
                original=json.loads(receipt.read_bytes())
                if tool=="gt_build" and params["plan"].checked_pages:
                    from gt_recheck import manifest
                    result["evidence_sha256"]=manifest(temporary,creation=bool(params["plan"].page_creation))
                receipt.write_text(json.dumps(dict(original,**result),ensure_ascii=False,indent=2),"utf8")
                if tool=="gt_build" and params["plan"].checked_pages:
                    result["receipt_sha256"]=digest(receipt.read_bytes())
            if tool=="gt_build" and params.get("job_dir"):
                from gt_build_jobs import artifacts,identity
                from gt_context import save
                job_path=Path(params["job_dir"])
                save(job_path/"publish.json",dict(task_id=job_path.name,plan_sha256=identity(params["plan"]),
                                                  files=artifacts(temporary)))
                if cancelled and cancelled():raise InterruptedError("取消发布")
            supervisor_session(baseline)
            if cancelled and cancelled():
                raise InterruptedError("已取消发布")
            _publish(result,temporary,final)
            if building:
                trace["published"]=True
            if tool in WRITES or tool in ('gt_build','gt_convert'):
                register_output(result, final)
        if final and tool in ("gt_project_audit","gt_design_preview","gt_gtx_patch","gt_gtx_batch_layout","gt_gty_patch","gt_visual_edit") and result.get("display"):
            # Reuse the exact object table from this isolated operation, including the cold-reopened copy.
            from gt_context import Store
            from contextlib import suppress
            with suppress(OSError, ValueError, KeyError):
                store = Store()
                if result.get("project") and final.is_dir():
                    project_file, csv = final/result["project"], final/"after"/"objects.csv"
                    expected = result["sha256"]
                    original=store.info(params["path"])
                    if original["sha256"]==result["source_sha256"]:
                        original_csv=final/"station_source.csv"
                        store.seed_cache(original["project_id"],original_csv if original_csv.exists() else final/"before"/"objects.csv",result["display"],origin="source_control")
                else:
                    project_file = Path(params["path"])
                    csv = final/"audit"/"objects.csv" if tool=="gt_design_preview" else final/"objects.csv"
                    expected = result["source_sha256"]
                if csv.is_file():
                    info = (store.get(result["output_project_id"]) if result.get("output_project_id")
                            else store.info(project_file))
                    if info["sha256"]==expected:
                        store.seed_cache(info["project_id"],csv,result["display"],origin="cold_reopen" if result.get("project") else tool)
                        result["object_cache_seeded"] = True
        if inplace:
            result['edit_execution']='private_window_station'
        if result.get("isolation"):result["isolation"]["job_drained"]=True
        result.update(execution='private_window_station',elapsed_seconds=round(time.monotonic()-start,3))
        return result


if __name__=='__main__':
    mode, root, tag = sys.argv[1:]
    folder = Path(root)
    try:
        if mode=='launch':
            _launch(folder,tag)
        elif mode=='work':
            _worker(folder,tag)
        elif mode=='probe_child':
            if require_private()!=tag:
                raise IsolationError("探针窗口站不符")
            (folder/'child.json').write_text(json.dumps(dict(ok=True,location=location())),"utf8")
        else:
            raise ValueError('未知后台操作')
    except Exception as exc:
        import traceback
        where = ' / '.join(f.name for f in traceback.extract_tb(exc.__traceback__) if
                           Path(f.filename).name in ('gt_migration.py','gt_native87.py','gt_acceptance.py','gt_builder.py','gt_page_creation.py','gt_reference_controls.py','gt_blank.py','gt_fresh.py','gt_switching.py','gt_formats.py','layout_gt.py','gt_batch.py','gt_page_editor.py','gt_patch.py','gt_patch_native.py','gt_inplace.py','gt_fast.py'))
        failure = dict(timeout=isinstance(exc, TimeoutError), error=f'{type(exc).__name__}: {exc} {where}'.strip())
        if type(exc).__name__=="IsolationError":
            failure["isolation_blocked"]=True
        # The worker runs this file as __main__ while layout_gt imports gt_background.
        phase = getattr(exc, "editor_start_phase", None)
        if failure["timeout"] and phase in EditorStartTimeout.phases:
            failure["editor_start_phase"] = phase
            failure["startup_stats"] = getattr(exc,"startup_stats",{})
            wait = getattr(exc, "startup_wait", None)
            if wait in EditorStartTimeout.waits:
                failure["startup_wait"] = wait
        (folder/'out.json').write_text(json.dumps(failure,ensure_ascii=False),encoding='utf8')
