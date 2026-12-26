"""Read positions and enabled device fields on a disposable VT5 desktop."""

import ctypes as C
import re
import struct
import time
from collections import Counter, defaultdict

import win32api

import bindings
from hiddenwin import U, W, children, cls, send, text

U.IsWindowEnabled.argtypes = [W.HWND]
U.GetScrollInfo.argtypes = [W.HWND, C.c_int, C.c_void_p]


def check_commands(exe):
    """Verify the localized command table before issuing any editing command."""
    from pathlib import Path

    dll = Path(exe).parent / "Language" / "2052" / "VTBDLG.dll"
    handle = win32api.LoadLibraryEx(str(dll), 0, 2)
    try:
        for command, name in (
            (1039, "取消组合"),
            (1042, "移至底层"),
            (1048, "部件属性设定"),
            (1083, "编辑基本画面"),
            (1084, "编辑窗口 1"),
            (1085, "编辑窗口 2"),
            (1086, "编辑窗口 3"),
        ):
            if win32api.LoadString(handle, command).splitlines()[-1].strip() != name:
                raise RuntimeError("本机命令表与已验证版本不同，跳过属性复核")
    finally:
        win32api.FreeLibrary(handle)


def targets(out, ids):
    records = bindings.prepare(out, ids, True)[0]
    sizes = {}
    for r in records:
        if r["window"] == "B":
            sizes[r["page"]] = r["screen_size"]
    # A global window uses the surrounding base canvas as its coordinate system.
    default = (
        next(iter(sizes.values()), None) if len(set(sizes.values())) == 1 else None
    )
    position = Counter(
        (r["page"], r["window"], r["label"], r["anchor_x"], r["anchor_y"])
        for r in records
    )
    jobs = defaultdict(list)
    for r in records:
        if r["references"] or r["window"] not in ("B", "G", "1", "2", "3", "aux"):
            continue
        if (
            position[r["page"], r["window"], r["label"], r["anchor_x"], r["anchor_y"]]
            != 1
        ):
            continue
        size = sizes.get(r["page"], default)
        if size:
            jobs[r["page"]].append(dict(r, base_size=size))
    return jobs


def geometry(canvas, zoom):
    if not re.fullmatch(r"[1-9]\d{0,3}%", zoom or ""):
        raise ValueError("未识别缩放比例")
    scale = int(zoom[:-1]) / 100
    bounds = []
    for axis in (0, 1):
        buf = C.create_string_buffer(struct.pack("II5i", 28, 23, 0, 0, 0, 0, 0), 28)
        if not U.GetScrollInfo(canvas, axis, buf):
            raise RuntimeError("滚动区域不可用")
        _, _, lo, hi, visible, pos, _ = struct.unpack("II5i", buf.raw)
        bounds.append((lo, hi, visible, pos))
    return scale, bounds


def project(row, scale, bounds):
    pt = []
    for axis, field in enumerate(("anchor_x", "anchor_y")):
        lo, hi, visible, pos = bounds[axis]
        size = row["base_size"][axis]
        origin = (hi - lo + 1 - size * scale) / 2 - (pos - lo)
        offset = 0
        if row.get("window") in ("1", "2", "3", "G"):
            offset = row["screen_origin"][axis]
        elif row.get("window") == "aux":
            # A bottom slide tab is drawn below the base in the editor.
            width, height = row["screen_size"]
            if width != row["base_size"][0] or tuple(row["screen_origin"]) != (
                0,
                row["base_size"][1] - height,
            ):
                return None
            offset = row["base_size"][1] if axis else 0
        value = round(origin + scale * (offset + row[field] + (10 if axis == 0 else 7)))
        if not 0 <= value < visible:
            return None
        pt.append(value)
    return pt


def enabled(c, dlg):
    while c and c != dlg:
        if not U.IsWindowEnabled(c):
            return False
        c = U.GetParent(c)
    return c == dlg


def fields(dlg):
    values = []
    for c in children(dlg):
        if cls(c) not in ("Edit", "ComboBox") or not enabled(c, dlg):
            continue
        val = text(c, 2048)
        if U.GetDlgCtrlID(c) == 20324 and re.fullmatch(
            r"\[[0-9a-fA-F]{2}\]\s*\S.*", val
        ):
            values.append(val)
    return values


