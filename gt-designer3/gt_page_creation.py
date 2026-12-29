"""GTY 1.411 private wizard. Create empty screens before drawing any controls."""
import re
import time
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from gt_blank import EmptyTemplate, read, inventory, zero_objects, validate_contents, screen_table
from gt_checks import require
from gt_context import digest


class PageCreation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    method: Literal["reference","native"] = Field(description="reference 仅引用显式空白来源。native 自建窗口，不接收来源。可执行范围由原厂实测的目标、尺寸和控件逐项决定。")
    window_source: EmptyTemplate | None = Field(None,description=(
        "reference 含 W 页时必填，native 禁止传入。可信同型号空 GTY 的绝对路径与 sha256。只允许无标题 B-1 和全屏 W-1。"))


NATIVE_PENDING="native_window_pending"
SWITCH_PENDING="reference_switch_pending_native"
SWITCH_TARGETS=("B","W")
NATIVE_SIZES=()


def origin(plan):
    return "wizard_native" if plan.page_creation.method=="native" else "wizard_reference"


def capability():
    from gt_reference_controls import capability as control_capability
    return dict(reference_controls=control_capability(),method="reference",model="GT37**-WX",plc="iQ-F",series=3000,
                basic_source="wizard_empty_B-1",window_source="explicit_blank_B-1_W-1",
                window_size=[1280,800],window_without_source=bool(NATIVE_SIZES),
                reference_switch=dict(dispatch=bool(SWITCH_TARGETS),verified_targets=list(SWITCH_TARGETS),
                                      pending_targets=[k for k in ("B","W") if k not in SWITCH_TARGETS],
                                      writer="switch_grid",reason=None if set(SWITCH_TARGETS)=={"B","W"} else SWITCH_PENDING,
                                      export_comparison=True),
                native=dict(method="native",scope="new_wizard_only",external_source=False,
                            requires_windows=True,dispatch=bool(NATIVE_SIZES),verified_sizes=[list(s) for s in NATIVE_SIZES],
                            reason=None if NATIVE_SIZES else NATIVE_PENDING),
                creates_pages=True,existing_project=False,resume=False,
                controls=["文本","画面切换开关","数值显示","数值输入","字符串显示","字符串输入",
                          *control_capability()["verified_kinds"]],
                evidence_receipt=True,editor="1.411.0.0",switch_targets=["basic","overlap_1"],
                window_feedback_verified=False)


def expected_action(target):
    """The exported fixed action must agree with the separate type and number fields."""
    return "画面切换"+target[2:]+(" 基本" if target.startswith("B-") else " 重叠1")


def declarations(plan):
    """Expose intended page origins and fixed destinations even when execution is pending."""
    from gt_fresh import supports
    method=plan.page_creation.method
    source=plan.page_creation.window_source
    pages=[]
    switches=[]
    numbers={p.screen for p in plan.pages}
    for p in plan.pages:
        window=p.screen.startswith("W-")
        via=("native_window" if method=="native" else "external_blank") if window else (
            "wizard" if p.screen=="B-1" else "wizard_blank_copy")
        size=[p.width,p.height] if window else [plan.width,plan.height]
        pages.append(dict(screen=p.screen,title=p.title,size=size,source=via,
                          source_sha256=source.sha256 if source and via=="external_blank" else None,
                          expected_initial_objects=0))
        for n,item in enumerate(p.items,1):
            if item.kind!="画面切换开关":
                continue
            target=item.target
            exists=target in numbers
            switches.append(dict(screen=p.screen,item=n,x=item.x,y=item.y,target=target,
                                 declared_target=exists,mode="固定值",
                                 action=expected_action(target) if exists else None,
                                 font=item.font or plan.font,states=["OFF","ON"],text=item.text,
                                 writer_available=exists and target[0] in SWITCH_TARGETS and supports(plan,p,item)))
    return dict(method=method,pages=pages,fixed_switches=switches,native_verified=False)


