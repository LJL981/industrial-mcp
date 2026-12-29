"""Declarative native build with a wizard or a verified, copied empty page set."""
from pathlib import Path
from typing import Literal
from tempfile import TemporaryDirectory
from uuid import uuid4
from types import SimpleNamespace
import json, time, re
from pydantic import BaseModel, ConfigDict, Field, model_validator
from gt_checks import require, rect
import gt_fresh
from gt_build_trace import phase
from gt_blank import EmptyTemplate
from gt_page_creation import PageCreation
from gt_switching import ScreenSwitch
from gt_acceptance import Requirements, evaluate
from gt_contracts import StringSpec, NumberSpec, Overlay, contract_review, font_policy, capability_note

COMMAND = dict(位图=800,注释显示=33009,画面调用=870,矩形=538,填充矩形=539,圆形=529,直线=532,文本=543,位开关=679,字开关=680,
               画面切换开关=682,位指示灯=655,字指示灯=659,数值输入=665,数值显示=664,
               字符串显示=634,字符串输入=635,面板仪表=667)
DEVICE = dict(位开关=2543,字开关=2667,位指示灯=2824,字指示灯=2824,数值显示=31003,
              数值输入=31003,字符串显示=2518,字符串输入=2518,面板仪表=24408)
MODELS = {2000:("GT25**-W",800,480,".GTX"),3000:("GT37**-FH",1920,1080,".GTY")}
RESOLUTIONS = {2000:{"GT25**-W":(800,480)},
               3000:{"GT37**-WX":(1280,800),"GT37**-X":(1024,768),"GT37**-FH":(1920,1080)}}
ACTIONS={"点动":4551,"置位":4598,"位复位":4586,"位反转":4318}
PLC = {"iQ-F":"MELSEC iQ-F","MX":"MELSEC MX Controller","iQ-R":"MELSEC iQ-R, RnMT/NC/RT, CR800-D"}


def native_build_status(series):
    return "wizard_blocked" if series==2000 else "partial"


def capabilities(installed):
    versions={2000:"1.410.0.3",3000:"1.411.0.0"}
    return {str(s):dict(editor=versions[s],version_matches=installed.get(str(s))==versions[s],
                        native_build=native_build_status(s),
                        engineering=capability_note(s),
                        create=models,convert_from_gtx=list(models) if s==3000 else [],
                        io="按工程类型与操作校验，机型列表仅用于新建和转换")
            for s,models in RESOLUTIONS.items()}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)


class Comment(Strict):
    number: int = Field(ge=1,le=9999)
    texts: list[str] = Field(min_length=1,max_length=8)


class Group(Strict):
    number: int = Field(ge=1,le=999)
    title: str = Field(min_length=1,max_length=16,pattern=r"^[^\x00-\x1f:]+$")
    records: list[Comment] = Field(min_length=1,max_length=512)


Font = Literal["轮廓黑体","微软雅黑","UD黑体","UDP明朝","UD明朝"]
TEXT_KINDS = {"文本","注释显示","位开关","字开关","画面切换开关","位指示灯","数值输入","数值显示","字符串输入","字符串显示"}


class Item(Strict):
    font: Font | None = None
    string_spec: StringSpec | None = None
    character_code: Literal["Unicode"] | None = None
    display_digits: int | None = Field(None,ge=1,le=64,description="GTY 建页的 Unicode 字符串显示位数。每位监视一个 D 字。与 PLC 预留字数分开指定。")
    number_spec: NumberSpec | None = None
    kind: Literal["位图","注释显示","开关","画面调用","矩形","填充矩形","圆形","直线","文本","位开关","字开关","画面切换开关","位指示灯","字指示灯","数值显示","数值输入","字符串显示","字符串输入","面板仪表"]
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int | None = Field(None,ge=1)
    height: int | None = Field(None,ge=1)
    text: str = Field("",max_length=60,pattern=r"^[^\x00-\x1f]*$")
    device: str = Field("",pattern=r"^(?:(?:G[BD]|[MD])(?:0|[1-9][0-9]{0,3})|[XY][0-9A-F]{1,4})?$")
    action: Literal["字写入","切页","点动","置位","位复位","位反转"] | None = None
    lamp_device: str = Field("",pattern=r"^(?:(?:GB|M)(?:0|[1-9][0-9]{0,3})|[XY][0-9A-F]{1,4})?$")
    visible_when_on: str = ""
    enabled_when_on: str = ""
    visible_when_off: str = ""
    enabled_when_off: str = ""
    display_level: int | None = Field(None,ge=0,le=15)
    action_level: int | None = Field(None,ge=0,le=15)
    group: int | None = Field(None,ge=1,le=999)
    comment: int | None = Field(None,ge=1,le=9999)
    image: str | None = None
    expected_native_sha256: str | None = Field(None,pattern="^[a-f0-9]{64}$")
    image_sha256: str | None = Field(None,pattern="^[a-f0-9]{64}$")
    expected_figures: list[str] = Field(default_factory=list,max_length=2)
    target: str = ""
    value: int | None = Field(None,ge=0,le=32767)


class Page(Strict):
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,3}$")
    title: str = Field("",max_length=24,pattern=r"^[^\x00-\x1f:]*$")
    width: int | None = Field(None,ge=16)
    height: int | None = Field(None,ge=16)
    items: list[Item] = Field(max_length=128)


class Rebind(Strict):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    field: Literal["device","lamp_device","visible_when_on","visible_when_off","enabled_when_on","enabled_when_off"]
    before: str = Field(min_length=1,max_length=8)
    after: str = Field(min_length=1,max_length=8)


class PageEdit(Strict):
    bindings: list[Rebind] = Field(default_factory=list,max_length=640)
    op: Literal["copy","rename","delete"]
    screen: str
    destination: str = ""
    title: str | None = Field(None,max_length=24,pattern=r"^[^\x00-\x1f:]*$")


class Plan(Strict):
    empty_template: EmptyTemplate | None = None
    page_creation: PageCreation | None = None
    screen_switch: ScreenSwitch | None = None

    @property
    def checked_pages(self):
        return self.empty_template is not None or self.page_creation is not None

    @model_validator(mode="before")
    @classmethod
    def _font_defaults(cls,data):
        if isinstance(data,dict) and data.get("series")==3000 and data.get("font") in ("UDP明朝","UD明朝"):
            req=data.get("requirements",{})
            if isinstance(req,dict) and "outline" not in req:
                return dict(data,requirements=dict(req,outline=False))
        return data

    series: Literal[2000,3000]
    model: str
    width: int
    height: int
    font: Font
    native_copy: bool = False
    checkpoint_pages: int = Field(0,ge=0,le=32)
    plc: Literal["iQ-F","MX","iQ-R"]
    groups: list[Group] = Field(default_factory=list,max_length=8)
    requirements: Requirements = Field(default_factory=Requirements)
    edits: list[PageEdit] = Field(default_factory=list,max_length=32)
    got_ip: str | None = None
    pages: list[Page] = Field(default_factory=list,max_length=32)
    overlays: list[Overlay] = Field(default_factory=list,max_length=32)


def compile_plan(plan, *, expand_only=False):
    """Apply explicit edits before opening the wizard, then resolve all references."""
    require(not (plan.checked_pages and plan.edits),"建页与空白模板需要完整清单，不接受编辑操作")
    pages={p.screen:p for p in plan.pages}
    require(len(pages)==len(plan.pages),"画面号重复")
    for edit in plan.edits:
        src=edit.screen
        require(src in pages,"编辑源画面不存在")
        require(edit.op=="copy" or not edit.bindings,"仅复制支持地址重绑")
        if edit.op=="copy":
            dest=edit.destination
            require(dest and dest not in pages and dest[:2]==src[:2],"复制目标重复或类型不同")
            original=pages[src]
            pages[dest]=Page(screen=dest,width=original.width,height=original.height,title=original.title if edit.title is None else edit.title,
                             items=[i.model_copy(deep=True) for i in original.items])
            changes=set()
            for patch in edit.bindings:
                key=(patch.x,patch.y,patch.field)
                matches=[i for i in pages[dest].items if (i.x,i.y)==key[:2]]
                require(key not in changes and len(matches)==1 and getattr(matches[0],patch.field)==patch.before,
                        f"{dest} {key} 重绑原值或对象不唯一")
                setattr(matches[0],patch.field,patch.after)
                changes.add(key)
        elif edit.op=="delete":
            require(src!="B-1" and not edit.destination and edit.title is None,"不能删除初始页或指定额外参数")
            del pages[src]
        else:
            require(not edit.destination and edit.title is not None,"改名需要标题")
            pages[src]=pages[src].model_copy(update={"title":edit.title})
    # Avoid serializing all objects for a second time. Never normalize a caller's
    # generic switch in place, even if validation of a later item fails.
    values=list(pages.values())
    if any(i.kind=="开关" for p in values for i in p.items):
        values=[p.model_copy(deep=True) for p in values]
    result=Plan.model_validate(dict(plan.model_dump(exclude={"pages","edits"}),pages=values,edits=[]))
    for page in result.pages:
        for item in page.items:
            if item.kind=="开关":
                require(item.action is not None,"通用开关必须显式指定单一动作")
                item.kind={"字写入":"字开关","切页":"画面切换开关"}.get(item.action,"位开关")
                if item.kind!="位开关":item.action=None
    if not expand_only:
        validate(result)
    return result


