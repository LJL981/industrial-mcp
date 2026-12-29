"""Native dialogs on the verified copy only. No global keyboard or mouse."""
import time
from gt_checks import require


def communication(w):
    import layout_gt as gt
    from gt_builder import click
    gt.require_private()
    w.guard()
    current=lambda:gt.active_gt.current_page(w.h)
    start=current()
    result=dict(source="saved_copy",station=None,plc_ip=None,driver=None)
    for cmd,page in ((37282,"连接机器设置"),(37458,"GOT以太网设置")):
        w.post(w.h,gt.wc.WM_COMMAND,cmd,0)
        gt.pause_until(lambda:gt.dialog(w.pid,"新功能的通知") or current()==page)
        time.sleep(.4)
        note=gt.dialog(w.pid,"新功能的通知")
        if note:
            require(w.series==2000 and cmd==37282 and "以太网相关的各功能的设置方法已从连接机器设置分离" in
                    gt.readtext(gt.child(note,"Static",44632),512),"连接设置遇到未知通知")
            click(note,1)
        gt.pause_until(lambda:current()==page and gt.gui.IsWindowEnabled(w.h))
        if cmd==37282:
            for n,key in enumerate(("vendor","plc","interface","driver"),49002):
                boxes=[c for c in gt.children(w.h,"ComboBox") if gt.gui.GetDlgCtrlID(c)==n]
                if boxes:result[key]=gt.readtext(gt.only(boxes)) or None
        else:
            for n,key in ((1003,"got_ip"),(1011,"subnet")):
                field=gt.child(w.h,"SysIPAddress32",n)
                result[key]=gt.readtext(field) or None
                result[key+"_enabled"]=bool(gt.gui.IsWindowEnabled(field))
            result["port_update"]=bool(result["got_ip_enabled"] and result["subnet_enabled"] and
                gt.gui.SendMessage(gt.child(w.h,"Button",49076),gt.wc.BM_GETCHECK,0,0)==1)
        require("取消" in gt.readtext(gt.child(w.h,"Button",545)),"无法确认退出设置按钮")
        click(w.h,545)
        gt.pause_until(lambda:current()==start)
        w.guard()
    result["unknown"]=[k for k,v in result.items() if v is None]
    result["network_readback"]=not result["unknown"] and result["port_update"]
    return result


def inspect_network(path:str,expected_sha256:str,pid:int=0,screen_switch:bool=False):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from gt_fast import session
    from gt_recent import preserve
    from native_gt import digest
    src=Path(path)
    raw=src.read_bytes()
    require(digest(raw)==expected_sha256 and src.suffix.lower() in (".gtx",".gty"),"工程指纹或系列不符")
    require(not screen_switch or src.suffix.lower()==".gty","画面切换设置仅读 GTY")
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp=Path(folder)/("G387ab210"+src.suffix)
        tmp.write_bytes(raw)
        with preserve(tmp),session(tmp,"") as w:
            if screen_switch:
                from gt_switching import read
                result=dict(screen_switch=read(w))
            else:
                result=dict(communication=communication(w))
        require(tmp.read_bytes()==src.read_bytes()==raw,"读取期间工程发生变化")
    return dict(**result,source_sha256=expected_sha256,source_unchanged=True,online=False)


def call_window(w,v,item):
    import pythoncom
    import layout_gt as gt
    from gt_builder import click,dialog,anchor
    from gt_page_editor import _select
    z=dialog(w.pid,"画面调用")
    pythoncom.CoInitialize()
    try:
        _select(gt.child(z,"SysTreeView32",6556),item.target)
    finally:
        pythoncom.CoUninitialize()
    click(z,1)
    gt.pause_until(lambda:not gt.gui.IsWindow(z))
    for msg,button in ((512,0),(513,1),(514,0)):
        w.post(v,msg,button,anchor(w,v,item.x,item.y))
        time.sleep(.09)
    time.sleep(.3)



