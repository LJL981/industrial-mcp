"""Local project references, content-checked cache and durable operation receipts."""
from contextlib import contextmanager, suppress
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import time
from uuid import uuid4

import gt_background
from gt_verification import status, WRITES

SERIES = {".gtw": 1000, ".gtx": 2000, ".gty": 3000}
READ_TASKS = frozenset({"gt_design_preview", "gt_project_audit"})
MAX_ATTEMPTS = 2
RETRY_DELAY_MS = 2_000
RESET_MS = 10 * 60_000


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def key(prefix, *parts):
    data = json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()
    return prefix + hashlib.sha256(data).hexdigest()[:24]


def save(path, data):
    tmp = path.with_suffix("." + uuid4().hex + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    return json.loads(path.read_text("utf8"))


class Problem(ValueError):
    def __init__(self, code, message, next_tool=None, **args):
        super().__init__(message)
        self.data = dict(ok=False, error_code=code, message=message, retryable=code=="BUSY")
        if next_tool:
            self.data.update(next_tool=next_tool, next_args=args)


def error(exc):
    data = _error(exc)
    # Only accept the worker's fixed table/stage identifiers, never arbitrary UI text.
    csv_failure = re.match(r"^(?:RuntimeError: )?\[csv:(objects|screens|check):"
                           r"(menu|settings|save_dialog|save_path|save_confirm|file_ready)\]", str(exc))
    if isinstance(exc, RuntimeError) and csv_failure:
        data["csv_failure"] = dict(table=csv_failure[1], step=csv_failure[2])
        data["hint"] = "保留本次回执，检查隔离界面的 CSV 导出步骤，勿反复刷新或切换前台"
    build_trace=getattr(exc,"build_trace",None)
    if build_trace:
        data["build_trace"]=build_trace
    trace = getattr(exc, "patch_trace", None)
    if trace:
        data.update(trace)
        if not data.get("retryable"):
            data["hint"] = ("检查输出目录与源文件版本，勿覆盖或自动重试" if trace["stage"] == "publish"
                            else "保留调用编号与失败阶段，核对工程和参数，勿切换前台或重复写入")
    return data


def _error(exc):
    if isinstance(exc, Problem):
        return exc.data
    if isinstance(exc, gt_background.EditorStartTimeout):
        # A write can fail during cold reopen, after an earlier save. The task
        # layer opts in to a bounded restart only for known read-only jobs.
        info = dict(ok=False, error_code="EDITOR_START_TIMEOUT", retryable=False,
                    startup_phase=exc.editor_start_phase, message=str(exc),
                    hint="检查隔离编辑器启动状态，勿切换前台或重复写入")
        if exc.startup_stats:
            info["startup_stats"]=exc.startup_stats
        if exc.startup_wait:
            info["startup_wait"] = exc.startup_wait
        return info
    if isinstance(exc, gt_background.IsolationError):
        return dict(ok=False,error_code="ISOLATION_BLOCKED",retryable=False,message=str(exc),
                    hint="隔离保护触发，核对 build_trace 的阶段、输入采样及回收状态，禁止重试或切换前台")
    if isinstance(exc, gt_background.BackgroundBusy):
        return dict(ok=False, error_code="BUSY", retryable=True, message=str(exc),
                    dispatched=False, hint="等待当前后台任务完成")
    if isinstance(exc, gt_background.IsolationCleanupError):
        return dict(ok=False, error_code="ISOLATION_CLEANUP_FAILED", retryable=False,
                    pending_processes=exc.remaining, message=str(exc),
                    hint="核对本次隔离任务的进程退出状态，勿操作用户编辑器")
    if "仅支持双状态 Rect_12" in str(exc) or "仅支持简单注释文字色" in str(exc):
        return dict(ok=False,error_code="UNSUPPORTED_SHAPE",retryable=False,message=str(exc)[:450])
    code = ("TIMEOUT" if isinstance(exc, TimeoutError) else "INVALID_INPUT"
            if isinstance(exc, ValueError) else "OPERATION_FAILED")
    return dict(ok=False, error_code=code, message=str(exc)[:450], retryable=False,
                hint="核对路径、系列和参数，勿重复相同请求")


def _recovery(state, dest):
    """Recheck durable failures before dispatch. Never infer safety from error text."""
    if state["state"] == "running":
        state.update(ok=False, state="interrupted", error_code="INTERRUPTED", message="进程已退出，先核对输出")
    if state["state"] == "done":
        return
    operation = state["operation"]
    read_only = operation in READ_TASKS
    code = state.get("error_code")
    refused = code == "BUSY" and state.get("dispatched") is False
    transient = read_only and (code == "EDITOR_START_TIMEOUT" or state["state"] in ("cancelled", "interrupted"))
    state.update(retryable=False, next_action="inspect_failure")
    if state.pop("retry_after_ms", None) is not None:
        state.pop("next_args", None)
        state.pop("next_tool", None)
    if dest.exists():
        state.update(next_action="inspect_output", hint="输出已存在，核对结果，禁止重放或覆盖")
        return
    if not (transient or refused):
        if not read_only and state["state"] in ("cancelled", "interrupted"):
            state.update(hint="写入未确认完成，核对回执和副本，不重复执行")
        return
    failed_at = state.get("finished_unix_ms", state.get("started_unix_ms", 0))
    age = max(0, time.time_ns() // 1_000_000 - failed_at)
    if state.get("attempt_count", 1) >= MAX_ATTEMPTS:
        if age < RESET_MS:
            state.update(next_action="retry_limit", hint="已到恢复上限，停止调用并检查隔离环境")
            return
        # Only read-only jobs or refusals before dispatch can reach this point.
        state["retry_window_reset"] = True
    delay = max(0, RETRY_DELAY_MS - age) if refused or code == "EDITOR_START_TIMEOUT" else 0
    state.update(retryable=True, retry_after_ms=delay, next_action="resume",
                 hint="等待指定时间后使用相同参数和 resume=true 显式恢复")
    if operation == "gt_project_audit":
        state.update(next_tool="gt_check", next_args=dict(project_id=state["project_id"], mode="native", resume=True))
    elif operation == "gt_design_preview" and state.get("screens"):
        state.update(next_tool="gt_preview", next_args=dict(project_id=state["project_id"],
                                                           screen=state["screens"], resume=True,**state.get("preview_options",{})))


class Store:
    def __init__(self, root=None):
        self.root = root or Path(os.environ["LOCALAPPDATA"]) / "GTDesigner3-MCP" / "v07"

    def info(self, path):
        p = Path(path).resolve(strict=True)
        if p.suffix.lower() not in SERIES or not p.is_file() or not p.stat().st_size:
            raise Problem("UNSUPPORTED", "需提供非空 GTW、GTX 或 GTY 工程")
        sha = digest(p)
        pid = key("P", str(p).casefold(), sha)
        data = dict(project_id=pid, path=str(p), sha256=sha, series=SERIES[p.suffix.lower()],
                    source="disk", series_basis="extension")
        self.root.mkdir(parents=True, exist_ok=True)
        save(self.root / (pid + ".json"), data)
        return data

    def get(self, pid):
        if not re.fullmatch("P[0-9a-f]{24}", pid) or not (self.root / (pid+".json")).is_file():
            if isinstance(pid, str) and Path(pid).suffix.lower() in SERIES:
                raise Problem("UNKNOWN_PROJECT","传入的是路径，先取 project_id","gt_project_info",path=pid)
            raise Problem("UNKNOWN_PROJECT", "仅接受 gt_project_info 返回的 project_id 或写入回执的 output_project_id，勿使用路径、SHA 或任务号", "gt_project_info")
        data = read(self.root / (pid+".json"))
        p = Path(data["path"])
        if not p.is_file() or digest(p) != data["sha256"] or key("P", str(p).casefold(), data["sha256"]) != pid:
            raise Problem("STALE_PROJECT", "源文件已变化或移走，请重新读取", "gt_project_info", path=str(p))
        return data

    def sweep(self):
        """Remove only owned, unchanged cache pairs, never projects or task directories."""
        if not self.root.is_dir() or self.root.is_symlink() or self.root.is_junction():
            return
        for index in self.root.glob("P*.cache"):
            if not re.fullmatch("P[0-9a-f]{24}", index.stem) or index.is_symlink():
                continue
            try:
                if time.time()-index.stat().st_mtime < 7*86400:
                    continue
                with self.cache_lock(index.stem):
                    if time.time()-index.stat().st_mtime < 7*86400:
                        continue
                    data = read(index)
                    table = index.with_suffix(".csv")
                    if (isinstance(data,dict) and data.get("file")==table.name and not table.is_symlink()
                            and table.is_file() and digest(table)==data.get("sha256")):
                        table.unlink()
                        index.unlink()
            except (OSError, ValueError):
                continue

    @contextmanager
    def cache_lock(self, pid):
        with (self.root / (pid+".lck")).open("a+b") as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise Problem("BUSY", "该工程正在生成缓存，请稍后再试") from exc
            yield

    def cached(self, pid):
        index = self.root / (pid+".cache")
        cache = index.with_suffix(".csv")
        try:
            # Windows file timestamps may lead the process clock by one timer tick.
            stamp = index.stat().st_mtime
            if index.is_symlink() or cache.is_symlink() or not -0.05 <= time.time()-stamp < 3600:
                return None
            item = read(index)
            if isinstance(item,dict) and "display" in item and item.get("file")==cache.name and digest(cache)==item.get("sha256"):
                return cache
        except (OSError, ValueError):
            pass
        return None

    def cache_info(self, pid):
        self.get(pid)
        index = self.root / (pid+".cache")
        meta = read(index)
        return dict(object_table_sha256=meta["sha256"],
                    object_table_age_seconds=round(max(0,time.time()-index.stat().st_mtime),3),
                    object_table_origin=meta.get("origin","legacy"),
                    display=meta.get("display",{}))

    def publish_cache(self, pid, table, display=None, *, origin="export"):
        cache = self.root / (pid+".csv")
        sha = digest(table)
        os.replace(table, cache)
        save(cache.with_suffix(".cache"), dict(file=cache.name, sha256=sha, display=display or {}, origin=origin))
        return cache

    async def table(self, pid):
        data = self.get(pid)
        with self.cache_lock(pid):
            hit = self.cached(pid)
            if hit:
                return hit
            table = self.root / (uuid4().hex + ".csv")
            try:
                result = await gt_background.execute("gt_project_export", dict(path=data["path"], output=str(table)))
                if result["source_sha256"] != data["sha256"]:
                    raise Problem("STALE_PROJECT", "导出版本不匹配，请重新读取", "gt_project_info", path=data["path"])
                self.get(pid)
                return self.publish_cache(pid, table, result.get("display"))
            finally:
                table.unlink(missing_ok=True)

    def seed_cache(self, pid, export, display=None, *, origin="audit"):
        import shutil
        with self.cache_lock(pid):
            table = self.root / (uuid4().hex + ".csv")
            try:
                shutil.copyfile(export, table)
                self.publish_cache(pid, table, display, origin=origin)
            finally:
                table.unlink(missing_ok=True)

    def task(self, tid, cancel=False):
        if not re.fullmatch("T[0-9a-f]{24}", tid):
            raise Problem("UNKNOWN_TASK", "任务编号无效")
        folder = self.root / tid
        receipt = folder / "state.json"
        if not receipt.is_file():
            raise Problem("UNKNOWN_TASK", "无此任务记录")
        if folder.is_symlink() or folder.is_junction() or receipt.is_symlink():
            raise Problem("OUTPUT_CHANGED","任务目录或回执不允许链接")
        try:
            result = read(receipt)
            if result.get("task_id",tid)!=tid or not isinstance(result["state"],str):
                raise ValueError
        except (KeyError,TypeError,ValueError):
            raise Problem("OUTPUT_CHANGED","任务回执损坏，禁止重放") from None
        if result["state"] == "running":
            with (folder/"lock").open("r+b") as lock:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    if cancel:
                        (folder / ("cancel-" + result["attempt"])).touch()
                        result["cancel_requested"] = True
                    return result
                result = read(receipt)
        _recovery(result, Path(result["output"]))
        if result["state"] == "done":
            if not isinstance(result.get("artifacts"),dict) or not result["artifacts"]:
                raise Problem("OUTPUT_CHANGED","缺少任务证据索引")
            for filename, sha in result["artifacts"].items():
                from gt_bundle import artifact
                p = artifact(folder,filename)
                if digest(p) != sha:
                    raise Problem("OUTPUT_CHANGED", "已发布结果缺失或变化，不会重新写入")
            if result.get("operation") in WRITES and "verification" not in result:
                detail = folder/"detail.json"
                old = read(detail) if str(detail) in result["artifacts"] else {}
                result.update(status(old))
        return result

    def _audit_task(self, base, refresh):
        # A refresh never mutates an old receipt, nor can it reset the failure budget.
        # Choose the next generation under a short cross-process lock. Concurrent
        # callers then share the ordinary per-task dispatch lock.
        with self.cache_lock(base):
            marker = self.root / (base + ".latest")
            generation = read(marker) if marker.exists() else 0
            if type(generation) is not int or generation < 0:
                raise Problem("OUTPUT_CHANGED", "检查索引异常")
            tid = key("T",base,generation) if generation else base
            receipt = self.root / tid / "state.json"
            if refresh and receipt.is_file() and read(receipt).get("state")=="done":
                generation += 1
                tid = key("T",base,generation)
                save(marker,generation)
            return tid

    async def run(self, pid, tool, params, resume=False, report=None, *, refresh=False):
        data = self.get(pid)
        # Keep the 0.7.4 write identity across upgrades and rollbacks.
        namespace = "0.7.4" if tool in WRITES else gt_background.VERSION
        tid = key("T", namespace, pid, tool, params)
        if refresh and (tool != "gt_project_audit" or resume):
            raise ValueError("仅新原厂只读检查可刷新，不能与恢复合用")
        if tool == "gt_project_audit":
            tid = self._audit_task(tid,refresh)
        folder = self.root / tid
        folder.mkdir(exist_ok=True)
        receipt = folder / "state.json"
        if folder.is_symlink() or folder.is_junction() or receipt.is_symlink() or (folder/"lock").is_symlink():
            raise Problem("OUTPUT_CHANGED","任务目录、锁和回执不允许链接")
        with (folder / "lock").open("a+b") as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return dict(ok=True, state="running", task_id=tid, next_tool="gt_task", next_args={"task_id":tid})
            single_file = tool=="gt_gtx_edit" or (tool=="gt_gtx_batch_layout" and not params.get("previews"))
            dest = folder / (("copy.GTY" if data["series"]==3000 else "copy.GTX") if single_file else "result")
            count = 0
            if receipt.exists():
                try:
                    old = read(receipt)
                    if old.get("task_id",tid)!=tid or old["state"] not in ("done","running","failed","interrupted","cancelled"):
                        raise ValueError
                except (ValueError,KeyError,TypeError,AttributeError):
                    raise Problem("OUTPUT_CHANGED","任务回执损坏，禁止重放") from None
                if old["state"] == "done":
                    return dict(self.task(tid), replayed=True)
                _recovery(old, dest)
                if not resume or not old.get("retryable") or old.get("retry_after_ms"):
                    return dict(old, replayed=True)
                count = 0 if old.get("retry_window_reset") else old.get("attempt_count", 1)
            if dest.exists():
                raise Problem("OUTPUT_EXISTS", "输出已存在，禁止覆盖")
            attempt = uuid4().hex
            state = dict(started_unix_ms=time.time_ns()//1000000, attempt=attempt, task_id=tid, project_id=pid, operation=tool, output=str(dest), state="running", ok=True)
            state.update(attempt_count=count + 1, max_attempts=MAX_ATTEMPTS)
            if tool == "gt_design_preview":
                state["screens"] = params["screens"]
                options={k:True for k in ("asset_hashes","native_groups") if params.get(k)}
                if options:state["preview_options"]=options
            save(receipt, state)

            async def progress(progress, total=None, message=None):
                state.update(progress=progress, total=total, message=message)
                save(receipt, state)
                if report:
                    await report(progress, total, f"{tid} {message or ''}")

            try:
                await progress(0, None, "开始隔离操作")
                args = dict(params, path=data["path"], output=str(dest))
                if tool != "gt_project_audit":
                    args["expected_sha256"] = data["sha256"]
                if tool=="gt_gty_patch" and params.get("previews"):
                    pages=list(dict.fromkeys(c["screen"] for c in params["changes"]))
                    original=await self.run(pid,"gt_design_preview",dict(screens=pages),report=report)
                    if original.get("state")!="done" or not original.get("ok"):
                        raise Problem("PREVIEW_UNAVAILABLE","修改前截图未就绪，未写入。请核查原图任务")
                    images={page:dict(path=p,sha256=original["artifacts"][p])
                            for page,p in zip(pages,original["images"],strict=True)}
                    args["_baseline"]=dict(task_id=original["task_id"],source_sha256=original["source_sha256"],
                                           display=original["display"],images=images)
                flag = folder / ("cancel-" + attempt)
                result = await gt_background.execute(tool, args, progress=progress, cancelled=flag.exists)
                for key_name in ("call_id","phase_ms","elapsed_seconds","isolation"):
                    if key_name in result:
                        state[key_name] = result[key_name]
                if tool == "gt_gtx_edit":
                    state.update(shared=True,edited=len(result["changes"]),
                                 scope="共享注释表冷重开验证，未运行原厂画面检查")
                if tool == "gt_design_preview":
                    state["screens"] = result.get("screens",[])
                    if result.get("window_render") is not None:state["window_render"]=result["window_render"]
                    if result.get("native_groups") is not None:state["native_groups"]=result["native_groups"]
                    if result.get("asset_hashes") is not None:state["asset_hashes"]=result["asset_hashes"]
                    state["images"] = [str(dest/"preview"/(s+".png")) for s in state["screens"]]
                if result["source_sha256"] != data["sha256"]:
                    raise ValueError("操作期间源文件版本变化")
                self.get(pid)
                if tool == "gt_project_audit" and result.get("export") and not result.get("object_cache_seeded"):
                    with suppress(OSError, Problem):
                        self.seed_cache(pid, result["export"], result.get("display"))
                if tool in WRITES:
                    copy = dest if single_file else dest / ("project.GTY" if data["series"]==3000 else "project.GTX")
                    if not result["cold_reopen"] or digest(copy) != result["sha256"]:
                        raise ValueError("副本核验失败")
                    if result.get("output_project_id"):
                        registered=self.get(result["output_project_id"])
                        if registered["sha256"]!=result["sha256"] or Path(registered["path"])!=copy.resolve():
                            raise ValueError("已发布的副本标识或版本不匹配")
                    else:
                        registered=self.info(copy)
                    state.update(output_project_id=registered["project_id"], cold_reopen=True)
                    state.update(status(result),project_file=str(copy),source_unchanged=True,
                                 planned_changes=len(params.get("changes",[])))
                    if params.get("previews"):
                        for part in ("before_preview","preview"):
                            state[part]=[str(p) for p in sorted((dest/part).glob("*.png"))]
                        if result.get("preview_count"):
                            state["preview_evidence"] = dict(pairs=result["preview_count"],
                                file=str(dest/"differences.json"), key="preview_pairs", visual_verified=False)
                    if not single_file:
                        state["differences"]=str(dest/"differences.json")
                        state["export_differences"]=result.get("export_differences")
                    proof=result["verified"] if isinstance(result.get("verified"),dict) else {}
                    if proof.get("linked_readback"):
                        state.update(linked_readback=proof["linked_readback"], visual_verified=proof.get("visual_verified", False))
                    if proof.get("window_evidence"):
                        state["window_sizes_confirmed"]=len(proof["window_evidence"]["reproduced_on_source"])
                artifacts = [dest] if single_file else [p for p in dest.rglob("*") if p.is_file()]
                if not artifacts:
                    raise ValueError("输出为空")
                save(folder / "detail.json", result)
                artifacts.append(folder / "detail.json")
                state.update(state="done", progress=1, total=1, message="已完成",
                             detail=str(folder/"detail.json"), artifacts={str(p):digest(p) for p in artifacts})
                if state.get("delivery_ready") is False:
                    state.update(message="副本仅供复核。请检查 verification 和 detail，未通过交付核验。")
                for k in ("errors","warnings","edited","modified","skipped","objects","execution",
                          "source_sha256","sha256","export","check","elapsed_seconds","note",
                          "in_place","edit_execution","shared_tables_verified","property_dialogs","preflight_reused","visual_verified","startup_screen"):
                    if k in result and not isinstance(result[k], (dict,list)):
                        state[k] = result[k]
                steps=result.get("steps",{})
                preview_ms={k:round(1000*steps[v],3) for k,v in (("before","before_preview"),("after","preview")) if v in steps}
                if result.get("preview_steps"):
                    preview_ms["after"]=round(result["preview_steps"]["preview"]*1000,3)
                    state["before_preview_reused"]=bool(original.get("replayed"))
                    if not state["before_preview_reused"]:
                        preview_ms["before"]=original.get("preview_ms",{}).get("after")
                    state["before_preview_task"]=original["task_id"]
                if preview_ms:
                    state["preview_ms"]=preview_ms
                if result.get("display"):
                    state["display"] = result["display"]
                if result.get("object_cache_seeded"):
                    state["object_cache_seeded"] = True
                if "after" in result and isinstance(result["after"], dict):
                    state.update({k:result["after"][k] for k in ("errors","warnings") if k in result["after"]})
            except InterruptedError as exc:
                state.update(ok=False, state="cancelled", message=str(exc), error_code="CANCELLED", **getattr(exc,"patch_trace",{}))
            except Exception as exc:
                state.update(error(exc), state="failed")
            except BaseException:
                state.update(ok=False, state="interrupted", error_code="INTERRUPTED", message="任务中断，先核对输出")
                raise
            finally:
                state["finished_unix_ms"] = time.time_ns()//1000000
                _recovery(state, dest)
                if tool in WRITES and state["state"]!="done":
                    state.update(status(state))
                save(receipt, state)
            return state

