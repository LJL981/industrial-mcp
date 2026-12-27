"""Run one GT Designer task on a private Windows station and desktop.

The MCP host never changes its own station. A short-lived launcher creates
the window station, whose clipboard is separate from the user's WinSta0.
"""
from contextlib import contextmanager
import ctypes
import json
import os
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

VERSION = '0.9.0'
HERE = Path(__file__).resolve()
TIMEOUT = 180
JOB_LOCK = r'Local\GTDesigner3_MCP_061'
# Desktop workers cannot write or read the interactive station's clipboard.
# Clipboard transfers and COM (which creates its own nested job) need a private station.
STATION_TASKS = frozenset({'gt_gtx_comments','gt_gtx_compare','gt_gtx_edit','gt_gtx_duplicate',
                           'gt_gtx_batch_layout','gt_gtx_patch','gt_design_preview'})
UI_LIMITS = (job.JOB_OBJECT_UILIMIT_READCLIPBOARD | job.JOB_OBJECT_UILIMIT_WRITECLIPBOARD |
             job.JOB_OBJECT_UILIMIT_DESKTOP)



def location():
    return (ws.GetUserObjectInformation(ws.GetProcessWindowStation(), 2),
            ws.GetUserObjectInformation(ws.GetThreadDesktop(api.GetCurrentThreadId()), 2))


def _protected_desktop(tag):
    handle = job.OpenJobObject(job.JOB_OBJECT_QUERY,False,tag+'_job')
    try:
        limits = job.QueryInformationJobObject(handle,job.JobObjectBasicUIRestrictions)
        return (job.IsProcessInJob(api.GetCurrentProcess(),handle) and
                limits['UIRestrictionsClass'] & UI_LIMITS == UI_LIMITS)
    finally:
        handle.Close()


def require_private(clipboard=False):
    station, desktop = location()
    tag = os.environ.get('GT_MCP_STATION','')
    if tag.startswith('GTMCP_'):
        if (station,desktop)==(tag,'Work'):
            return
        if not clipboard and desktop==tag and _protected_desktop(tag):
            return
    raise RuntimeError('隔离环境不匹配，已阻止访问用户桌面')


def _spawn(folder, mode, tag, desktop=None, suspended=False):
    si = proc.STARTUPINFO()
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


def _worker(folder, tag):
    if location() != (tag,'Work') and location()[1]!=tag:
        raise RuntimeError('独立窗口站初始化失败，未启动编辑器')
    os.environ['GT_MCP_STATION'] = tag
    os.environ['GT_MCP_JOURNAL'] = str(folder/'mru.jsonl')
    os.environ['TEMP'] = os.environ['TMP'] = str(folder)
    import tempfile
    tempfile.tempdir = str(folder)
    require_private()
    import win32gui
    anchor = win32gui.CreateWindow('STATIC','GT Designer MCP',0,0,0,1,1,0,0,0,None)
    try:
        from pydantic import validate_call
        from server import _handlers
        call = json.loads((folder/'in.json').read_text('utf8'))
        action = _handlers[call['tool']]
        require_private(clipboard=call['tool'] in STATION_TASKS)
        result = validate_call(action)(**call['params'])
        (folder/'out.json').write_text(json.dumps({'result':result},ensure_ascii=False),encoding='utf8')
    finally:
        win32gui.DestroyWindow(anchor)


@contextmanager
def _job(folder, station):
    tag = 'GTMCP_' + uuid4().hex
    handle = job.CreateJobObject(None,tag+'_job')
    desktop = None
    try:
        info = job.QueryInformationJobObject(handle,job.JobObjectExtendedLimitInformation)
        info['BasicLimitInformation']['LimitFlags'] |= job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        job.SetInformationJobObject(handle,job.JobObjectExtendedLimitInformation,info)
        if station:
            process, thread = _spawn(folder,'launch',tag,suspended=True)
        else:
            flags = ctypes.c_ulong(UI_LIMITS)
            if not ctypes.windll.kernel32.SetInformationJobObject(
                    ctypes.c_void_p(int(handle)),job.JobObjectBasicUIRestrictions,ctypes.byref(flags),4):
                raise ctypes.WinError()
            desktop = ws.CreateDesktop(tag,0,wc.MAXIMUM_ALLOWED,None)
            process, thread = _spawn(folder,'work',tag,tag,suspended=True)
        try:
            try:
                job.AssignProcessToJobObject(handle,process)
                proc.ResumeThread(thread)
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
            accounting=job.JobObjectBasicAccountingInformation
            if job.QueryInformationJobObject(handle,accounting)['ActiveProcesses']:
                job.TerminateJobObject(handle,1)
                deadline=time.monotonic()+3
                while job.QueryInformationJobObject(handle,accounting)['ActiveProcesses']:
                    if time.monotonic()>deadline:break
                    time.sleep(.04)
        finally:
            handle.Close()
            if desktop:
                desktop.CloseDesktop()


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


