"""V1.3 manifests and independently callable native all-data checks."""

import json
import shutil
import tempfile
import uuid
from itertools import combinations
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from edit_guard import (
    EditChanges,
    Snapshot,
    differences,
    disk_check_many,
    image_check,
    independent,
    reference_check_many,
    require,
)

MAX_ITEMS = 20


class BatchItem(BaseModel):
    """同一份源工程上的记录。allow_reflow 只作用于本项。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    page: str = Field(pattern=r"^(?:[0-9]{1,8}|G[0-9]{4})$")
    offset: int = Field(ge=0)
    changes: EditChanges
    allow_reflow: bool = False


Manifest = Annotated[list[BatchItem], Field(min_length=1, max_length=MAX_ITEMS)]


def box(t, changes):
    width, height = t.get("extent", (None, None))
    x = changes.get("x", t["anchor_x"] - 2)
    y = changes.get("y", t["anchor_y"] - 2)
    w = changes.get("width", width)
    h = changes.get("height", height)
    if w is None or h is None:
        return None
    require(
        w > 0
        and h > 0
        and 0 <= x <= t.get("screen_size", t["base_size"])[0] - w
        and 0 <= y <= t.get("screen_size", t["base_size"])[1] - h,
        "目标边界超出画面",
    )
    return (x, y, x + w, y + h)


def intersects(a, b):
    return (
        a
        and b
        and max(a[0], b[0]) < min(a[2], b[2])
        and max(a[1], b[1]) < min(a[3], b[3])
    )


def conflicts(targets, initial, final):
    """Compare only known bounds among the selected records. Shared addresses are valid."""
    for i, j in combinations(range(len(targets)), 2):
        if targets[i]["screen"] != targets[j]["screen"]:
            continue
        if intersects(final[i], final[j]) and not intersects(initial[i], initial[j]):
            raise ValueError(f"清单第 {i + 1} 和第 {j + 1} 项会产生新的目标重叠")


def prepare(snapshot, items):
    ops = []
    for i, item in enumerate(TypeAdapter(Manifest).validate_python(items), 1):
        try:
            t = snapshot.target(item.page, item.offset)
            changes = item.changes.model_dump(exclude_none=True)
            snapshot.validate(t, changes)
            ops.append(dict(target=t, changes=changes, allow_reflow=item.allow_reflow))
        except ValueError as e:
            raise ValueError(f"清单第 {i} 项，{e}") from e
    targets = [op["target"] for op in ops]
    independent(snapshot, targets)
    conflicts(
        targets,
        [box(t, {}) for t in targets],
        [box(op["target"], op["changes"]) for op in ops],
    )
    return ops


def publish(source, sha, category, report, artifacts):
    """One directory rename. The source is never an output or an overwrite target."""
    root = Path.home() / "Documents" / "keyence-vtstudio-mcp" / category
    root.mkdir(parents=True, exist_ok=True)
    batch = category == "edits"
    prefix = (
        "structure_"
        if batch and "operation" in report
        else ("batch_" if batch else "check_")
    )
    dest = root / (prefix + uuid.uuid4().hex)
    metadata = "diff.json" if batch else "check.json"
    report.update(directory=str(dest), artifacts=list(artifacts))
    if batch:
        report.update(copy=str(dest / "edited.vfx"), diff=str(dest / metadata))
    else:
        report.update(report=str(dest / metadata), screenshot=str(dest / "check.png"))
    with tempfile.TemporaryDirectory(dir=root, prefix=".pending_") as tmp:
        staged = Path(tmp) / "verified"
        staged.mkdir()
        for name, path in artifacts.items():
            require(path.is_file() and path.stat().st_size > 0, f"缺少证据文件 {name}")
            shutil.copyfile(path, staged / name)
            require(sha(path) == sha(staged / name), f"交付文件不一致 {name}")
        if batch:
            require(
                sha(staged / "edited.vfx") == report["copy_sha256"],
                "重开与交付副本不一致",
            )
        (staged / metadata).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), "utf8"
        )
        require(sha(Path(source["path"])) == source["sha256"], "交付前源工程发生变化")
        staged.rename(dest)
    return report


def invoke(source, status, sha, worker, folder, origin, digest, view, ops=None):
    require(
        status.get("file_version") == "8.56",
        "本地校验和批量副本编辑仅验证了简体中文 VT5 8.56",
    )
    folder.mkdir()
    path = folder / "snapshot.vfx"
    shutil.copyfile(origin, path)
    require(sha(path) == digest, "临时副本哈希不符")
    job = dict(exe=status["exe"], out=str(folder), copy=str(path), view=view, ops=ops)
    result = worker(job, 420 if view == "project_check" else 1500)
    require(sha(Path(source["path"])) == source["sha256"], "执行期间源工程发生变化")
    apply = view == "batch_apply"
    if not apply:
        require(sha(path) == digest, "只读检查期间副本变化")
    if ops:
        require(
            result["saved"] is apply and len(result["values"]) == len(ops),
            "批次不完整或保存状态不符",
        )
        require(
            result["check"]["passed"] is True
            and result["check"]["confirmed"] is True
            and result["check"]["result"] == "正常",
            "原厂全数据校验未确认正常",
        )
    return result


def project_check(source, status, version, sha, worker):
    with tempfile.TemporaryDirectory(prefix="vtcheck_") as tmp:
        out = Path(tmp) / "check"
        result = invoke(
            source,
            status,
            sha,
            worker,
            out,
            Path(source["path"]),
            source["sha256"],
            "project_check",
        )
        report = dict(
            version=version,
            software=status["file_version"],
            project=source,
            source_hash_verified=True,
            **result,
            coverage="原厂本地全数据校验，未与设备比对，未仿真。",
        )
        return publish(source, sha, "checks", report, {"check.png": out / "check.png"})


def batch(
    source,
    status,
    version,
    sha,
    worker,
    expected_sha256,
    items,
    validate_only=False,
    *,
    structure_operation=None,
):
    require(type(validate_only) is bool, "validate_only 必须为布尔值")
    require(
        expected_sha256 == source["sha256"], "源文件 SHA-256 已变化，请重新定位全部目标"
    )
    path = Path(source["path"])
    with tempfile.TemporaryDirectory(prefix="vtbatch_") as tmp:
        original = Path(tmp) / "original.vfx"
        shutil.copyfile(path, original)
        require(sha(original) == expected_sha256, "源文件在复制期间变化")
        old = Snapshot(original)
        ops = prepare(old, items)
        targets = [op["target"] for op in ops]
        pages = list(dict.fromkeys(t["page"] for t in targets))
        report = dict(
            version=version,
            project=source,
            source_hash_verified=True,
            count=len(ops),
            page_count=len(old.ids),
            edited_pages=pages,
            validate_only=validate_only,
        )
        if structure_operation is not None:
            report.update(operation=structure_operation, route="native_batch")
        require(sha(path) == expected_sha256, "离线核对期间源工程变化")
        if validate_only:
            return dict(
                report,
                items=ops,
                native_saved=False,
                reopened=False,
                native_checked=False,
                coverage="仅离线检查布局、字段、重复记录与清单内可知边界。未启动原厂、未保存、未校验原厂数据。",
            )
        before, after = Path(tmp) / "before", Path(tmp) / "after"
        a = invoke(
            source,
            status,
            sha,
            worker,
            before,
            original,
            expected_sha256,
            "batch_apply",
            ops,
        )
        saved = before / "snapshot.vfx"
        digest = sha(saved)
        require(digest != expected_sha256, "未生成有效修改")
        new = Snapshot(saved)
        updated = disk_check_many(
            old, new, [(op["target"], op["changes"]) for op in ops]
        )
        images = image_check(old, new, ops, updated)
        verify = [dict(target=u, changes={}) for u in updated]
        b = invoke(
            source, status, sha, worker, after, saved, digest, "batch_verify", verify
        )
        require(
            a["pages"] == b["pages"]
            and sorted(old.ids) == sorted(p["id"] for p in b["pages"]),
            "重开后原厂页面目录不符",
        )
        metrics_before = a["check"]["metrics"]
        metrics_after = b["check"]["metrics"]
        require(
            metrics_before.get("images") == images["original"]
            and metrics_after.get("images") == images["total"],
            "原厂图像数与磁盘图像记录不相符",
        )
        require(
            metrics_before.keys() == metrics_after.keys(), "原厂校验前后读数集合变化"
        )
        metric_changes = {
            k: dict(before=v, after=metrics_after[k])
            for k, v in metrics_before.items()
            if v != metrics_after[k]
        }
        require(
            set(metric_changes) <= {"images", "used_kbyte"},
            "原厂页面、声音或容量上限发生变化",
        )
        deltas = []
        refs = []
        for i, (op, u, left, right) in enumerate(
            zip(ops, updated, a["values"], b["values"], strict=True), 1
        ):
            t = op["target"]
            try:
                old.verify_values(t, left)
                new.verify_values(u, right)
                delta = differences(left, right, op["changes"], op["allow_reflow"])
            except ValueError as e:
                raise ValueError(f"清单第 {i} 项，{e}") from e
            deltas.append(
                dict(
                    item=i,
                    **op,
                    updated_target=u,
                    before=left,
                    after=right,
                    differences=delta,
                    automatic_geometry=sorted(set(delta) - set(op["changes"])),
                )
            )
            refs.append((t, left, op["changes"]))
        conflicts(
            targets,
            [box(t, v) for t, v in zip(targets, a["values"], strict=True)],
            [box(t, v) for t, v in zip(updated, b["values"], strict=True)],
        )
        references = reference_check_many(before, after, refs)
        report.update(
            software=status["file_version"],
            items=deltas,
            copy_sha256=digest,
            checks=dict(before=a["check"], after=b["check"]),
            references=references,
            images=images,
            metric_changes=metric_changes,
            native_saved=True,
            native_checked=True,
            reopened=True,
            editor_pids=[a["pid"], b["pid"]],
            zoom=[a["zoom"], b["zoom"]],
            screens_checked=len(old.screens),
            coverage="原厂保存与冷重开，校验前后全部数据、两种交叉参考、画面记录及目标属性。未仿真、未下载、未现场验证。",
        )
        artifacts = {"edited.vfx": after / "snapshot.vfx"}
        for stage, folder in (("before", before), ("after", after)):
            for filename in (
                "check.png",
                "first.csv",
                "all.csv",
                *(p + ".png" for p in pages),
            ):
                artifacts[f"{stage}_{filename}"] = folder / filename
        return publish(source, sha, "edits", report, artifacts)
