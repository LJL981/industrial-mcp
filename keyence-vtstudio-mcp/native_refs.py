"""Native cross reference export. Only send commands to the private editor."""

import ctypes as C

from hiddenwin import U, children, cls, send, text


def one(parent, kind, caption=None, ident=None):
    hits = [
        c
        for c in children(parent)
        if cls(c) == kind
        and (caption is None or text(c, 128) == caption)
        and (ident is None or U.GetDlgCtrlID(c) == ident)
    ]
    if len(hits) != 1:
        raise RuntimeError(f"无法唯一核对原厂控件 {caption or ident}")
    return hits[0]


def dialog(app, title, seconds):
    def find():
        return next(
            (z for z in app.windows() if cls(z) == "#32770" and text(z, 128) == title),
            None,
        )

    result = app.wait(seconds, find)
    if not result:
        raise TimeoutError(f"等待{title}超时，未使用前台")
    return result


def export(app, main, out):
    U.PostMessageW(main, 0x111, 1148, 0)
    cross = dialog(app, "交叉参考", 240)
    app.idle(timeout=30)
    check = one(cross, "Button", "只显示首软元件")
    button = one(cross, "Button", "导出到CSV文件")
    initial = send(check, 240)
    if initial not in (0, 1):
        raise RuntimeError("未确认交叉参考范围")
    for state in (initial, 1 - initial):
        if state != initial:
            U.PostMessageW(check, 245, 0, 0)
            app.wait(0.3)
            if not app.wait(240, lambda: send(check, 240, timeout=500) == state):
                raise TimeoutError("切换软元件范围失败")
            app.idle(timeout=30)
        target = out / ("first.csv" if state else "all.csv")
        U.PostMessageW(button, 245, 0, 0)
        save = dialog(app, "导出交叉参考", 20)
        edit = one(save, "Edit", ident=1148)
        confirm = one(save, "Button", "保存(&S)", 1)
        buf = C.create_unicode_buffer(str(target))
        if (
            not send(edit, 12, 0, C.cast(buf, C.c_void_p))
            or text(edit, 1024) != str(target)
            or target.exists()
        ):
            raise RuntimeError("导出临时路径校验失败")
        U.PostMessageW(confirm, 245, 0, 0)
        if not app.wait(
            60,
            lambda: (
                save not in app.windows() and target.is_file() and target.stat().st_size
            ),
        ):
            raise TimeoutError("原厂 CSV 未生成")
        if not app.wait(60, lambda: send(cross, 0, timeout=500) == 0):
            raise TimeoutError("交叉参考尚未完成")
        app.idle(timeout=20)
    # Close the export dialog. This routine never saves the project.
    U.PostMessageW(cross, 0x10, 0, 0)
    if not app.wait(10, lambda: cross not in app.windows()):
        raise RuntimeError("未能关闭交叉参考")
