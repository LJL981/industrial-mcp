"""Native GT Designer3 1.410 copy-only property changes and preview tasks."""

import ctypes
import json
import struct
import time
from contextlib import contextmanager, nullcontext
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pythoncom
import win32clipboard as cb
import win32con as wc
import win32gui as gui
import win32process
import win32ui

import layout_gt as gt
from gt_background import require_private
from gt_batch import _progress
from gt_checks import check_diff, require
from gt_fast import Timing, reports, session, write
from gt_page_editor import _clipboard, _command, _write, open_page
from gt_patch_native import (
    apply_group,
    changed,
    check_group,
    jpeg_proof,
    parse,
    prepare,
)
from gt_project_data import grouped, pick, save_json, verify
from gt_recent import preserve
from gtd_export import records
from native_gt import _lock, digest


@contextmanager
def private_project(source, output, expected, *, preview_only=False):
    require_private(clipboard=True)
    timer = Timing()
    dest = Path(output).resolve()
    require(
        not dest.exists() and dest.parent.is_dir() and not dest.suffix,
        "请指定新的无扩展名目录",
    )
    with _lock, TemporaryDirectory(ignore_cleanup_errors=True) as work:
        ext = ".GTY" if preview_only and Path(source).suffix.lower()==".gty" else ".GTX"
        tmp = Path(work) / ("G3" + uuid4().hex[:8] + ext)
        p, data, _ = gt._ready(source, tmp, "")
        sha = digest(data)
        require(expected.lower() == sha, "源工程版本已变化")
        write(tmp, data)
        dest.mkdir()
        pythoncom.CoInitialize()
        try:
            with preserve(tmp):
                yield p, tmp, dest, sha, timer
            require(p.read_bytes() == data, "源文件发生变化，未发布")
        finally:
            pythoncom.CoUninitialize()


def esc(w):
    v = w.guard()
    w.post(v, wc.WM_KEYDOWN, 27, 0x10001)
    w.post(v, wc.WM_KEYUP, 27, 0xC0010001)
    time.sleep(0.05)


def from_editor(w, command, fmt):
    seq = cb.GetClipboardSequenceNumber()
    _command(w, command)
    gt.pause_until(
        lambda: cb.GetClipboardSequenceNumber() != seq and cb.IsClipboardFormatAvailable(fmt),
        interval=0.025,
    )
    time.sleep(0.045)
    w.guard()
    with _clipboard():
        require(
            win32process.GetWindowThreadProcessId(cb.GetClipboardOwner())[1] == w.pid,
            "剪贴板来源异常",
        )
        return cb.GetClipboardData(fmt)


def grab(w, p, cut=False, select=True):
    open_page(w, p, interval=0.045)
    if select:
        _command(w, 0x207)
        time.sleep(0.08)
    return from_editor(
        w,
        0xE123 if cut else 0xE122,
        cb.RegisterClipboardFormat("GTD_CLIPBOARD_DRAWOBJ_GROUPS"),
    )


def _paste_new(w, b):
    """Keep a real owner on the private station until the new object is accepted."""
    require_private(clipboard=True)
    w.guard()
    fmt=cb.RegisterClipboardFormat("GTD_CLIPBOARD_DRAWOBJ_GROUPS")
    owner=gui.CreateWindow("STATIC","",wc.WS_POPUP,0,0,0,0,0,0,0,None)
    try:
        cb.OpenClipboard(owner)
        try:
            _write({fmt:b})
        finally:
            cb.CloseClipboard()
        seq=cb.GetClipboardSequenceNumber()
        with _clipboard():
            require(cb.GetClipboardOwner()==owner and cb.IsClipboardFormatAvailable(fmt),
                    "新对象私有剪贴板所有者不符")
            data=cb.GetClipboardData(fmt)
            require(data[:len(b)]==b and not any(data[len(b):]),"新对象私有剪贴板回读不符")
        # A synchronous WM_COMMAND can overtake the queued cut/selection
        # notifications. Let the editor consume the cut first. Paste only once.
        view=w.guard()
        gt.pause_until(lambda:gt.geometry(w.h)==[""]*4,2,interval=.03)
        require(w.guard()==view and cb.GetClipboardSequenceNumber()==seq and
                cb.GetClipboardOwner()==owner,"回填前画布或私有剪贴板变化")
        w.post(w.h,wc.WM_COMMAND,0xE125,0)
        time.sleep(.25)
        v=w.guard()
        require(v==view and cb.GetClipboardSequenceNumber()==seq and cb.GetClipboardOwner()==owner,
                "新对象回填过程中私有剪贴板发生变化")
        w.post(v,wc.WM_KEYDOWN,13,0x1C0001)
        w.post(v,wc.WM_KEYUP,13,0xC01C0001)
        time.sleep(.18)
    finally:
        gui.DestroyWindow(owner)