def validate(plan):
    require(not plan.empty_template,"建页与填充已有模板互斥")
    require(plan.series==3000 and plan.model=="GT37**-WX" and plan.plc=="iQ-F",
            "引用建页仅适配 GOT3000 GT37**-WX、iQ-F")
    require(len(plan.pages)>1 and plan.pages[0].screen=="B-1","引用建页须从 B-1 开始并新增画面")
    windows=[p for p in plan.pages if p.screen.startswith("W-")]
    source=plan.page_creation.window_source
    if plan.page_creation.method=="native":
        require(not source and windows,"独立建窗必须含 W 页且禁止 window_source")
        require(all(p.width and p.height and p.width<=plan.width and p.height<=plan.height for p in windows),
                "独立建窗须显式声明窗口尺寸且不超过逻辑分辨率")
    else:
        require(bool(windows)==bool(source),"有窗口页时必须提供 window_source，无窗口页时不得传入")
        require(all((p.width,p.height)==(plan.width,plan.height) for p in windows),
                "引用建页仅支持显式全屏窗口尺寸")
    require(all(p.title==p.title.strip() and all(ord(c)<=0xffff for c in p.title) for p in plan.pages),
            "画面标题首尾不可空白，且仅支持基本多文种平面")
    validate_contents(plan)
    if source:
        read(source)


def _plain_screens(rows):
    """Do not silently import screen-level overrides from an otherwise empty project."""
    pages=screen_table(rows)
    require(rows[:2]==[["搜索一览表"],["搜索对象:"]] and not rows[3] and
            rows[4]=="种类 画面 画面组 标题 详细说明 安全 画面设计的个别设置 指定背景色 背景色".split(),
            "引用画面表不完整或存在筛选")
    for row in rows[5:]:
        if any(row):
            require(row[2]=="未分类" and row[4:]==["","0","无","",""],
                    "引用画面含非默认分组、说明、安全级别或背景设置")
    return pages


def _snapshot(w,file,expected):
    import layout_gt as gt
    w.guard()
    rows,_=gt._export_open(w,file,"screens",3000,batch=True)
    actual=_plain_screens(rows)
    require(actual==expected,f"原厂页表有计划外变化，期望 {list(expected)}，实际 {list(actual)}")
    return actual


def prepare_source(plan,tmp):
    """Never open the file supplied by the caller. Check a byte-identical copy."""
    from gt_builder import Page, PLC
    from gt_fast import session,write
    from gt_native87 import communication
    from gt_recent import preserve
    from gtd_export import load_export
    import layout_gt as gt
    gt.require_private(clipboard=True)
    spec=plan.page_creation.window_source
    if not spec:
        return None
    path=tmp.with_name("G3"+uuid4().hex[:10]+".GTY")
    write(path,read(spec))
    expected=plan.model_copy(update={"pages":[Page(screen="B-1",items=[]),
                         Page(screen="W-1",width=plan.width,height=plan.height,items=[])]})
    with preserve(path),session(path,"B-1") as w:
        proof=inventory(w,expected,path.with_suffix(".csv"))
        _plain_screens(load_export(path.with_suffix(".csv")))
        proof["initial_objects"]=zero_objects(w)
        link=communication(w)
        require(link.get("plc")==PLC[plan.plc] and link.get("interface")=="以太网",
                "窗口来源的 PLC 或接口不匹配")
    require(digest(path)==spec.sha256,"窗口来源副本已变化")
    proof.update(sha256=spec.sha256,plc=link["plc"],interface=link["interface"])
    return path,proof


