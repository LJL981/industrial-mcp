"""VT5 8.56 zh-CN. A single selection in the private worker, without ungrouping."""

import ctypes as C
import time
from pathlib import Path

import native_refs
import position_check as pc
from edit_guard import Snapshot, require
from hiddenwin import K, U, W, capture_rgb, children, cls, rect, send, text

POSITION = {"x": 15871, "y": 15872, "width": 15875, "height": 15876}


def single(items, description):
    matches = list(items)
    require(len(matches) == 1, f"无法唯一确认{description}，找到 {len(matches)} 项")
    return matches[0]


def field(h, ident, kind=None, enabled=True):
    return single(
        (
            c
            for c in children(h)
            if U.GetDlgCtrlID(c) == ident
            and (kind is None or cls(c) == kind)
            and (not enabled or pc.enabled(c, h))
        ),
        f"原厂字段 {ident}",
    )


def post(h, msg, w=0, l=0):
    require(U.PostMessageW(h, msg, w, l), "发送原厂窗口消息失败")


def click(app, h, x, y):
    require(0 <= x < 32768 and 0 <= y < 32768, "选择位置无效")
    for msg, w in ((512, 0), (513, 1), (514, 0)):
        post(h, msg, w, x | (y << 16))
    app.wait(0.25)


def replace(app, e, val, enter=False):
    click(app, e, 4, 6)
    require(send(e, 177, 0, -1) is not None, "原厂全选失败")
    buf = C.create_unicode_buffer(str(val))
    require(send(e, 194, 1, C.cast(buf, C.c_void_p)) is not None, "原厂输入超时")
    app.wait(0.25)
    require(text(e, 512) == str(val), f"原厂未接受字段 {U.GetDlgCtrlID(e)} 的输入")
    if enter:
        for msg in (256, 257):
            post(e, msg, 13, 1)
        app.wait(0.3)


