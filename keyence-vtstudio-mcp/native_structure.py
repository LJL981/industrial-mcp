"""Private VT5 editor. Baseline and cold verification use distinct read-only jobs."""

import ctypes as C
from pathlib import Path

import win32api

import native_check
import native_edit as ed
import native_refs
import position_check as pc
from edit_guard import Snapshot, packed_at, require
from hiddenwin import send, text


def check_commands(exe):
    lib = win32api.LoadLibraryEx(
        str(Path(exe).parent / "Language/2052/VTBDLG.dll"), 0, 2
    )
    try:
        for command, expected in (
            (1110, "配置文本部件。\n文本部件"),
            (1035, "删除选中的对象。\n删除"),
            (1108, "配置图像。\n图像"),
        ):
            require(
                win32api.LoadString(lib, command).replace("\r", "") == expected,
                "结构编辑命令表不符",
            )
    finally:
        win32api.FreeLibrary(lib)


def select_new(h, kind, size):
    x, y = [int(text(ed.field(h, i, "Edit"), 32)) for i in (15871, 15872)]
    return ed.selection(
        h,
        {
            "kind": kind,
            "label": "",
            "base_size": size,
            "anchor_x": x + 2,
            "anchor_y": y + 2,
        },
    )


def create(app, h, job, baseline):
    page = job["page"]
    ins = job["insert"]
    kind = ins["kind"] if ins else "文本部件"
    check_commands(job["exe"])
    require(
        kind in ("文本部件", "图像")
        and not ed.dialogs(app)
        and ed.title_ok(text(h, 512), page, False),
        "工程窗口状态不符",
    )
    idx = dict(baseline.pages)[page]["B"]
    size = packed_at(baseline.screens[idx][1], 6, "HH")
    canvas = ed.field(h, 59648)
    scale, bounds = pc.geometry(canvas, text(ed.field(h, 1314, "ComboBox"), 64))
    x, y = size[0] // 3, size[1] // 3
    point = pc.project({"base_size": size, "anchor_x": x, "anchor_y": y}, scale, bounds)
    require(point, "插入位置不在可见画布")
    ed.post(h, 273, 1108 if kind == "图像" else 1110)
    app.wait(0.55)
    require(not ed.dialogs(app), "进入绘制模式时发生意外弹窗")
    ed.click(app, canvas, *point)
    if kind == "图像":
        w = native_refs.dialog(app, "打开图像", 6)
        app.wait(0.4)
        require(ed.dialogs(app) == [w], "有其他对话框")
        e = native_refs.one(w, "Edit", ident=1148)
        image = Path(job["out"]) / "i.png"
        buf = C.create_unicode_buffer(str(image))
        require(
            image.is_file()
            and send(e, 12, 0, C.cast(buf, C.c_void_p)) == 1
            and text(e, 1024) == str(image),
            "原厂图片路径输入失败",
        )
        ed.post(native_refs.one(w, "Button", "打开(&O)", 1), 245)
        require(app.wait(12, lambda: w not in app.windows()), "图像对话框未关闭")
    app.wait(0.6)
    require(
        not ed.dialogs(app) and ed.title_ok(text(h, 512), page, True),
        "没有确认新增对象",
    )
    values = select_new(h, kind, size)
    if kind == "文本部件":
        edit = ed.field(h, 37070, "Edit")
        require(text(edit, 512) == "FixedText", "无法确认新建文本默认值")
        if not ins:
            # Mark the isolated staged project dirty, removing only the selected new object.
            ed.post(h, 273, 1035)
            app.wait(0.6)
            require(
                not ed.dialogs(app)
                and "选择" not in text(ed.field(h, 59393, "XTPStatusBar"), 512),
                "临时文本删除未确认",
            )
            return None
        if ins["text"] != "FixedText":
            ed.replace(app, edit, ins["text"])
            ed.click(app, ed.field(h, 15871, "Edit"), 4, 6)
            require(
                text(ed.field(h, 37070, "Edit"), 512) == ins["text"], "新增文字不符"
            )
    for axis in ("x", "y"):
        if values[axis] != ins[axis]:
            ed.replace(
                app, ed.field(h, ed.POSITION[axis], "Edit"), ins[axis], enter=True
            )
            require(not ed.dialogs(app), "调整坐标时出现对话框")
    app.wait(0.45)
    values = select_new(h, kind, size)
    require(
        all(ins[k] == v for k, v in values.items() if k in ins),
        "插入后的原厂尺寸或位置有变化",
    )
    return values


def run(app, job, inspect):
    out = Path(job["out"])
    page = job["page"]
    path = out / "snapshot.vfx"
    require(path == Path(job["copy"]) and path.is_file(), "只处理临时副本")
    baseline = Snapshot(path)
    app.wait(3.4)
    data = inspect(app, out, [page], "canvas")
    ids = [r["id"] for r in data["pages"]]
    require(sorted(ids) == sorted(baseline.ids), "原厂与磁盘目录不符")
    h = native_check.main_window(app)
    result = {"pid": app.pid, "pages": data["pages"], "saved": False}
    if job["view"] == "structure_apply":
        values = create(app, h, job, baseline)
        ed.save_on_close(app, h, page)
        result.update(saved=True, values=values)
    else:
        checked = native_check.check(app, h, job["exe"], out, ids)
        require(
            checked["passed"] and checked["confirmed"] and checked["result"] == "正常",
            f"原厂全数据校验未通过 {checked}",
        )
        native_refs.export(app, h, out)
        app.wait(0.4)
        require(
            not ed.dialogs(app) and ed.title_ok(text(h, 512), page, False),
            "校验后原厂窗口异常",
        )
        result.update(check=checked)
    return result
