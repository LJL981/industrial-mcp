"""Read zoom from the private editor. Never change the user's zoom or desktop."""
import ctypes
import re

import win32api
import win32con as wc
import win32gui as gui
import win32process

import layout_gt as gt
from gt_checks import require


def zoom_value(options, custom):
    require(len(options)==1,"无法确认唯一画面倍率")
    match=re.match(r"^(\d+)%",options[0])
    value=match[1] if match else custom if options[0].startswith("自定义") else ""
    require(value.isdecimal() and 25<=int(value)<=400,"画面缩放未知")
    return int(value)


def editor_zoom(w):
    gt.require_private()
    w.guard()
    from gt_inplace import click_relative
    toolbar=gt.only([h for h in gt.children(w.h,"XTPToolBar") if gui.GetWindowText(h)=="显示"])
    import pythoncom
    from gt_page_editor import _accessible
    pythoncom.CoInitialize()
    try:
        acc=_accessible(toolbar)
        require(acc.Invoke(-5003,0,pythoncom.DISPATCH_PROPERTYGET,True,2)=="缩放","显示工具栏不匹配")
        del acc
    finally:
        pythoncom.CoUninitialize()
    click_relative(w,toolbar,toolbar,132,13)

    def popup():
        boxes=[]
        def collect(h,_):
            if (win32process.GetWindowThreadProcessId(h)[1]==w.pid and gt.shown(h)
                    and gui.GetClassName(h)=="ListBox"):
                boxes.append(h)
        gui.EnumWindows(collect,None)
        return boxes[0] if len(boxes)==1 else None

    box=gt.pause_until(popup,3,interval=.025)
    count=gui.SendMessage(box,wc.LB_GETCOUNT,0,0)
    require(1<=count<=32,"倍率选项异常")
    labels=[]
    for i in range(count):
        buf=ctypes.create_unicode_buffer(64)
        require(0<=gui.SendMessage(box,wc.LB_GETTEXTLEN,i,0)<64,"缩放选项异常")
        ctypes.windll.user32.SendMessageW(box,wc.LB_GETTEXT,i,buf)
        labels.append(buf.value)
    require(labels.count("自定义")==1,"无法读取自定义缩放")
    height=gui.SendMessage(box,wc.LB_GETITEMHEIGHT,0,0)
    y=height*labels.index("自定义")+height//2
    require(0<y<gui.GetClientRect(box)[3],"倍率菜单已滚动")
    pos=win32api.MAKELONG(12,y)
    for msg,wp in [(wc.WM_MOUSEMOVE,0),(wc.WM_LBUTTONDOWN,1),(wc.WM_LBUTTONUP,0)]:
        w.post(box,msg,wp,pos)
    panel=gt.pause_until(lambda:gt.dialog(w.pid,"缩放"),3,interval=.025)
    try:
        checked=[gt.readtext(h) for h in gt.children(panel,"Button")
                 if gui.GetDlgCtrlID(h)!=7549 and gui.SendMessage(h,wc.BM_GETCHECK,0,0)==1]
        zoom=zoom_value(checked,gt.readtext(gt.child(panel,"Edit",3731)))
    finally:
        gt.confirm_dialog(panel,False)
    w.guard()
    return dict(zoom=zoom,dpi=ctypes.windll.user32.GetDpiForWindow(w.h),source="缩放对话框")
