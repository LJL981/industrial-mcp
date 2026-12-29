"""Durable, opt-in page checkpoints and idempotent publication for gt_build."""
import hashlib
import json
import msvcrt
import re
from pathlib import Path
from uuid import uuid4

import gt_background as bg
from gt_checks import require
from gt_context import Store, digest, error, read, save


def build_deadline(plan,counts):
    """Allow time for guarded native property writes, including staged readback."""
    if not plan.page_creation:
        return 120+counts["objects"]*6+counts["screens"]*3
    budget=120+counts["screens"]*27+len(plan.overlays)*45
    for page in plan.pages:
        for i in page.items:
            if i.kind=="位开关":
                budget+=18+8*sum(bool(v) for v in (
                    i.lamp_device,i.visible_when_on or i.visible_when_off,i.enabled_when_on or i.enabled_when_off))
            elif i.number_spec and i.number_spec.input_configuration:
                budget+=90
            elif i.character_code or (i.number_spec and i.number_spec.format=="REAL"):
                budget+=32
            elif i.kind=="文本":
                budget+=9
            else:
                budget+=20
    return budget


def identity(plan):
    import layout_gt as gt
    spec = dict(plan=plan.model_dump(), server=bg.VERSION, isolation=bg.POLICY,
                editor=gt.EDITORS[plan.series][1])
    raw = json.dumps(spec, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def directory(tid):
    require(re.fullmatch(r"B[0-9a-f]{24}", tid), "构建编号无效")
    root = Store().root
    path = root / tid
    for d in (root.parent, root, path):
        require(not d.is_symlink() and not d.is_junction(), "构建任务禁止链接目录")
    if path.exists():
        require(not any(f.is_symlink() or f.is_junction() for f in path.iterdir()), "构建缓存禁止链接")
    return path


def snapshot(folder, plan, tmp, completed, stage):
    """Keep the previous committed generation until both new files are durable."""
    if not folder:
        return
    folder = Path(folder)
    token = uuid4().hex
    data = tmp.read_bytes()
    require(data, "工程快照为空")
    dest = folder / (token + ".part")
    with dest.open("xb") as f:
        f.write(data)
    mark = folder / "checkpoint.json"
    previous = read(mark) if mark.exists() else {}
    save(mark, dict(plan_sha256=identity(plan), stage=stage, completed=completed,
                    token=token, sha256=hashlib.sha256(data).hexdigest()))
    discard(folder, previous)


def discard(folder, meta):
    token = meta.get("token", "")
    if re.fullmatch("[0-9a-f]{32}", token):
        (folder / (token + ".part")).unlink(missing_ok=True)


def restore(folder, plan, tmp):
    meta = read(Path(folder) / "checkpoint.json")
    require(meta["plan_sha256"] == identity(plan) and re.fullmatch("[0-9a-f]{32}", meta["token"]),
            "清单或编辑器版本已变化")
    data = (Path(folder) / (meta["token"] + ".part")).read_bytes()
    require(hashlib.sha256(data).hexdigest() == meta["sha256"], "构建快照已变化")
    with tmp.open("xb") as f:
        f.write(data)
    return meta


def artifacts(path):
    require(path.is_dir() and not path.is_symlink() and not path.is_junction(), "工程输出目录失效")
    files = {}
    for item in path.iterdir():
        require(item.is_file() and not item.is_symlink(), "工程证据必须为普通文件")
        files[item.name] = digest(item)
    require("receipt.json" in files, "缺少构建回执")
    return files


def replay(folder, state):
    dest = Path(state["output"])
    manifest = read(folder / "publish.json")
    require(state.get("isolation_policy")==bg.POLICY and manifest["task_id"] == state["task_id"]
            and manifest["plan_sha256"] == state["plan_sha256"]
            and artifacts(dest) == manifest["files"], "已发布工程或证据变化，禁止重复写入")
    detail = read(dest / "receipt.json")
    require(detail["cold_reopen"] and detail["sha256"] == manifest["files"].get(detail["project"]),
            "工程与回执不一致")
    result = {k:v for k,v in detail.items() if k not in ("matches", "plan", "evidence")}
    if "evidence_sha256" in detail:
        result["receipt_sha256"]=manifest["files"]["receipt.json"]
    bg.register_output(result, dest)
    return dict(result, ok=True, state="done", task_id=state["task_id"], replayed=True)


def locked(handle):
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return True
    return False


def status(tid, cancel=False):
    folder = directory(tid)
    require((folder / "state.json").is_file(), "构建尚未启动或编号不存在")
    with (folder / "lock").open("r+b") as handle:
        running = locked(handle)
        state = read(folder / "state.json")
        require(state["task_id"] == tid, "构建任务记录不匹配")
        if running:
            if cancel and state["state"] == "running":
                (folder / ("cancel-" + state["attempt"])).touch()
                state["cancel_requested"] = True
            return state
        if Path(state["output"]).exists() or state["state"] == "done":
            return replay(folder, state)
        if state["state"] == "running":
            state.update(ok=False, state="interrupted")
        state["checkpoint_available"] = (folder / "checkpoint.json").is_file()
        return state


async def run(plan, output, tid, resume, report, timeout):
    from gt_builder import requires_fresh_build
    require(not (requires_fresh_build(plan) and resume), "建页、模板、控制字或格式构建不支持恢复")
    import layout_gt as gt
    from gt_builder import MODELS
    gt.editor("project" + MODELS[plan.series][3])
    dest = Path(output).resolve()
    fingerprint = identity(plan)
    folder = directory(tid)
    folder.mkdir(parents=True,exist_ok=True)
    receipt = folder / "state.json"
    with (folder / "lock").open("a+b") as handle:
        if locked(handle):
            if receipt.exists():
                active = read(receipt)
                require(active["plan_sha256"] == fingerprint and Path(active["output"]) == dest,
                        "运行任务的清单或输出不匹配")
            return dict(state="running", task_id=tid, next_tool="gt_task", next_args=dict(task_id=tid))
        previous = read(receipt) if receipt.exists() else None
        if previous:
            require(previous["task_id"] == tid and previous["plan_sha256"] == fingerprint
                    and Path(previous["output"]) == dest, "构建清单、输出或版本不匹配")
            if dest.exists() or previous["state"] == "done":
                return replay(folder, previous)
            require(not requires_fresh_build(plan), "建页、模板、控制字或格式构建中断，请重新预检并指定新输出目录")
            require(resume, "中断任务须核对进度后显式 resume=true")
        else:
            require(not resume and not dest.exists() and dest.parent.is_dir(), "新构建需要新目录，恢复需要原任务")
        state = dict(task_id=tid, plan_sha256=fingerprint, output=str(dest), state="running", isolation_policy=bg.POLICY,
                     attempt=uuid4().hex, operation="gt_build", ok=True)
        flag = folder / ("cancel-" + state["attempt"])
        save(receipt, state)

        async def progress(progress, total=None, message=None):
            state.update(progress=progress, total=total, message=message)
            save(receipt, state)
            if report:
                await report(progress, total, f"{tid} {message or ''}")

        try:
            await progress(0, None, "恢复检查" if resume else "准备构建")
            if flag.exists():
                raise InterruptedError("构建启动前已取消，未启动编辑器")
            params = dict(plan=plan, output=str(dest), job_dir=str(folder),
                          resume=resume and (folder / "checkpoint.json").is_file())
            result = await bg.execute("gt_build", params, timeout=timeout, progress=progress, cancelled=flag.exists)
            state.update(state="done", message="已完成", sha256=result["sha256"])
            if (folder / "checkpoint.json").exists():
                discard(folder, read(folder / "checkpoint.json"))
                (folder / "checkpoint.json").unlink(missing_ok=True)
            return dict(result, task_id=tid, state="done", replayed=False)
        except Exception as exc:
            state.update(error(exc), state="cancelled" if isinstance(exc, InterruptedError) else "failed",
                         checkpoint_available=(folder / "checkpoint.json").exists())
            if isinstance(exc,(bg.IsolationError,bg.IsolationCleanupError)):
                state.update(incident_id=tid+"-"+state["attempt"],retryable=False)
            return state
        except BaseException:
            state.update(ok=False, state="interrupted")
            raise
        finally:
            save(receipt, state)
