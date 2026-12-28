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

VERSION = '0.9.30'
HERE = Path(__file__).resolve()
TIMEOUT = 180
JOB_LOCK = r'Local\GTDesigner3_MCP_061'
# Desktop workers cannot write or read the interactive station's clipboard.
# Clipboard transfers and COM (which creates its own nested job) need a private station.
STATION_TASKS = frozenset({'gt_gtx_comments','gt_gtx_compare','gt_gtx_edit','gt_gtx_duplicate',
                           'gt_gtx_batch_layout','gt_gtx_patch','gt_design_preview'})
UI_LIMITS = (job.JOB_OBJECT_UILIMIT_READCLIPBOARD | job.JOB_OBJECT_UILIMIT_WRITECLIPBOARD |
             job.JOB_OBJECT_UILIMIT_DESKTOP)


class BackgroundBusy(RuntimeError):
    """The worker did not acquire the semaphore and never dispatched a job."""


class EditorStartTimeout(TimeoutError):
    """Only the two startup waits may signal this error, never editing or saving."""
    phases = {"window": "工程窗口", "report_panel": "检查面板"}

    waits = frozenset(("file_owner", "main_window", "project_title", "window_enabled", "active_page"))

    def __init__(self, phase, wait=None):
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
        if call['tool']=='gt_gty_patch':
            from gt_gty import apply as action
        else:
            action = _handlers[call['tool']]
        if call.get("editing") and call["tool"]=="gt_gtx_patch":
            from gt_inplace import edit as action
        else:
            require_private(clipboard=call['tool'] in STATION_TASKS)
        result = validate_call(action)(**call['params'])
        (folder/'out.json').write_text(json.dumps({'result':result},ensure_ascii=False),encoding='utf8')
    finally:
        win32gui.DestroyWindow(anchor)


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
            _drain_job(handle)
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
            if params.get("previews"):
                timeout += 6*min(len(params.get("changes",[])),64)
        if tool in ('gt_gtx_patch','gt_gty_patch'):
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
        final = None
        if tool=="gt_gtx_patch" and params.get("dry_run") and params.get("output"):
            raise ValueError("dry_run 不接受输出路径")
        if params.get('output'):
            final = Path(params['output']).resolve()
            if final.exists() or not final.parent.is_dir():
                raise ValueError('输出已存在或父目录无效，请指定新路径')
            staging = stack.enter_context(_workspace(dir=final.parent,prefix='.GTstage_'))
            temporary = staging/final.name
            params['output'] = str(temporary)
        if trace:
            stack.enter_context(_observe(folder, trace))
        async def dispatch(folder, private_station, params, *, editing=False):
            payload = to_jsonable_python(dict(tool=tool,params=params,editing=editing))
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
                if response.get('editor_start_phase') in EditorStartTimeout.phases:
                    raise EditorStartTimeout(response['editor_start_phase'], response.get('startup_wait'))
                if response.get('timeout'):
                    raise TimeoutError(response['error'])
                raise RuntimeError(response['error'])
            return response['result']

        inplace = tool=="gt_gtx_patch" and params.get("in_place") and not params.get("dry_run")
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
        result = await dispatch(folder,private_station,params)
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
            if expected and digest(Path(params['path']).read_bytes()) != expected:
                raise RuntimeError('发布前源工程已变化，未输出')
            from gt_verification import WRITES, status
            if tool in WRITES:
                project = temporary / result.get("project","") if temporary.is_dir() else temporary
                if (not result.get("source_sha256") or not project.is_file() or project.is_symlink()
                        or (temporary.is_dir() and project.parent!=temporary)
                        or digest(project.read_bytes())!=result.get("sha256")):
                    raise ValueError("发布前副本文件或版本不匹配，未输出")
                result.update(status(result),source_unchanged=True)
                if temporary.is_dir() and result.get("project"):
                    from gt_verification import evidence
                    evidence(temporary,result,params.get("changes",[]), previews=params.get("previews",False))
            _publish(result,temporary,final)
            if tool in WRITES:
                register_output(result, final)
        if final and tool in ("gt_project_audit","gt_design_preview","gt_gtx_patch","gt_gtx_batch_layout","gt_gty_patch") and result.get("display"):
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
            result['edit_execution']='private_desktop'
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
                           Path(f.filename).name in ('layout_gt.py','gt_batch.py','gt_page_editor.py','gt_patch.py','gt_patch_native.py','gt_inplace.py','gt_fast.py'))
        failure = dict(timeout=isinstance(exc, TimeoutError), error=f'{type(exc).__name__}: {exc} {where}'.strip())
        # The worker runs this file as __main__ while layout_gt imports gt_background.
        phase = getattr(exc, "editor_start_phase", None)
        if failure["timeout"] and phase in EditorStartTimeout.phases:
            failure["editor_start_phase"] = phase
            wait = getattr(exc, "startup_wait", None)
            if wait in EditorStartTimeout.waits:
                failure["startup_wait"] = wait
        (folder/'out.json').write_text(json.dumps(failure,ensure_ascii=False),encoding='utf8')