def paste(w, b, *, fresh=False):
    if fresh:
        return _paste_new(w,b)
    w.guard()
    with _clipboard():
        _write({cb.RegisterClipboardFormat("GTD_CLIPBOARD_DRAWOBJ_GROUPS"): b})
    seq = cb.GetClipboardSequenceNumber()
    _command(w, 0xE125)
    time.sleep(0.18)
    v = w.guard()
    require(cb.GetClipboardSequenceNumber() == seq, "粘贴时原厂数据发生变化")
    w.post(v, wc.WM_KEYDOWN, 13, 0x1C0001)
    w.post(v, wc.WM_KEYUP, 13, 0xC01C0001)
    time.sleep(0.16)


def paint(w):
    # PrintWindow forces the isolated editor to draw called windows before export.
    v = w.guard()
    _, _, width, height = gui.GetClientRect(v)
    dc = gui.GetDC(v)
    hdc = win32ui.CreateDCFromHandle(dc)
    mem = hdc.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    try:
        bmp.CreateCompatibleBitmap(hdc, width, height)
        mem.SelectObject(bmp)
        require(ctypes.windll.user32.PrintWindow(v, mem.GetSafeHdc(), 3), "编辑器未重绘")
    finally:
        mem.DeleteDC()
        hdc.DeleteDC()
        gui.ReleaseDC(v, dc)
        gui.DeleteObject(bmp.GetHandle())


@contextmanager
def expanded_view(w):
    """Render every child frame on a sufficiently large private viewport."""
    if w.series!=3000:
        yield
        return
    require_private(clipboard=True)
    w.guard()
    saved=gui.GetWindowPlacement(w.h)
    try:
        gui.ShowWindow(w.h,wc.SW_RESTORE)
        gui.SetWindowPos(w.h,0,0,0,3080,2150,wc.SWP_NOZORDER|wc.SWP_NOACTIVATE)
        time.sleep(.25)
        yield
    finally:
        gui.SetWindowPlacement(w.h,saved)


def maximize_view(w):
    mdi=gt.only(gt.children(w.h,"MDIClient"))
    frame=gui.SendMessage(mdi,wc.WM_MDIGETACTIVE,0,0)
    require(frame and gui.GetWindowText(frame).startswith(w.screen+":"),"活动画面不符")
    gui.SendMessage(mdi,wc.WM_MDIMAXIMIZE,frame,0)
    return gui.GetClientRect(w.guard())[2:]


def capture(w,pages,dest):
    with expanded_view(w):
        return _capture(w,pages,dest)


def _capture(w, pages, dest):
    from PIL import Image

    dest.mkdir()
    require_private(clipboard=True)
    w.guard()
    w.send_command(w.h,8293)
    try:
        for n, p in enumerate(pages):
            _progress(n, len(pages), "导出 " + p)
            open_page(w, p, interval=0.035)
            # The synchronous command completes before the forced native paint.
            # The clipboard sequence and editor PID are still checked per page.
            w.send_command(w.h,796)
            view=maximize_view(w) if w.series==3000 else None
            paint(w)
            esc(w)
            raw = from_editor(w, 37303, wc.CF_DIB)
            require(
                raw[:4] == struct.pack("<i", 40) and struct.unpack_from("<HI", raw, 14) == (32, 3),
                "未知画面格式",
            )
            header = struct.pack("<2sIHHI", b"BM", len(raw) + 14, 0, 0, 66)
            with Image.open(BytesIO(header + raw)) as im:
                if view:
                    require(view[0]>=im.width and view[1]>=im.height,f"{p} 视口 {view} 无法完整覆盖 {im.size}")
                im.save(dest / (p + ".png"))
    finally:
        w.guard()
        w.send_command(w.h,8293)