def device_number(device,plc,bit):
    m=re.fullmatch(r"(GB|GD|M|D|X|Y)([0-9A-F]+)",device)
    require(m is not None and (m[1] in ("M","GB","X","Y") if bit else m[1] in ("GD","D")),"地址类型与控件不符")
    code,digits=m.groups()
    base=(8 if plc=="iQ-F" else 16) if code in ("X","Y") else 10
    require(base!=8 or set(digits)<=set("01234567"),"iQ-F 的 X/Y 需八进制地址")
    number=int(digits,base)
    require(number<=({"X":255,"Y":255}.get(code,7999) if plc=="iQ-F" and not code.startswith("G") else 9999),"地址超出已适配范围")
    return code,number


def font_blockers(plan):
    issues=[]
    for page in plan.pages:
        for index,i in enumerate(page.items,1):
            k=i.kind
            family=i.font or plan.font
            policy=font_policy(plan.series,k)
            available=policy["supported"]
            if (i.font and k not in TEXT_KINDS and k!="开关") or family not in available:
                issues.append(dict(screen=page.screen,item=index,x=i.x,y=i.y,kind=k,field="font",requested=family,
                    **{**policy,"supported":available if k in TEXT_KINDS or k=="开关" else []},
                    source="item" if i.font else "plan",stage="preflight",status="unsupported"))
    return issues


def validate(plan, *, structure_only=False, _items_reviewed=False):
    from ipaddress import IPv4Address
    s=plan.series
    require(RESOLUTIONS[s].get(plan.model)==(plan.width,plan.height),"型号或逻辑分辨率未适配")
    if plan.screen_switch:
        from gt_switching import validate as validate_switch
        validate_switch(plan)
    if plan.page_creation:
        from gt_page_creation import validate as validate_creation
        validate_creation(plan)
    if plan.empty_template:
        from gt_blank import validate as validate_template
        validate_template(plan)
    require(plan.font in (("轮廓黑体",) if s==2000 else ("微软雅黑","UD黑体","UDP明朝","UD明朝")),"字体与系列不匹配")
    if s==3000:
        require(plan.got_ip is None,"GTY 暂不支持指定 GOT IP")
    if plan.got_ip is not None:
        addr=IPv4Address(plan.got_ip)
        require(addr.is_private and not addr.is_loopback and not addr.is_multicast and addr.packed[-1] not in (0,255),"GOT IP 需为内网主机地址")
    for ip in (plan.requirements.plc_ip,plan.requirements.subnet):
        if ip:IPv4Address(ip)
    from gt_native87 import library_bytes
    require(not plan.groups or plan.pages,"注释库需要画面")
    require(len({g.number for g in plan.groups})==len(plan.groups),"注释组重号")
    refs=set()
    for g in plan.groups:
        require(g.title.strip()==g.title,"注释标题首尾不可空白")
        nums=[r.number for r in g.records]
        require(nums==sorted(set(nums)),"注释号必须升序且唯一")
        for r in g.records:
            require(len(r.texts)==len(g.records[0].texts),"缺少翻译列，请显式提供空字符串")
            require(all(len(t)<=120 and not re.search(r'[\x00-\x1f"]',t) for t in r.texts),"注释超长或包含未适配转义字符")
            refs.add((g.number,r.number))
        library_bytes(s,g)
    ids={p.screen for p in plan.pages}
    require(len(ids)==len(plan.pages) and (not ids or plan.pages[0].screen=="B-1"),"应从 B-1 开始且画面号唯一")
    require(sum(len(p.items) for p in plan.pages)<=1200,"对象上限 1200")
    if not structure_only:
        blocked=font_blockers(plan) or contract_review(plan)["blockers"]
        require(not blocked, str(blocked[:3]))
    for page in plan.pages:
        require(page.items,"画面至少一个对象")
        require((page.width is None)==(page.height is None) and (not page.width or
                page.screen.startswith("W-") and page.width<=plan.width and page.height<=plan.height),"窗口尺寸须成对且不超过画布")
        seen=set()
        for i in page.items:
            # Preflight collected all item errors already. Bitmap verification
            # still has to read the supplied source; execution always checks all.
            if not (structure_only and _items_reviewed) or i.kind=="位图":
                validate_item(plan,page,i,ids,refs,seen)
    return dict(screens=len(ids) or 1,objects=sum(len(p.items) for p in plan.pages),initial="B-1")


def validate_item(plan,page,i,ids,refs,seen,*,problems=None):
    """Fail fast during construction. Preflight collects independent constraints."""
    def check(condition,reason,attribute=None):
        if problems is None:
            require(condition,reason)
        elif not condition:
            problems.append((reason,attribute))

    def address(value,bit,key):
        try:
            device_number(value,plan.plc,bit)
        except ValueError as exc:
            check(False,str(exc),key)

    s=plan.series
    k=i.kind

    if i.display_digits is not None:
        from gt_dynamic import direct_unicode
        check(k=="字符串显示" and i.character_code=="Unicode" and plan.page_creation and
              i.width and i.height and i.width%i.display_digits==0 and (not i.string_spec or direct_unicode(i))
              and not i.number_spec,"自定义位数仅适用于建页的 Unicode 字符串显示，须显式指定宽高且宽度为显示位数的整数倍","display_digits")
        if i.width and i.display_digits<6 and i.width%i.display_digits==0:
            check(i.x+i.width//i.display_digits*6<=(page.width or plan.width),
                  "字符串的六位初始编辑框超出画面","display_digits")
    if i.character_code:
        check(not (plan.native_copy or plan.checkpoint_pages) and gt_fresh.supports(plan,page,i),
                "字符代码限已适配的 GTY 原生新字符串控件，不支持恢复或复制")
    if i.number_spec:
        check(not (plan.native_copy or plan.checkpoint_pages),"显式数值格式不支持原生复制或恢复")
        if not i.width and i.number_spec.format=="REAL":
            from gt_blank import object_box
            wide,high=object_box(i)
            check(i.x+wide<=(page.width or plan.width) and i.y+high<=(page.height or plan.height),
                    "实数默认尺寸越界")
    check(k!="面板仪表" or not i.width,"仪表暂仅接受原厂默认尺寸")
    check((i.x,i.y) not in seen,"同页对象起点重复","x,y")
    seen.add((i.x,i.y))
    check((i.width is None)==(i.height is None) and i.x+(i.width or 1)<=(page.width or plan.width) and i.y+(i.height or 1)<=(page.height or plan.height),"尺寸缺失或越界")
    if k=="位图":
        from gt_acceptance import bitmap
        check(i.width and i.image and i.image_sha256,"位图须提供文件、SHA256 和原始尺寸")
        if problems is None:bitmap(i)
    else:check(i.image is None and i.image_sha256 is None and i.expected_native_sha256 is None,"非位图禁止指定素材")
    if native_text(plan,i):
        check(i.x+gty_text_width(i.text)<=(page.width or plan.width) and
                i.y+30<=(page.height or plan.height),"GTY 原生文本框越界")
    check((i.group,i.comment) in refs if k=="注释显示" else i.group is None and i.comment is None,"注释引用未解析或不适用")
    check(k=="位开关" or (i.display_level is None and i.action_level is None),"安全等级仅允许位开关")
    check(not i.expected_figures or k.endswith("开关"),"状态图形核验仅允许开关")
    check(not (i.visible_when_on and i.visible_when_off or i.enabled_when_on and i.enabled_when_off),"ON/OFF 条件冲突","conditions")
    check(k!="开关" and (not i.action or i.action in ACTIONS),"动作与原生类型不符","action")
    if k=="画面调用":
        target=next((p for p in plan.pages if p.screen==i.target),None)
        check(target and i.target.startswith("W-") and page.screen.startswith("B-") and not i.width,"基本页只能按窗口原尺寸静态调用已声明的窗口")
        if target:check(i.x+(target.width or plan.width)<=plan.width and i.y+(target.height or plan.height)<=plan.height,"调用窗口越界")
    check((k=="文本" and i.width is None and i.text) or
            (k!="文本" and (k in ("注释显示","画面调用") or k in DEVICE or k.endswith("开关") or i.width is not None)),"图元需尺寸，文本需内容并自动定宽")
    check(not i.text or k=="文本" or k.endswith("开关"),"该对象不接受文本","text")
    check((k=="字开关")== (i.value is not None),"字开关必须指定常数，其他对象不接受常数","value")
    check(i.target in ids if k in ("画面切换开关","画面调用") else not i.target,"目标画面缺失或参数多余","target")
    check(k=="位开关" or (i.action is None and not (i.lamp_device or i.visible_when_on or i.enabled_when_on or i.visible_when_off or i.enabled_when_off)),"动作、显示和灯条件仅支持位开关")
    if k in DEVICE:
        address(i.device,k.startswith("位"),"device")
        check(not (i.device.startswith("X") and k=="位开关"),"输入 X 不接受写入动作","device")
        for key in ("lamp_device","visible_when_on","enabled_when_on","visible_when_off","enabled_when_off"):
            signal=getattr(i,key)
            if signal:
                if not re.fullmatch(r"(?:GB|M)(?:0|[1-9][0-9]{0,3})|[XY][0-9A-F]{1,4}",signal):
                    check(False,"位条件地址格式错误",key)
                    continue
                address(signal,True,key)
        close=(s==2000 and page.screen.startswith("W-") and k=="字开关" and i.device=="GD101" and i.value==0)
        check(close or not re.fullmatch(r"GD[0-9]+",i.device) or not 97<=int(i.device[2:])<=105,"避免占用画面切换区","device")
    else:
        check(not i.device,"该对象不接受地址","device")