def _nodes(tree):
    """Read labels and native checkbox states, including collapsed groups."""
    import layout_gt as gt
    import pythoncom
    from gt_page_editor import _accessible
    pythoncom.CoInitialize()
    try:
        obj=_accessible(tree)
        nodes={}
        def traverse(parent,depth):
            require(depth<12,"原厂引用树深度异常")
            node=gt.gui.SendMessage(tree,0x110A,4 if parent else 0,parent)
            while node:
                require(node not in nodes and len(nodes)<512,"原厂引用树结构异常")
                ident=gt.gui.SendMessage(tree,0x112B,node,0)
                require(ident,"原厂引用树节点缺少标识")
                label=obj.Invoke(-5003,0,pythoncom.DISPATCH_PROPERTYGET,True,ident)
                state=gt.gui.SendMessage(tree,0x1127,node,0xf000) & 0xf000
                nodes[node]=(parent,label.strip(),state)
                traverse(node,depth+1)
                node=gt.gui.SendMessage(tree,0x110A,1,node)
        traverse(0,0)
        return nodes
    finally:
        pythoncom.CoUninitialize()


def _selection(nodes,stem,screen,checked):
    """Only one leaf and its two ancestors may be selected."""
    def unique(parent,name):
        hits=[k for k,(p,label,_) in nodes.items() if p==parent and label==name]
        require(len(hits)==1,"原厂引用树未唯一定位 "+name)
        return hits[0]
    root=unique(0,stem)
    group=unique(root,{"B-1":"基本画面","W-1":"窗口画面"}[screen])
    leaf=unique(group,screen)
    require(not any(p==leaf for p,_,_ in nodes.values()),"引用源画面含其他节点")
    chosen={k for k,(_,_,state) in nodes.items() if state!=0x1000}
    require(chosen==({root,group,leaf} if checked else set()) and
            (not checked or nodes[leaf][2]==0x2000),"原厂引用选择含其他数据或缺失目标")
    return leaf


def _vacant(family,number,existing):
    require(re.fullmatch(r"[1-9][0-9]{0,3}",number),"原厂空号超出已验证范围")
    key=family+"-"+number
    require(key not in existing,"原厂建议页号已占用，禁止覆盖")
    return key


def _reference(w,path,sha,family,existing):
    import layout_gt as gt
    from gt_builder import dialog,choose,click
    from gt_formats import _key,_focus
    ui,c=gt.gui,gt.wc
    gt.require_private(clipboard=True)
    w.guard()
    require(w.series==3000 and w.screen=="B-1" and digest(path)==sha,"引用工程或当前页不符")
    w.post(w.h,c.WM_COMMAND,32853,0)
    z=dialog(w.pid,"其他工程的引用")
    gt.check_editor_window(z,w.pid)
    time.sleep(.35)

    def child(cls,n):
        item=gt.child(z,cls,n)
        gt.check_editor_window(item,w.pid)
        return item

    def focus(h):
        w.post(z,c.WM_NEXTDLGCTL,h,1)
        time.sleep(.13)
        require(_focus(w,h)==h,"原厂引用框焦点未就绪")

    field=child("Edit",1001)
    focus(field)
    gt.set_edit(field,str(path))
    w.post(z,c.WM_NEXTDLGCTL,child("Button",1002),1)
    tree=child("SysTreeView32",1004)
    gt.pause_until(lambda:ui.SendMessage(tree,0x1105,0,0)>1 and ui.IsWindowEnabled(z),8)
    time.sleep(.3)
    require(gt.readtext(field,4096)==str(path),"引用文件路径不一致")
    linked=child("Button",1003)
    require("与画面相关" in gt.readtext(linked),"未确认关联数据选项")
    if ui.SendMessage(linked,c.BM_GETCHECK,0,0)==1:
        click(z,1003,.22)
    require(ui.SendMessage(linked,c.BM_GETCHECK,0,0)==0,"禁止附带关联数据")
    old=family+"-1"
    leaf=_selection(_nodes(tree),path.stem,old,False)
    ui.SendMessage(tree,0x1114,0,leaf)
    ui.SendMessage(tree,0x110B,9,leaf)
    focus(tree)
    require(ui.SendMessage(tree,0x110a,9,0)==leaf,"未选中空白源页")
    _key(w,tree,c.VK_SPACE)
    _selection(_nodes(tree),path.stem,old,True)
    combo={"B":1006,"W":1012}[family]
    require(ui.IsWindowEnabled(child("ComboBox",combo)),"引用编号选项未启用")
    choose(z,combo,"起始编号指定")
    time.sleep(.24)
    edit=child("Edit",combo+1)
    require(ui.IsWindowEnabled(edit),"引用起始号不可用")
    # Typing the desired number here is unreliable. Verify a free native
    # destination and renumber in the page grid after the actual import.
    temporary=_vacant(family,gt.readtext(edit),existing)
    button=child("Button",1070)
    require(gt.readtext(button)=="执行(&T)" and ui.IsWindowEnabled(button)
            and gt.readtext(field,4096)==str(path) and digest(path)==sha
            and ui.SendMessage(linked,c.BM_GETCHECK,0,0)==0,"执行引用前核验失败")
    _selection(_nodes(tree),path.stem,old,True)
    w.post(button,c.BM_CLICK,0,0)
    for text in ("覆盖当前打开的画面时，将关闭该画面。","引用结束。"):
        popup=dialog(w.pid,"MELSOFT GT Designer3 (GOT3000)",10)
        gt.check_editor_window(popup,w.pid)
        labels=[gt.readtext(h,512) for h in gt.children(popup,"Static")]
        require(not ui.IsWindowEnabled(z) and [v for v in labels if v]==[text]
                and gt.readtext(gt.child(popup,"Button",2))=="确定","遇到非预期的原厂引用提示")
        click(popup,2,.3)
        gt.pause_until(lambda:not ui.IsWindow(popup))
    gt.pause_until(lambda:ui.IsWindowEnabled(z))
    require(gt.readtext(child("Button",2))=="关闭(&C)","未确认关闭引用窗口")
    click(z,2,.4)
    gt.pause_until(lambda:not ui.IsWindow(z) and ui.IsWindowEnabled(w.h))
    w.guard()
    require(digest(path)==sha,"原厂引用期间来源变化")
    return temporary


