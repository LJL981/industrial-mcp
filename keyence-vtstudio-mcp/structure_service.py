"""End-to-end structural validation. Only the native compressed save can be published."""

import hashlib
import shutil
import tempfile
from collections import Counter
from pathlib import Path

import bindings
import structure as st
from batch_service import batch, publish
from edit_guard import Snapshot, require


def references(before, after, op):
    report = {}
    for mode in ("first", "all"):

        def counts(root, mode=mode):
            rows = bindings.read_csv((root / (mode + ".csv")).read_bytes(), mode)
            return Counter(
                (p, w, label, addr, bw)
                for addr, bw, p, w, labels in rows
                for label in labels.split() or [""]
            )

        a, b = counts(before), counts(after)
        expected = a.copy()
        if op.action == "page_delete":
            expected = Counter({k: n for k, n in a.items() if k[0] != op.page})
        if op.action == "page_copy":
            for k, n in a.items():
                if k[0] == op.page:
                    require(k[1] == "B", "待复制页有非基本页引用")
                    expected[(op.new_page, *k[1:])] += n
        require(
            expected == b,
            f"原厂 {mode} 引用并非预定变化，缺少 {(expected - b).most_common(2)}，新增 {(b - expected).most_common(2)}",
        )
        report[mode] = {
            "before": a.total(),
            "after": b.total(),
            "added": (b - a).total(),
            "removed": (a - b).total(),
        }
    return report


def changes(s, sc):
    result = []
    for i in sorted(s.screens.keys() | sc.keys()):
        raw = s.screens.get(i, (None, None))[1]
        if raw != sc.get(i):
            result.append(
                {
                    "screen": i,
                    "before": hashlib.sha256(raw).hexdigest() if raw else None,
                    "after": hashlib.sha256(sc[i]).hexdigest() if i in sc else None,
                }
            )
    return result


def inventory(source, sha, version, page):
    s = Snapshot(Path(source["path"]))
    idx, base, raw, _ = st.basic(s, page)
    rows = st.simple(s, page)
    require(sha(Path(source["path"])) == source["sha256"], "读取期间工程已变化")
    return {
        "project": source,
        "version": version,
        "page": page,
        "screen": idx,
        "base_offset": base,
        "objects": rows,
        "order": "从底层到顶层，offset 为工程绝对偏移，start/end/group 为画面相对偏移。",
        "size": list(st.packed_at(raw, 6, "HH")),
    }