def verify(plan,rows):
    todo={(p.screen,i.x,i.y):i for p in plan.pages for i in p.items}
    pages={p.screen:p for p in plan.pages}
    bounds={p.screen:(p.width or plan.width,p.height or plan.height) for p in plan.pages}
    fonts=0
    font_states=[]
    matches=[]
    number_formats=[]
    for row in rows:
        f=row["fields"]
        x,y,w,h=rect(f)
        key=(row["screen"],x,y)
        i=todo.pop(key,None)
        require(i and row["kind"]=={"填充矩形":"矩形","注释显示":"注释显示(简单)"}.get(i.kind,i.kind),f"意外对象 {key} {row['kind']}")
        require(x+w<=bounds[key[0]][0] and y+h<=bounds[key[0]][1] and (not i.width or (w,h)==(i.width,i.height)),f"{key} 尺寸不符")
        if plan.checked_pages:
            from gt_blank import object_box, data_format
            if (w,h)!=object_box(i):
                from gt_formats import measured_text
                require(measured_text(plan,i,(x,y,w,h),f),f"{key} 默认尺寸不符")
            if data_format(i) and not i.number_spec:
                require(f.get("数据格式")==data_format(i),f"{key} 默认数据格式不符")
        if plan.page_creation and i.kind in ("位开关","字开关","位指示灯"):
            from gt_reference_controls import verify as verify_control
            verify_control(plan,i,row)
        if i.number_spec:
            from gt_formats import readback
            number_formats.append(dict(screen=key[0],x=x,y=y,device=i.device,fields=readback(i,f),
                                       word_order_verified=False,runtime_verified=False))
        if i.character_code:
            require(f.get("数据格式")=="无符号BIN16" and f.get("显示位数")==str(i.display_digits or 6),"字符代码对象的位数或数据格式不符")
        if plan.series==2000 and i.kind in ("矩形","填充矩形"):
            require(bool(f.get("图形颜色"))==(i.kind=="填充矩形"),f"{key} 填充类型不符 {f.get('图形颜色')} {f.get('填充图案')}")
        if i.device:
            def dev(v):
                return device_number(v,plan.plc,i.kind.startswith("位"))
            expected={dev(v) for v in (i.device,i.lamp_device,i.visible_when_on,i.enabled_when_on,i.visible_when_off,i.enabled_when_off) if v}
            if i.number_spec and i.number_spec.input_configuration:
                # GT does export the permit in the object table. Notification is read via the property grid.
                expected.add(device_number(i.number_spec.enabled_bit,plan.plc,True))
                observed={device_number(v,plan.plc,v.startswith(("M","GB"))) for v in row["devices"]}
            else:
                observed=set(map(dev,row["devices"]))
            require(observed==expected and dev(f.get("监视软元件",""))==dev(i.device),f"{key} 软元件不符 {row['devices']} {f.get('监视软元件')} {f.get('指示灯功能')} {row['action']}")
        if i.kind=="位开关":
            action,_,dst=row["action"].partition(" ")
            require(action==(i.action or "点动") and dev(dst.strip())==dev(i.device),f"{key} 位动作不符 {row['action']}")
            if i.lamp_device:
                require(f.get("指示灯功能")=="位的ON/OFF" and dev(f.get("指示灯功能软元件",""))==dev(i.lamp_device),"灯条件不符")
            if i.visible_when_on or i.visible_when_off:
                require(f.get("显示/隐藏")=="有" and f.get("显示/隐藏控制触发")==("ON中显示" if i.visible_when_on else "OFF中显示") and
                        dev(f.get("显示/隐藏软元件",""))==dev(i.visible_when_on or i.visible_when_off),"显示条件不符")
            else:
                require(not f.get("显示/隐藏软元件"),"未计划的显示条件")
            if i.enabled_when_on or i.enabled_when_off:
                require(f.get("显示/动作触发类型")==("ON中" if i.enabled_when_on else "OFF中") and
                        dev(f.get("显示/动作触发软元件",""))==dev(i.enabled_when_on or i.enabled_when_off),"操作条件不符")
            else:
                require(not f.get("显示/动作触发软元件"),"未计划的操作条件")
        if i.value is not None:
            require(re.fullmatch(r"字设置\s+"+i.device+r"\s*\+\s*"+str(i.value),row["action"].strip()),"字设置不符 "+row["action"])
        if i.kind=="注释显示":
            require((f.get("组号"),f.get("注释号"))==(str(i.group),str(i.comment)) and f.get("字体")== (i.font or plan.font),f"{key} 注释引用或字体不符")
        if i.kind=="画面调用":
            wide,high=bounds[i.target]
            require(f.get("画面种类")=="窗口画面" and f.get("画面编号")==i.target[2:] and
                    0<w<=wide and 0<h<=high,f"{key} 静态调用不符 {f}")
        elif i.target:
            require(f.get("画面编号")==i.target[2:] and f.get("切换画面种类")==("基本" if i.target[0]=="B" else "重叠窗口1"),f"{key} 跳转不符 {row['action']}")
            if plan.page_creation:
                from gt_page_creation import expected_action
                require(" ".join(f.get("动作设置","").split())==expected_action(i.target),
                        f"{key} 切换动作与目标不一致")
            if gt_fresh.supports(plan,pages[key[0]],i):
                gt_fresh.verify_switch(i,f)
        for state_index,state in enumerate([f,*f.get("子记录",[])]):
            if i.text and (state is f or "字体" in state):
                require(state.get("文本(中)")==i.text,f"{key} 文本不符")
            if (state.get("字体") or state.get("文本(中)") or
                    (state is f and (i.kind in DEVICE or i.kind in ("文本","画面切换开关","注释显示"))) or
                    (i.kind.endswith("开关") and state.get("图形"))):
                actual=state.get("字体")
                expected_font=i.font or plan.font
                status="missing" if not actual else "matched" if actual==expected_font else "mismatch"
                font_states.append(dict(screen=key[0],x=x,y=y,kind=i.kind,row=row["row"],state=state_index,
                                        requested=expected_font,actual=actual,status=status))
                require(status=="matched",f"{key} 状态 {state_index} 字体不符 {actual}，要求 {expected_font} ({status})")
                fonts+=1
        matches.append(dict(screen=key[0],id=row["id"],kind=i.kind,box=[x,y,w,h],row=row["row"]))
    require(not todo,f"缺少 {len(todo)} 个对象")
    return dict(font_records=fonts,matches=matches,font_states=font_states,number_formats=number_formats)


def dialog(pid,name,seconds=7):
    import layout_gt as gt
    try:
        return gt.pause_until(lambda:gt.dialog(pid,name),seconds,interval=.07)
    except RuntimeError as e:
        titles=[]
        def find(h,_):
            if gt.win32process.GetWindowThreadProcessId(h)[1]==pid and gt.shown(h) and gt.gui.GetClassName(h)=="#32770":
                titles.append(gt.gui.GetWindowText(h))
        gt.gui.EnumWindows(find,None)
        raise ValueError(f"未找到 {name}，当前 {titles}") from e


def click(panel,n,delay=.4):
    import layout_gt as gt
    b=gt.child(panel,"Button",n)
    require(gt.gui.IsWindowEnabled(b),f"按钮 {n} 未启用")
    gt.gui.PostMessage(b,gt.wc.BM_CLICK,0,0)
    time.sleep(delay)


