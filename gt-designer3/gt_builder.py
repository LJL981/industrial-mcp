"""Declarative native build. No source project, clipboard or user desktop."""
from pathlib import Path
from typing import Literal
from tempfile import TemporaryDirectory
from uuid import uuid4
from types import SimpleNamespace
import json, time, subprocess, re
from pydantic import BaseModel, ConfigDict, Field
from gt_checks import require, rect
from gt_acceptance import Requirements, evaluate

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


def capabilities(installed):
    versions={2000:"1.410.0.3",3000:"1.411.0.0"}
    return {str(s):dict(editor=versions[s],version_matches=installed.get(str(s))==versions[s],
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


class Item(Strict):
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


class PageEdit(Strict):
    op: Literal["copy","rename","delete"]
    screen: str
    destination: str = ""
    title: str | None = Field(None,max_length=24,pattern=r"^[^\x00-\x1f:]*$")


class Plan(Strict):
    series: Literal[2000,3000]
    model: str
    width: int
    height: int
    font: Literal["轮廓黑体","微软雅黑","UD黑体"]
    plc: Literal["iQ-F","MX","iQ-R"]
    groups: list[Group] = Field(default_factory=list,max_length=8)
    requirements: Requirements = Field(default_factory=Requirements)
    edits: list[PageEdit] = Field(default_factory=list,max_length=32)
    got_ip: str | None = None
    pages: list[Page] = Field(default_factory=list,max_length=32)


def compile_plan(plan):
    """Apply explicit edits before opening the wizard, then resolve all references."""
    pages={p.screen:p for p in plan.pages}
    require(len(pages)==len(plan.pages),"画面号重复")
    for edit in plan.edits:
        src=edit.screen
        require(src in pages,"编辑源画面不存在")
        if edit.op=="copy":
            dest=edit.destination
            require(dest and dest not in pages and dest[:2]==src[:2],"复制目标重复或类型不同")
            original=pages[src]
            pages[dest]=Page(screen=dest,width=original.width,height=original.height,title=original.title if edit.title is None else edit.title,
                             items=[i.model_copy(deep=True) for i in original.items])
        elif edit.op=="delete":
            require(src!="B-1" and not edit.destination and edit.title is None,"不能删除初始页或指定额外参数")
            del pages[src]
        else:
            require(not edit.destination and edit.title is not None,"改名需要标题")
            pages[src]=pages[src].model_copy(update={"title":edit.title})
    result=Plan.model_validate(dict(plan.model_dump(),pages=list(pages.values()),edits=[]))
    for page in result.pages:
        for item in page.items:
            if item.kind=="开关":
                require(item.action is not None,"通用开关必须显式指定单一动作")
                item.kind={"字写入":"字开关","切页":"画面切换开关"}.get(item.action,"位开关")
                if item.kind!="位开关":item.action=None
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


def validate(plan):
    from ipaddress import IPv4Address
    s=plan.series
    require(RESOLUTIONS[s].get(plan.model)==(plan.width,plan.height),"型号或逻辑分辨率未适配")
    require(plan.font in (("轮廓黑体",) if s==2000 else ("微软雅黑","UD黑体")),"字体与系列不匹配")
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
    require(sum(len(p.items) for p in plan.pages)<=160,"对象上限 160")
    for page in plan.pages:
        require(page.items,"画面至少一个对象")
        require((page.width is None)==(page.height is None) and (not page.width or
                page.screen.startswith("W-") and page.width<=plan.width and page.height<=plan.height),"窗口尺寸须成对且不超过画布")
        seen=set()
        for i in page.items:
            k=i.kind
            require(s!=3000 or not k.startswith("数值") or plan.font=="UD黑体","GTY 数值控件仅适配 UD黑体")
            require(k!="面板仪表" or not i.width,"仪表暂仅接受原厂默认尺寸")
            require((i.x,i.y) not in seen,"同页对象起点重复")
            seen.add((i.x,i.y))
            require((i.width is None)==(i.height is None) and i.x+(i.width or 1)<=(page.width or plan.width) and i.y+(i.height or 1)<=(page.height or plan.height),"尺寸缺失或越界")
            if k=="位图":
                from gt_acceptance import bitmap
                require(i.width and i.image and i.image_sha256,"位图须提供文件、SHA256 和原始尺寸")
                bitmap(i)
            else:require(i.image is None and i.image_sha256 is None and i.expected_native_sha256 is None,"非位图禁止指定素材")
            require((i.group,i.comment) in refs if k=="注释显示" else i.group is None and i.comment is None,"注释引用未解析或不适用")
            require(k=="位开关" or (i.display_level is None and i.action_level is None),"安全等级仅允许位开关")
            require(not i.expected_figures or k.endswith("开关"),"状态图形核验仅允许开关")
            require(not (i.visible_when_on and i.visible_when_off or i.enabled_when_on and i.enabled_when_off),"ON/OFF 条件冲突")
            require(k!="开关" and (not i.action or i.action in ACTIONS),"动作与原生类型不符")
            if k=="画面调用":
                target=next((p for p in plan.pages if p.screen==i.target),None)
                require(target and i.target.startswith("W-") and page.screen.startswith("B-") and not i.width,"基本页只能按窗口原尺寸静态调用已声明的窗口")
                require(i.x+(target.width or plan.width)<=plan.width and i.y+(target.height or plan.height)<=plan.height,"调用窗口越界")
            require((k=="文本" and i.width is None and i.text) or
                    (k!="文本" and (k in ("注释显示","画面调用") or k in DEVICE or k.endswith("开关") or i.width is not None)),"图元需尺寸，文本需内容并自动定宽")
            require(not i.text or k=="文本" or k.endswith("开关"),"该对象不接受文本")
            require((k=="字开关")== (i.value is not None),"字开关必须指定常数，其他对象不接受常数")
            require(i.target in ids if k in ("画面切换开关","画面调用") else not i.target,"目标画面缺失或参数多余")
            require(k=="位开关" or (i.action is None and not (i.lamp_device or i.visible_when_on or i.enabled_when_on or i.visible_when_off or i.enabled_when_off)),"动作、显示和灯条件仅支持位开关")
            if k in DEVICE:
                device_number(i.device,plan.plc,k.startswith("位"))
                require(not (i.device.startswith("X") and k=="位开关"),"输入 X 不接受写入动作")
                for signal in (i.lamp_device,i.visible_when_on,i.enabled_when_on,i.visible_when_off,i.enabled_when_off):
                    if signal:
                        require(re.fullmatch(r"(?:GB|M)(?:0|[1-9][0-9]{0,3})|[XY][0-9A-F]{1,4}",signal),"位条件地址格式错误")
                        device_number(signal,plan.plc,True)
                close=(s==2000 and page.screen.startswith("W-") and k=="字开关" and i.device=="GD101" and i.value==0)
                require(close or not i.device.startswith("GD") or not 97<=int(i.device[2:])<=105,"避免占用画面切换区")
            else:
                require(not i.device,"该对象不接受地址")
    return dict(screens=len(ids) or 1,objects=sum(len(p.items) for p in plan.pages),initial="B-1")


def verify(plan,rows):
    todo={(p.screen,i.x,i.y):i for p in plan.pages for i in p.items}
    bounds={p.screen:(p.width or plan.width,p.height or plan.height) for p in plan.pages}
    fonts=0
    matches=[]
    for row in rows:
        f=row["fields"]
        x,y,w,h=rect(f)
        key=(row["screen"],x,y)
        i=todo.pop(key,None)
        require(i and row["kind"]=={"填充矩形":"矩形","注释显示":"注释显示(简单)"}.get(i.kind,i.kind),f"意外对象 {key} {row['kind']}")
        require(x+w<=bounds[key[0]][0] and y+h<=bounds[key[0]][1] and (not i.width or (w,h)==(i.width,i.height)),f"{key} 尺寸不符")
        if i.kind in ("矩形","填充矩形"):
            require(bool(f.get("图形颜色"))==(i.kind=="填充矩形"),f"{key} 填充类型不符")
        if i.device:
            def dev(v):
                return device_number(v,plan.plc,i.kind.startswith("位"))
            expected={dev(v) for v in (i.device,i.lamp_device,i.visible_when_on,i.enabled_when_on,i.visible_when_off,i.enabled_when_off) if v}
            require(set(map(dev,row["devices"]))==expected and dev(f.get("监视软元件",""))==dev(i.device),f"{key} 软元件不符 {row['devices']} {f.get('监视软元件')} {f.get('指示灯功能')} {row['action']}")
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
            require((f.get("组号"),f.get("注释号"))==(str(i.group),str(i.comment)) and f.get("字体")==plan.font,f"{key} 注释引用或字体不符")
        if i.kind=="画面调用":
            wide,high=bounds[i.target]
            require(f.get("画面种类")=="窗口画面" and f.get("画面编号")==i.target[2:] and
                    0<w<=wide and 0<h<=high,f"{key} 静态调用不符 {f}")
        elif i.target:
            require(f.get("画面编号")==i.target[2:] and f.get("切换画面种类")==("基本" if i.target[0]=="B" else "重叠窗口1"),f"{key} 跳转不符 {row['action']}")
        for state in [f,*f.get("子记录",[])]:
            if i.text and (state is f or "字体" in state):
                require(state.get("文本(中)")==i.text,f"{key} 文本不符")
            if state.get("字体") or state.get("文本(中)") or (state is f and (i.kind in DEVICE or i.kind=="画面切换开关")):
                require(state.get("字体")==plan.font,f"{key} 字体不符 {state.get('字体')}")
                fonts+=1
        matches.append(dict(screen=key[0],id=row["id"],kind=i.kind,box=[x,y,w,h],row=row["row"]))
    require(not todo,f"缺少 {len(todo)} 个对象")
    return dict(font_records=fonts,matches=matches)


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
    gt.pause_until(lambda:any(gt.gui.GetDlgCtrlID(t)==n for t in gt.children(panel,"ComboBox")),3)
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
    time.sleep(.22)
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
    choose(z,13384,f"{plan.model} ({plan.width}x{plan.height})")
    click(z,12324)
    click(z,12324)
    choose(z,13386,PLC[plan.plc])
    for n,value in [(13382,"以太网:多CPU连接对应"),(13387,"以太网(三菱电机), 网关")]:
        click(z,12324)
        choose(z,n,value)
    click(z,12324)
    click(z,12324)
    if plan.got_ip:
        parts=sorted([c for c in gt.children(z,"Edit") if gt.gui.GetDlgCtrlID(c)==1003],key=lambda c:gt.gui.GetWindowRect(c)[0])
        require(len(parts)==4,"IP 地址框未确认")
        for c,v in zip(parts,plan.got_ip.split(".")):
            gt.set_edit(c,v)
    click(z,12324)
    for n,v in [(13388,"GD100"),(13389,"GD101")]:
        require(gt.readtext(gt.child(z,"GTDDeviceEdit",n))==v,"切换地址不符")
    click(z,12324)
    click(z,12324)
    click(z,12325,1.6)
    notice=gt.dialog(pid,"新功能的通知")
    if notice:
        click(notice,1)


def start(plan,tmp):
    import layout_gt as gt
    _,exe=gt.editor(tmp)
    proc=subprocess.Popen([exe],cwd=exe.parent)
    pid=proc.pid
    wizard(pid,plan)
    h=gt.main_window(pid)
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
    left,top=gui.ClientToScreen(v,(0,0))
    a,b,*_=gui.GetWindowRect(w.h)
    gui.SetWindowPos(w.h,0,a-left-x-16,b-top-y-16,0,0,21)
    return gt.win32api.MAKELONG(x+16,y+16)


def properties(w,v,i,plan):
    import layout_gt as gt
    from gt_inplace import click_relative
    gui=gt.gui
    k=i.kind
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
    time.sleep(.38)
    if k.endswith("开关") and any(gui.GetDlgCtrlID(c)==8571 for c in gt.children(z,"ComboBox")):
        visible=[]
        def first(h,_):
            if gt.shown(h) and gui.GetClassName(h).startswith("Afx:") and gui.GetDlgCtrlID(h)==1000:
                visible.append(h)
        gui.EnumChildWindows(z,first,None)
        click_relative(w,gt.only(visible),z,44,68)
        time.sleep(.24)
    if i.device:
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
            gt.pause_until(text_ready,3,interval=.06)
        choose(z,8571,plan.font)
    if k=="位指示灯" and w.series==3000:
        bars=[]
        def bar(h,_):
            if gt.shown(h) and gui.GetClassName(h).startswith("Afx:") and gui.GetDlgCtrlID(h)==1000:
                bars.append(h)
        gui.EnumChildWindows(z,bar,None)
        click_relative(w,gt.only(bars),z,124,68)
        time.sleep(.28)
        choose(z,8690,plan.font)
    if k=="注释显示":
        for n,value in ((9053,i.group),(9117,i.comment)):
            ctrl=gt.child(z,"Edit",n)
            if gt.readtext(ctrl)!=str(value):gt.set_edit(ctrl,value)
        choose(z,8558,plan.font)
    if k=="文本":
        choose(z,8606,plan.font)
    elif k.startswith(("数值","字符串")):
        choose(z,8664 if k.startswith("数值") else 8552,plan.font)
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
        time.sleep(.28)
        require("控制显示" in gt.readtext(gt.child(z,"Button",30034)) and
                gt.readtext(gt.child(z,"ComboBox",2562))=="通常","动作条件页未确认")
        if i.visible_when_on or i.visible_when_off:
            click(z,30034)
            choose(z,30610,"ON中显示" if i.visible_when_on else "OFF中显示")
            gt.set_edit(gt.child(z,"GTDDeviceEdit",30033),i.visible_when_on or i.visible_when_off)
        if i.enabled_when_on or i.enabled_when_off:
            choose(z,2562,"ON中" if i.enabled_when_on else "OFF中")
            gt.set_edit(gt.child(z,"GTDDeviceEdit",2561),i.enabled_when_on or i.enabled_when_off)
    gt.confirm_dialog(z)
    if k=="面板仪表" and gt.dialog(w.pid,k):
        gt.confirm_dialog(gt.dialog(w.pid,k))


def draw(w,i,plan):
    import layout_gt as gt
    from gt_patch import esc
    from gt_batch import _submit,_wait_rect
    esc(w)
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
        time.sleep(.055)
    time.sleep(.27)
    if i.device or i.target or i.text or i.comment:
        properties(w,v,i,plan)
    w.guard()
    if i.width or (w.series==3000 and i.kind!="文本"):
        before=tuple(map(int,gt.geometry(w.h)))
        after=(x,y,i.width or before[2],i.height or before[3])
        if before!=after:
            _submit(w,gt.fields(w.h),SimpleNamespace(before=before,after=after,screen=w.screen,id=i.kind))
            _wait_rect(lambda:gt.geometry(w.h),list(map(str,after)),i.kind)
    esc(w)


def build(plan: Plan,output: str):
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
        with preserve(tmp):
            w=start(plan,tmp)
            timer.mark("wizard")
            env=editor_zoom(w)
            require(env["zoom"]==100 and env["dpi"]==96,"构建需要 100% 缩放与 96 DPI")
            from gt_batch import _progress
            from gt_page_editor import open_page
            from gt_native87 import communication,library,window_sizes
            library(w,plan.groups,Path(folder),True)
            passes=[(p,False) for p in plan.pages]+[(p,True) for p in plan.pages if any(i.kind=="画面调用" for i in p.items)]
            for index,(page,calls) in enumerate(passes):
                _progress(index,len(passes)+1,("调用 " if calls else "新建 ")+page.screen)
                if calls:open_page(w,page.screen)
                else:page_create(w,page,plan)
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
                for i in page.items:
                    if (i.kind=="画面调用")!=calls:continue
                    try:
                        draw(w,i,plan)
                    except Exception as e:
                        import traceback
                        where="/".join(f"{t.name}:{t.lineno}" for t in traceback.extract_tb(e.__traceback__))
                        raise ValueError(f"{page.screen} {i.kind} ({i.x},{i.y}) {e} {where}") from e
                timer.mark(page.screen+("_calls" if calls else ""))
            if plan.pages:
                from gt_page_editor import open_page
                open_page(w,"B-1")
                w.save()
            gt.close_after_check(w)
            timer.mark("close")
            _progress(len(passes),len(passes)+1,"冷开核验")
            data=tmp.read_bytes()
            with session(tmp,"") as cold:
                display=read_display(cold)
                require(display.get("model")==plan.model and display.get("logical_resolution")==[plan.width,plan.height],f"冷开机型不符 {display}")
                timer.mark("reopen")
                sizes=window_sizes(cold,plan)
                network=communication(cold)
                tables=library(cold,plan.groups,dest,False)
                timer.mark("communication")
                rows=[]
                if plan.pages:
                    rows,summary,csv,report=reports(cold,Path(folder)/"audit",timer,"native")
                    proof=verify(plan,rows)
                    require(summary["errors"]==0,f"原厂错误 {summary}")
                    write(dest/"objects.csv",csv.read_bytes())
                    write(dest/"check.csv",report.read_bytes())
                else:
                    summary=dict(errors=None,warnings=None)
                    proof=dict(matches=[],font_records=0)
            require(data==tmp.read_bytes(),"冷开期间文件发生变化")
        write(dest/project,data)
    from gt_migration import evidence
    states=evidence(rows if plan.pages else [])
    states.update(library_verified=bool(tables),groups=tables)
    result=dict(window_sizes=sizes,library_verified=bool(tables),comment_groups=len(tables),comment_references=len(states["comments"]),project=project,sha256=digest(data),cold_reopen=True,display=display,
                native_check=bool(plan.pages),outline_unconfirmed=states["outline_unconfirmed"],
                communication=dict(network,wizard_verified=True),
                font=plan.font,font_records=proof["font_records"],
                **counts,**timer.report())
    result.update(summary)
    issues=[dict(screen=r["screen"],row=r["row"],field="window_extent",status="unknown")
            for r in rows if r["kind"]=="画面调用" and rect(r["fields"])[2:]==(1,1)]
    for p in plan.pages:
        for item in p.items:
            if item.image:issues.append(dict(screen=p.screen,box=[item.x,item.y,item.width,item.height],
                    field="native_bitmap_digest",expected=item.expected_native_sha256,source=item.image_sha256,status="unknown"))
    result.update(evaluate(plan,rows,summary,network,states,issues),
                  size_bytes=len(data),
                  scope="冷开核对机型、导出对象与原厂检查，未仿真或联机" if plan.pages else "仅冷开核对机型",
                  editor_version=".".join(map(str,gt.EDITORS[plan.series][1])))
    write(dest/"receipt.json",json.dumps(dict(result,plan=plan.model_dump(),matches=proof["matches"],evidence=states),ensure_ascii=False,indent=2).encode())
    return result
