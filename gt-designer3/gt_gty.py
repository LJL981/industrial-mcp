"""GOT3000 1.411 text attributes on linked, direct-label bit switches."""
import re
import os
from pathlib import Path
from copy import deepcopy
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from gt_checks import rect,require,check_diff
from gt_identity import index,verify_layout
from gt_patch_native import PropertyChange
from gt_project_data import grouped

FIELDS={"字号":"字体大小","文本颜色":"文本颜色"}
SHAPE="FA Material Switch : SW_03_"
LABEL_FIELDS=tuple(f"文本({position})" for position in "中上下左右")


def label_fields(state):
    """Count only exported direct labels, never the object name or PLC overlay."""
    return [key for key in LABEL_FIELDS if state.get(key,"").strip()]


def linked_readback(item):
    """Preserve separate native values for both states without claiming pixel verification."""
    fields=item["fields"]
    result=dict(screen=item["screen"],id=item["id"])
    for name, state in (("OFF",fields),("ON",fields["子记录"][0])):
        result[name]=dict(font=state["字体"], size=state["字体大小"], color=state["文本颜色"],
                          label_fields=label_fields(state))
    return result


def available(rows,item):
    f=item["fields"]
    if (not item["screen"].startswith("B-") or item["kind"]!="位开关" or not item["id"]
        or f.get("图形")!=SHAPE+"0" or f.get("OFF=ON")!="有" or f.get("字体")!="UDP黑体"
        or not f.get("监视软元件") or not f.get("名称")
        or f.get("动作设置")!="点动 "+f["监视软元件"]
        or not re.fullmatch("#[0-9A-Fa-f]{6}",f.get("文本颜色",""))
        or not f.get("字体大小","").isdecimal()):
        return {}
    sub=f.get("子记录") or []
    if (len(sub)!=1 or sub[0].get("种类")!="条件 ON" or sub[0].get("图形")!=SHAPE+"1"
        or any(sub[0].get(k)!=f[k] for k in ("字体",*FIELDS.values()))
        or any(sub[0].get(k,"")!=f.get(k,"") for k in LABEL_FIELDS)
        or sum(rect(r["fields"])==rect(f) for r in rows)!=1):
        return {}
    return {key:f[value] for key,value in FIELDS.items()}


def plan(rows,changes):
    catalog=index(rows)
    groups=grouped(rows)
    selected={}
    require(1<=len(changes)<=32,"GTY 文本属性每批 1 至 32 项")
    for c in changes:
        key=c.screen,str(c.id)
        require(key in catalog and c.field in FIELDS,"GTY 仅开放已核验的位开关字号和文本颜色")
        current=available(groups[c.screen],catalog[key])
        require(current.get(c.field)==c.before,"不支持的 GTY 位开关、状态不同或原值不匹配")
        target=selected.setdefault(key,{})
        require(c.field not in target,"字段冲突")
        require(c.before.upper()!=expected(c),"请求值与原值相同")
        target[c.field]=c
    return selected


def expected(c):
    return "#"+c.after.upper() if c.field=="文本颜色" else c.after


def verify(rows,after,targets,*,compare=False):
    mismatches=[]
    normalized=deepcopy(after)
    lookup=index(normalized)
    changes=[]
    for key,edits in targets.items():
        require(key in lookup,"目标编号发生变化")
        f=lookup[key]["fields"]
        require(len(f.get("子记录",[]))==1,"状态数量发生变化")
        for label,c in edits.items():
            values=[]
            for name,state in zip(('OFF','ON'),[f,f['子记录'][0]]):
                field=FIELDS[label]
                value=state.get(field,"").upper()
                require(value,f"{key} {label} 缺少回读")
                values.append(value)
                if value!=expected(c):
                    require(compare,f"{key} {label} ON/OFF 回读不符")
                    mismatches.append(dict(screen=c.screen,id=c.id,state=name,field=label,
                                           expected=expected(c),actual=value))
                state[field]=c.before
            if any(v!=c.before.upper() for v in values):
                changes.append(dict(screen=c.screen,id=c.id,field=label,before=c.before,
                                    after=values[0] if values[0]==values[1] else dict(zip(("OFF","ON"),values)),
                                    states=["OFF","ON"]))
    proof=verify_layout(rows,normalized,{})
    if compare:
        proof.update(mismatch_count=len(mismatches),mismatches=mismatches)
    actual=index(after)
    states=[linked_readback(actual[key]) for key in targets]
    return dict(**proof,changed_fields=len(changes),changes=changes,
                linked_readback=states,visual_verified=False)