def pixel(c):
    w, h, rgb = capture_rgb(c)
    i = (w * (h // 2) + w // 3) * 3
    return "#" + rgb[i : i + 3].hex().upper()


def choose_color(app, c, rgb):
    prior = set(app.windows())
    left, _, right, _ = rect(c)
    click(app, c, right - left - 10, 10)

    def swatches():
        for popup in set(app.windows()) - prior:
            cells = [
                b
                for b in children(popup)
                if cls(b) == "Button"
                and 10001 <= U.GetDlgCtrlID(b) <= 10078
                and pc.enabled(b, popup)
            ]
            if cells:
                return popup, cells

    found = app.wait(2, swatches)
    require(found, "没有找到原厂调色板")
    popup, cells = found
    selected = next((b for b in cells if pixel(b) == rgb), None)
    require(selected, f"原厂调色板中无精确颜色 {rgb}")
    click(app, selected, 7, 7)
    require(
        app.wait(2, lambda: popup not in app.windows() and pixel(c) == rgb),
        "原厂颜色回读不一致",
    )


def check(c):
    value = send(c, 240)
    require(value in (0, 1), "原厂复选框状态不明")
    return bool(value)


def toggle(app, c, val):
    require(check(c) != val, "复选框没有变化")
    post(c, 245)
    require(app.wait(2, lambda: check(c) == val), "复选框状态核对失败")
    app.wait(0.25)


def dialogs(app):
    return [w for w in app.windows() if cls(w) == "#32770" and text(w, 128)]


def bounds(values, t):
    for a, b, lim in zip(
        ("x", "y"),
        ("width", "height"),
        t.get("screen_size", t["base_size"]),
        strict=True,
    ):
        require(
            0 <= values[a] and 0 < values[b] and values[a] + values[b] <= lim,
            "对象超出基本画面边界",
        )


def selection(h, t):
    x, y, r, b, w, height = [
        int(text(field(h, i, "Edit", False), 64)) for i in range(15871, 15877)
    ]
    require(
        [x + 2, y + 2] == [t["anchor_x"], t["anchor_y"]]
        and (r, b) == (x + w - 1, y + height - 1),
        "原厂选中位置与目标不符",
    )
    if "extent" in t:
        require(t["extent"] == [w, height], "目标尺寸与磁盘记录不符")
    label = f"[{t['label']}]" if t["label"] else ""
    expected = f"{t['kind']} ({x}, {y})-({r}, {b}) {w}x{height} {label} 选择"
    actual = text(field(h, 59393, "XTPStatusBar"), 1024)
    require(actual == expected, f"控件类型、标号或选择状态不符，原厂显示 {actual}")
    values = dict(x=x, y=y, width=w, height=height)
    bounds(values, t)
    return values


def read_panel(app, h, t, values):
    switch = t["kind"] == "开关"
    caption, mode, size, color, bold = (
        (1036, 3692, 3608, 3682, 20431)
        if switch
        else (37070, 37075, 37055, 37061, 20401)
    )
    if switch and not any(U.GetDlgCtrlID(c) == caption for c in children(h)):
        click(app, field(h, 3301, "SysTabControl32"), 88, 12)
    require(
        text(field(h, mode, "ComboBox", False), 128) == "直接输入", "仅支持直接输入文字"
    )
    values.update(
        text=text(field(h, caption, "Edit"), 8192),
        font_size=int(text(field(h, size, "Edit"), 32)),
        text_color=pixel(field(h, color, "Button")),
        bold=check(field(h, bold, "Button")),
    )
    require(values["text"] == t["text"], "原厂文字与指定记录不符")
    return dict(text=caption, font_size=size, text_color=color, bold=bold)


def read_dialog(app, h, t, values):
    post(h, 273, 1048)
    dlg = native_refs.dialog(app, t["kind"], 5)
    app.wait(0.35)
    require(dialogs(app) == [dlg], "出现额外的原厂弹窗")
    numeric = t["kind"] == "数值显示"
    require(
        text(field(dlg, 10021 if numeric else 13007, "Edit", False), 1024)
        == t["label"],
        "属性标号不符",
    )
    values["address"] = text(field(dlg, 20324, "Edit"), 2048)
    require(pc.fields(dlg) == [values["address"]], "不是唯一启用的地址")
    ids = {"address": 20324}
    if numeric:
        ids.update(
            font_size=39209,
            bold=20401,
            text_color=20406,
            background_color=10060,
            background_transparent=10006,
        )
        values.update(
            font_size=int(text(field(dlg, 39209, "Edit"), 64)),
            bold=check(field(dlg, 20401, "Button")),
            text_color=pixel(field(dlg, 20406, "Button")),
            background_color=pixel(field(dlg, 10060, "Button", False)),
            background_transparent=check(field(dlg, 10006, "Button")),
        )
    return dlg, ids


def apply_fields(app, h, t, changes, baseline):
    values = selection(h, t)
    panel = t["kind"] in ("开关", "文本部件")
    positional = t.get("position_only", False)
    if positional:
        parent = h
        ids = {}
    elif panel:
        parent = h
        ids = read_panel(app, h, t, values)
    else:
        parent, ids = read_dialog(app, h, t, values)
    baseline.verify_values(t, values)
    require(
        changes.keys() <= values.keys()
        and all(values[k] != v for k, v in changes.items()),
        "仅允许提交与当前属性不同的字段",
    )
    bounds(values | changes, t)
    if "background_color" in changes:
        require(
            not (values | changes)["background_transparent"],
            "请显式关闭背景透明后再设置背景色",
        )
    for key in (
        "address",
        "background_transparent",
        "background_color",
        "text_color",
        "bold",
        "text",
        "font_size",
    ):
        if key not in changes:
            continue
        e = field(parent, ids[key])
        value = changes[key]
        if key in ("bold", "background_transparent"):
            toggle(app, e, value)
        elif key in ("background_color", "text_color"):
            choose_color(app, e, value)
        else:
            replace(app, e, value, enter=panel and key == "font_size")
            if key == "text":
                click(app, field(h, 15871, "Edit"), 4, 6)
        require(
            dialogs(app) == ([] if panel else [parent]), f"设置 {key} 时出现意外弹窗"
        )
    if not panel and not positional:
        ok = bool(ids.keys() & changes.keys())
        button = native_refs.one(
            parent, "Button", "OK" if ok else "取消", 1 if ok else 2
        )
        post(button, 245)
        require(
            app.wait(5, lambda: parent not in app.windows()), "属性对话框未正常退出"
        )
        app.wait(0.4)
    for key, ident in POSITION.items():
        if key in changes:
            replace(app, field(h, ident, "Edit"), changes[key], enter=True)
            require(not dialogs(app), "更改位置或尺寸时出现意外弹窗")
    return values


def title_ok(title, page, dirty):
    import re

    return bool(
        re.match(
            r"^VT STUDIO - snapshot\.vfx +" + (r"\* +" if dirty else "") + r"- ", title
        )
    ) and pc.view_matches(title, page, "G" if page.startswith("G") else "B")


def save_on_close(app, h, page):
    title = text(h, 512)
    require(
        title_ok(title, page, True) and not dialogs(app),
        "原厂未确认当前页修改状态",
    )
    post(h, 16)
    dlg = single(app.wait(6, lambda: dialogs(app)) or [], "保存确认框")
    app.wait(0.18)
    prompts = [
        text(c, 1024).replace("\r", "")
        for c in children(dlg)
        if cls(c) == "Static" and text(c, 1024)
    ]
    require(
        text(dlg, 128) == "VT STUDIO"
        and prompts == ["更新了snapshot.vfx。\n是否保存？"]
        and dialogs(app) == [dlg],
        "未识别到唯一副本保存提示",
    )
    post(native_refs.one(dlg, "Button", "是(&Y)", 6), 245)
    until = time.monotonic() + 120
    while app.alive():
        require(time.monotonic() < until, "原厂保存关闭超时")
        require(not any(w != dlg for w in dialogs(app)), "保存过程中出现额外对话框")
        time.sleep(0.1)
    code = W.DWORD()
    K.GetExitCodeProcess.argtypes = [W.HANDLE, C.POINTER(W.DWORD)]
    require(
        K.GetExitCodeProcess(app.hp, C.byref(code)) and code.value == 0,
        f"原厂进程未正常退出，代码 {code.value}",
    )


def run(app, job, inspect):
    t = job["target"]
    out = Path(job["out"])
    page = t["page"]
    path = out / "snapshot.vfx"
    require(
        path == Path(job["copy"]) and path.is_file(), "必须在本次工作目录使用隔离副本"
    )
    baseline = Snapshot(path)
    require(baseline.target(page, t["offset"]) == t, "隔离副本与目标记录不匹配")
    pc.check_commands(job["exe"])
    app.wait(3.4)
    data = inspect(app, out, [page], "canvas")
    ids = [r["id"] for r in data["pages"]]
    require(sorted(ids) == sorted(job["ids"]), "原厂与磁盘页面目录不符")
    h = single(
        (w for w in app.windows() if title_ok(text(w, 512), page, False)),
        "工程窗口",
    )
    if job["view"] != "edit_target":
        native_refs.export(app, h, out)
        app.wait(0.4)
    changes = job["changes"] if job["view"] == "edit_apply" else {}
    values, zoom = visit(app, h, t, changes, baseline)
    if changes:
        save_on_close(app, h, page)
    else:
        require(
            not dialogs(app) and title_ok(text(h, 512), page, False),
            "只读期间窗口状态异常",
        )
    return dict(
        values=values, pid=app.pid, pages=data["pages"], zoom=zoom, saved=bool(changes)
    )


def visit(app, h, t, changes, baseline):
    page = t["page"]
    window = t["window"]
    if window in ("1", "2", "3"):
        require(pc.view_matches(text(h, 512), page, "B"), "子窗口所属基本画面未确认")
        post(h, 273, 1083 + int(window))
        require(
            app.wait(4, lambda: pc.view_matches(text(h, 512), page, window)),
            "原厂未进入指定子窗口",
        )
        app.idle(timeout=6)
    require(
        pc.view_matches(text(h, 512), page, window) and not dialogs(app),
        "未停留在基本画面",
    )
    canvas = field(h, 59648)
    zoom = text(field(h, 1314, "ComboBox"), 64)
    point = pc.project(t, *pc.geometry(canvas, zoom))
    require(point, "目标不在当前可见画布")
    click(app, canvas, *point)
    require(
        pc.view_matches(text(h, 512), page, window) and not dialogs(app),
        "选择后画面发生变化",
    )
    values = apply_fields(app, h, t, changes, baseline)
    if window in ("1", "2", "3"):
        post(h, 273, 1083)
        require(
            app.wait(4, lambda: pc.view_matches(text(h, 512), page, "B")),
            "未返回基本画面",
        )
        app.idle(timeout=6)
    return values, zoom