def _property(w,index,label,before,after):
    import pythoncom
    from gt_formats import Grid
    pythoncom.CoInitialize()
    try:
        time.sleep(.33)
        grid=Grid(w)
        require(grid.value(1)==("画面编号",w.screen[2:]) and grid.value(3)==("标题",""),
                "改页前画面编号或标题不符")
        grid.edit(index,label,before,after,digits=index==1)
    finally:
        pythoncom.CoUninitialize()


def _identify(w,temporary,page):
    import layout_gt as gt
    from gt_page_editor import open_page
    from gt_patch import esc
    from gt_build_trace import phase
    phase("open_import",page.screen)
    open_page(w,temporary)
    require(gt.active_gt.current_page(w.h)==temporary+":","待编号画面非空标题或活动页不符")
    if temporary!=page.screen:
        phase("edit_number",page.screen)
        _property(w,1,"画面编号",temporary[2:],page.screen[2:])
        require(gt.active_gt.current_page(w.h)==page.screen+":","目标画面编号未保留")
        w.screen=page.screen
        w.guard()
        esc(w)
    if page.title:
        phase("edit_title",page.screen)
        _property(w,3,"标题","",page.title)
        require(gt.active_gt.current_page(w.h)==page.screen+":"+page.title,"目标画面标题未保留")
        w.guard()
        esc(w)
    phase("return_base",page.screen)
    open_page(w,"B-1")


def _size_request(original,limits,wanted):
    """Reject a changed range, invalid initial value or implicit clamping."""
    require(len(original)==len(limits)==len(wanted)==2,"窗口尺寸字段不完整")
    for axis,before,limit,n in zip("XY",original,limits,wanted):
        span=re.fullmatch(r"([1-9][0-9]*)[～~]([1-9][0-9]*)",limit.strip())
        require(span and re.fullmatch("[0-9]+",before) and int(span[1])<=int(before)<=int(span[2]),
                f"窗口 {axis} 原值或范围未确认")
        require(type(n) is int and int(span[1])<=n<=int(span[2]),
                f"窗口 {axis} 请求 {n}，原厂范围 {limit}")
    return [str(v) for v in wanted]


