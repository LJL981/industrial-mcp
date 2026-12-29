"""One explicitly configured GTY superimpose channel on a new, verified page set."""
import re
import struct
import time

from gt_checks import require


def supported(plan,spec):
    """The control word selects a screen number. It does not report what was displayed."""
    return bool(plan.series==3000 and plan.model=="GT37**-WX" and plan.plc=="iQ-F"
                and plan.page_creation and len(plan.overlays)==1 and not plan.screen_switch
                and spec.configuration_only and spec.feedback_word is None
                and spec.close_value==spec.x==spec.y==0
                and re.fullmatch(r"D(?:0|[1-9][0-9]{0,2}|[1-7][0-9]{3})",spec.control_word)
                and spec.base in {p.screen for p in plan.pages}
                and len(spec.targets)==len(set(spec.targets))
                and set(spec.targets)=={p.screen for p in plan.pages if p.screen.startswith("W-")})


def _spec(plan):
    require(len(plan.overlays)==1 and supported(plan,plan.overlays[0]),"叠加窗口通道、位置、目标或反馈要求超出适配范围")
    return plan.overlays[0]


def _environment(word=None):
    def entry(value):
        return dict(value=value,enabled=value is not None)
    return dict(scope="project",basic=entry("GD100"),overlap=[entry("GD101")]+[entry(None) for _ in range(4)],
                superimpose=[entry(word),entry(None)],format="BIN",hidden_number=0,
                overlap_1_position_explicit=False,runtime_feedback_verified=False)


def configure(w,plan):
    import layout_gt as gt
    from gt_switching import _view,_values,_edit
    from gt_builder import click
    from gt_recheck import _same
    spec=_spec(plan)
    page=_view(w)
    before=_values(w,page)
    option=gt.child(page,"Button",2988)
    require(_same(before,_environment()) and gt.readtext(option)=="1" and
            not gt.gui.IsWindowEnabled(gt.child(page,"Button",544)) and
            gt.gui.SendMessage(option,gt.wc.BM_GETCHECK,0,0)==0,"窗口通道非空或环境设置已变化")
    click(page,2988,.32)
    pending=_environment()
    pending["superimpose"][0]["enabled"]=True
    require(_same(_values(w,page),pending) and gt.gui.SendMessage(option,gt.wc.BM_GETCHECK,0,0)==1,
            "未单独启用叠加窗口1")
    selected=_environment(spec.control_word)
    _edit(w,page,6521,spec.control_word,selected)
    return dict(before=before,selected=selected)


def _page(w,plan):
    import layout_gt as gt
    spec=_spec(plan)
    gt.require_private(clipboard=True)
    w.guard()
    page=gt.only([p for p in plan.pages if p.screen==spec.base])
    require(w.screen==page.screen and gt.active_gt.current_page(w.h)==page.screen+":"+page.title,
            "叠加位置的基本页或标题不符")
    return page


def place(w,plan):
    import layout_gt as gt
    from gt_builder import anchor
    from gt_patch import esc
    _page(w,plan)
    spec=_spec(plan)
    view=w.guard()
    w.post(w.h,gt.wc.WM_COMMAND,695,0)
    time.sleep(.48)
    require(w.guard()==view,"叠加窗口1放置前画布变化")
    point=anchor(w,view,spec.x,spec.y)
    for msg,btn in ((512,0),(513,1),(514,0)):
        w.post(view,msg,btn,point)
        time.sleep(.11)
    time.sleep(.42)
    esc(w)


def _point(spec):
    return dict(screen=spec.base,box=[spec.x,spec.y,1,1],native_class="CGTDWindowPosition",
                type_codes=[65,65],channel="superimpose_1")


def marker(raw,spec,title,model):
    """Read only the selected 1.411 marker. Two 63s would identify overlap 1."""
    from gt_fresh import page_shift,model_marker
    header=bytes.fromhex("fffeff05")+"1.411".encode("utf-16le")+bytes.fromhex("0100ffffe8031200")+b"CGTDWindowPosition"
    require(len(raw)>=123 and raw[9:49]==header,"原厂版本、位置对象数量或类型变化")
    shift=page_shift(raw,spec.base,65,title)
    require(len(raw)>=123+shift and raw[81+shift:95+shift]==model_marker(model),
            "位置对象机型或记录长度不符")
    values=struct.unpack_from("<6I",raw,99+shift)
    require(values==(spec.x,spec.y,spec.x,spec.y,65,65),"叠加窗口1的通道或坐标不符")
    return _point(spec)


def observe(w,plan):
    import layout_gt as gt
    import pythoncom
    from gt_switching import read
    from gt_page_editor import open_page
    from gt_patch import esc,grab
    from gt_formats import Grid,_key
    spec=_spec(plan)
    open_page(w,spec.base)
    env=read(w)
    require(env==_environment(spec.control_word),"叠加环境提交后变化")
    page=_page(w,plan)
    esc(w)
    view=w.guard()
    box=list(map(str,_point(spec)["box"]))
    pythoncom.CoInitialize()
    try:
        # This special object is selectable but absent from the object CSV.
        for _ in range(len(page.items)+1):
            _key(w,view,gt.wc.VK_TAB)
            if gt.geometry(w.h)!=box:
                continue
            require(Grid(w).rows()==[("公共信息",""),*zip(("X坐标","Y坐标","宽度","高度"),box)],
                    "窗口位置属性与几何框不符")
            point=marker(grab(w,page.screen,select=False),spec,page.title,plan.model)
            esc(w)
            return dict(environment=env,marker=point)
        raise ValueError("指定基本页未选中叠加窗口位置")
    finally:
        pythoncom.CoUninitialize()


def checked(plan,change):
    from gt_recheck import _same
    spec=_spec(plan)
    env=_environment(spec.control_word)
    stage=dict(environment=env,marker=_point(spec))
    require(_same(change,dict(before=_environment(),selected=env,before_save=stage,cold=stage)),
            "叠加窗口通道或位置缺少相符的保存前及冷开证据")
    return dict(**change,configuration_verified=True,scope="configuration_only",
                declared_targets=spec.targets,feedback_word=None,runtime_feedback_verified=False)


def verify_receipt(plan,result):
    from gt_recheck import _same
    if not plan.overlays:
        require("overlay_configuration" not in result,"回执包含额外叠加窗口设置")
        return
    proof=result.get("overlay_configuration")
    require(isinstance(proof,dict),"回执缺少叠加窗口证据")
    change={k:proof.get(k) for k in ("before","selected","before_save","cold")}
    require(_same(checked(plan,change),proof),"叠加窗口回执与请求不符")