def library_bytes(series,group):
    gty=series==3000
    sep="\t" if gty else ","
    n=len(group.records[0].texts)
    lines=[["[File Format]","[1.400S]" if gty else "[1.195D]"],
           ["[Comment Group No.]",str(group.number)],
           ["[Column No. / Remark]",*(f'"{i+1} "' for i in range(n))],
           ["[Windows Font]",*(["无指定" if gty else '"无指定"']*n)],
           ["[Character Set]"],
           ["[Kanji Region]",*(["2"]*n),"[Color]","[Reverse]","[Blink]","[Style]","[Solid]"]]
    if not gty:
        lines[-1].extend(["[12dot HQ Gothic]","[12dot HQ Mincho]","[16dot HQ Gothic]","[16dot HQ Mincho]"])
    for row in group.records:
        lines.append([str(row.number),*(f'"{s}"' for s in row.texts),"#FFFFFF","No","None","",""])
        if not gty:lines[-1].extend(["0"]*4)
    return "".join(sep.join(line)+"\r\n" for line in lines).encode("utf16" if gty else "gbk")


def parse_library(raw,series,group):
    import csv,io
    gty=series==3000
    lines=list(csv.reader(io.StringIO(raw.decode("utf16" if gty else "gbk")),delimiter="\t" if gty else ",",strict=True))
    require(len(lines)>=7 and lines[1]==["[Comment Group No.]",str(group.number)],"注释组号未确认")
    n=len(group.records[0].texts)
    require([x.strip() for x in lines[2][1:]]==[str(i+1) for i in range(n)],"注释列不符")
    expected=[[str(r.number),*r.texts] for r in group.records]
    require([r[:n+1] for r in lines[6:] if r]==expected,"注释库全文、记录号或语言列不符")
    return [r.model_dump() for r in group.records]


def select_group(w,group):
    from gt_page_editor import _accessible
    import pythoncom,layout_gt as gt
    from gt_builder import dialog,click
    w.post(w.h,gt.wc.WM_COMMAND,440,0)
    z=dialog(w.pid,"打开注释组")
    tree=gt.child(z,"SysTreeView32",9655)
    pythoncom.CoInitialize()
    try:
        acc=_accessible(tree)
        send=gt.gui.SendMessage
        node=send(tree,0x110A,4,send(tree,0x110A,0,0))
        matches=[]
        for _ in range(1024):
            if not node:break
            ident=send(tree,0x112B,node,0)
            name=acc.Invoke(-5003,0,pythoncom.DISPATCH_PROPERTYGET,True,ident)
            if name==f"{group.number} {group.title}":matches.append(node)
            node=send(tree,0x110A,1,node)
        require(not node and len(matches)==1,"注释组目录不唯一或超限")
        send(tree,0x110B,9,matches[0])
        require(send(tree,0x110A,9,0)==matches[0],"未选中注释组")
    finally:
        pythoncom.CoUninitialize()
    click(z,8513)


def library(w,groups,folder,create):
    from gt_builder import click,dialog
    import layout_gt as gt
    result=[]
    for group in groups:
        w.guard()
        current=lambda:gt.active_gt.current_page(w.h)
        start=current()
        mdi=gt.only(gt.children(w.h,"MDIClient"))
        original=gt.gui.SendMessage(mdi,gt.wc.WM_MDIGETACTIVE,0,0)
        def wait(test,step):
            try:gt.pause_until(test)
            except RuntimeError as e:
                raise ValueError(f"注释组 {group.number} {step} 未确认，当前页 {current()}，新建={create}") from e
        title=f"No. {group.number} {group.title} 注释一览表"
        if create:
            w.post(w.h,gt.wc.WM_COMMAND,8234,0)
            z=dialog(w.pid,"注释组属性")
            gt.set_edit(gt.child(z,"Edit",9027),group.number)
            gt.set_edit(gt.child(z,"Edit",9047),group.title)
            click(z,1,.75)
        else:
            select_group(w,group)
        wait(lambda:current()==title,"打开")
        ext=".txt" if w.series==3000 else ".csv"
        path=folder/("group"+str(group.number)+ext)
        if create:
            path.write_bytes(library_bytes(w.series,group))
        w.post(w.h,gt.wc.WM_COMMAND,8229 if create else 8228,0)
        z=dialog(w.pid,"打开" if create else "另存为")
        time.sleep(.45)
        require(ext in gt.readtext(gt.child(z,"ComboBox",1136)).lower(),"注释导入导出格式不符")
        gt.set_edit(gt.child(z,"Edit",1148),str(path))
        click(z,1,.85)
        wait(lambda:gt.gui.IsWindowEnabled(w.h) and current()==title and path.is_file(),"导入导出")
        if not create:
            result.append(dict(number=group.number,title=group.title,file=path.name,
                               records=parse_library(path.read_bytes(),w.series,group)))
        mdi=gt.only(gt.children(w.h,"MDIClient"))
        frame=gt.gui.SendMessage(mdi,gt.wc.WM_MDIGETACTIVE,0,0)
        require(frame and title in gt.gui.GetWindowText(frame),"活动注释表不符")
        w.post(mdi,gt.wc.WM_MDIACTIVATE,original,0)
        wait(lambda:current()==start,"还原画面")
        w.guard()
    return result