def _size_field(w,panel,edit,before,desired):
    """Send digit keys only to the verified private numeric control, then check focus loss."""
    import layout_gt as gt
    from gt_formats import _focus,_key
    ui,c=gt.gui,gt.wc
    require(gt.readtext(edit)==before and ui.GetParent(edit)==panel,"窗口尺寸原值或所属框变化")
    if before==desired:
        return
    w.post(panel,c.WM_NEXTDLGCTL,edit,1)
    gt.pause_until(lambda:_focus(w,edit)==edit,2)
    ui.SendMessage(edit,c.EM_SETSEL,0,-1)
    for digit in desired:
        require(digit in "0123456789" and _focus(w,edit)==edit,"尺寸输入焦点或数字不符")
        _key(w,edit,ord(digit))
    require(gt.readtext(edit)==desired,f"窗口尺寸输入不符，请求 {desired}，实读 {gt.readtext(edit)}")


def _native_window(w,page,known):
    """One explicit command on the isolated wizard project. No import or foreground fallback."""
    import layout_gt as gt
    from gt_builder import dialog
    from gt_formats import _focus,_key
    from gt_build_trace import phase
    gt.require_private(clipboard=True)
    w.guard()
    require(w.series==3000 and w.screen=="B-1" and page.screen.startswith("W-") and page.screen not in known,
            "独立建窗当前页或目标页不符")
    ui,c=gt.gui,gt.wc
    phase("native_window",page.screen)
    w.post(w.h,c.WM_COMMAND,740,0)
    panel=dialog(w.pid,"窗口画面的属性")
    gt.check_editor_window(panel,w.pid)
    time.sleep(.3)
    require(not ui.IsWindowEnabled(w.h) and ui.IsWindowEnabled(panel)
            and ui.GetWindow(panel,c.GW_OWNER)==w.h,"窗口属性未独占当前新建工程")

    def checked_child(d,kind,n):
        h=gt.child(d,kind,n)
        gt.check_editor_window(h,w.pid)
        require(ui.IsWindowEnabled(h),"窗口属性控件未启用")
        return h

    def confirm(d,*,unchanged=False):
        ok=checked_child(d,"Button",2 if unchanged else 1)
        require(gt.readtext(ok)==("取消" if unchanged else "确定"),"未确认窗口属性按钮")
        require(ui.GetParent(ok)==d,"窗口确认按钮不属于目标框")
        w.post(d,c.WM_NEXTDLGCTL,ok,1)
        gt.pause_until(lambda:_focus(w,ok)==ok,2)
        _key(w,ok,c.VK_SPACE)
        try:
            parent=w.h if d==panel else panel
            gt.pause_until(lambda:ui.IsWindowEnabled(parent) and
                          (not ui.IsWindow(d) or not gt.shown(d)),5)
        except RuntimeError as exc:
            status="窗口属性未提交" if d==panel else "窗口尺寸未关闭"
            raise ValueError(f"{status}，原尺寸 {original}，未变更={unchanged}，"
                             f"对话框启用={ui.IsWindowEnabled(d)}，父窗口启用={ui.IsWindowEnabled(parent)}") from exc

    number=checked_child(panel,"Edit",3641)
    title=checked_child(panel,"Edit",3640)
    proposed=_vacant("W",gt.readtext(number),known)
    require(not gt.readtext(title) and gt.readtext(checked_child(panel,"Edit",3646))=="0",
            "初始窗口标题或安全等级不符")
    phase("native_window_size",page.screen)
    btn=checked_child(panel,"Button",2091)
    require("画面尺寸" in gt.readtext(btn),"未找到窗口尺寸按钮")
    w.post(btn,c.BM_CLICK,0,0)
    def size_dialog():
        matches=[]
        def find(h,_):
            if (gt.win32process.GetWindowThreadProcessId(h)[1]==w.pid and gt.shown(h)
                    and ui.GetClassName(h)=="#32770" and ui.IsWindowEnabled(h)):
                matches.append(h)
        ui.EnumWindows(find,None)
        return gt.only(matches) if matches and not ui.IsWindowEnabled(panel) else None
    time.sleep(.38)
    size=gt.pause_until(size_dialog,5)
    gt.check_editor_window(size,w.pid)
    require(ui.GetWindowText(size)==f"窗口画面尺寸更改 - ({proposed})","未确认目标窗口的尺寸对话框")
    fields=[checked_child(size,"Edit",n) for n in (3601,3602)]
    original=[gt.readtext(h) for h in fields]
    limits=[gt.readtext(checked_child(size,"Static",n)) for n in (6503,6513)]
    requested=_size_request(original,limits,[page.width,page.height])
    unchanged=original==requested
    for field,before,desired in zip(fields,original,requested):
        _size_field(w,size,field,before,desired)
    if not unchanged:
        ok=checked_child(size,"Button",1)
        w.post(size,c.WM_NEXTDLGCTL,ok,1)
        gt.pause_until(lambda:_focus(w,ok)==ok,2)
        actual=[gt.readtext(field) for field in fields]
        require(actual==requested,f"窗口尺寸失焦后未保留，初值 {original}，请求 {requested}，实读 {actual}")
    phase("native_window_size_confirm",page.screen)
    confirm(size,unchanged=unchanged)
    gt.pause_until(lambda:ui.IsWindowEnabled(panel))
    phase("native_window_confirm",page.screen)
    require(gt.readtext(number)==proposed[2:] and gt.readtext(title)=="","原厂建议窗口号或空标题已变化")
    confirm(panel)
    gt.pause_until(lambda:ui.IsWindowEnabled(w.h) and
                   gt.active_gt.current_page(w.h)==proposed+":")
    w.screen=proposed
    w.guard()
    _identify(w,proposed,page)
    return proposed