def choose(panel,n,name):
    import layout_gt as gt
    try:
        gt.pause_until(lambda:any(gt.gui.GetDlgCtrlID(t)==n for t in gt.children(panel,"ComboBox")),4,interval=.04)
    except RuntimeError as exc:
        raise ValueError(f"未找到选项框 {n}，当前 {[gt.gui.GetDlgCtrlID(c) for c in gt.children(panel,'ComboBox')]}") from exc
    c=gt.child(panel,"ComboBox",n)
    if gt.readtext(c)==name:
        return
    gui,wc=gt.gui,gt.wc
    index=gui.SendMessage(c,wc.CB_FINDSTRINGEXACT,-1,name)
    if not 0<=index<4096:
        choices=[]
        for j in range(min(10,gui.SendMessage(c,wc.CB_GETCOUNT,0,0))):
            length=gui.SendMessage(c,wc.CB_GETLBTEXTLEN,j,0)
            if 0<=length<=128:
                buf=gui.PyMakeBuffer((length+1)*2)
                m=gui.SendMessage(c,wc.CB_GETLBTEXT,j,buf)
                choices.append(bytes(buf)[:m*2].decode("utf-16le"))
        raise ValueError(f"没有选项 {name}，前十项 {choices}")
    gui.SendMessage(c,wc.CB_SETCURSEL,index,0)
    gui.PostMessage(gui.GetParent(c),wc.WM_COMMAND,gt.win32api.MAKELONG(n,wc.CBN_SELCHANGE),c)
    time.sleep(.25 if n in (13384,13386,13382,13387,49003,4139) else .07)
    require(gt.readtext(c)==name,f"选项未确认 {name}")


def wizard(pid,plan):
    import layout_gt as gt
    click(dialog(pid,"工程选择",15),2092)
    if plan.series==3000:
        z=dialog(pid,"新建")
        gt.pause_until(lambda:any(gt.gui.GetDlgCtrlID(c)==4139 for c in gt.children(z,"ComboBox")))
        choose(z,4139,f"{plan.model} ({plan.width}x{plan.height})")
        click(z,1,2.3)
        return
    click(dialog(pid,"新建工程向导"),1,.8)
    z=dialog(pid,"工程的新建向导")
    def advance(delay=.4):
        # ID_WIZNEXT is a property sheet button. Use PSM_PRESSBUTTON
        # only for the verified sheet with an active page.
        b=gt.child(z,"Button",12324)
        gt.check_editor_window(z,pid)
        require("下一步" in gt.readtext(b) and gt.gui.IsWindowEnabled(b) and gt.gui.IsWindowEnabled(z),
                "向导下一步不可用")
        sheet=gt.gui.GetParent(b)
        page=gt.gui.SendMessage(sheet,gt.wc.WM_USER+118,0,0)
        require(sheet==z and page and gt.gui.IsChild(z,page),f"非标准向导 {sheet==z} {page}")
        gt.gui.PostMessage(sheet,gt.wc.WM_USER+113,1,0)
        time.sleep(delay)

    choose(z,13384,f"{plan.model} ({plan.width}x{plan.height})")
    # On a non-interactive station the wizard can still be creating the page
    # after a button is enabled. Never queue two Next commands on the same page.
    def panel_controls():
        return tuple((gt.gui.GetDlgCtrlID(c),c) for cls in ("ComboBox","Edit","GTDDeviceEdit","Button","Static")
                     for c in gt.children(z,cls) if gt.gui.GetDlgCtrlID(c) not in (12324,12325))
    for step in (1,2):
        prior=panel_controls()
        advance(.25)
        try:
            gt.pause_until(lambda:panel_controls()!=prior and gt.gui.IsWindowEnabled(z),5,interval=.08)
        except RuntimeError as exc:
            dialogs=[]
            def inspect(hwnd,_):
                if gt.win32process.GetWindowThreadProcessId(hwnd)[1]==pid and gt.shown(hwnd) and gt.gui.GetClassName(hwnd)=="#32770":
                    dialogs.append((gt.gui.GetWindowText(hwnd),[gt.readtext(h,96) for h in gt.children(hwnd,"Static")][:4]))
                return True
            gt.gui.EnumWindows(inspect,None)
            raise ValueError(f"新建向导第 {step} 步未切页，窗口 {dialogs[:3]}") from exc
        time.sleep(.18)
    choose(z,13386,PLC[plan.plc])
    for n,value in [(13382,"以太网:多CPU连接对应"),(13387,"以太网(三菱电机), 网关")]:
        advance()
        choose(z,n,value)
    advance()
    advance()
    if plan.got_ip:
        parts=sorted([c for c in gt.children(z,"Edit") if gt.gui.GetDlgCtrlID(c)==1003],key=lambda c:gt.gui.GetWindowRect(c)[0])
        require(len(parts)==4,"IP 地址框未确认")
        for c,v in zip(parts,plan.got_ip.split(".")):
            gt.set_edit(c,v)
    advance()
    for n,v in [(13388,"GD100"),(13389,"GD101")]:
        require(gt.readtext(gt.child(z,"GTDDeviceEdit",n))==v,"切换地址不符")
    advance()
    advance()
    click(z,12325,1.6)
    notice=gt.dialog(pid,"新功能的通知")
    if notice:
        click(notice,1)


def start(plan,tmp):
    import layout_gt as gt
    _,exe=gt.editor(tmp)
    proc=gt.start_editor(exe)
    pid=proc.pid
    wizard(pid,plan)
    # The GTY wizard can close before the untitled MDI frame has a project title.
    h=gt.pause_until(lambda:gt.main_window(pid,pending=True),10,interval=.1,start_phase="window")
    if plan.series==3000:
        gt.pause_until(lambda:gt.active_gt.current_page(h)=="连接机器设置",8)
        choose(h,49003,PLC[plan.plc])
        require(gt.readtext(gt.child(h,"ComboBox",49003))==PLC[plan.plc] and gt.readtext(gt.child(h,"ComboBox",49004))=="以太网","连接设置不符")
        click(h,546,1)
        notice=gt.dialog(pid,"MELSOFT GT Designer3 (GOT3000)")
        if notice and not gt.gui.IsWindowEnabled(h):
            labels=[gt.readtext(c,512) for c in gt.children(notice,"Static")]
            require(any("转换连接机器吗？" in t and "请检查软元件号" in t for t in labels)
                    and gt.active_gt.current_page(h)=="连接机器设置" and "无标题" in gt.gui.GetWindowText(h),
                    "新建连接设备遇到未知提示")
            click(notice,6,1)
    gt.pause_until(lambda:gt.active_gt.current_page(h).startswith("B-1:"),8)
    gt.gui.PostMessage(h,gt.wc.WM_COMMAND,727,0)
    z=dialog(pid,"工程另存为")
    time.sleep(.5)
    require(tmp.suffix in gt.readtext(gt.child(z,"ComboBox",1136)) and not tmp.exists(),"工程格式或路径不符")
    gt.set_edit(gt.child(z,"Edit",1148),str(tmp))
    click(z,1,1)
    gt.pause_until(lambda:tmp.is_file() and pid in gt.active_gt.owners(tmp) and gt.gui.IsWindowEnabled(h),15)
    return gt.EditWindow(tmp,pid,"B-1",proc)


def page_create(w,page,plan):
    import layout_gt as gt
    if page.screen=="B-1":
        if page.title:
            w.post(w.h,gt.wc.WM_COMMAND,746,0)
            panel=gt.pause_until(lambda:gt.dialog(w.pid,"画面的属性") or gt.dialog(w.pid,"基本画面的属性"))
            gt.set_edit(gt.child(panel,"Edit",3640),page.title)
            gt.confirm_dialog(panel)
            gt.pause_until(lambda:gt.active_gt.current_page(w.h)=="B-1:"+page.title)
        return
    window=page.screen.startswith("W")
    w.post(w.h,gt.wc.WM_COMMAND,740 if window else 738,0)
    if window:
        z=dialog(w.pid,"画面的属性" if w.series==2000 else "窗口画面的属性")
        if w.series==2000:
            require(gt.readtext(gt.child(z,"Edit",3647))=="窗口画面","画面类型异常")
        time.sleep(.25)
        if not any(gt.gui.GetDlgCtrlID(b)==2091 for b in gt.children(z,"Button")):
            raise ValueError("窗口尺寸未确认 "+str([(gt.gui.GetDlgCtrlID(b),gt.readtext(b)) for c in ("Edit","Button") for b in gt.children(z,c)][:18]))
        click(z,2091)
        panels=[]
        def find(h,_):
            if gt.win32process.GetWindowThreadProcessId(h)[1]==w.pid and gt.shown(h) and gt.gui.GetClassName(h)=="#32770" and gt.gui.IsWindowEnabled(h):
                panels.append(h)
        gt.gui.EnumWindows(find,None)
        size=gt.only(panels)
        for n,value in [(3601,page.width or plan.width),(3602,page.height or plan.height)]:
            gt.set_edit(gt.child(size,"Edit",n),value)
        gt.confirm_dialog(size)
        for n,value in [(3641,page.screen[2:]),(3640,page.title)]:
            gt.set_edit(gt.child(z,"Edit",n),value)
        gt.confirm_dialog(z)
        gt.pause_until(lambda:gt.active_gt.current_page(w.h)==page.screen+":"+page.title)
    else:
        gt.fill_screen(w.pid,int(page.screen[2:]),page.title)
    w.screen=page.screen
    w.guard()