def _preview_pages(w, pages, dest, window_images, window_sizes):
    """Reuse a native image only within this same pre- or post-edit session."""
    needed = [page for page in pages if page not in window_sizes]
    if needed:
        capture(w,needed,dest)
    else:
        dest.mkdir()
    for page in pages:
        if page in window_sizes:
            name = page + ".png"
            write(dest/name,(window_images/name).read_bytes())


def preview(source, output, sha, screens, *, asset_hashes=False, native_groups=False):
    with private_project(source, output, sha, preview_only=True) as (_, tmp, dest, sha, timer):
        with session(tmp, "") as w:
            from gt_display import read_display
            display = read_display(w)
            data, check, *_ = reports(w, dest / "audit", timer, "original")
            pages = pick(grouped(data), screens)
            groups=None
            if native_groups:
                import gt_groups

                groups=gt_groups.inventory(w,data,pages)
            assets=None
            if asset_hashes:
                from gt_maintenance import image_evidence

                assets=image_evidence(w,data,pages)
            timer.mark("before_capture")
            capture(w, pages, dest / "preview")
            from gt_migration import window_proof
            coverage=window_proof(data,pages,dest/"preview",display)
            timer.mark("preview")
        timer.mark("close_preview")
    return dict(
        output=str(dest),
        screens=pages, display=display,asset_hashes=assets,native_groups=groups,window_render=coverage,
        source_sha256=sha,
        check=check,
        **timer.report(),
    )


def protected(w, groups):
    proof = {}
    for page, rows in groups.items():
        if any(i["kind"] == "JPEG" for i in rows):
            b = grab(w, page)
            _, js = parse(page, b, len(rows), image_only=True)
            proof[page] = jpeg_proof(b, js, rows)
            esc(w)
    return proof


def report_key(objects, check):
    return dict(
        editor=list(gt.EDITORS[2000][1]),
        layout="all-fields-v1",
        objects=digest(objects),
        check=digest(check),
    )


def load_checkpoint(source, sha):
    try:
        record = json.loads((source.parent / "receipt.json").read_text("utf8"))
    except (OSError, ValueError):
        return {}
    if (
        isinstance(record, dict)
        and record.get("schema") == "gtx-patch-v1"
        and record.get("sha256") == sha
        and record.get("cold_reopen") is True
        and isinstance(record.get("after"), dict)
    ):
        return record
    return {}


def baseline(w, source, dest, timer, checkpoint):
    # The source SHA was verified against the receipt. Read the exact bytes
    # used for the hash once so a concurrent edit cannot change the input.
    key = checkpoint.get("report_key")
    if key and checkpoint.get("cold_reopen") and not checkpoint.get("after",{}).get("warnings"):
        folder = source.parent / "after"
        try:
            table = (folder / "objects.csv").read_bytes()
            report = (folder / "check.csv").read_bytes()
        except OSError:
            pass
        else:
            if key == report_key(table, report):
                dest.mkdir()
                write(dest / "objects.csv", table)
                check = dest / "check.csv"
                write(check, report)
                items = records(dest / "objects.csv")
                counts = dict(objects=len(items), screens=len(grouped(items)), errors=0, warnings=0)
                require(
                    counts == checkpoint["after"] and not check_diff(check, check)["after"],
                    "已保存的检查结果异常",
                )
                timer.mark("baseline_cache")
                return items, counts, check, True
    items, counts, _, check = reports(w, dest, timer, "before")
    return items, counts, check, False


def reuse_audit(folder, dest, edited):
    """Reuse only the authenticated source report from this invocation."""
    require(Path(edited["filename"]).name==edited["filename"], "检查文件名异常")
    table = (folder/"objects.csv").read_bytes()
    report = (folder/edited["filename"]).read_bytes()
    require(digest(table)==edited["objects"] and digest(report)==edited["check"], "基线校验失败")
    dest.mkdir()
    write(dest/"objects.csv",table)
    write(dest/"check.csv",report)
    data = records(dest/"objects.csv")
    counts = edited["counts"]
    require(len(data)==counts["objects"] and len(grouped(data))==counts["screens"],"基线计数不符")
    return data,counts,dest/"check.csv",True


def _read_shared_pair(original,candidate):
    """One private COM helper build, two serial reads on distinct disposable files."""
    import native_gt
    start=time.monotonic()
    with TemporaryDirectory(ignore_cleanup_errors=True) as work:
        first,_=native_gt.invoke(work,original)
        second,_=native_gt.invoke(work,candidate)
    return first,second,round(time.monotonic()-start,3)


