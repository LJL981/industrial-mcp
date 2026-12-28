"""Native page navigation and clipboard for isolated editor jobs."""

import ctypes
import re
from contextlib import contextmanager

import pythoncom
import win32clipboard as clip
import win32con as wc
import win32gui as gui
import win32process

import active_gt
import layout_gt as gt
from gt_checks import require


def _command(w, command):
    w.guard()
    gt.require_private(clipboard=True)
    w.post(w.h, wc.WM_COMMAND, command, 0)


def _accessible(tree):
    # Native TreeView item IDs map to MSAA child IDs, independent of DPI or scroll.
    obj = ctypes.c_void_p()
    iid = (ctypes.c_ubyte * 16).from_buffer_copy(
        bytes(pythoncom.MakeIID("{618736E0-3C3D-11CF-810C-00AA00389B71}"))
    )
    rc = ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        ctypes.c_void_p(tree), -4, ctypes.byref(iid), ctypes.byref(obj)
    )
    require(rc == 0 and obj.value, "无法读取画面树")
    try:
        return pythoncom.ObjectFromAddress(obj.value, pythoncom.IID_IDispatch)
    finally:
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(obj)


def _select(tree, screen):
    family, n = screen.split("-")
    group = {"W": "窗口画面", "B": "基本画面"}[family]
    acc = _accessible(tree)

    def nodes(parent):
        item = gui.SendMessage(tree, 0x110A, 4 if parent else 0, parent)
        for _ in range(10000):
            if not item:
                return
            ident = gui.SendMessage(tree, 0x112B, item, 0)
            require(ident, "未取得画面树编号")
            title = acc.Invoke(-5003, 0, pythoncom.DISPATCH_PROPERTYGET, True, ident)
            yield item, (title or "").strip()
            item = gui.SendMessage(tree, 0x110A, 1, item)
        raise ValueError("画面树超过读取上限")

    roots = list(nodes(0))
    candidates = roots[:]
    if len(roots) == 1:
        gui.SendMessage(tree, 0x1102, 2, roots[0][0])
        candidates.extend(nodes(roots[0][0]))
    categories = [key for key, title in candidates if group in title]
    require(
        len(categories) == 1, f"画面树未找到唯一的 {group}，类别 {[t[:16] for _, t in candidates[:8]]}"
    )
    category = categories[0]
    gui.SendMessage(tree, 0x1102, 2, category)
    pages = list(nodes(category))
    if not n:
        pages = [(key,title) for key,title in pages if re.match(rf"^(?:{family}-)?0*[1-9]\d*(?![0-9])",title)]
        require(bool(pages),"原厂画面树没有可打开的基本画面")
        n = re.match(rf"^(?:{family}-)?0*([1-9]\d*)",pages[0][1]).group(1)
    selected = [key for key, title in pages if re.match(rf"^(?:{family}-)?0*{n}(?![0-9])", title)]
    require(len(selected) == 1, f"未找到唯一画面 {screen}，前缀 {[t[:5] for _, t in pages[:3]]}")
    node = selected[0]
    gui.SendMessage(tree, 0x110B, 9, node)
    require(gui.SendMessage(tree, 0x110A, 9, 0) == node, "画面树选中失败")
    return family+"-"+n


def open_initial(pid, hwnd, screen=""):
    """Caller already verified the isolated process and its temporary path."""
    gt.require_private()
    require(gt.main_window(pid)==hwnd and gui.IsWindowEnabled(hwnd),"编辑器尚未就绪")
    gui.PostMessage(hwnd,wc.WM_COMMAND,0x2E7,0)
    dlg=gt.pause_until(lambda:gt.dialog(pid,"打开画面"))
    pythoncom.CoInitialize()
    try:
        selected=_select(gt.child(dlg,"SysTreeView32",6558),screen or "B-")
    finally:
        pythoncom.CoUninitialize()
    button=gt.child(dlg,"Button",6595)
    require("打开" in gt.readtext(button) and gui.IsWindowEnabled(button),"打开画面按钮不可用")
    gui.PostMessage(button,wc.BM_CLICK,0,0)
    gt.pause_until(lambda:active_gt.current_page(hwnd).startswith(selected+":"))
    return selected


def _activate_open_page(w, screen):
    """Use a verified existing MDI frame when revisiting a page in this copy."""
    mdi = gui.FindWindowEx(w.h, 0, "MDIClient", None)
    if not mdi:
        return False
    matches = []
    def inspect(child, _):
        if (gui.GetParent(child) == mdi and gui.GetWindowLong(child,wc.GWL_EXSTYLE) & wc.WS_EX_MDICHILD
                and gui.GetWindowText(child).startswith(screen+":")):
            matches.append(child)
        return True
    gui.EnumChildWindows(mdi, inspect, None)
    if not matches:
        return False
    require(len(matches)==1, "打开的画面窗口不唯一")
    frame = matches[0]
    require(all(win32process.GetWindowThreadProcessId(h)[1]==w.pid for h in (mdi,frame)),
            "打开的画面不属于当前编辑器")
    w.post(mdi,wc.WM_MDIACTIVATE,frame,0)
    def active():
        ok, current = gui.SendMessageTimeout(mdi,wc.WM_MDIGETACTIVE,0,0,wc.SMTO_ABORTIFHUNG,800)
        return ok and current==frame and active_gt.current_page(w.h).startswith(screen+":")
    gt.pause_until(active,interval=.025)
    return True


def open_page(w, screen, *, interval=0.12):
    if screen == w.screen:
        return w.guard()
    w.guard()
    gt.require_private()
    if w.series in (2000,3000) and _activate_open_page(w, screen):
        w.screen = screen
        return w.guard()
    w.post(w.h, wc.WM_COMMAND, 0x2E7, 0)
    dlg = gt.pause_until(lambda: gt.dialog(w.pid, "打开画面"), interval=interval)
    try:
        tree = gt.child(dlg, "SysTreeView32", 6558)
        # MSAA is thread-local. Balance the native reference even with nested pywin32 callers.
        ole = ctypes.oledll.ole32
        ole.CoInitializeEx(None, 2)
        try:
            _select(tree, screen)
        finally:
            ole.CoUninitialize()
        btn = gt.child(dlg, "Button", 6595)
        require("打开" in gt.readtext(btn) and gui.IsWindowEnabled(btn), "打开按钮不可用")
        w.post(btn, wc.BM_CLICK, 0, 0)
        gt.pause_until(lambda: not gui.IsWindow(dlg), interval=interval)
    finally:
        if gui.IsWindow(dlg) and gt.dialog(w.pid, "打开画面") == dlg:
            w.post(dlg, wc.WM_CLOSE, 0, 0)
            gt.pause_until(lambda: not gui.IsWindow(dlg))
    gt.pause_until(lambda: active_gt.current_page(w.h).startswith(screen + ":"), interval=interval)
    w.screen = screen
    return w.guard()


@contextmanager
def _clipboard():
    gt.require_private(clipboard=True)
    clip.OpenClipboard()
    try:
        yield
    finally:
        clip.CloseClipboard()


def _write(data):
    clip.EmptyClipboard()
    for kind, value in data.items():
        clip.SetClipboardData(kind, value)