def operand_a(app, dlg, cs):
    """Inspect operand A only when the native expression and grid are recognizable."""
    from hiddenwin import rect

    if not any(U.GetDlgCtrlID(c) == 20207 and "运算" in text(c, 80) for c in cs):
        return None
    btn = next(
        (
            c
            for c in cs
            if cls(c) == "Button" and U.GetDlgCtrlID(c) == 20322 and enabled(c, dlg)
        ),
        None,
    )
    if not btn:
        return None

    def inner(parent):
        return app.wait(
            1.5,
            lambda: next(
                (
                    w
                    for w in app.windows()
                    if w != parent
                    and cls(w) == "#32770"
                    and text(w, 100) == "软元件设定"
                ),
                None,
            ),
        )

    def cancel(w):
        U.PostMessageW(w, 16, 0, 0)
        if not app.wait(2, lambda: w not in app.windows()):
            raise RuntimeError("未能关闭运算属性")

    # PLC station group selector may be fixed. The variable and station fields must be enabled.
    def field(w, id):
        controls = [
            c
            for c in children(w)
            if U.GetDlgCtrlID(c) == id and (id == 20312 or enabled(c, w))
        ]
        return text(controls[0], 2048).strip() if len(controls) == 1 else ""

    U.PostMessageW(btn, 245, 0, 0)
    formula = inner(dlg)
    if not formula:
        return None
    try:
        expression = field(formula, 19367)
        grid = next((c for c in children(formula) if cls(c) == "VSFlexGridN"), None)
        if (
            not grid
            or field(formula, 19401) != "运算"
            or not re.search(r"\bA\b", expression)
        ):
            return None
        left, top, right, bottom = rect(grid)
        if (right - left, bottom - top) != (273, 111):
            return None
        for msg, w in [(512, 0), (513, 1), (514, 0)]:
            U.PostMessageW(grid, msg, w, 259 | (10 << 16))
        operand = inner(formula)
        if not operand:
            return None
        try:
            if (
                field(operand, 19401) != "PLC软元件"
                or field(operand, 20312) != "A"
                or "变量" not in field(operand, 19468)
            ):
                return None
            station = field(operand, 20272)
            name = field(operand, 20324)
            if not re.fullmatch("[0-9]{1,2}", station) or not name or "..." in name:
                return None
            return dict(
                function="运算 A",
                expression=expression,
                addresses=[f"[{int(station):02d}]{name}"],
            )
        finally:
            cancel(operand)
    finally:
        cancel(formula)


def read_dialog(app, dlg, row):
    kind = text(dlg, 100)
    cs = children(dlg)
    labels = [
        text(c, 256)
        for c in cs
        if cls(c) == "Edit" and U.GetDlgCtrlID(c) in (10021, 13007, 10517)
    ]
    if labels != [row["label"]]:
        return dict(reason="label_mismatch", kind=kind)
    actions = []
    tree = next(
        (c for c in cs if cls(c) == "SysTreeView32" and U.GetDlgCtrlID(c) == 13010),
        None,
    )
    if tree:
        item = send(tree, 0x110A, 0)
        while item and len(actions) < 64:
            if not send(tree, 0x110B, 9, item) or send(tree, 0x110A, 9) != item:
                return dict(reason="action_unverified", kind=kind)
            controls = children(dlg)
            op = next(
                (text(c, 100) for c in controls if U.GetDlgCtrlID(c) == 13006), ""
            )
            actions.append(dict(function=op, addresses=fields(dlg)))
            item = send(tree, 0x110A, 1, item)
        if item or item is None:
            return dict(reason="action_incomplete", kind=kind)
    else:
        actions.append(dict(function=kind, addresses=fields(dlg)))
        if kind == "消息显示" and not actions[0]["addresses"]:
            op = operand_a(app, dlg, cs)
            if op:
                actions.append(op)
    return dict(kind=kind, actions=actions, reason="inspected")


class PageChanged(RuntimeError):
    """Stop the current page if the native editor changes its active view."""


def view_matches(title, page, window):
    if window == "G":
        return bool(re.search(r"全局窗口\s+No\.\s*" + re.escape(page) + r"\s*$", title))
    suffix = "窗口" + window if window in ("1", "2", "3") else "基本画面"
    return bool(
        re.search(r"页号\s*" + re.escape(page) + r"\s+" + suffix + r"\s*$", title)
    )


def verify_page(app, h, canvas, zoom_box, rows, verified, deadline):
    groups = defaultdict(list)
    for row in rows:
        groups[row["window"]].append(row)
    results = []
    page = rows[0]["page"]
    for window in ("B", "aux", "G", "1", "2", "3"):
        if window not in groups or deadline.is_set():
            continue

        def in_view(window=window):
            return verified() and view_matches(text(h, 512), page, window)

        if not in_view():
            if window not in ("1", "2", "3") or not verified():
                raise PageChanged("原厂当前画面未确认 " + text(h, 512))
            U.PostMessageW(h, 273, 1083 + int(window), 0)
            if not app.wait(3, in_view):
                raise PageChanged("未确认目标窗口 " + text(h, 512))
            app.idle(timeout=8)
        results.extend(
            verify_view(
                app, h, canvas, text(zoom_box, 64), groups[window], in_view, deadline
            )
        )
    if (
        any(k in groups for k in ("1", "2", "3"))
        and verified()
        and not view_matches(text(h, 512), page, "B")
    ):
        U.PostMessageW(h, 273, 1083, 0)
        if not app.wait(
            3, lambda: verified() and view_matches(text(h, 512), page, "B")
        ):
            raise PageChanged("未能返回基本画面 " + text(h, 512))
    return results