async def execute(tool, params, timeout=None, progress=None, cancelled=None):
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
    if timeout is None:
        timeout = TIMEOUT
        if tool=='gt_gtx_batch_layout':
            timeout += 10+2*min(len(params.get('changes',[])),160)
        if tool=='gt_gtx_patch':
            timeout += 6*min(len(params.get("changes",[])),64)
        if tool=='gt_design_preview':
            timeout += 6*min(len(params.get('screens') or []) or 64,64)
    if tool != 'gt_gtx_compare':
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
    private_station = tool in STATION_TASKS
    start = time.monotonic()
    with ExitStack() as stack:
        # A named semaphore also serializes separate MCP clients sharing the MRU.
        lock = event.CreateSemaphore(None,1,1,JOB_LOCK)
        stack.callback(lock.Close)
        if event.WaitForSingleObject(lock,0)!=wc.WAIT_OBJECT_0:
            raise RuntimeError('另一个 GT 后台任务正在运行，请等待该任务结束')
        stack.callback(event.ReleaseSemaphore,lock,1)
        if tool == "gt_gtx_patch":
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
                prepare(records(table),changes)
        folder = stack.enter_context(_workspace(prefix='GTjob_'))
        final = None
        if params.get('output'):
            final = Path(params['output']).resolve()
            if final.exists() or not final.parent.is_dir():
                raise ValueError('输出已存在或父目录无效，请指定新路径')
            staging = stack.enter_context(_workspace(dir=final.parent,prefix='.GTstage_'))
            temporary = staging/final.name
            params['output'] = str(temporary)
        if trace:
            stack.enter_context(_observe(folder, trace))
        payload = to_jsonable_python(dict(tool=tool,params=params))
        (folder/'in.json').write_text(json.dumps(payload,ensure_ascii=False),encoding='utf8')
        try:
            with _job(folder,private_station) as process:
                last_update = None
                while event.WaitForSingleObject(process,0)==wc.WAIT_TIMEOUT:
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
                    await anyio.sleep(.06)
                if proc.GetExitCodeProcess(process) or not (folder/'out.json').is_file():
                    raise RuntimeError('后台任务未完成，未转到用户桌面')
        finally:
            _repair_recent(folder)
        response = json.loads((folder/'out.json').read_text('utf8'))
        if 'error' in response:
            if trace and response.get('timeout'):
                raise TimeoutError(response['error'])
            raise RuntimeError(response['error'])
        if trace:
            trace["stage"] = "publish"
        result = response['result']
        await anyio.lowlevel.checkpoint()
        if cancelled and cancelled():
            raise InterruptedError('已取消隔离任务，未发布输出')
        if final:
            expected = result.get('source_sha256') or result.get('sha256')
            if expected and digest(Path(params['path']).read_bytes()) != expected:
                raise RuntimeError('发布前源工程已变化，未输出')
            _publish(result,temporary,final)
        if final and tool in ("gt_project_audit","gt_design_preview","gt_gtx_patch") and result.get("display"):
            # Reuse the exact object table from this isolated operation, including the cold-reopened copy.
            from gt_context import Store
            from contextlib import suppress
            with suppress(OSError, ValueError, KeyError):
                store = Store()
                if tool=="gt_gtx_patch":
                    project_file, csv = final/"project.GTX", final/"after"/"objects.csv"
                    expected = result["sha256"]
                else:
                    project_file = Path(params["path"])
                    csv = final/"audit"/"objects.csv" if tool=="gt_design_preview" else final/"objects.csv"
                    expected = result["source_sha256"]
                if csv.is_file():
                    info = store.info(project_file)
                    if info["sha256"]==expected:
                        store.seed_cache(info["project_id"],csv,result["display"])
                        result["object_cache_seeded"] = True
        result.update(execution='private_window_station' if private_station else 'private_desktop',elapsed_seconds=round(time.monotonic()-start,3))
        return result


if __name__=='__main__':
    mode, root, tag = sys.argv[1:]
    folder = Path(root)
    try:
        if mode=='launch':
            _launch(folder,tag)
        elif mode=='work':
            _worker(folder,tag)
        else:
            raise ValueError('未知后台操作')
    except Exception as exc:
        import traceback
        where = ' / '.join(f.name for f in traceback.extract_tb(exc.__traceback__) if
                           Path(f.filename).name in ('layout_gt.py','gt_batch.py','gt_page_editor.py','gt_patch.py','gt_patch_native.py','gt_fast.py'))
        (folder/'out.json').write_text(json.dumps({'timeout':isinstance(exc,TimeoutError),'error':f'{type(exc).__name__}: {exc} {where}'.strip()},ensure_ascii=False),encoding='utf8')