def create(w,plan,tmp,source,timer):
    """Import from empty projects, verify the exact page delta, then allow drawing."""
    import layout_gt as gt
    from gt_batch import _progress
    from gt_fast import write
    from gtd_export import load_export
    gt.require_private(clipboard=True)
    w.guard()
    require(w.series==3000 and w.path==tmp.resolve() and plan.page_creation,
            "未确认新工程副本")
    from gt_build_trace import phase
    phase("initial_inventory")
    native=plan.page_creation.method=="native"
    require(not native or source is None,"独立建窗禁止引用外部工程")
    start=_snapshot(w,tmp.with_suffix(".start.csv"),{"B-1":""})
    blank=tmp.with_name("Empty"+uuid4().hex[:10]+".GTY")
    write(blank,tmp.read_bytes())
    sha=digest(blank)
    result=dict(wizard_pages=start,wizard_objects=zero_objects(w),wizard_sha256=sha,added=[],
                window_source=source[1] if source else None,related_data=False)
    known=dict(start)
    for index,page in enumerate(plan.pages[1:],1):
        if native and page.screen.startswith("W-"):
            _progress(0,len(plan.pages)+1,f"独立建窗并核对 {page.screen}")
            proposed=_native_window(w,page,known)
            known[page.screen]=page.title
            delta=_snapshot(w,tmp.with_suffix(f".added{index}.csv"),known)
            result["added"].append(dict(source="native_window",suggested=proposed,screen=page.screen,
                    title=page.title,size=[page.width,page.height],pages=dict(delta),initial_objects=zero_objects(w)))
            timer.mark("create_"+page.screen)
            continue
        phase("reference",page.screen)
        _progress(0,len(plan.pages)+1,f"引用空页并核对 {page.screen}")
        family=page.screen[0]
        path,expected=(blank,sha) if family=="B" else (source[0],source[1]["sha256"])
        temporary=_reference(w,path,expected,family,known)
        _snapshot(w,tmp.with_suffix(f".added{index}.csv"),{**known,temporary:""})
        phase("renumber",page.screen)
        _identify(w,temporary,page)
        known[page.screen]=page.title
        result["added"].append(dict(source=family+"-1",source_sha256=expected,
                                    imported=temporary,screen=page.screen,title=page.title))
        timer.mark("create_"+page.screen)
    phase("renumber","B-1")
    _identify(w,"B-1",plan.pages[0])
    phase("created_inventory")
    created=tmp.with_suffix(".created.csv")
    result.update(inventory(w,plan,created))
    require(_plain_screens(load_export(created))==result["pages"],"绘制前完整页表不符")
    result["initial_objects"]=zero_objects(w)
    return result