def close_prompt(app, expected):
    # Toolbar coordinates can be available before the modal text is rendered.
    # Never accept a different warning, even when its title is identical.
    def find():
        return next(
            (
                w
                for w in app.windows()
                if cls(w) == "#32770"
                and text(w, 100) == "VT STUDIO"
                and any(
                    cls(c) == "Static"
                    and text(c, 100).strip() == "无法关闭当前显示的窗口。"
                    for c in children(w)
                )
            ),
            None,
        )

    return app.wait(3, find) if expected else find()


def verify_view(app, h, canvas, zoom, rows, verified, deadline):
    bar = next(
        (
            c
            for c in children(h)
            if cls(c) == "XTPToolBar" and text(c, 50) == "位置/大小"
        ),
        None,
    )
    if not bar:
        raise RuntimeError("未找到位置工具栏")
    edits = {U.GetDlgCtrlID(c): c for c in children(bar) if cls(c) == "Edit"}

    def selection():
        vals = [text(edits[i], 24) for i in (15871, 15872, 15873, 15874)]
        if all(re.fullmatch("-?[0-9]+", v) for v in vals):
            return list(map(int, vals))

    def select(x, y):
        U.PostMessageW(canvas, 256, 27, 0)
        U.PostMessageW(canvas, 257, 27, 0)
        for m, w in [(512, 0), (513, 1), (514, 0)]:
            U.PostMessageW(canvas, m, w, x | (y << 16))
        time.sleep(0.13)
        return app.wait(0.35, selection)

    scale, bounds = geometry(canvas, zoom)
    results = []
    for row in rows:
        if deadline.is_set():
            break
        pt = project(row, scale, bounds)
        item = {
            k: row[k]
            for k in ("page", "window", "offset", "label", "anchor_x", "anchor_y")
        }
        item.update(point=pt, zoom=zoom, reason="outside_view")
        results.append(item)
        signature = row.get("record", {})
        close = (
            signature.get("kind") == "window_switch"
            and (row["window"], signature["family"], signature["flags"])
            in bindings.CLOSE_ACTIONS
        )
        if (
            row["window"] in ("G", "1", "2", "3")
            and row["anchor_x"] >= row["screen_size"][0] - 40
            and row["anchor_y"] < 40
            and not close
        ):
            item["reason"] = "window_close_region"
            continue
        if not pt:
            continue
        if not verified():
            raise PageChanged("页号已改变 " + text(h, 200))
        item.update(view_verified=True, view_title=text(h, 512))
        expected = [row["anchor_x"] - 2, row["anchor_y"] - 2]
        box = select(*pt)
        if row["window"] in ("1", "2", "3", "G"):
            popup = close_prompt(app, close)
            if popup:
                U.PostMessageW(popup, 16, 0, 0)
                if (
                    not app.wait(
                        3,
                        lambda popup=popup: (
                            popup not in app.windows() and U.IsWindowEnabled(h)
                        ),
                    )
                    or not verified()
                ):
                    raise RuntimeError("窗口提示未关闭")
                item["reason"] = (
                    "native_close_prompt" if close else "window_close_region"
                )
                item["prompt"] = "无法关闭当前显示的窗口。"
                continue
        if not verified():
            raise PageChanged("点击后画面改变 " + text(h, 512))
        changes = []
        # Only unwrap layers covering the desired point in the private editor.
        for cmd in (1039, 1042, 1042):
            if (
                not box
                or box[:2] == expected
                or not (
                    box[0] <= expected[0] + 12 <= box[2]
                    and box[1] <= expected[1] + 9 <= box[3]
                )
            ):
                break
            if not verified():
                raise PageChanged("未确认目标页 " + text(h, 200))
            U.PostMessageW(h, 273, cmd, 0)
            time.sleep(0.08)
            new = select(*pt)
            changes.append(cmd)
            if new == box and cmd == 1042:
                break
            box = new
        item.update(box=box, commands=changes, reason="position_mismatch")
        if not box or box[:2] != expected or not verified() or selection() != box:
            continue
        U.PostMessageW(h, 273, 1048, 0)
        dlg = app.wait(
            2.5,
            lambda: next(
                (w for w in app.windows() if cls(w) == "#32770" and text(w, 100)), None
            ),
        )
        if not dlg:
            item["reason"] = "dialog_missing"
            continue
        try:
            app.wait(
                0.6,
                lambda dlg=dlg: any(
                    cls(c) == "Edit"
                    and U.GetDlgCtrlID(c) in (10021, 13007, 10517)
                    and text(c, 256)
                    for c in children(dlg)
                ),
            )
            time.sleep(0.025)
            item.update(read_dialog(app, dlg, row))
        finally:
            U.PostMessageW(dlg, 16, 0, 0)
            if not app.wait(2, lambda dlg=dlg: dlg not in app.windows()):
                raise RuntimeError("属性窗口未能关闭")
        if not verified():
            raise PageChanged("复核后页号不一致 " + text(h, 200))
    return results
