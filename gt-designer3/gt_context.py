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

SERIES = {".gtw": 1000, ".gtx": 2000, ".gty": 3000}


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
    if "仅支持双状态 Rect_12" in str(exc) or "仅支持简单注释文字色" in str(exc):
        return dict(ok=False,error_code="UNSUPPORTED_SHAPE",retryable=False,message=str(exc)[:450])
    busy = "另一个 GT 后台任务" in str(exc)
    code = ("BUSY" if busy else "TIMEOUT" if isinstance(exc, TimeoutError)
            else "INVALID_INPUT" if isinstance(exc, ValueError) else "OPERATION_FAILED")
    return dict(ok=False, error_code=code, message=str(exc)[:450], retryable=busy,
                hint="等待当前任务完成后再试" if busy else "核对路径、系列和参数，勿重复相同请求")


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
            raise Problem("UNKNOWN_PROJECT", "请用工程路径获取标识", "gt_project_info")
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
            if index.is_symlink() or cache.is_symlink() or not 0 <= time.time()-index.stat().st_mtime < 3600:
                return None
            item = read(index)
            if isinstance(item,dict) and "display" in item and item.get("file")==cache.name and digest(cache)==item.get("sha256"):
                return cache
        except (OSError, ValueError):
            pass
        return None

    def publish_cache(self, pid, table, display=None):
        cache = self.root / (pid+".csv")
        sha = digest(table)
        os.replace(table, cache)
        save(cache.with_suffix(".cache"), dict(file=cache.name, sha256=sha, display=display or {}))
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

    def seed_cache(self, pid, export, display=None):
        import shutil
        with self.cache_lock(pid):
            table = self.root / (uuid4().hex + ".csv")
            try:
                shutil.copyfile(export, table)
                self.publish_cache(pid, table, display)
            finally:
                table.unlink(missing_ok=True)

    def task(self, tid, cancel=False):
        if not re.fullmatch("T[0-9a-f]{24}", tid):
            raise Problem("UNKNOWN_TASK", "任务编号无效")
        folder = self.root / tid
        receipt = folder / "state.json"
        if not receipt.is_file():
            raise Problem("UNKNOWN_TASK", "无此任务记录")
        result = read(receipt)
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
                if result["state"] == "running":
                    result.update(state="interrupted", ok=False, error_code="INTERRUPTED",
                                  message="进程已退出。核对输出，未发布时可显式恢复。")
        if result["state"] == "done":
            for filename, sha in result["artifacts"].items():
                p = Path(filename)
                if not p.is_file() or digest(p) != sha:
                    raise Problem("OUTPUT_CHANGED", "已发布结果缺失或变化，不会重新写入")
        return result

    async def run(self, pid, tool, params, resume=False, report=None):
        data = self.get(pid)
        # Keep the 0.7.4 write identity across upgrades and rollbacks.
        namespace = "0.7.4" if tool in ("gt_gtx_patch", "gt_gtx_batch_layout","gt_gtx_edit") else gt_background.VERSION
        tid = key("T", namespace, pid, tool, params)
        folder = self.root / tid
        folder.mkdir(exist_ok=True)
        receipt = folder / "state.json"
        with (folder / "lock").open("a+b") as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return dict(ok=True, state="running", task_id=tid, next_tool="gt_task", next_args={"task_id":tid})
            single_file = tool in ("gt_gtx_batch_layout","gt_gtx_edit")
            dest = folder / ("copy.GTX" if single_file else "result")
            if receipt.exists():
                old = read(receipt)
                if old["state"] == "done":
                    old = self.task(tid)
                if old["state"] == "done" or not resume or dest.exists():
                    if old["state"] == "running":
                        old.update(ok=False, state="interrupted", message="检查输出后用 resume=true 恢复")
                    return dict(old, replayed=True)
                if old["state"] == "failed" and not old.get("retryable"):
                    return dict(old, replayed=True)
            if dest.exists():
                raise Problem("OUTPUT_EXISTS", "输出已存在，禁止覆盖")
            attempt = uuid4().hex
            state = dict(started_unix_ms=time.time_ns()//1000000, attempt=attempt, task_id=tid, project_id=pid, operation=tool, output=str(dest), state="running", ok=True)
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
                flag = folder / ("cancel-" + attempt)
                result = await gt_background.execute(tool, args, progress=progress, cancelled=flag.exists)
                for key_name in ("call_id","phase_ms","elapsed_seconds"):
                    if key_name in result:
                        state[key_name] = result[key_name]
                if tool == "gt_gtx_edit":
                    state.update(shared=True,edited=len(result["changes"]),
                                 scope="共享注释表冷重开验证，未运行原厂画面检查")
                if tool == "gt_design_preview":
                    state["screens"] = result.get("screens",[])
                    state["images"] = [str(dest/"preview"/(s+".png")) for s in state["screens"]]
                if result["source_sha256"] != data["sha256"]:
                    raise ValueError("操作期间源文件版本变化")
                self.get(pid)
                if tool == "gt_project_audit" and result.get("export") and not result.get("object_cache_seeded"):
                    with suppress(OSError, Problem):
                        self.seed_cache(pid, result["export"], result.get("display"))
                if tool in ("gt_gtx_patch", "gt_gtx_batch_layout","gt_gtx_edit"):
                    copy = dest if single_file else dest / "project.GTX"
                    if not result["cold_reopen"] or digest(copy) != result["sha256"]:
                        raise ValueError("副本核验失败")
                    state.update(output_project_id=self.info(copy)["project_id"], cold_reopen=True)
                artifacts = [dest] if single_file else [p for p in dest.rglob("*") if p.is_file()]
                if not artifacts:
                    raise ValueError("输出为空")
                save(folder / "detail.json", result)
                artifacts.append(folder / "detail.json")
                state.update(state="done", progress=1, total=1, message="已完成",
                             detail=str(folder/"detail.json"), artifacts={str(p):digest(p) for p in artifacts})
                for k in ("errors","warnings","edited","modified","skipped","objects","execution",
                          "source_sha256","sha256","export","check","elapsed_seconds","note"):
                    if k in result and not isinstance(result[k], (dict,list)):
                        state[k] = result[k]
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
                state.update(ok=False, state="interrupted", message="任务中断，先核对输出")
                raise
            finally:
                state["finished_unix_ms"] = time.time_ns()//1000000
                save(receipt, state)
            return state

