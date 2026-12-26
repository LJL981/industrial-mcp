"""Offline VT5 all-data check. No communications or device comparison commands."""

import re
from pathlib import Path

import win32api

import native_refs
from edit_guard import require
from hiddenwin import U, children, cls, screenshot, text
from native_edit import dialogs, post, single

LOCAL_CHECK = 1150
DESCRIPTION = "关于全部数据执行数据校验。\n校验所有数据"
COUNTERS = {
    "pages": (8154, "页数", 8053),
    "global_windows": (8155, "全局窗口数量", 8055),
    "form_screens": (8156, "表单画面数量", 8058),
    "screens": (8157, "画面数量", 8057),
    "images": (8178, "图像数量", 8060),
    "sounds": (8210, "语音数据数量", 8211),
    "used_kbyte": (8165, "已使用容量", 8050),
}


def verify_command(exe):
    dll = Path(exe).parent / "Language" / "2052" / "VTBDLG.dll"
    h = win32api.LoadLibraryEx(str(dll), 0, 2)
    try:
        # The device comparison command has the SAME short caption. Check the full prompt.
        value = win32api.LoadString(h, LOCAL_CHECK).replace("\r", "")
        require(value == DESCRIPTION, "原厂本地全工程校验命令不匹配，已停止")
    finally:
        win32api.FreeLibrary(h)


def interpret(title, fields, ids, messages=()):
    """Keep nonstandard or incomplete results distinct from a verified clean check."""
    result = dict(
        scope="local_all_data",
        command=LOCAL_CHECK,
        title=title,
        result=fields.get(8052, ""),
        passed=False,
        confirmed=False,
        metrics={},
    )
    if (
        title == "数据校验"
        and fields.get(2) == "确定"
        and 8052 not in fields
        and messages
    ):
        result.update(confirmed=True, result="\n".join(messages), dialog="message")
        return result
    if title != "数据校验" or fields.get(8152) != "结果" or not result["result"]:
        return result
    result["confirmed"] = True
    for key, (label, expected, number) in COUNTERS.items():
        raw = fields.get(number, "")
        if fields.get(label) == expected and raw.isascii() and raw.isdecimal():
            result["metrics"][key] = int(raw)
    m = result["metrics"]
    capacity = fields.get(8051, "")
    if capacity.startswith("/") and capacity[1:].isascii() and capacity[1:].isdecimal():
        m["capacity_kbyte"] = int(capacity[1:])
    result["catalog_matches"] = (
        m.get("pages") == sum(p.isdecimal() for p in ids)
        and m.get("global_windows") == sum(p.startswith("G") for p in ids)
        and len(ids) == m.get("pages", 0) + m.get("global_windows", 0)
    )
    result["passed"] = (
        result["result"] == "正常"
        and result["catalog_matches"]
        and m.get("screens", 0) > 0
        and "used_kbyte" in m
        and m["used_kbyte"] <= m.get("capacity_kbyte", -1)
    )
    return result


def clean_title(title):
    # Global windows can have an extra blank before the separator.
    return bool(re.match(r"^VT STUDIO - snapshot\.vfx +- (?:页号|全局窗口)", title))


def check(app, h, exe, out, ids):
    verify_command(exe)
    require(
        h in app.windows() and clean_title(text(h, 512)) and not dialogs(app),
        "必须在未修改的隔离工程窗口执行数据校验",
    )
    post(h, 273, LOCAL_CHECK)

    def completed():
        return [
            w
            for w in dialogs(app)
            if (
                text(w, 128) == "数据校验"
                and any(
                    (U.GetDlgCtrlID(c) == 8052 and text(c, 128))
                    or (cls(c) == "Button" and text(c, 128) in ("确定", "OK", "关闭"))
                    for c in children(w)
                )
            )
            or (
                text(w, 128) == "VT STUDIO"
                and any(cls(c) == "Button" for c in children(w))
            )
        ]

    wins = app.wait(300, completed)
    require(wins, "等待原厂本地全数据校验超时，结果未确认")
    w = single(wins, "数据校验窗口")
    app.wait(0.35)
    require(dialogs(app) == [w], "数据校验期间出现额外对话框")
    fields = {}
    messages = []
    for c in children(w):
        if cls(c) not in ("Static", "Button"):
            continue
        k = U.GetDlgCtrlID(c)
        value = text(c, 2048)
        if cls(c) == "Static" and value:
            messages.append(value)
        if k not in (-1, 65535):
            require(k not in fields, "原厂校验字段不唯一")
            fields[k] = value
    result = interpret(text(w, 128), fields, ids, messages)
    require(screenshot(w, out / "check.png"), "原厂校验截图失败")
    if not result["passed"]:
        result["messages"] = messages
        return result
    post(native_refs.one(w, "Button", "OK", 1), 245)
    require(app.wait(5, lambda: w not in app.windows()), "未关闭原厂校验结果")
    app.wait(0.25)
    require(
        not dialogs(app) and clean_title(text(h, 512)),
        "校验后原厂状态异常",
    )
    return result


def main_window(app):
    return single(
        (w for w in app.windows() if clean_title(text(w, 512))),
        "隔离工程窗口",
    )


def run(app, job, inspect):
    out = Path(job["out"])
    require(Path(job["copy"]) == out / "snapshot.vfx", "需要隔离工程副本")
    app.wait(3.4)
    data = inspect(app, out, None, "canvas")
    ids = [r["id"] for r in data["pages"]]
    return dict(
        check=check(app, main_window(app), job["exe"], out, ids),
        pid=app.pid,
        page_ids=ids,
    )