def anchor(w,v,x,y):
    # The private desktop has no input pointer. Position only this job's verified frame.
    import layout_gt as gt
    gui=gt.gui
    gt.check_editor_window(w.h,w.pid)
    left,top=gui.ClientToScreen(v,(0,0))
    a,b,*_=gui.GetWindowRect(w.h)
    gui.SetWindowPos(w.h,0,a-left-x-16,b-top-y-16,0,0,21)
    return gt.win32api.MAKELONG(x+16,y+16)


def properties(w,v,i,plan):
    import layout_gt as gt
    from gt_inplace import click_relative
    gui=gt.gui
    k=i.kind
    font=i.font or plan.font
    font_change=None
    if k!="文本" or not gt.dialog(w.pid,k):
        gt.pause_until(lambda:all(v.isdecimal() for v in gt.geometry(w.h)),2,interval=.04)
        x,y,a,b=map(int,gt.geometry(w.h))
        pos=anchor(w,v,x+a//2,y+b//2)
        w.post(v,515,1,pos)
        w.post(v,514,0,pos)
    if k=="面板仪表":
        time.sleep(.65)
        note=gt.dialog(w.pid,"新功能的通知")
        if note:
            click(note,1)
        time.sleep(.6)
        panels=[]
        def find(h,_):
            if gt.win32process.GetWindowThreadProcessId(h)[1]==w.pid and gt.shown(h) and gui.GetWindowText(h)==k and gui.IsWindowEnabled(h) and gui.GetClassName(h)=="#32770":
                panels.append(h)
        gui.EnumWindows(find,None)
        z=gt.only(panels)
    else:
        z=dialog(w.pid,"注释显示(简单)" if k=="注释显示" else k)
    gt.pause_until(lambda:gui.IsWindowEnabled(z) and gt.children(z,"Button"),interval=.02)
    time.sleep(.085)
    if k.endswith("开关") and any(gui.GetDlgCtrlID(c)==8571 for c in gt.children(z,"ComboBox")):
        visible=[]
        def first(h,_):
            if gt.shown(h) and gui.GetClassName(h).startswith("Afx:") and gui.GetDlgCtrlID(h)==1000:
                visible.append(h)
        gui.EnumChildWindows(z,first,None)
        click_relative(w,gt.only(visible),z,44,68)
        time.sleep(.085)
    if i.device and not k.startswith(("数值","字符串")):
        gt.set_edit(gt.child(z,"GTDDeviceEdit",DEVICE[k]),i.device)
    if i.action:
        click(z,ACTIONS[i.action],.15)
    if i.lamp_device:
        click(z,24446,.2)
        gt.set_edit(gt.child(z,"GTDDeviceEdit",31009),i.lamp_device)
    if i.value is not None:
        gt.set_edit(gt.child(z,"Edit",3840),i.value)
    if i.target:
        choose(z,2689,"基本" if i.target[0]=="B" else "重叠窗口1")
        gt.set_edit(gt.child(z,"Edit",3861),i.target[2:])
    if k.endswith("开关") and (i.text or w.series==3000):
        tabs=[]
        def tab(h,_):
            if gt.shown(h) and gui.GetClassName(h).startswith("Afx:") and gui.GetDlgCtrlID(h)==1000:
                tabs.append(h)
        gui.EnumChildWindows(z,tab,None)
        click_relative(w,gt.only(tabs),z,170 if i.target else 132,68)
        def text_ready():
            return (any(gui.GetDlgCtrlID(c)==8571 for c in gt.children(z,"ComboBox"))
                    and any(gui.GetDlgCtrlID(c)==3766 for c in gt.children(z,"Edit")))
        try:
            gt.pause_until(text_ready,3,interval=.06)
        except RuntimeError:
            # Only a tab selection is idempotent. Never replay an object write.
            require(gui.IsWindowEnabled(z) and not text_ready(),"文本页不可用")
            click_relative(w,gt.only(tabs),z,163 if i.target else 127,70)
            try:
                gt.pause_until(text_ready,3,interval=.06)
            except RuntimeError as exc:
                ids={cls:sorted({gui.GetDlgCtrlID(c) for c in gt.children(z,cls)})[:12]
                     for cls in ("ComboBox","Edit")}
                raise ValueError(f"开关文字属性页未就绪，已停止，字段编号 {ids}") from exc
        before=gt.readtext(gt.child(z,"ComboBox",8571))
        choose(z,8571,font)
    if k=="位指示灯" and w.series==3000:
        bars=[]
        def bar(h,_):
            if gt.shown(h) and gui.GetClassName(h).startswith("Afx:") and gui.GetDlgCtrlID(h)==1000:
                bars.append(h)
        gui.EnumChildWindows(z,bar,None)
        click_relative(w,gt.only(bars),z,124,68)
        time.sleep(.11)
        before=gt.readtext(gt.child(z,"ComboBox",8690))
        choose(z,8690,font)
    if k=="注释显示":
        for n,value in ((9053,i.group),(9117,i.comment)):
            ctrl=gt.child(z,"Edit",n)
            if gt.readtext(ctrl)!=str(value):gt.set_edit(ctrl,value)
        choose(z,8558,font)
    if k=="文本":
        choose(z,8606,font)
    elif k.startswith(("数值","字符串")):
        font_id=8664 if k.startswith("数值") else 8552
        before=gt.readtext(gt.child(z,"ComboBox",font_id))
        choose(z,font_id,font)
        # Changing the font can rebuild the editor fields. Bind only afterwards.
        time.sleep(.16)
        address=gt.child(z,"GTDDeviceEdit",DEVICE[k])
        if w.series==3000:
            gt.require_private()
            gt.check_editor_window(z,w.pid)
            gui.PostMessage(z,gt.wc.WM_NEXTDLGCTL,address,1)
            time.sleep(.09)
        gt.set_edit(address,i.device)
        if w.series==3000:
            gui.PostMessage(z,gt.wc.WM_NEXTDLGCTL,gt.child(z,"Button",1),1)
            time.sleep(.15)
            require(gt.readtext(address)==i.device,"数值或字符串软元件失焦后不符")
        selected=gt.readtext(gt.child(z,"ComboBox",font_id))
        require(selected==font,"绑定地址后字族发生变化")
        font_change=dict(screen=w.screen,x=i.x,y=i.y,kind=k,before=before,selected=selected,requested=font)
    if i.text:
        gt.set_edit(gt.child(z,"Edit",3678 if k=="文本" else 3766),i.text)
    if i.display_level is not None or i.action_level is not None:
        bars=[]
        def security_tab(h,_):
            if gt.shown(h) and gui.GetClassName(h).startswith("Afx:") and gui.GetDlgCtrlID(h)==1000:
                bars.append(h)
        gui.EnumChildWindows(z,security_tab,None)
        click_relative(w,gt.only(bars),z,183,68)
        time.sleep(.3)
        for n,value in ((3759,i.display_level),(3760,i.action_level)):
            if value is not None:gt.set_edit(gt.child(z,"Edit",n),value)
    if i.visible_when_on or i.enabled_when_on or i.visible_when_off or i.enabled_when_off:
        bars=[]
        def condition_tab(h,_):
            if gt.shown(h) and gui.GetClassName(h).startswith("Afx:") and gui.GetDlgCtrlID(h)==1000:
                bars.append(h)
        gui.EnumChildWindows(z,condition_tab,None)
        click_relative(w,gt.only(bars),z,252,68)
        time.sleep(.11)
        require("控制显示" in gt.readtext(gt.child(z,"Button",30034)) and
                gt.readtext(gt.child(z,"ComboBox",2562))=="通常","动作条件页未确认")
        if i.visible_when_on or i.visible_when_off:
            click(z,30034)
            choose(z,30610,"ON中显示" if i.visible_when_on else "OFF中显示")
            gt.set_edit(gt.child(z,"GTDDeviceEdit",30033),i.visible_when_on or i.visible_when_off)
        if i.enabled_when_on or i.enabled_when_off:
            choose(z,2562,"ON中" if i.enabled_when_on else "OFF中")
            gt.set_edit(gt.child(z,"GTDDeviceEdit",2561),i.enabled_when_on or i.enabled_when_off)
    if font_change and w.series==3000:
        try:
            gt.confirm_dialog(z)
        except RuntimeError as exc:
            if not gui.IsWindow(z):
                raise
            gt.check_editor_window(z,w.pid)
            raise ValueError(f"数值或字符串属性未关闭，按钮路径，地址已保留={gt.readtext(address)==i.device}，字体={selected}") from exc
    else:
        gt.confirm_dialog(z,fast=True)
    if k=="面板仪表" and gt.dialog(w.pid,k):
        gt.confirm_dialog(gt.dialog(w.pid,k))
    return font_change


GTY_NATIVE_FONTS={"UD明朝":252,"UDP明朝":262,"UD黑体":251}


def native_text(plan,item):
    return plan.series==3000 and item.kind=="文本" and (item.font or plan.font) in GTY_NATIVE_FONTS


def needs_private_clipboard(plan):
    return bool(plan.page_creation) or any(native_text(plan,item) or gt_fresh.supports(plan,page,item)
               for page in plan.pages for item in page.items)


def requires_fresh_build(plan):
    return bool(plan.checked_pages or plan.screen_switch or any(
        item.number_spec or item.character_code for page in plan.pages for item in page.items))


def gty_text_width(text):
    # Conservative width for a single line in the verified 30-pixel default.
    return 30*(len(text.encode("utf-16le"))//2)


def gty_text_payload(raw,screen,box,text,font,*,title=None,model="GT37**-WX"):
    """Replace the editable text in one freshly drawn GTY 1.411 default, never an existing object."""
    import struct
    from gt_patch_native import u32
    header=bytes.fromhex("fffeff05")+"1.411".encode("utf-16le")+bytes.fromhex("0100ffffe9030800")+b"CGTDText"
    require(len(raw)>=300 and raw[9:39]==header,"GTY 文本版本、数量或对象类型不符")
    require(title is not None or screen.startswith("B-"),"GTY 窗口文本需要已核验的模板页")
    shift=gt_fresh.page_shift(raw,screen,55,title)
    start=113+shift
    require(raw[71+shift:85+shift]==gt_fresh.model_marker(model)
            and 10000<=u32(raw,85+shift)<65536,"GTY 文本内部标识不符")
    require(raw[start:start+22]==bytes.fromhex("fffeff09")+"EnterText".encode("utf-16le")
            and u32(raw,start+22)==0 and u32(raw,start+26)==261
            and u32(raw,start+30)==30 and u32(raw,start+34)==100,"GTY 新文本默认属性已变化")
    x,y,width,height=box
    require((width,height)==(124,30) and struct.unpack_from("<4i",raw,start+115)==(x,y,x+width-1,y+height-1),
            "GTY 原生文本与选择位置不符")
    encoded=text.encode("utf-16le")
    require(0<len(encoded)<=240 and font in GTY_NATIVE_FONTS,"GTY 文字或字体不支持")
    # Use the native 30-pixel cell as the upper width bound for proportional glyphs.
    units=len(encoded)//2
    adjusted=gty_text_width(text)
    changed=bytearray(raw)
    struct.pack_into("<I",changed,start+26,GTY_NATIVE_FONTS[font])
    struct.pack_into("<i",changed,start+123,x+adjusted-1)
    changed[start+3:start+22]=bytes([units])+encoded
    return bytes(changed),(x,y,adjusted,height)


def write_native_text(w,i,plan):
    import layout_gt as gt
    from gt_patch import grab,paste
    from gt_batch import _wait_rect
    gt.require_private(clipboard=True)
    w.guard()
    # The toolbar can still describe the previous selection. Require two
    # exact readings of the freshly drawn default before issuing a single cut.
    box=(i.x,i.y,124,30)
    _wait_rect(lambda:gt.geometry(w.h),list(map(str,box)),w.screen+" 新文本")
    w.guard()
    raw=grab(w,w.screen,cut=True,select=False)
    page=gt.only([p for p in plan.pages if p.screen==w.screen])
    data,expected=gty_text_payload(raw,w.screen,box,i.text,i.font or plan.font,
                                   title=page.title,model=plan.model)
    require(i.x+expected[2]<=(page.width or plan.width) and i.y+expected[3]<=(page.height or plan.height),"GTY 文本框越界")
    paste(w,data,fresh=True)
    try:
        _wait_rect(lambda:gt.geometry(w.h),list(map(str,expected)),w.screen+" 文本回填")
    except ValueError:
        if gt.geometry(w.h)!=[""]*4:
            raise
        _confirm_unselected_text(w,i,plan,expected)


def _confirm_unselected_text(w,i,plan,expected):
    """Check the real object list when the editor clears selection. Never paste twice."""
    import layout_gt as gt
    from gt_blank import object_count
    from gt_patch import esc
    gt.require_private(clipboard=True)
    w.guard()
    esc(w)
    count=object_count(w)
    require(count>0,"文本回填后无选中框且全画面对象数为零")
    report=w.path.with_suffix("."+uuid4().hex[:10]+".selection.csv")
    _,rows=gt._export_open(w,report,"objects",w.series,batch=True)
    w.guard()
    require(len(rows)==count,"回填后对象表数量发生变化")
    hits=[r for r in rows if r["screen"]==w.screen and r["kind"]=="文本"
          and tuple(rect(r["fields"]))==tuple(expected)]
    require(len(hits)==1,f"文本回填后无选中框，对象表共 {count} 项，未唯一定位期望矩形")
    fields=hits[0]["fields"]
    require(fields.get("字体")== (i.font or plan.font) and fields.get("文本(中)")==i.text
            and not fields.get("子记录"),"回填后原厂文本、字族或状态不符")


def draw(w,i,plan):
    import layout_gt as gt
    from gt_patch import esc
    from gt_batch import _submit,_wait_rect
    v=w.guard()
    x,y=i.x,i.y
    a,b=x+(i.width or 48)-1,y+(i.height or 32)-1
    if i.kind=="位图":
        from gt_native87 import place_bitmap
        place_bitmap(w,v,i)
        esc(w)
        return
    if i.kind=="画面调用":
        w.post(w.h,gt.wc.WM_COMMAND,COMMAND[i.kind],0)
        from gt_native87 import call_window
        call_window(w,v,i)
        w.guard()
        esc(w)
        return
    w.send_command(w.h,COMMAND[i.kind])
    for msg,button,u,t in [(512,0,x,y),(513,1,x,y),(512,1,a,b),(514,0,a,b)]:
        w.post(v,msg,button,anchor(w,v,u,t))
        time.sleep(.022)
    time.sleep(.06)
    if i.kind!="文本":
        gt.pause_until(lambda:all(t.isdecimal() for t in gt.geometry(w.h)),2,interval=.015)
    font_change=None
    if native_text(plan,i) and plan.model=="GT37**-WX" and (i.font or plan.font) in ("UD明朝","UDP明朝"):
        from gt_formats import write_text_grid
        write_text_grid(w,i,plan)
    elif native_text(plan,i):
        write_native_text(w,i,plan)
    elif plan.page_creation and i.kind=="画面切换开关":
        from gt_formats import write_switch_grid
        font_change=write_switch_grid(w,i,plan)
    elif plan.page_creation and i.kind in ("位开关","字开关","位指示灯"):
        from gt_reference_controls import write
        font_change=write(w,i,plan)
    elif plan.page_creation and i.kind in ("数值显示","数值输入","字符串显示"):
        from gt_formats import write_data_grid
        font_change=write_data_grid(w,i,plan)
    elif gt_fresh.supports(plan,gt.only([p for p in plan.pages if p.screen==w.screen]),i):
        font_change=gt_fresh.apply(w,i,plan)
    elif i.device or i.target or i.text or i.comment:
        font_change=properties(w,v,i,plan)
    w.guard()
    if i.number_spec and i.number_spec.format=="REAL":
        from gt_formats import apply
        box=tuple(map(int,gt.geometry(w.h)))
        esc(w)
        apply(w,i,box)
        default=(400 if i.number_spec.decimals else 280,80)
        w.pick((*box[:2],*default),100)
    if i.width or (w.series==3000 and i.kind!="文本"):
        before=tuple(map(int,gt.geometry(w.h)))
        after=(x,y,i.width or before[2],i.height or before[3])
        if i.display_digits is not None:
            # Resize the six-position default before increasing the number of
            # cells. Expanding at the default height could exceed the canvas.
            after=(x,y,(i.width//i.display_digits)*6,i.height)
        if before!=after:
            _submit(w,gt.fields(w.h),SimpleNamespace(before=before,after=after,screen=w.screen,id=i.kind))
            _wait_rect(lambda:gt.geometry(w.h),list(map(str,after)),i.kind)
    esc(w)
    if plan.empty_template and i.kind=="画面切换开关" and i.target.startswith("W-") and i.target!="W-1":
        from gt_formats import window_target
        window_target(w,i,after)
    if i.number_spec and i.number_spec.input_configuration:
        from gt_numeric_input import configure
        from gt_blank import object_box
        font_change["input_before_save"]=configure(w,i,(i.x,i.y,*object_box(i)),write=True)
    if i.character_code:
        from gt_formats import character
        font_change["character_before_save"]=character(w,i,write=True)
    return font_change


def copy_signature(plan,page):
    if plan.native_copy and page.screen.startswith("B-") and all(
            i.kind not in ("位图","画面调用","注释显示") for i in page.items):
        return tuple(i.model_dump_json(exclude_defaults=True) for i in page.items)


def copy_map(plan):
    first={}
    copied={}
    for page in plan.pages:
        key=copy_signature(plan,page)
        if key and key in first:copied[page.screen]=first[key]
        elif key:first[key]=page.screen
    return copied


def page_passes(plan):
    return len(plan.pages)+sum(any(i.kind=="画面调用" for i in p.items) for p in plan.pages)


def prepare_pages(plan: Plan,output: str,job_dir: str="",resume: bool=False):
    from gt_build_jobs import restore,snapshot
    import layout_gt as gt
    from gt_recent import preserve
    from gt_environment import editor_zoom
    from gt_fast import Timing
    from native_gt import digest
    gt.require_private()
    plan=compile_plan(plan)
    require(not (requires_fresh_build(plan) and resume),"建页、模板、控制字或格式任务不允许恢复")
    tmp=Path(output)
    folder=tmp.parent
    timer=Timing()
    with preserve(tmp):
        completed=0
        font_changes=[]
        template_proof=None
        creation_proof=None
        if plan.page_creation:
            from gt_page_creation import prepare_source
            phase("source_check")
            source=prepare_source(plan,tmp)
            if source:
                timer.mark("window_source_checked")
        if plan.empty_template:
            from gt_blank import start as template_start
            require(not resume,"模板构建不支持恢复")
            phase("template")
            w,template_proof=template_start(plan,tmp)
            timer.mark("template_checked")
        elif resume:
            phase("restore")
            meta=restore(job_dir,plan,tmp)
            if meta["stage"]=="prepared":
                return dict(sha256=meta["sha256"],**timer.report())
            completed=meta["completed"]
            require(meta["stage"]=="pages" and 0<completed<len(plan.pages),"快照阶段异常")
            w=gt.open_private(tmp,"B-1",report_ready=True)
            _,rows=gt._export_open(w,tmp.with_suffix(".csv"),"objects",w.series,batch=True)
            pending=copy_map(plan)
            pages=[q.model_copy(update={"items":[i for i in q.items if i.kind!="画面调用"]})
                   for q in plan.pages[:completed] if q.screen not in pending]
            verify(plan.model_copy(update={"pages":pages}),rows)
            timer.mark("resume_verified")
        else:
            phase("wizard")
            w=start(plan,tmp)
            timer.mark("wizard")
        env=editor_zoom(w)
        require(env["zoom"]==100 and env["dpi"]==96,"构建需要 100% 缩放与 96 DPI")
        if plan.page_creation:
            from gt_page_creation import create
            creation_proof=create(w,plan,tmp,source,timer)
            timer.mark("created_pages_checked")
        switch_change=None
        if plan.screen_switch:
            from gt_switching import configure
            phase("screen_switch")
            switch_change=configure(w,plan.screen_switch)
            timer.mark("screen_switch")
        overlay_change=None
        if plan.overlays:
            from gt_overlay import configure
            phase("overlay_config")
            overlay_change=configure(w,plan)
            timer.mark("overlay_config")
        from gt_batch import _progress
        from gt_page_editor import open_page
        from gt_native87 import library
        if not resume:library(w,plan.groups,Path(folder),True)
        passes=[(p,False) for p in plan.pages]+[(p,True) for p in plan.pages if any(i.kind=="画面调用" for i in p.items)]
        copied=copy_map(plan)
        for index,(page,calls) in enumerate(passes):
            if index<completed:continue
            phase("draw",page.screen)
            _progress(index,len(passes)+len(copied)+1,("调用 " if calls else "填充 " if plan.checked_pages else "新建 ")+page.screen)
            if calls or plan.checked_pages:
                open_page(w,page.screen)
                if plan.checked_pages:
                    require(gt.active_gt.current_page(w.h)==page.screen+":"+page.title,"已核验画面发生变化")
            else:page_create(w,page,plan)
            if page.screen in copied:
                timer.mark(page.screen+"_empty")
                continue
            if w.series==3000:
                # GTY centers small canvases when maximized. Use a child frame
                # with a stable origin, expanding only to the requested extents.
                gui,wc=gt.gui,gt.wc
                mdi=gt.only(gt.children(w.h,"MDIClient"))
                frame=gui.SendMessage(mdi,wc.WM_MDIGETACTIVE,0,0)
                require(frame and gui.GetWindowText(frame).startswith(page.screen+":"),"画面框不符")
                gui.SendMessage(mdi,wc.WM_MDIRESTORE,frame,0)
                wide=max(min(page.width or plan.width,1200),max(i.x+(i.width or 48)+64 for i in page.items))
                high=max(min(page.height or plan.height,700),max(i.y+(i.height or 48)+88 for i in page.items))
                gui.SetWindowPos(frame,0,0,0,wide,high,wc.SWP_NOZORDER|wc.SWP_NOACTIVATE)
                time.sleep(.3)
            if plan.overlays and page.screen==plan.overlays[0].base:
                from gt_overlay import place
                phase("overlay_place",page.screen)
                place(w,plan)
                phase("draw",page.screen)
            for item_no,i in enumerate(page.items,1):
                if (i.kind=="画面调用")!=calls:continue
                if plan.page_creation:
                    _progress(index,len(passes)+len(copied)+1,f"填充 {page.screen} 第 {item_no}/{len(page.items)} 项 {i.kind}")
                try:
                    font_change=draw(w,i,plan)
                    if font_change:
                        font_changes.append(font_change)
                except gt.IsolationError:
                    raise
                except Exception as e:
                    import traceback
                    where="/".join(f"{t.name}:{t.lineno}" for t in traceback.extract_tb(e.__traceback__))
                    raise ValueError(f"{page.screen} {i.kind} ({i.x},{i.y}) {e} {where}") from e
            timer.mark(page.screen+("_calls" if calls else ""))
            if (job_dir and plan.checkpoint_pages and index+1<len(plan.pages)
                    and (index+1)%plan.checkpoint_pages==0 and any(i.kind!="画面调用" for i in page.items)):
                w.save()
                snapshot(job_dir,plan,tmp,index+1,"pages")
                timer.mark(page.screen+"_save")
        if plan.pages:
            from gt_page_editor import open_page
            if plan.overlays:
                from gt_overlay import observe
                phase("overlay_read",plan.overlays[0].base)
                overlay_change["before_save"]=observe(w,plan)
                timer.mark("overlay_before_save")
            phase("before_save")
            open_page(w,"B-1")
            if plan.checked_pages or any(c.get("method")=="new_native_object" for c in font_changes):
                report=tmp.with_suffix(".before.csv")
                _,current=gt._export_open(w,report,"objects",w.series,batch=True)
                prepared=plan.model_copy(update={"pages":[p for p in plan.pages if p.screen not in copied]})
                try:
                    if prepared.page_creation:
                        from gt_reference_controls import check_columns
                        from gtd_export import load_export
                        check_columns(prepared,load_export(report))
                    proof=verify(prepared,current)
                except ValueError:
                    if job_dir:
                        from gt_fast import write
                        write(Path(job_dir)/("failed-before-"+uuid4().hex[:8]+".csv"),report.read_bytes())
                    raise
                for change in font_changes:
                    if change.get("method")!="new_native_object":continue
                    found=[s for s in proof["font_states"]
                           if all(s[k]==change[k] for k in ("screen","x","y","kind"))]
                    require(found,"保存前缺少控件原厂回读")
                    change.update(selected=found[0]["actual"],before_save_states=found)
                timer.mark("before_save_verified")
            phase("save")
            w.save()
        phase("close")
        gt.close_after_check(w)
        timer.mark("close")
    if not requires_fresh_build(plan):
        snapshot(job_dir,plan,tmp,len(plan.pages),"prepared")
    return dict(sha256=digest(tmp.read_bytes()),font_changes=font_changes,template_check=template_proof,
                creation_check=creation_proof,switch_change=switch_change,overlay_change=overlay_change,**timer.report())


def duplicate_pages(plan: Plan,path: str,expected: str):
    import layout_gt as gt
    from gt_recent import preserve
    from gt_page_editor import open_page
    from gt_patch import grab,paste,esc
    from gt_batch import _progress
    from gt_fast import Timing
    from native_gt import digest
    gt.require_private(clipboard=True)
    tmp=Path(path)
    require(digest(tmp.read_bytes())==expected,"复制前工程摘要不符")
    copies=copy_map(plan)
    timer=Timing()
    cache={}
    with preserve(tmp):
        w=gt.open_private(tmp,"B-1")
        for j,(dest,source) in enumerate(copies.items()):
            _progress(page_passes(plan)+j,page_passes(plan)+len(copies)+1,"复制 "+dest)
            if source not in cache:
                cache[source]=grab(w,source)
                esc(w)
            open_page(w,dest)
            paste(w,cache[source])
            esc(w)
            timer.mark(dest+"_copy")
        open_page(w,"B-1")
        w.save()
        gt.close_after_check(w)
    timer.mark("copy_close")
    return dict(sha256=digest(tmp.read_bytes()),**timer.report())


def build(plan: Plan,output: str,seed: str="",seed_sha: str="",job_dir: str="",resume: bool=False):
    import layout_gt as gt
    from gt_fast import Timing,session,reports,write
    from gt_environment import editor_zoom
    from gt_display import read_display
    from gt_recent import preserve
    from native_gt import digest
    gt.require_private()
    plan=compile_plan(plan)
    counts=validate(plan)
    timer=Timing()
    dest=Path(output)
    dest.mkdir()
    project="project"+MODELS[plan.series][3]
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp=Path(folder)/("G3"+uuid4().hex[:9]+MODELS[plan.series][3])
        from gt_native87 import communication,library,window_sizes
        from gt_batch import _progress
        copied=copy_map(plan)
        if seed:
            require(not requires_fresh_build(plan),"模板、控制字或格式任务不接受外部阶段文件")
            initial=Path(seed).read_bytes()
            require(digest(initial)==seed_sha,"待复核工程摘要不符")
            write(tmp,initial)
        else:
            require(not copied,"原生复制需要独立窗口站")
            detail=prepare_pages(plan,str(tmp),job_dir,resume)
            timer.steps.update(detail["steps"])
            timer.last=time.perf_counter()
        with preserve(tmp):
            total=page_passes(plan)+len(copied)+1
            phase("reopen")
            _progress(total-1,total,"冷开核验")
            data=tmp.read_bytes()
            with session(tmp,"") as cold:
                display=read_display(cold)
                require(display.get("model")==plan.model and display.get("logical_resolution")==[plan.width,plan.height],f"冷开机型不符 {display}")
                timer.mark("reopen")
                phase("cold_inventory")
                if plan.checked_pages:
                    from gt_blank import inventory
                    final_pages=inventory(cold,plan,dest/"screens.csv")
                    sizes=final_pages["window_sizes"]
                else:
                    sizes=window_sizes(cold,plan)
                phase("communication")
                network=communication(cold)
                timer.mark("communication")
                # Window position participates in canvas selection but is absent from the CSV.
                # Confirm its native class, channel and coordinates before any grouped traversal.
                overlay_proof=None
                if plan.overlays:
                    from gt_overlay import observe,checked
                    phase("overlay_read",plan.overlays[0].base)
                    overlay_proof=checked(plan,dict(detail["overlay_change"],cold=observe(cold,plan)))
                    timer.mark("overlay_verified")
                from gt_property_pass import describe,cold_pass
                changes=[] if seed else detail.get("font_changes",[])
                property_log=[]
                if describe(plan)["grouped"]:
                    from gt_recheck import _objects
                    saved=_objects(tmp.with_suffix(".before.csv"),plan)
                    character_codes,input_settings,property_log=cold_pass(cold,plan,changes,saved,overlay_proof=overlay_proof)
                    timer.mark("properties_verified")
                else:
                    from gt_formats import cold_characters
                    from gt_numeric_input import cold_inputs
                    character_codes=cold_characters(cold,plan,changes)
                    if character_codes:
                        timer.mark("characters_verified")
                    input_settings=cold_inputs(cold,plan,changes)
                    if input_settings:
                        timer.mark("inputs_verified")
                if plan.screen_switch:
                    from gt_switching import read as read_switch, verify as verify_switch
                    switch_proof=verify_switch(plan.screen_switch,detail["switch_change"],read_switch(cold))
                    timer.mark("switch_verified")
                tables=library(cold,plan.groups,dest,False)
                if plan.groups:
                    timer.mark("library")
                rows=[]
                if plan.pages:
                    phase("native_check")
                    rows,summary,csv,report=reports(cold,Path(folder)/"audit",timer,"native")
                    try:
                        if plan.page_creation:
                            from gt_reference_controls import check_columns
                            from gtd_export import load_export
                            check_columns(plan,load_export(csv))
                        proof=verify(plan,rows)
                    except ValueError:
                        if job_dir:
                            write(Path(job_dir)/("failed-"+uuid4().hex[:8]+".csv"),csv.read_bytes())
                        raise
                    require(summary["errors"]==0,f"原厂错误 {summary}")
                    write(dest/"objects.csv",csv.read_bytes())
                    write(dest/"check.csv",report.read_bytes())
                else:
                    summary=dict(errors=None,warnings=None)
                    proof=dict(matches=[],font_records=0)
            require(data==tmp.read_bytes(),"冷开期间文件发生变化")
        phase("evidence")
        if plan.empty_template:
            from gt_blank import read as read_template
            read_template(plan.empty_template)
        if plan.checked_pages or proof.get("number_formats") or character_codes:
            write(dest/"before_save.csv",tmp.with_suffix(".before.csv").read_bytes())
        if plan.page_creation:
            from gtd_export import records
            require(records(dest/"before_save.csv")==rows,"新建页保存前与冷开对象不一致")
            from gt_browser_rows import identity
            require(identity(rows)["unique"],"新建页原厂对象 ID、位置或子记录不唯一")
            write(dest/"created_screens.csv",tmp.with_suffix(".created.csv").read_bytes())
        write(dest/project,data)
    from gt_migration import evidence
    states=evidence(rows if plan.pages else [])
    states.update(library_verified=bool(tables),groups=tables)
    result=dict(copied_pages=copied,window_sizes=sizes,library_verified=bool(tables),comment_groups=len(tables),comment_references=len(states["comments"]),project=project,sha256=digest(data),cold_reopen=True,display=display,
                native_check=bool(plan.pages),outline_unconfirmed=states["outline_unconfirmed"],
                communication=dict(network,wizard_verified=not bool(plan.empty_template)),
                font=plan.font,font_records=proof["font_records"],font_states=proof.get("font_states",[]),
                font_changes=[] if seed else detail.get("font_changes",[]),
                fonts_by_family=states["fonts_by_family"],resumed=resume,
                **counts,**timer.report())
    result.update(summary)
    if property_log:
        result["property_pass"]=property_log
    if input_settings:
        result.update(input_settings=input_settings)
    if character_codes:
        result.update(character_codes=character_codes)
    if plan.screen_switch:
        result.update(screen_switch=switch_proof)
    if plan.overlays:
        result.update(overlay_configuration=overlay_proof)
    if proof.get("number_formats"):
        from gtd_export import records
        prior=verify(plan,records(dest/"before_save.csv"))["number_formats"]
        require(prior==proof["number_formats"],"保存前与冷开的数值格式不一致")
        result.update(number_formats=prior)
    if plan.empty_template:
        result.update(build_origin="empty_template",template_checked=True,template_check=detail["template_check"],
                      cold_inventory=final_pages,source_unchanged=True,created_pages=False)
    if plan.page_creation:
        from gt_page_creation import origin
        result.update(build_origin=origin(plan),created_pages=True,creation_check=detail["creation_check"],
                      cold_inventory=final_pages,external_window_source=bool(plan.page_creation.window_source))
    issues=[dict(screen=r["screen"],row=r["row"],field="window_extent",status="unknown")
            for r in rows if r["kind"]=="画面调用" and rect(r["fields"])[2:]==(1,1)]
    for p in plan.pages:
        for item in p.items:
            if plan.series==3000 and item.kind in ("矩形","填充矩形"):
                # Both native commands export identical color fields on 1.411.
                issues.append(dict(screen=p.screen,box=[item.x,item.y,item.width,item.height],
                                   field="rectangle_fill",expected=item.kind,status="unknown"))
            if item.image:issues.append(dict(screen=p.screen,box=[item.x,item.y,item.width,item.height],
                    field="native_bitmap_digest",expected=item.expected_native_sha256,source=item.image_sha256,status="unknown"))
    result.update(evaluate(plan,rows,summary,network,states,issues),
                  size_bytes=len(data),
                  scope="冷开核对机型、导出对象与原厂检查，未仿真或联机" if plan.pages else "仅冷开核对机型",
                  editor_version=".".join(map(str,gt.EDITORS[plan.series][1])))
    write(dest/"receipt.json",json.dumps(dict(result,plan=plan.model_dump(),matches=proof["matches"],evidence=states),ensure_ascii=False,indent=2).encode())
    return result