def adjust(w,row,edits,zoom):
    import layout_gt as gt
    import win32api
    import win32gui as gui
    import win32con as wc
    from gt_inplace import confirm,choose,click_relative
    from gt_patch import esc
    f=row["fields"]
    box=rect(f)
    esc(w)
    w.pick(box,zoom)
    view=w.guard()
    x,y,width,height=box
    point=(round((x+width/2+18)*zoom/100),round((y+height/2+18)*zoom/100))
    require(tuple(gt.geometry(w.h))==tuple(map(str,box)),"GTY 选中对象不匹配")
    pos=win32api.MAKELONG(*point)
    w.post(view,wc.WM_LBUTTONDBLCLK,1,pos)
    w.post(view,wc.WM_LBUTTONUP,0,pos)
    panel=gt.pause_until(lambda:gt.dialog(w.pid,"位开关"),5,interval=.05)
    try:
        def text(cls,i):
            return gt.readtext(gt.child(panel,cls,i))
        def checked(i):
            return gui.SendMessage(gt.child(panel,"Button",i),wc.BM_GETCHECK,0,0)==1
        require(text("Edit",24334)==f["名称"] and text("GTDDeviceEdit",2543)==f["监视软元件"]
                and checked(4551),"位开关身份、动作或地址不匹配")
        tabs=[]
        def find(h,_):
            if gt.shown(h) and gui.GetDlgCtrlID(h)==1000 and gui.GetClassName(h).startswith("Afx:"):
                tabs.append(h)
        gui.EnumChildWindows(panel,find,None)
        click_relative(w,gt.only(tabs),panel,156,66)
        gt.pause_until(lambda:any(gui.GetDlgCtrlID(h)==8570 for h in gt.children(panel,"ComboBox")),4,interval=.05)
        require(text("ComboBox",24408)=="直接标签" and checked(24418) and
                text("ComboBox",8571)==f["字体"] and text("ComboBox",8570)==f["字体大小"],
                "要求直接标签、联动状态与原字体")
        if "文本颜色" in edits:
            c=edits["文本颜色"]
            color=bytes.fromhex(c.before[1:])
            choose(w,gt.child(panel,"Button",1769),c.model_copy(update={"before":",".join(map(str,color))}))
        # A colour-only change needs a text-page commit notification. Retain the
        # existing size unless it was explicitly included in the request.
        size=edits["字号"].after if "字号" in edits else f["字体大小"]
        box=gt.child(panel,"ComboBox",8570)
        if "字号" not in edits:
            # On 1.411 a no-op selection does not commit the colour. Cycle a
            # neighbour inside the unsaved dialog, then restore the exact size.
            old=gui.SendMessage(box,wc.CB_GETCURSEL,0,0)
            require(old>=0 and gui.SendMessage(box,wc.CB_GETCOUNT,0,0)>1,"字号原选项不可读")
            alt=old-1 if old else 1
            require(gui.SendMessage(box,wc.CB_SETCURSEL,alt,0)==alt,"无法刷新文本页")
            for event in (wc.CBN_SELCHANGE,wc.CBN_SELENDOK):
                w.post(gui.GetParent(box),wc.WM_COMMAND,win32api.MAKELONG(8570,event),box)
            time.sleep(.15)
            require(gt.readtext(box)!=size,"原厂文本页未刷新")
        i=gui.SendMessage(box,wc.CB_FINDSTRINGEXACT,-1,size)
        require(i>=0 and gui.SendMessage(box,wc.CB_SETCURSEL,i,0)==i,"原厂字号不可选")
        for event in (wc.CBN_SELCHANGE,wc.CBN_SELENDOK):
            w.post(gui.GetParent(box),wc.WM_COMMAND,win32api.MAKELONG(8570,event),box)
        time.sleep(.15)
        require(gt.readtext(box)==size,"原厂字号选择失败")
        require(checked(24418),"联动状态变化")
        confirm(w,panel)
    finally:
        if gui.IsWindow(panel):
            gt.confirm_dialog(panel,False)
    w.guard()