def _zero(n):
    return type(n) is int and n==0


def verify_creation(plan,result,created,cold):
    """Validate provenance and both inventories before publication and on replay."""
    from gt_builder import PLC
    require(result.get("build_origin")==origin(plan) and result.get("created_pages") is True
            and result["communication"].get("wizard_verified") is True and not result.get("template_checked"),
            "向导引用建页来源不符")
    before=result["creation_check"]
    after=result["cold_inventory"]
    spec=plan.page_creation.window_source
    require(result.get("external_window_source") is bool(spec)
            and before["wizard_pages"]=={"B-1":""} and _zero(before["wizard_objects"])
            and _zero(before["initial_objects"]) and before["related_data"] is False
            and re.fullmatch(r"[a-f0-9]{64}",before["wizard_sha256"]),"缺少向导初始页或零对象证据")
    source=before["window_source"]
    size=[plan.width,plan.height]
    if spec:
        require(source["sha256"]==spec.sha256 and _zero(source["initial_objects"])
                and source["pages"]=={"B-1":"","W-1":""} and source["window_sizes"]=={"W-1":size}
                and source["tree_verified"] is True and source["active_pages_verified"] is True
                and source["display"]["model"]==plan.model and source["display"]["logical_resolution"]==size
                and source["plc"]==PLC[plan.plc] and source["interface"]=="以太网","窗口来源核验记录不符")
    else:
        require(source is None,"存在未指定的窗口来源")
    seen={"B-1"}
    expected_pages={"B-1":""}
    require(len(before["added"])==len(plan.pages)-1,"新增画面记录数量不符")
    for page,entry in zip(plan.pages[1:],before["added"],strict=True):
        family=page.screen[0]
        expected_pages[page.screen]=page.title
        if family=="W" and plan.page_creation.method=="native":
            require(spec is None and set(entry)=={"source","suggested","screen","title","size","pages","initial_objects"}
                    and entry["source"]=="native_window" and entry["screen"]==page.screen and page.screen not in seen
                    and entry["title"]==page.title and entry["size"]==[page.width,page.height]
                    and entry["pages"]==expected_pages and _zero(entry["initial_objects"])
                    and entry["suggested"]==_vacant("W",entry["suggested"][2:],seen),"独立建窗来源或增量证据不符")
            seen.add(page.screen)
            continue
        require(family=="B" or spec is not None,"引用建窗来源缺失")
        sha=before["wizard_sha256"] if family=="B" else spec.sha256
        require(entry["source"]==family+"-1" and entry["source_sha256"]==sha and
                entry["imported"]==_vacant(family,entry["imported"][2:],seen) and page.screen not in seen
                and entry["screen"]==page.screen and entry["title"]==page.title,"新增页类型、编号或来源不一致")
        seen.add(page.screen)
    pages=_plain_screens(created)
    require(pages=={p.screen:p.title for p in plan.pages},"建页画面表与清单不符")
    windows={p.screen:[p.width,p.height] for p in plan.pages if p.screen.startswith("W-")}
    require(_plain_screens(cold)==pages and result["window_sizes"]==windows and
            result["display"]["model"]==plan.model and result["display"]["logical_resolution"]==size,
            "建页或冷开页表、机型、窗口尺寸不符")
    for record in (before,after):
        require(record["tree_verified"] is True and record["active_pages_verified"] is True and
                record["pages"]==pages and record["window_sizes"]==windows and record["display"]==result["display"],
                "画面树、活动页、机型或窗口尺寸缺少一致证据")
    return pages
