"""Explicit native input permissions and write-complete notification on new GTY pages."""
import re
import time
from gt_checks import require


def supported(i):
    n=i.number_spec
    return bool(n and n.input_configuration=="permit_and_notify" and i.kind=="数值输入"
                and n.format=="REAL" and n.decimals==2 and not n.display_only
                and not i.string_spec and not i.character_code and n.completion_source=="got_event"
                and n.enabled_bit!=n.complete_bit and all(
                    re.fullmatch(r"M(?:0|[1-9][0-9]{0,2}|[1-7][0-9]{3})",s or "")
                    for s in (n.enabled_bit,n.complete_bit))
                and all(v is None for v in (n.ack_bit,n.cancel_bit,n.timeout_ms,n.minimum,n.maximum,n.word_order)))


def proof(screen,i):
    require(supported(i),"输入通知要求超出配置范围")
    n=i.number_spec
    return dict(screen=screen,x=i.x,y=i.y,kind=i.kind,device=i.device,mode=n.input_configuration,
                format=n.format,decimals=n.decimals,enabled_bit=n.enabled_bit,trigger="ON中",
                complete_bit=n.complete_bit,write_complete_action="ON",completion_source=n.completion_source,
                separate_write=False,ack_verified=False,interlock_verified=False,runtime_verified=False)


def _open(grid,i):
    grid.expect({2:("种类","数值输入"),3:("软元件...",i.device),4:("数据格式","实数(32位)"),
                 5:("字体","UD明朝"),10:("显示格式","实数"),17:("小数部位数:固定值","2")},
                "输入地址、字族、数据格式或精度变化")
    grid.group(23,"扩展功能","安全(显示)")
    grid.expect({3:("软元件...",i.device),31:("写入软元件设置","无"),35:("写入结束时动作","ON")},
                "存在独立写入目标或结束动作不符")


def _collapse(grid):
    grid.point(23,top=True,expand=True)
    grid.group(24,"显示/动作条件","控制显示/隐藏")
    require(grid.value(25)==("控制显示/隐藏","无"),"输入对象存在额外显示条件")


def _finished(grid,n):
    grid.expect({33:("写入结束软元件设置","有"),34:("写入结束软元件...",n.complete_bit),
                 35:("写入结束时动作","ON")},"写入结束位或动作不符")


def configure(w,i,box,*,write,selected=False):
    import layout_gt as gt
    import pythoncom
    from gt_formats import Grid
    from gt_reference_controls import _binding
    from gt_patch import esc
    gt.require_private(clipboard=True)
    require(w.series==3000 and supported(i),"数值输入的配置范围不符")
    require(not (selected and write),"批量核对不能写入数值属性")
    if not selected:
        w.pick(box,100)
        time.sleep(.36)
    require(tuple(map(int,gt.geometry(w.h)))==box,"数值输入位置不符")
    n=i.number_spec
    pythoncom.CoInitialize()
    try:
        grid=Grid(w)
        _open(grid,i)
        if write:
            grid.choose(33,"写入结束软元件设置","无","有")
            grid.reselect()
            _open(grid,i)
            require(grid.value(33)==("写入结束软元件设置","有"),"写入结束标志未启用")
            _binding(grid,34,"写入结束软元件...",n.complete_bit)
        _finished(grid,n)
        _collapse(grid)
        if write:
            grid.choose(26,"触发类型","通常","ON中")
            grid.reselect()
            grid.group(24,"显示/动作条件","控制显示/隐藏")
            _binding(grid,27,"触发软元件...",n.enabled_bit)
            grid.reselect()
            grid.group(24,"显示/动作条件","控制显示/隐藏")
        grid.expect({3:("软元件...",i.device),25:("控制显示/隐藏","无"),26:("触发类型","ON中"),
                     27:("触发软元件...",n.enabled_bit)},"数值输入许可位或方向不符")
        _open(grid,i)
        _finished(grid,n)
        require(tuple(map(int,gt.geometry(w.h)))==box,"数值输入最终选择框不符")
    finally:
        pythoncom.CoUninitialize()
    if not selected:
        esc(w)
    return proof(w.screen,i)


def cold_inputs(w,plan,changes):
    from gt_page_editor import open_page
    from gt_blank import object_box
    from gt_build_trace import phase
    result=[]
    for p in plan.pages:
        for idx,i in enumerate(p.items,1):
            if not supported(i):
                continue
            phase("cold_input",p.screen)
            open_page(w,p.screen)
            try:
                cold=configure(w,i,(i.x,i.y,*object_box(i)),write=False)
            except ValueError as exc:
                raise ValueError(f"冷开 {p.screen} 第 {idx} 项 {i.kind} ({i.x},{i.y}) {exc}") from exc
            require(sum(c.get("input_before_save")==cold for c in changes)==1,"保存前与冷开的输入事件不符")
            result.append(cold)
    if result:
        open_page(w,"B-1")
    return result


def verify_receipt(plan,result):
    from gt_recheck import _same
    expected=[proof(p.screen,i) for p in plan.pages for i in p.items if supported(i)]
    before=[c["input_before_save"] for c in result.get("font_changes",[]) if "input_before_save" in c]
    require(_same(expected,before) and _same(expected,result.get("input_settings",[])),
            "输入许可和完成通知证据缺失、错位或有额外声明")
