"""GOT3000 new controls. Explicit field writes and independent exported-field proof."""
import re
from gt_checks import require

KINDS=("字开关","位开关","位指示灯")
FONTS=("UD明朝","UDP明朝")
# A kind must pass both isolated single-control and combined builds.
VERIFIED_KINDS=KINDS
WORD_VALUES=(1,)
WORD_PENDING="word_constant_pending_native"
PENDING="reference_control_pending_native"


def allows(item):
    return item.kind in VERIFIED_KINDS and (item.kind!="字开关" or item.value in WORD_VALUES)
COLUMNS={"种类","OFF=ON","字体","文本(中)","数据格式","动作设置","常数","监视软元件",
         "指示灯功能","指示灯功能软元件","显示/隐藏","显示/隐藏软元件","显示/隐藏控制触发",
         "显示/动作触发类型","显示/动作触发软元件","安全(显示)","安全(动作)","偏置功能","偏置软元件"}
WORD_COLUMNS=COLUMNS|{"间接软元件"}


def capability():
    pending=[k for k in KINDS if k not in VERIFIED_KINDS]
    complete=not pending and len(set(WORD_VALUES))==32768 and all(0<=n<=32767 for n in WORD_VALUES)
    return dict(kinds=list(KINDS),fonts=list(FONTS),scope="page_creation",status=PENDING if not VERIFIED_KINDS
                else "verified" if complete else "partial",verified_kinds=list(VERIFIED_KINDS),pending_kinds=pending,
                native_verified=complete,dispatch=bool(VERIFIED_KINDS),dimensions="explicit",states=["OFF","ON"],
                bit=dict(address="M0-M7999",action="点动",conditions=["ON","OFF"],feedback="M0-M7999"),
                word=dict(address="D0-D7999",constant=[0,32767],verified_values=list(WORD_VALUES),
                          other_values=WORD_PENDING),lamp=dict(address="M0-M7999"))


def _addr(value,prefix):
    return bool(re.fullmatch(prefix+r"(?:0|[1-9][0-9]{0,2}|[1-7][0-9]{3})",value))


def gaps(plan,i):
    """Fields outside this particular adapter. General type checks still run."""
    invalid=[]
    if (not plan.page_creation or plan.empty_template or plan.series!=3000 or
            plan.model!="GT37**-WX" or plan.plc!="iQ-F" or i.kind not in KINDS):
        return ["path"]
    if not i.width or not i.height:
        invalid.append("dimensions")
    if (i.font or plan.font) not in FONTS:
        invalid.append("font")
    if not _addr(i.device,"D" if i.kind=="字开关" else "M"):
        invalid.append("device")
    if (i.kind=="字开关")!=(i.value is not None):
        invalid.append("value")
    if i.action!=("点动" if i.kind=="位开关" else None):
        invalid.append("action")
    for key in ("lamp_device","visible_when_on","visible_when_off","enabled_when_on","enabled_when_off"):
        value=getattr(i,key)
        if value and (i.kind!="位开关" or not _addr(value,"M")):
            invalid.append(key)
    for key in ("number_spec","string_spec","character_code","display_level","action_level","image","group","comment"):
        if getattr(i,key) is not None:
            invalid.append(key)
    if i.target:invalid.append("target")
    if i.kind=="位指示灯" and i.text:invalid.append("text")
    if i.visible_when_on and i.visible_when_off:invalid.append("visible_when")
    if i.enabled_when_on and i.enabled_when_off:invalid.append("enabled_when")
    return invalid


def _trigger(on,off,default):
    return "ON中" if on else "OFF中" if off else default


def expected(i):
    visible=i.visible_when_on or i.visible_when_off
    enable=i.enabled_when_on or i.enabled_when_off
    word=i.kind=="字开关"
    lamp=i.kind=="位指示灯"
    action=(f"字设置 {i.device} + {i.value}" if word else "" if lamp else f"{i.action} {i.device}")
    return {"监视软元件":i.device,"数据格式":"有符号BIN16" if word else "位",
            "动作设置":action,"常数":str(i.value) if word else "",
            "指示灯功能":"位的ON/OFF" if i.lamp_device else "" if lamp else "按键触摸状态",
            "指示灯功能软元件":i.lamp_device,"显示/隐藏":"有" if visible else "无",
            "显示/隐藏软元件":visible,"显示/隐藏控制触发":_trigger(i.visible_when_on,i.visible_when_off,"")+"显示" if visible else "",
            "显示/动作触发类型":_trigger(i.enabled_when_on,i.enabled_when_off,"通常"),
            "显示/动作触发软元件":enable,"安全(显示)":"0","安全(动作)":"" if lamp else "0",
            "偏置功能":"无","偏置软元件":"","OFF=ON":"有"}