def run(
    source, status, version, sha, worker, expected_sha256, operation, validate_only
):
    op = st.Operation.model_validate(operation)
    path = Path(source["path"])
    require(
        type(validate_only) is bool and expected_sha256 == source["sha256"],
        "源 SHA-256 不符或预检模式无效",
    )
    with tempfile.TemporaryDirectory(prefix="vts_") as tmp:
        root = Path(tmp)
        original = root / "source.vfx"
        shutil.copyfile(path, original)
        require(sha(original) == expected_sha256, "复制期间源工程发生变化")
        s = Snapshot(original)
        try:
            pg, sc, insert, png = st.plan(s, op)
        except st.ComplexScreen:
            if op.action not in ("move", "align"):
                raise
            items = st.native_motion(s, op)
            return batch(
                source,
                status,
                version,
                sha,
                worker,
                expected_sha256,
                items,
                validate_only,
                structure_operation=op.model_dump(exclude_none=True),
            )
        require(
            st.compose(s, s.directory_bytes, {i: b for i, (_, b) in s.screens.items()})
            == s.buf,
            "无法无损还原源画面记录顺序",
        )
        stage = root / "stage.vfx"
        stage.write_bytes(st.envelope(original, st.compose(s, pg, sc)))
        staged = Snapshot(stage)
        require(
            staged.directory_bytes == pg
            and {k: r for k, (_, r) in staged.screens.items()} == sc,
            "临时结构解析结果异常",
        )
        preview = None if insert else st.verify(s, staged, op, pg, sc, None)
        page = op.new_page or op.page
        if op.action == "page_delete":
            page = next(p for p in staged.ids if p.isdecimal())
        report = {
            "version": version,
            "project": source,
            "operation": op.model_dump(exclude_none=True),
            "route": "staged_structure",
            "source_hash_verified": True,
            "validate_only": validate_only,
            "planned_insert": insert,
            "edited_page": op.new_page or op.page,
            "capture_pages": {"before": op.page, "after": page},
            "native_saved": False,
            "reopened": False,
            "native_checked": False,
        }
        require(sha(path) == expected_sha256, "预检期间源工程发生变化")
        if validate_only:
            return dict(
                report,
                planned_change=preview,
                coverage="仅离线预检。新增控件的实际几何、图像归属、原厂校验与重开结果尚未确认。",
            )
        require(status.get("file_version") == "8.56", "仅支持简体中文 VT5 8.56")

        def invoke(folder, src, which, apply=False):
            folder.mkdir()
            dest = folder / "snapshot.vfx"
            shutil.copyfile(src, dest)
            digest = sha(src)
            require(sha(dest) == digest, "临时工程复制不一致")
            if apply and png:
                (folder / "i.png").write_bytes(png)
                require(sha(folder / "i.png") == op.image_sha256, "临时图像不一致")
            job = {
                "exe": status["exe"],
                "out": str(folder),
                "copy": str(dest),
                "view": "structure_apply" if apply else "structure_inspect",
                "page": which,
                "insert": insert if apply else None,
            }
            result = worker(job, 900)
            require(
                sha(path) == expected_sha256 and result["saved"] is apply,
                "源哈希或保存状态异常",
            )
            if apply:
                with dest.open("rb") as f:
                    require(
                        f.read(7)[2:] == b"-lh5-" and sha(dest) != digest,
                        "没有原厂压缩保存结果",
                    )
            else:
                check = result["check"]
                require(
                    sha(dest) == digest
                    and check["passed"]
                    and check["confirmed"]
                    and check["result"] == "正常",
                    "只读检查或原厂校验失败",
                )
            return result

        before, edit, after = root / "before", root / "edit", root / "after"
        a = invoke(before, original, op.page)
        pids = [a["pid"]]
        if op.action == "page_delete":
            # VT5 can exit on open if its saved editing view still refers to a removed page.
            # Let VT5 persist a surviving view. Never guess a startup-page field.
            retained = root / "retained"
            prepared = invoke(retained, original, page, True)
            pids.append(prepared["pid"])
            retained_path = retained / "snapshot.vfx"
            base = Snapshot(retained_path)
            st.verify(
                s,
                base,
                op,
                s.directory_bytes,
                {k: r for k, (_, r) in s.screens.items()},
                None,
            )
            stage.write_bytes(st.envelope(retained_path, st.compose(base, pg, sc)))
            st.verify(s, Snapshot(stage), op, pg, sc, None)
            report["retained_view"] = page
        b = invoke(edit, stage, page, True)
        saved = edit / "snapshot.vfx"
        digest = sha(saved)
        require(digest != expected_sha256, "工程没有变化")
        new = Snapshot(saved)
        validation = st.verify(s, new, op, pg, sc, insert)
        if insert:
            require(
                all(
                    validation["object"][k] == b["values"][k]
                    for k in ("x", "y", "width", "height")
                ),
                "原厂选中对象与磁盘记录不一致",
            )
        c = invoke(after, saved, page)
        require(
            sha(after / "snapshot.vfx") == digest and b["pages"] == c["pages"],
            "重开后的工程或目录发生变化",
        )
        left, right = a["check"]["metrics"], c["check"]["metrics"]
        require(
            left.keys() == right.keys()
            and all(
                left[k] == right[k]
                for k in left
                if k not in {"pages", "screens", "images", "used_kbyte"}
            ),
            "原厂校验读数发生其他变化",
        )
        require(
            left["images"] == validation["images"]["original"]
            and right["images"] == validation["images"]["total"]
            and right["screens"] - left["screens"] == len(new.screens) - len(s.screens),
            "原厂图像数或画面数与记录不一致",
        )
        refs = references(before, after, op)
        report.update(
            **validation,
            copy_sha256=digest,
            software=status["file_version"],
            checks={"before": a["check"], "after": c["check"]},
            references=refs,
            screen_changes=changes(s, {i: raw for i, (_, raw) in new.screens.items()}),
            native_saved=True,
            reopened=True,
            native_checked=True,
            editor_pids=pids + [b["pid"], c["pid"]],
            coverage="临时结构暂存、原厂关闭保存和新进程重开。核对目录、画面、两种引用、消息报警、变量、图像及原厂全数据校验。未证明间接跳转或脚本逻辑，未仿真或连接设备。",
        )
        artifacts = {"edited.vfx": after / "snapshot.vfx"}
        for label, folder, p in (("before", before, op.page), ("after", after, page)):
            for name in ("check.png", "first.csv", "all.csv", p + ".png"):
                artifacts[label + "_" + name] = folder / name
        return publish(source, sha, "edits", report, artifacts)
