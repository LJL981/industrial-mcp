"""Coordinate two disposable native runs. Only publish after all checks."""

import json
import shutil
import tempfile
import uuid
from pathlib import Path

from edit_guard import Snapshot, differences, disk_check, reference_check, require


def publish(base, source, sha, report, folders):
    base.mkdir(parents=True, exist_ok=True)
    dest = base / ("edit_" + uuid.uuid4().hex)
    page = report["target"]["page"]
    report.update(
        directory=str(dest), copy=str(dest / "edited.vfx"), diff=str(dest / "diff.json")
    )
    with tempfile.TemporaryDirectory(dir=base, prefix=".pending_") as tmp:
        stage = Path(tmp) / "result"
        stage.mkdir()
        edited = stage / "edited.vfx"
        shutil.copyfile(folders["after"] / "snapshot.vfx", edited)
        require(sha(edited) == report["copy_sha256"], "交付副本校验失败")
        for name, folder in folders.items():
            for key in ("first.csv", "all.csv", page + ".png"):
                file = folder / key
                require(file.stat().st_size > 0, "缺少原厂复核文件")
                out = stage / (
                    name + ".png" if key.endswith(".png") else name + "_" + key
                )
                shutil.copyfile(file, out)
        (stage / "diff.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), "utf8"
        )
        require(sha(source) == report["project"]["sha256"], "源工程在交付前发生变化")
        stage.rename(dest)
    return report


def run(
    source,
    status,
    version,
    sha,
    worker,
    page,
    offset,
    expected=None,
    changes=None,
    allow_reflow=False,
):
    require(status.get("file_version") == "8.56", "副本编辑仅验证了简体中文 VT5 8.56")
    require(type(offset) is int and offset >= 0, "记录偏移无效")
    apply = changes is not None
    if apply:
        require(type(allow_reflow) is bool, "allow_reflow 必须为布尔值")
        require(expected == source["sha256"], "源文件 SHA-256 与预期不同，请重新定位")
        require(changes, "不允许空修改")
    path = Path(source["path"])
    with tempfile.TemporaryDirectory(prefix="vtedit_") as tmp:
        folders = {name: Path(tmp) / name for name in ("before", "after")}
        before, after = folders.values()
        before.mkdir()
        # Keep an immutable baseline separate from the copy opened by VT STUDIO.
        original = Path(tmp) / "original.vfx"
        shutil.copyfile(path, original)
        require(sha(original) == source["sha256"], "源文件在复制期间变化")
        old = Snapshot(original)
        target = old.target(page, offset)
        if apply:
            old.validate(target, changes)

        def invoke(folder, view, t, f, digest):
            copy = folder / "snapshot.vfx"
            shutil.copyfile(f, copy)
            require(sha(copy) == digest, "临时副本哈希不符")
            job = dict(
                exe=status["exe"],
                copy=str(copy),
                out=str(folder),
                view=view,
                target=t,
                ids=old.ids,
                changes=changes if view == "edit_apply" else {},
            )
            result = worker(job, 900 if view != "edit_target" else 120)
            require(result["saved"] == (view == "edit_apply"), "原厂保存状态异常")
            if view != "edit_apply":
                require(sha(copy) == digest, "只读复核过程中副本发生变化")
            require(sha(path) == source["sha256"], "执行期间源文件变化，拒绝交付")
            return result

        first = invoke(
            before,
            "edit_apply" if apply else "edit_target",
            target,
            original,
            source["sha256"],
        )
        old.verify_values(target, first["values"])
        report = dict(
            version=version,
            software=status["file_version"],
            project=source,
            target=target,
            source_hash_verified=True,
            page_count=len(old.ids),
        )
        if not apply:
            return dict(report, values=first["values"])
        saved = before / "snapshot.vfx"
        digest = sha(saved)
        require(digest != source["sha256"], "原厂保存未产生新内容")
        new = Snapshot(saved)
        updated = disk_check(old, new, target, changes)
        after.mkdir()
        second = invoke(after, "edit_verify", updated, saved, digest)
        require(first["pages"] == second["pages"], "重开后原厂目录有变化")
        new.verify_values(updated, second["values"])
        delta = differences(first["values"], second["values"], changes, allow_reflow)
        refs = reference_check(before, after, target, first["values"], changes)
        report.update(
            copy_sha256=digest,
            updated_target=updated,
            requested=changes,
            allow_reflow=allow_reflow,
            before=first["values"],
            after=second["values"],
            differences=delta,
            automatic_geometry=sorted(set(delta) - set(changes)),
            references=refs,
            native_saved=True,
            reopened=True,
            editor_pids=[first["pid"], second["pid"]],
            zoom=[first["zoom"], second["zoom"]],
            screens_checked=len(old.screens),
            coverage="磁盘副本，原厂重开，目标属性、画面记录、目录、MG/AM 文本及两种交叉参考。未做原厂数据检查、仿真或现场验证。",
        )
        base = Path.home() / "Documents" / "keyence-vtstudio-mcp" / "edits"
        return publish(base, path, sha, report, folders)