def declaration(plan):
    """An explicit list for a later native comparison, never an execution ticket."""
    if not plan.page_creation:
        return []
    return [dict(screen=p.screen,item=n,kind=i.kind,x=i.x,y=i.y,width=i.width,height=i.height,
                 font=i.font or plan.font,text=i.text,fields=expected(i),states=2,
                 unsupported_fields=unsupported,native_verified=False,
                 writer_available=allows(i) and not unsupported)
            for p in plan.pages for n,i in enumerate(p.items,1) if i.kind in KINDS
            for unsupported in [gaps(plan,i)]]


def _binding(grid,index,label,address):
    require(grid.value(index)==(label,""),"原厂设备地址已有值或属性名不符")
    grid.edit(index,label,"",address)
    require(grid.value(index)==(label,address),"原厂设备地址未保留")


def write_fields(grid,i):
    """No toggles through an unverified tab index. Check the active property before writing."""
    if i.kind=="字开关":
        require(grid.value(3)==("数据格式","有符号BIN16") and grid.value(6)==("设置值: 常数","有")
                and grid.value(7)==("常数","0"),"新字开关格式或常数模式不符")
        _binding(grid,2,"软元件...",i.device)
        if i.value==1:
            # GT's "Add Data" preset supplies a step of one. The final user-defined
            # setting MUST have the indirect operand off, otherwise this increments.
            require(grid.value(4)==("模式","用户指定") and grid.value(8)==("设置值: 间接软元件","无"),
                    "字开关原始操作模式不符")
            grid.choose(4,"模式","用户指定","数据加法")
            grid.reselect()
            require(grid.value(5)==("变化量","1") and grid.value(7)==("常数","1")
                    and grid.value(9)==("间接软元件...",i.device),"数据加法预设或地址不符")
            grid.choose(4,"模式","数据加法","用户指定")
            grid.reselect()
            grid.choose(8,"设置值: 间接软元件","有","无")
            grid.reselect()
            require(grid.value(2)==("软元件...",i.device) and grid.value(4)==("模式","用户指定") and
                    grid.value(6)==("设置值: 常数","有") and grid.value(8)==("设置值: 间接软元件","无"),
                    "字开关不是单一固定值操作")
        elif i.value:
            grid.edit(7,"常数","0",str(i.value),digits=True)
        require(grid.value(7)==("常数",str(i.value)),"字开关常数不符")
        return 18
    if i.kind=="位指示灯":
        require(grid.value(2)==("指示灯种类","位"),"指示灯类型不符")
        _binding(grid,3,"软元件...",i.device)
        return 7
    require(i.kind=="位开关" and i.action=="点动" and grid.value(3)==("动作设置","点动")
            and grid.value(4)==("指示灯功能","按键触摸状态"),"新位开关动作或反馈不符")
    _binding(grid,2,"软元件...",i.device)
    if i.lamp_device:
        grid.choose(4,"指示灯功能","按键触摸状态","位的ON/OFF")
        grid.reselect()
        require(grid.value(2)==("软元件...",i.device) and grid.value(4)==("指示灯功能","位的ON/OFF"),
                "刷新后点动开关的请求或反馈方式不符")
        _binding(grid,6,"指示灯功能:软元件...",i.lamp_device)
    return 9


def _unique(rows,labels,start):
    found=[(j,label,value) for j,(label,value) in enumerate(rows) if j>start and label in labels]
    require(len(found)==1,"未找到唯一条件属性 "+"/".join(labels))
    return found[0]


def _action_rows(grid):
    rows=grid.rows()
    group,_,_=_unique(rows,("动作条件",),0)
    if group+1==len(rows) or rows[group+1][0]!="控制显示/隐藏":
        rows=grid.expand(group,"动作条件",before=rows)
    return group,rows


def _condition_address(grid,rows,group,labels,anchor,address):
    idx,label,_=_unique(rows,labels,group)
    at,_,_=_unique(rows,(anchor,),group)
    qualified=(label in ("控制显示/隐藏:软元件...","显示/隐藏软元件...") and
               idx==at+2 and rows[at+1][0] in ("控制显示/隐藏:控制触发","控制显示/隐藏:触发类型"))
    require(idx==at+1 or qualified,"条件软元件与前置属性不对应")
    _binding(grid,idx,label,address)