def window_sizes(w,plan):
    import layout_gt as gt
    from gt_builder import click,dialog
    from gt_page_editor import open_page
    start=w.screen
    sizes={}
    for page in plan.pages:
        if not page.screen.startswith("W-"):continue
        open_page(w,page.screen)
        w.post(w.h,gt.wc.WM_COMMAND,746,0)
        z=dialog(w.pid,"画面的属性" if w.series==2000 else "窗口画面的属性")
        time.sleep(.28)
        require(gt.readtext(gt.child(z,"Edit",3641))==page.screen[2:],"窗口页号不符")
        click(z,2091)
        panels=[]
        def find(h,_):
            if (gt.win32process.GetWindowThreadProcessId(h)[1]==w.pid and gt.shown(h) and
                gt.gui.GetClassName(h)=="#32770" and gt.gui.IsWindowEnabled(h)):
                panels.append(h)
        gt.gui.EnumWindows(find,None)
        size=gt.only(panels)
        actual=[int(gt.readtext(gt.child(size,"Edit",n))) for n in (3601,3602)]
        require(actual==[page.width or plan.width,page.height or plan.height],f"{page.screen} 窗口尺寸不符 {actual}")
        sizes[page.screen]=actual
        click(size,2)
        click(z,2)
        w.guard()
    open_page(w,start)
    return sizes


def place_bitmap(w,v,item):
    import layout_gt as gt
    from pathlib import Path
    from gt_builder import dialog,click,anchor
    from gt_acceptance import bitmap
    from uuid import uuid4
    raw=bitmap(item)
    tmp=w.path.with_name(uuid4().hex+Path(item.image).suffix)
    tmp.write_bytes(raw)
    w.post(w.h,gt.wc.WM_COMMAND,800,0)
    z=dialog(w.pid,"打开文件")
    time.sleep(.45)
    gt.set_edit(gt.child(z,"Edit",1148),str(tmp))
    click(z,1,.8)
    w.guard()
    for msg,button in ((512,0),(513,1),(514,0)):
        w.post(v,msg,button,anchor(w,v,item.x,item.y))
        time.sleep(.1)
    time.sleep(.35)
    require(list(map(int,gt.geometry(w.h)))==[item.x,item.y,item.width,item.height],"导入图片位置或尺寸不符")


def read_build_assets(path:str,expected_sha256:str,table:str):
    from pathlib import Path
    from gt_fast import session
    from gt_maintenance import image_evidence
    from gtd_export import records
    from native_gt import digest
    from gt_recent import preserve
    from tempfile import TemporaryDirectory
    import layout_gt as gt
    gt.require_private(clipboard=True)
    src=Path(path)
    data=src.read_bytes()
    require(digest(data)==expected_sha256,"图片复核前工程变化")
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tmp=Path(folder)/("G387ab213"+src.suffix)
        tmp.write_bytes(data)
        with preserve(tmp),session(tmp,"") as w:
            assets=image_evidence(w,records(table))
        require(tmp.read_bytes()==src.read_bytes()==data,"图片复核期间工程变化")
    return dict(assets=assets)
