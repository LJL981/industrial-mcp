"""Explicit GTY project-wide overlap-1 setting, independent of PLC runtime feedback."""
import time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from gt_checks import require


class ScreenSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    channel: Literal["overlap_1"]
    before: Literal["GD101"]
    control_word: str = Field(pattern=r"^D(?:0|[1-9][0-9]{0,2}|[1-7][0-9]{3})$")
    hidden_number: int = Field(ge=0,le=0)


def validate(plan):
    spec=plan.screen_switch
    if not spec:
        return
    require(plan.series==3000 and plan.model in ("GT37**-WX","GT37**-X") and plan.plc=="iQ-F",
            "重叠窗口 1 控制字只支持 GT37**-X/WX 和 iQ-F")
    require(plan.pages and not (plan.overlays or plan.native_copy or plan.checkpoint_pages),
            "全局控制字须有对象清单，不可混用按页叠加窗口、原生复制或断点")
    # Device spans (including typed two-word and array data) are checked in contract_review.


def _view(w):
    import layout_gt as gt
    gt.require_private()
    w.guard()
    w.post(w.h,gt.wc.WM_COMMAND,37272,0)
    gt.pause_until(lambda:gt.active_gt.current_page(w.h)=="环境设置")
    time.sleep(.45)
    mdi=gt.only(gt.children(w.h,"MDIClient"))
    page=gt.gui.SendMessage(mdi,gt.wc.WM_MDIGETACTIVE,0,0)
    gt.check_editor_window(page,w.pid)
    require(gt.readtext(gt.child(page,"Static",24430))=="重叠窗口" and
            gt.readtext(gt.child(page,"Static",24431))=="叠加窗口","未识别窗口类型")
    return page


def _values(w,page):
    import layout_gt as gt
    def field(kind,n):
        h=gt.child(page,kind,n)
        gt.check_editor_window(h,w.pid)
        return h
    def flag(n):
        return gt.gui.SendMessage(field("Button",n),gt.wc.BM_GETCHECK,0,0)==1
    def word(n):
        h=field("GTDDeviceEdit",n)
        return dict(value=gt.readtext(h) or None,enabled=bool(gt.gui.IsWindowEnabled(h)))
    fmt=[name for name,n in [("BIN",4810),("BCD",4806)] if flag(n)]
    hidden=gt.readtext(field("Edit",24701))
    require(len(fmt)==1 and hidden.isdecimal(),"切换数据格式或隐藏编号缺少证据")
    return dict(scope="project",basic=word(6518),
                overlap=[word(n) for n in (6519,6520,24390,24394,24398)],
                superimpose=[word(n) for n in (6521,24611)],format=fmt[0],hidden_number=int(hidden),
                overlap_1_position_explicit=flag(2869),runtime_feedback_verified=False)


def _exit(w,page,commit):
    import layout_gt as gt
    from gt_builder import click
    n=546 if commit else 545
    require(gt.readtext(gt.child(page,"Button",n))==("确定" if commit else "取消"),
            "环境设置按钮不符")
    click(page,n,.65)
    gt.pause_until(lambda:gt.active_gt.current_page(w.h).startswith(w.screen+":"),5)
    w.guard()


def read(w):
    require(w.series==3000,"画面切换设置仅读 GTY")
    page=_view(w)
    result=_values(w,page)
    _exit(w,page,False)
    return result


def expected(spec,before):
    from copy import deepcopy
    require(isinstance(before,dict) and before.get("scope")=="project"
            and before.get("runtime_feedback_verified") is False and len(before.get("overlap",[]))==5
            and len(before.get("superimpose",[]))==2 and type(before.get("hidden_number")) is int,
            "窗口通道证据缺失")
    require(before["basic"]==dict(enabled=True,value="GD100") and
            before["overlap"][0]==dict(enabled=True,value=spec.before)
            and before["format"]=="BIN" and before["hidden_number"]==spec.hidden_number and
            not before["overlap_1_position_explicit"],"重叠窗口 1 原值、模式、位置或隐藏编号不符")
    require(all(x==dict(value=None,enabled=False) for x in before["overlap"][1:]+before["superimpose"]),
            "模板含其他窗口通道设置，未覆盖")
    after=deepcopy(before)
    after["overlap"][0]["value"]=spec.control_word
    return after


def configure(w,spec):
    import layout_gt as gt
    require(w.series==3000,"全局窗口设置仅写入新建 GTY 测试副本")
    page=_view(w)
    before=_values(w,page)
    after=expected(spec,before)
    _edit(w,page,6519,spec.control_word,after)
    return dict(before=before,selected=after,scope="project",channel=spec.channel)


def _edit(w,page,number,word,after):
    import layout_gt as gt
    import ctypes
    from gt_background import _ThreadInfo
    field=gt.child(page,"GTDDeviceEdit",number)
    parent=gt.gui.GetParent(field)
    gt.check_editor_window(parent,w.pid)
    apply=gt.child(page,"Button",544)
    require(gt.gui.IsWindowEnabled(field) and
            bool(gt.gui.IsWindowEnabled(apply))==(number==6521),"环境设置已有其他修改或通道未启用")
    tid=gt.win32process.GetWindowThreadProcessId(field)[0]
    def focused(h):
        info=_ThreadInfo()
        info.size=ctypes.sizeof(info)
        require(ctypes.windll.user32.GetGUIThreadInfo(tid,ctypes.byref(info)),"未取得测试控件焦点")
        return info.focus==h
    w.post(parent,gt.wc.WM_NEXTDLGCTL,field,1)
    gt.pause_until(lambda:focused(field),2,interval=.04)
    gt.gui.SendMessage(field,gt.wc.EM_SETSEL,0,-1)
    for char in word:
        w.post(field,gt.wc.WM_CHAR,ord(char),1)
        time.sleep(.06)
    sibling=gt.child(page,"GTDDeviceEdit",6518)
    w.post(parent,gt.wc.WM_NEXTDLGCTL,sibling,1)
    gt.pause_until(lambda:focused(sibling) and gt.gui.IsWindowEnabled(apply),3,interval=.06)
    require(_values(w,page)==after,"提交前窗口或其他通道回读不符")
    _exit(w,page,True)


def verify(spec,change,actual):
    require(change.get("scope")=="project" and change.get("channel")==spec.channel,
            "重叠窗口设置的范围或通道不符")
    require(expected(spec,change["before"])==change["selected"]==actual,
            "冷开重叠窗口控制字或其他通道与提交前不符")
    return dict(scope="project",channel=spec.channel,before=change["before"],selected=change["selected"],
                cold=actual,configuration_verified=True,runtime_feedback_verified=False)