def conditions(grid,i):
    """Do not conflate visibility with an operation permit or the lamp feedback."""
    group,rows=_action_rows(grid)
    visible=i.visible_when_on or i.visible_when_off
    enabled=i.enabled_when_on or i.enabled_when_off
    require(rows[group+1]==("控制显示/隐藏","无") and
            _unique(rows,("触发类型",),group)[2]=="通常","新位开关条件不为空")
    if visible:
        grid.choose(group+1,"控制显示/隐藏","无","有")
        grid.reselect()
        group,rows=_action_rows(grid)
        require(rows[group+1]==("控制显示/隐藏","有"),"显示条件未保留")
        n,key,current=_unique(rows,("控制显示/隐藏:控制触发","控制显示/隐藏:触发类型","控制触发"),group)
        desired=_trigger(i.visible_when_on,i.visible_when_off,"")+"显示"
        require(current in ("ON中显示","OFF中显示"),"显示条件触发方向未确认")
        if current!=desired:
            grid.choose(n,key,current,desired)
        _condition_address(grid,rows,group,("控制显示/隐藏:软元件...","显示/隐藏软元件...","控制软元件"),
                           "控制显示/隐藏",visible)
    if enabled:
        n,key,_=_unique(rows,("触发类型",),group)
        grid.choose(n,key,"通常",_trigger(i.enabled_when_on,i.enabled_when_off,""))
        grid.reselect()
        group,rows=_action_rows(grid)
        require(_unique(rows,("触发类型",),group)[2]==_trigger(i.enabled_when_on,i.enabled_when_off,""),
                "操作条件未保留")
        _condition_address(grid,rows,group,("触发类型:软元件...","触发软元件...","触发软元件"),
                           "触发类型",enabled)


def write(w,i,plan):
    import layout_gt as gt
    import pythoncom,time
    from gt_formats import Grid,linked_label
    gt.require_private(clipboard=True)
    w.guard()
    page=gt.only([p for p in plan.pages if p.screen==w.screen])
    require(w.series==3000 and not gaps(plan,i) and allows(i) and
            gt.active_gt.current_page(w.h)==page.screen+":"+page.title,"当前画面或新控件类型未确认")
    time.sleep(.32)
    box=tuple(map(int,gt.geometry(w.h)))
    require(len(box)==4 and min(box[2:])>0 and abs(box[0]-i.x)<=1 and abs(box[1]-i.y)<=1,
            "新操作控件起点与选择框不符")
    pythoncom.CoInitialize()
    try:
        grid=Grid(w)
        group=write_fields(grid,i)
        if i.kind=="位开关" and (i.visible_when_on or i.visible_when_off or i.enabled_when_on or i.enabled_when_off):
            conditions(grid,i)
        linked_label(grid,group,i.font or plan.font,i.text)
    finally:
        pythoncom.CoUninitialize()
    w.guard()
    require(tuple(map(int,gt.geometry(w.h)))==box,"新控件选择框发生变化")
    return dict(screen=w.screen,x=i.x,y=i.y,kind=i.kind,before="UDP黑体",requested=i.font or plan.font,
                method="new_native_object",writer="reference_grid",initial_box=list(box))


def check_columns(plan,table):
    if plan.page_creation and any(i.kind in KINDS for p in plan.pages for i in p.items):
        has_word=any(i.kind=="字开关" for p in plan.pages for i in p.items)
        required=WORD_COLUMNS if has_word else COLUMNS
        require(len(table)>5 and table[2]==["搜索范围:全部画面"] and required.issubset(table[4])
                and len(table[4])==len(set(table[4])),"操作控件原厂表范围或条件、动作、状态列不完整")


def compare(plan,i,row):
    """A missing nonempty value is unknown. Blank fields are checked explicitly."""
    f=row["fields"]
    sub=f.get("子记录",[])
    fields=expected(i)
    if i.kind=="字开关":
        # 27.7. An indirect operand makes the action a sum even with a constant set.
        fields["间接软元件"]=""
    for key,value in fields.items():
        actual=f.get(key,"")
        if key=="动作设置":
            actual=" ".join(actual.split())
        yield key,value,actual,None
    yield "combined_action",fields["动作设置"]," ".join(row.get("action","").split()),None
    yield "state_count",2,len(sub)+1,None
    for n,state in enumerate([f,*sub]):
        yield "state_kind",i.kind+" [条件 OFF]" if n==0 else "条件 ON",state.get("种类"),n
        yield "state_font",i.font or plan.font,state.get("字体"),n
        yield "state_text",i.text,state.get("文本(中)",""),n
        if n:
            extra=sorted(k for k in WORD_COLUMNS-{"种类","字体","文本(中)"} if state.get(k))
            yield "extra_state_fields",[],extra,n
    devices=sorted(set(v for v in (i.device,i.lamp_device,i.visible_when_on,i.visible_when_off,
                                    i.enabled_when_on,i.enabled_when_off) if v))
    yield "devices",devices,sorted(row.get("devices",[])),None
    unexpected=sorted({r["field"] for r in row.get("refs",[])
                       if r["field"] not in ("监视软元件","动作设置","指示灯功能软元件","显示/隐藏软元件","显示/动作触发软元件")})
    yield "unexpected_bindings",[],unexpected,None


def verify(plan,i,row):
    require(not gaps(plan,i),"操作控件声明超出适配范围")
    for field,want,got,state in compare(plan,i,row):
        require(want==got,f"{row['screen']} {i.kind} ({i.x},{i.y}) {field} 状态 {state} 回读不符")
