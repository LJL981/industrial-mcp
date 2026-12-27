"""Native GT Designer3 1.410 copy-only property changes and preview tasks."""

import ctypes
import json
import struct
import time
from contextlib import contextmanager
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
def private_project(source, output, expected):
    require_private(clipboard=True)
    timer = Timing()
    dest = Path(output).resolve()
    require(
        not dest.exists() and dest.parent.is_dir() and not dest.suffix,
        "请指定新的无扩展名目录",
    )
    with _lock, TemporaryDirectory(ignore_cleanup_errors=True) as work:
        tmp = Path(work) / ("G3" + uuid4().hex[:8] + ".GTX")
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


def paste(w, b):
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


def capture(w, pages, dest):
    from PIL import Image

    dest.mkdir()
    _command(w, 8293)
    try:
        for n, p in enumerate(pages):
            _progress(n, len(pages), "导出 " + p)
            open_page(w, p, interval=0.05)
            _command(w, 796)
            time.sleep(0.15)
            paint(w)
            time.sleep(0.1)
            esc(w)
            raw = from_editor(w, 37303, wc.CF_DIB)
            require(
                raw[:4] == struct.pack("<i", 40) and struct.unpack_from("<HI", raw, 14) == (32, 3),
                "未知画面格式",
            )
            header = struct.pack("<2sIHHI", b"BM", len(raw) + 14, 0, 0, 66)
            with Image.open(BytesIO(header + raw)) as im:
                im.save(dest / (p + ".png"))
    finally:
        _command(w, 8293)


def preview(source, output, sha, screens):
    with private_project(source, output, sha) as (_, tmp, dest, sha, timer):
        with session(tmp, "") as w:
            from gt_display import read_display
            display = read_display(w)
            data, check, *_ = reports(w, dest / "audit", timer, "original")
            pages = pick(grouped(data), screens)
            capture(w, pages, dest / "preview")
        timer.mark("capture")
    return dict(
        output=str(dest),
        screens=pages, display=display,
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


def apply(source, output, expected, changes, previews, allow_existing=False):
    with private_project(source, output, expected) as (p, tmp, dest, sha, timer):
        checkpoint = load_checkpoint(p, sha)
        with session(tmp, "") as w:
            from gt_display import read_display
            display = read_display(w)
            startup = w.screen
            timer.mark("open")
            data, check, first, cache_hit = baseline(w, p, dest / "before", timer, checkpoint)
            from gt_checks import warning_gate
            selected = {c.screen for c in changes}
            warning_gate(first, check, selected, allow_existing)
            if first.name != "check.csv":
                write(dest / "before/check.csv", first.read_bytes())
            groups = grouped(data)
            targets = prepare(data, changes)
            pages = pick(groups, list(dict.fromkeys(c.screen for c in changes)))
            plan = {page: [c for c in changes if c.screen == page] for page in pages}
            pictures = protected(w, groups)
            timer.mark("protect")
            modified = []
            for n, (page, edits) in enumerate(plan.items()):
                _progress(n, len(pages), "核对并写入 " + page)
                if any(changed(c) for c in edits):
                    group = grab(w, page, True)
                    paste(w, apply_group(page, group, len(groups[page]), edits))
                    esc(w)
                    modified.append(page)
            open_page(w, startup)
            timer.mark("patch")
            if modified:
                w.save()
            timer.mark("save")
        saved = tmp.read_bytes()
        require(bool(modified) == (digest(saved) != sha), "副本保存结果异常")
        _progress(len(pages), len(pages), "冷重开并核验")
        with session(tmp, startup) as w:
            timer.mark("cold_reopen")
            require(protected(w, groups) == pictures, "原始 JPEG 或图像位置发生变化")
            after, result, csv, last = reports(w, dest / "after", timer, "after")
            write(dest / "after/check.csv", last.read_bytes())
            warning_gate(last, result, selected, allow_existing)
            checks = check_diff(first,last)
            require(not checks["added"] and not checks["removed"], "配色前后检查项变化")
            verified = verify(data, after, pages, targets)
            verified["checks"] = checks
            for page, edits in plan.items():
                check_group(page, grab(w, page), len(groups[page]), edits)
                esc(w)
            timer.mark("verify")
            if previews:
                capture(w, pages, dest / "preview")
                timer.mark("preview")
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