def apply(path:str,output:str,expected_sha256:str,changes:list[PropertyChange],pid:int=0):
    import layout_gt as gt
    from gt_environment import editor_zoom
    from gt_display import read_display
    from gt_fast import session,reports,write,preserve,Timing,digest
    from gt_page_editor import open_page
    from gt_batch import _progress
    from gt_background import location
    gt.require_private()
    require(location()[1]==os.environ["GT_MCP_STATION"],"GTY 属性写入要求禁用剪贴板的独立桌面")
    timer=Timing()
    dest=Path(output).resolve()
    require(not dest.exists() and not dest.suffix and Path(path).suffix.lower()==".gty","须为 GTY 和新的输出目录")
    with TemporaryDirectory(ignore_cleanup_errors=True) as work:
        tmp=Path(work)/("G3"+uuid4().hex[:8]+".GTY")
        source,raw,_=gt._ready(path,tmp,"")
        require(digest(raw)==expected_sha256,"源工程已变化")
        dest.mkdir()
        write(tmp,raw)
        with preserve(tmp):
            with session(tmp,"") as w:
                home=w.screen
                display=read_display(w)
                timer.mark("open")
                rows,before,_,first=reports(w,dest/"before",timer,"before")
                require(not before["errors"] and not before["warnings"],"GTY 文本属性要求零错误零警告")
                targets=plan(rows,changes)
                table=index(rows)
                for n,((page,ident),edits) in enumerate(targets.items()):
                    _progress(n,len(targets),"GTY "+page+" "+ident)
                    open_page(w,page,interval=.04)
                    adjust(w,table[page,ident],edits,editor_zoom(w)["zoom"])
                open_page(w,home)
                timer.mark("edit")
                w.save()
            saved=tmp.read_bytes()
            require(saved!=raw,"未确认 GTY 保存")
            timer.mark("save")
            with session(tmp,home) as w:
                timer.mark("cold_reopen")
                require(display==read_display(w),"GTY 机型或分辨率变化")
                after,counts,_,last=reports(w,dest/"after",timer,"after")
                proof=verify(rows,after,targets)
                proof["checks"]=check_diff(first,last)
                require(not counts["errors"] and not counts["warnings"] and not proof["checks"]["added"],
                        "GTY 检查项变化")
            require(saved==tmp.read_bytes() and source.read_bytes()==raw,"工程在验证期间变化")
        for name,report in (("before",first),("after",last)):
            write(dest/name/"check.csv",report.read_bytes())
        write(dest/"project.GTY",saved)
    return dict(project="project.GTY",output=str(dest),series=3000,display=display,
                verified=proof,before=before,after=counts,cold_reopen=True,
                source_sha256=expected_sha256,sha256=digest(saved),**timer.report())


def capture_candidate(path:str,expected_sha256:str,pages:list[str],output:str,display:dict):
    """Read a verified, unpublished candidate on a separate clipboard station."""
    import layout_gt as gt
    from gt_fast import session,write,preserve,Timing,digest
    from gt_patch import capture
    from gt_display import read_display
    gt.require_private(clipboard=True)
    timer=Timing()
    with TemporaryDirectory(ignore_cleanup_errors=True) as work:
        tmp=Path(work)/("G3"+uuid4().hex[:8]+".GTY")
        raw=Path(path).read_bytes()
        require(digest(raw)==expected_sha256,"截图副本版本不匹配")
        write(tmp,raw)
        with preserve(tmp),session(tmp,"") as w:
            require(display==read_display(w),"截图机型或分辨率变化")
            timer.mark("open")
            capture(w,pages,Path(output))
            timer.mark("preview")
        require(tmp.read_bytes()==raw,"截图期间副本发生变化")
    return timer.report()