def apply(source, output, expected, changes, previews, allow_existing=False, *, in_place=False, allow_unrelated=False):
    from gt_palette import Phases
    from gt_verification import control_export,capture_windows,reconcile,status
    phases=Phases()
    phases.mark("open")
    with private_project(source, output, expected) as (p, tmp, dest, sha, timer), ThreadPoolExecutor(max_workers=1) as reader:
        checkpoint = {} if in_place else load_checkpoint(p, sha)
        prepared = None
        if in_place:
            import tempfile
            import native_gt
            from gt_inplace import validate, proof
            validate(changes)
            root = Path(tempfile.gettempdir())
            candidate = (root/"edit"/"candidate.GTX").read_bytes()
            edited = json.loads((root/"candidate.json").read_text("utf8"))
            require(digest(candidate)==edited["sha256"] and edited["source_sha256"]==sha, "临时副本变化")
            original=tmp.read_bytes()
            require(digest(original)==sha,"核验基线已变化")
            # This thread only reads private byte copies. Publication waits for both
            # exports and the full native table comparison.
            snapshots=reader.submit(_read_shared_pair,original,candidate)
            original_records = {}
            if (root/"prepared"/"baseline.json").is_file():
                prepared = json.loads((root/"prepared"/"baseline.json").read_text("utf8"))
        with (nullcontext() if prepared else session(tmp, "")) as w:
            from gt_display import read_display
            display = prepared["display"] if prepared else read_display(w)
            startup = prepared["startup"] if prepared else w.screen
            timer.mark("open")
            phases.mark("baseline")
            if in_place:
                data, check, first, cache_hit = reuse_audit(root/"edit"/"audit",dest/"before",edited)
                timer.mark("baseline_cache")
            else:
                data, check, first, cache_hit = baseline(w, p, dest / "before", timer, checkpoint)
            from gt_checks import warning_gate
            selected = {c.screen for c in changes}
            warning_gate(first, check, selected, allow_existing, rows=data, changes=changes if allow_unrelated else ())
            if first.name != "check.csv":
                write(dest / "before/check.csv", first.read_bytes())
            groups = grouped(data)
            targets = prepare(data, changes, multi=in_place)
            pages = pick(groups, list(dict.fromkeys(c.screen for c in changes)))
            plan = {page: [c for c in changes if c.screen == page] for page in pages}
            if prepared:
                from gt_prepared import restore as restore_baseline
                control,delta,original_sizes,original_records,pictures = restore_baseline(
                    root/"prepared",sha,data,pages,previews,dest)
                modified = [page for page, edits in plan.items() if any(map(changed,edits))]
                timer.mark("preflight_evidence")
            else:
                control,delta = data,[]
                original_sizes = {}
                if previews and not in_place:
                    timer.mark("prepare_preview")
                    capture(w,pages,dest/"before_preview")
                    timer.mark("before_preview")
                timer.mark("baseline_evidence")
                pictures = protected(w, groups)
                timer.mark("protect")
                modified = []
                for n, (page, edits) in enumerate(plan.items()):
                    _progress(n, len(pages), ("核对原始记录 " if in_place else "核对并写入 ") + page)
                    if in_place:
                        original_records[page] = proof(page,grab(w,page),groups[page],edits)
                        esc(w)
                        if any(map(changed,edits)):
                            modified.append(page)
                    elif any(changed(c) for c in edits):
                        group = grab(w, page, True)
                        paste(w, apply_group(page, group, len(groups[page]), edits))
                        esc(w)
                        modified.append(page)
                if in_place:
                    control,delta=control_export(w,data,dest)
                    original_sizes=capture_windows(w,delta,startup,dest/"windows_before")
                    if previews:
                        timer.mark("prepare_preview")
                        _preview_pages(w,pages,dest/"before_preview",dest/"windows_before",original_sizes)
                        timer.mark("before_preview")
                open_page(w, startup, interval=.04)
                timer.mark("patch")
                if modified and not in_place:
                    w.save()
                timer.mark("save")
        phases.mark("state_check")
        parallel_shared = bool(prepared) and not any(c.field=="字体" for c in changes)
        if in_place:
            require(tmp.read_bytes()==original, "原工程副本发生变化")
            tmp.write_bytes(candidate)
            require(tmp.read_bytes()==candidate, "待核验工程发生变化")
            restore = {}
            if not parallel_shared:
                shared,updated,shared_seconds=snapshots.result()
                from gt_inplace import font_restore_plan
                restore=font_restore_plan(shared,updated,groups,changes)
                if restore:
                    with TemporaryDirectory(ignore_cleanup_errors=True) as work:
                        actual, corrected=native_gt.invoke(work,candidate,restore)
                    native_gt.verify(shared,{},actual)
                    tmp.write_bytes(corrected)
                    corrected_sha,updated=native_gt.snapshot(tmp)
                    require(corrected_sha==digest(corrected),"共享表恢复后副本已变化")
                native_gt.verify(shared,{},updated)
                timer.mark("shared")
        saved = tmp.read_bytes()
        require(bool(modified) == (digest(saved) != sha), "副本保存结果异常")
        _progress(len(pages), len(pages), "冷重开并核验")
        phases.mark("cold_reopen")
        with session(tmp, startup) as w:
            timer.mark("cold_reopen")
            if prepared:
                require(display==read_display(w),"预检与冷重开显示信息不一致")
            require(protected(w, groups) == pictures, "原始 JPEG 或图像位置发生变化")
            phases.mark("after_reports")
            after, result, csv, last = reports(w, dest / "after", timer, "after")
            write(dest / "after/check.csv", last.read_bytes())
            warning_gate(last, result, selected, allow_existing, rows=after, changes=changes if allow_unrelated else ())
            checks = check_diff(first,last)
            require(not checks["added"] and not checks["removed"], "配色前后检查项变化")
            phases.mark("field_check")
            verified = verify(control, after, pages, targets)
            verified["checks"] = checks
            for page, edits in plan.items():
                if in_place:
                    current = proof(page,grab(w,page),groups[page],edits,saved=True)
                    require(current["ids"]==original_records[page]["ids"],page+" 原厂编号顺序变化")
                    for ident,value in current["masked_records"].items():
                        require(value==original_records[page]["masked_records"][ident],f"{page} {ident} 目标非计划字段变化")
                else:
                    check_group(page, grab(w, page), len(groups[page]), edits)
                esc(w)
            timer.mark("verify")
            final_sizes = capture_windows(w,delta,startup,dest/"windows_after")
            reconcile(verified,delta,original_sizes,final_sizes,startup,display)
            timer.mark("window_evidence")
            if previews:
                timer.mark("prepare_after_preview")
                _preview_pages(w,pages,dest/"preview",dest/"windows_after",final_sizes)
                timer.mark("preview")
        if parallel_shared:
            shared,updated,shared_seconds=snapshots.result()
            native_gt.verify(shared,{},updated)
            timer.mark("shared")
        require(saved == tmp.read_bytes(), "核验期间副本发生变化")
        write(dest / "project.GTX", saved)
        meta = dict(
            source_sha256=sha,
            sha256=digest(saved),
            verified=verified,
            report_key=report_key(csv.read_bytes(), last.read_bytes()),
            baseline_cached=cache_hit, display=display,
            before=check,
            after=result,
            cold_reopen=True,
            jpeg=pictures,
            modified=modified,
            skipped=sum(not changed(c) for c in changes),
        )
        if in_place:
            meta.update(in_place=True, preflight_reused=bool(prepared), interaction_ms=edited.get("interaction_ms",{}),
                        calibration=edited["calibration"], property_dialogs=edited["property_dialogs"], restored_font_groups=sorted(restore), edit_steps=edited["steps"], edit_seconds=edited["seconds"], allow_unrelated=allow_unrelated, shared_tables_verified=len(shared["tables"]),
                        native_records=original_records,shared_seconds=shared_seconds)
        phases.mark("receipt")
        meta.update(phase_ms=phases.ms)
        meta.update(status(meta), planned_changes=len(changes),screens=pages if previews else [])
        timer.mark("close_output")
        save_json(
            dest / "receipt.json",
            dict(
                schema="gtx-patch-v1",
                requested=[c.model_dump() for c in changes],
                **meta,
                **timer.report(),
            ),
        )
    return dict(output=str(dest), project="project.GTX", **meta, **timer.report())
