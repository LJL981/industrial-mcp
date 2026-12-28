"""GOT2000 simple comment colour via a protected desktop, without cut/paste."""
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

import win32api
import win32con as wc
import win32gui as gui
import win32process

import layout_gt as gt
from gt_batch import _key, _progress
from gt_checks import rect, require, warning_gate
from gt_fast import Timing, preserve, reports, session, write
from gt_page_editor import open_page
from gt_patch_native import (PropertyChange, SWITCH_FIELDS, TEXT_OPTIONS, SHAPE, changed, parse, prepare,
                             record_slots, rgb, rgb565, u32)
from gt_project_data import grouped
from native_gt import digest


def validate(changes):
    require(1 <= len(changes) <= 32 and all(
        isinstance(c, PropertyChange) and c.field in ("文本颜色",*TEXT_OPTIONS,*SWITCH_FIELDS)
        for c in changes), "原位编辑仅支持 1 至 32 个简单注释或指定开关属性")
    require(len({(c.screen,c.id,c.field) for c in changes})==len(changes),"同一对象字段重复")
    if any(c.screen.startswith("W-") for c in changes):
        require(len({c.screen for c in changes})==1 and not any(c.field in SWITCH_FIELDS for c in changes),"窗口仅限单窗口简单注释")


def target(rows, c):
    matches = [r for r in rows if r["screen"] == c.screen and r["id"] == str(c.id)]
    kind = "画面切换开关" if c.field in SWITCH_FIELDS else "注释显示(简单)"
    from gt_patch_native import momentary
    if len(matches)==1 and c.field in SWITCH_FIELDS and momentary(matches[0]):
        kind="开关"
    require(len(matches)==1 and matches[0]["kind"]==kind, "无法定位唯一目标")
    fields = matches[0]["fields"]
    box = rect(fields)
    require(sum(rect(r["fields"]) == box for r in rows)==1, "注释矩形不唯一")
    if kind=="开关":
        return box,None,("开关",fields["按键输入对象用户ID"])
    if kind=="画面切换开关":
        return box,None,fields["画面编号"]
    require(all(fields.get(k,"").isdecimal() for k in ("组号","注释号")), "仅适配固定组号与注释号")
    return box, fields["组号"], fields["注释号"]


def proof(page, data, rows, edits, *, saved=False):
    """Preserve native ID order and compare each target independently of its RGB."""
    _, starts = parse(page, data, len(rows), image_only=True)
    ids = [u32(data,j+22) for j in starts]
    hashes = {}
    masks = {}
    def mask(ident,j,stop,pos,n):
        start,last,parts=masks.setdefault(ident,[j,stop,[]])
        masks[ident][1]=max(last,stop)
        parts.append((pos,n))
    for c in edits:
        target(rows,c)
        require(c.id in ids and page == c.screen, "原厂记录未找到目标编号")
        i = ids.index(c.id)
        j = starts[i]
        end = starts[i+1] if i+1<len(starts) else len(data)
        if c.field in TEXT_OPTIONS:
            require(end-j>260 and data[j+222:j+225]==bytes.fromhex("fffeff"),"注释结构异常")
            at=j+238+data[j+225]*2
            pos={"水平对齐":j+198,"垂直对齐":at+24,"字号":j+206,"字体":j+202}[c.field]
            require(pos+4<=end and at+4<=end,"注释记录截断")
            expected=c.after if saved else c.before
            if c.field!="字体":
                val=int(expected) if c.field=="字号" else TEXT_OPTIONS[c.field].index(expected)
                require(u32(data,pos)==val,"原厂文字属性与清单不符")
            stop=end if i+1<len(starts) else max(at+4,pos+4)
            mask(c.id,j,stop,pos,4)
            continue
        tone = c.after if saved else rgb(c.before)
        if c.field in SWITCH_FIELDS:
            import re
            positions=[m.start() for m in re.finditer(re.escape(SHAPE.encode("utf-16le")),data[j:end])]
            require(len(positions)==2 and min(positions)>=48,"双状态图形记录不匹配")
            at=j+positions[0 if c.field.startswith("ON") else 1]-48+4*c.field.endswith("边框色")
            require(rgb565(data[at:at+3].hex())==rgb565(tone), "原厂开关颜色不匹配")
            hashes[str(c.id)] = dict(shape=SHAPE,order=positions)
            continue
        at, = record_slots(data,j,end,c,tone,saved=saved)
        # The last record is followed by variable clipboard trailer bytes.
        stop = end if i+1<len(starts) else at+4
        mask(c.id,j,stop,at,3)
    for ident,(start,stop,parts) in masks.items():
        buf=bytearray(data[start:stop])
        for pos,n in parts:
            buf[pos-start:pos-start+n]=bytes(n)
        hashes[str(ident)]=digest(buf)
    return dict(ids=ids, masked_records=hashes)


def palette(pid):
    found = []
    def inspect(h,_):
        if (win32process.GetWindowThreadProcessId(h)[1]==pid and gt.shown(h)
                and gui.GetClassName(h).startswith("Afx:")):
            bars = {gui.GetDlgCtrlID(t):t for t in gt.children(h,"ToolbarWindow32")}
            if set(bars)=={38,49} and gui.SendMessage(bars[38],wc.WM_USER+24,0,0)==1:
                found.append(bars[38])
    gui.EnumWindows(inspect,None)
    return found[0] if len(found)==1 else None


def confirm(w, panel):
    btn = gt.child(panel,"Button",1)
    require(gt.readtext(btn)=="确定" and gui.IsWindowEnabled(btn),"无法确认对话框")
    w.post(btn,wc.BM_CLICK,0,0)
    gt.pause_until(lambda:not gui.IsWindow(panel),6,interval=.025)


def set_color(w, panel, c):
    button = gt.child(panel,"Button",1703)
    override = gt.child(panel,"Button",8954)
    require(gui.IsWindowEnabled(button) and gui.SendMessage(override,wc.BM_GETCHECK,0,0)==1,
            "未启用独立注释属性，禁止更改共享属性")
    choose(w,button,c)
    notify_text(w,panel)


def choose(w,button,c):
    w.post(button,wc.BM_CLICK,0,0)
    bar = gt.pause_until(lambda:palette(w.pid),5,interval=.018)
    _,_,width,height = gui.GetClientRect(bar)
    point = win32api.MAKELONG(width//2,height//2)
    w.post(bar,wc.WM_LBUTTONDOWN,1,point)
    w.post(bar,wc.WM_LBUTTONUP,0,point)
    color = gt.pause_until(lambda:gt.dialog(w.pid,"详细调色板" if w.series==3000 else "65536色"),5,interval=.018)
    try:
        edits = [gt.child(color,"Edit",i) for i in (24408,24410,24412)]
        def read():
            return bytes(int(gt.readtext(e)) for e in edits).hex()
        convert = (lambda v:v.lower()) if w.series==3000 else rgb565
        require(convert(read())==convert(rgb(c.before)), "属性框原色不符")
        def focus(control):
            if w.series == 2000:
                # Finish focus transfer and the previous component's validation
                # before selecting digits. The native picker remains authoritative.
                require(win32process.GetWindowThreadProcessId(color)[1]==w.pid and
                        win32process.GetWindowThreadProcessId(control)[1]==w.pid,
                        "调色框所属进程变化")
                ok,_=gui.SendMessageTimeout(color,wc.WM_NEXTDLGCTL,control,1,wc.SMTO_ABORTIFHUNG,3000)
                require(ok,"调色框焦点切换未确认")
            else:
                w.post(color,wc.WM_NEXTDLGCTL,control,1)
        for i,value in enumerate(bytes.fromhex(c.after)):
            e = edits[i]
            if gt.readtext(e)==str(value):
                continue
            focus(e)
            if w.series!=2000:
                time.sleep(.025)
            gui.SendMessage(e,wc.EM_SETSEL,0,-1)
            for digit in str(value):
                w.post(e,wc.WM_CHAR,ord(digit),1)
            gt.pause_until(lambda:gt.readtext(e)==str(value),1,interval=.015)
            focus(edits[(i+1)%3])
            if w.series!=2000:
                time.sleep(.04)
        require(convert(read())==convert(c.after), "调色框回读不符")
        confirm(w,color)
    finally:
        if gui.IsWindow(color):
            with suppress(Exception):
                gt.confirm_dialog(color,False)


def notify_text(w,panel):
    # Designer 1.410 can drop a colour-only edit. Notify its text style handler
    # with the existing state, without clicking or toggling the bold control.
    style = gt.child(panel,"Button",24418)
    before = gui.SendMessage(style,wc.BM_GETCHECK,0,0)
    require(before in (0,1) and gui.IsWindowEnabled(style), "无法确认文字属性")
    w.send_command(panel,24418,style)
    require(gui.SendMessage(style,wc.BM_GETCHECK,0,0)==before, "文字样式发生变化")


def _dialog_plan(rows, changes):
    """One checked dialog per changed object. Preserve order within each state."""
    order = {(r["screen"],r["id"]):i for i,r in enumerate(rows) if r["id"]}
    dialogs = {}
    for c in changes:
        if changed(c):
            dialogs.setdefault((c.screen,str(c.id)), []).append(c)
    # The switch panel opens on OFF. Finish those controls before selecting ON,
    # even for an interleaved list. The submitted manifest stays in caller order.
    return [sorted(dialogs[k], key=lambda c:c.field.startswith("ON"))
            for k in sorted(dialogs, key=order.__getitem__)]


def _select_object(w,view,index,box,zoom,previous,readers,metrics,*,slow=False):
    from gt_patch import esc
    controls = gt.fields(w.h)
    owner = win32process.GetWindowThreadProcessId(view)
    require(owner[1]==w.pid and len(set(controls))==4 and
            all(win32process.GetWindowThreadProcessId(h)==owner for h in controls),
            "画布与坐标栏所属线程不一致")
    def read():
        return tuple(readers.map(gt.readtext,controls))
    if previous and previous[0] <= index and read()==previous[1]:
        jump=index-previous[0]
    else:
        esc(w)
        jump=index
    for _ in range(jump):
        _key(w,view,wc.VK_TAB,0xf0001)
    metrics["tabs"]+=jump
    expected=tuple(map(str,box))
    until=time.monotonic()+min(3,.20+.02*jump)
    observed=read()
    while observed!=expected and time.monotonic()<until:
        time.sleep(.012)
        observed=read()
    # Tab traversal can pass through the requested object while later queued
    # Tabs are still pending. Don't act on the first concurrent snapshot.
    # Read all coordinates in order after the queue has settled, then allow
    # the isolated canvas scan only before any property dialog is opened.
    if observed==expected:
        time.sleep(.065)
        observed=tuple(map(gt.readtext,controls))
    if observed!=expected:
        metrics["selection_scans"]+=1
        if slow:w.pick(box,zoom,readers=readers,slow=True)
        else:w.pick(box,zoom,readers=readers)
    require(view==w.guard() and tuple(map(gt.readtext,controls))==expected,"画布或选中对象变化")
    return expected


def interact(w, rows, edits, previous, readers, metrics):
    gt.require_private()
    c = edits[0]
    box,group,number = target(rows,c)
    require(all((e.screen,e.id)==(c.screen,c.id) and target(rows,e)==(box,group,number)
                for e in edits[1:]), "同一属性框的目标不一致")
    t=time.perf_counter()
    view=open_page(w,c.screen,interval=.04)
    metrics["page"]+=round((time.perf_counter()-t)*1000)
    from gt_environment import editor_zoom
    if c.screen not in w.calibration:
        t=time.perf_counter()
        w.calibration[c.screen]=editor_zoom(w)
        metrics["zoom"]+=round((time.perf_counter()-t)*1000)
    zoom=w.calibration[c.screen]["zoom"]
    index = next(i+1 for i,r in enumerate(rows) if r["id"]==str(c.id))
    t=time.perf_counter()
    expected=_select_object(w,view,index,box,zoom,previous,readers,metrics)
    metrics["select"]+=round((time.perf_counter()-t)*1000)
    x,y,width,height = box
    point=(round((x+width/2+18)*zoom/100),round((y+height/2+18)*zoom/100))
    require(all(0<a<b for a,b in zip(point,gui.GetClientRect(view)[2:])),"目标不在视口内")
    pos = win32api.MAKELONG(*point)
    t=time.perf_counter()
    w.post(view,wc.WM_LBUTTONDBLCLK,1,pos)
    w.post(view,wc.WM_LBUTTONUP,0,pos)
    if c.field in SWITCH_FIELDS:
        switch(w,edits,number)
        metrics["switch"]+=round((time.perf_counter()-t)*1000)
        return index,expected
    panel = gt.pause_until(lambda:gt.dialog(w.pid,"注释显示(简单)"),5,interval=.018)
    try:
        for e in edits:
            require([gt.readtext(gt.child(panel,"Edit",i)) for i in (9053,9117)]==[group,number],
                    "属性窗口注释引用不匹配")
            if e.field in TEXT_OPTIONS:
                set_text(w,panel,e)
            else:
                set_color(w,panel,e)
        confirm(w,panel)
        metrics["comment"]+=round((time.perf_counter()-t)*1000)
        return index, expected
    finally:
        if gui.IsWindow(panel):
            with suppress(Exception):
                gt.confirm_dialog(panel,False)


def edit(path: str, expected_sha256: str, changes: list[PropertyChange],
         allow_existing: bool=False, allow_unrelated: bool=False):
    """Internal job. Only the station worker can publish a verified candidate."""
    from gt_background import location
    import os
    import tempfile
    gt.require_private()
    require(location()[1]==os.environ["GT_MCP_STATION"], "仅在禁止剪贴板的独立桌面执行")
    validate(changes)
    root = Path(tempfile.gettempdir())
    tmp = root/("G3"+uuid4().hex[:8]+".GTX")
    source,raw,_ = gt._ready(path,tmp,"")
    require(digest(raw)==expected_sha256.lower(), "源工程版本已变化")
    write(tmp,raw)
    timer = Timing()
    with preserve(tmp),session(tmp,"") as w:
        startup = w.screen
        w.calibration={}
        timer.mark("open")
        rows,counts,table,report = reports(w,root/"audit",timer,"before")
        warning_gate(report,counts,{c.screen for c in changes},allow_existing,rows=rows,changes=changes if allow_unrelated else ())
        prepare(rows,changes,multi=True)
        groups = grouped(rows)
        dialogs = _dialog_plan(rows,changes)
        previous = None
        page = None
        metrics=dict(page=0,zoom=0,select=0,comment=0,switch=0,tabs=0,selection_scans=0)
        # Only read-only coordinate snapshots are parallel. All editor changes
        # remain serialized on the worker's original isolated thread.
        with ThreadPoolExecutor(max_workers=4,initializer=gt.require_private) as readers:
            for i,edits in enumerate(dialogs):
                c = edits[0]
                _progress(i,len(dialogs),f"原位修改 {c.screen} {c.id}，{len(edits)} 项属性")
                try:
                    previous = interact(w,groups[c.screen],edits,previous if c.screen==page else None,readers,metrics)
                except (ValueError,RuntimeError) as exc:
                    raise ValueError(f"第{i+1}个对象 {c.screen} {c.id} {exc}") from exc
                page = c.screen
        open_page(w,startup,interval=.04)
        timer.mark("edit")
        if dialogs:
            w.save()
    require(source.read_bytes()==raw,"源工程已变化")
    saved = tmp.read_bytes()
    write(root/"candidate.GTX",saved)
    timer.mark("save_close")
    return dict(sha256=digest(saved),source_sha256=digest(raw),counts=counts,
                objects=digest(table.read_bytes()),check=digest(report.read_bytes()),
                filename=report.name,calibration=w.calibration,property_dialogs=len(dialogs),
                interaction_ms=metrics,**timer.report())


def click_relative(w, control, origin, x, y):
    import ctypes
    dpi = ctypes.windll.user32.GetDpiForWindow(origin)
    require(72<=dpi<=384,"不能识别窗口 DPI")
    left,top,*_=gui.GetWindowRect(origin)
    point=gui.ScreenToClient(control,(left+round(x*dpi/96),top+round(y*dpi/96)))
    require(all(0<=a<b for a,b in zip(point,gui.GetClientRect(control)[2:])),"状态页位置异常")
    pos=win32api.MAKELONG(*point)
    for msg,buttons in [(wc.WM_MOUSEMOVE,0),(wc.WM_LBUTTONDOWN,1),(wc.WM_LBUTTONUP,0)]:
        w.post(control,msg,buttons,pos)


def switch(w,edits,number):
    ordinary=isinstance(number,tuple)
    panel=gt.pause_until(lambda:gt.dialog(w.pid,"开关" if ordinary else "画面切换开关"),5,interval=.04)
    try:
        if ordinary:
            require(gt.readtext(gt.child(panel,"Edit",9112))==number[1],"按键输入对象用户ID变化")
        else:
            require(gt.readtext(gt.child(panel,"Edit",3861))==number and
                    gui.SendMessage(gt.child(panel,"Button",4489),wc.BM_GETCHECK,0,0)==1,
                    "切换目标不符")
        tabs=[]
        def find_tab(handle,_):
            if gt.shown(handle) and gui.GetDlgCtrlID(handle)==1000 and gui.GetClassName(handle).startswith("Afx:"):
                tabs.append(handle)
        gui.EnumChildWindows(panel,find_tab,None)
        tab=gt.only(tabs)
        require(gui.GetClassName(tab).startswith("Afx:"),"未知属性页结构")
        click_relative(w,tab,panel,113 if ordinary else 140,68)
        gt.pause_until(lambda:gt.children(panel,"VSFlexGrid8N") and any(gui.GetDlgCtrlID(h)==2767 for h in gt.children(panel,"ComboBox")),3,interval=.04)
        combo=gt.child(panel,"ComboBox",2767)
        require(gt.readtext(combo)==SHAPE,"开关图形不符")
        check=gt.child(panel,"Button",38124)
        if gui.SendMessage(check,wc.BM_GETCHECK,0,0)==1:
            w.post(check,wc.BM_CLICK,0,0)
        gt.pause_until(lambda:gui.SendMessage(check,wc.BM_GETCHECK,0,0)==0,2,interval=.03)
        grid=gt.only(gt.children(panel,"VSFlexGrid8N"))
        on=False
        for c in edits:
            if c.field.startswith("ON") and not on:
                click_relative(w,grid,panel,182,196)
                time.sleep(.18)
                on=True
            require(c.field in SWITCH_FIELDS and on==c.field.startswith("ON"),"开关状态顺序不符")
            choose(w,gt.child(panel,"Button",1937 if c.field.endswith("边框色") else 2135),c)
            for event in (wc.CBN_SELCHANGE,wc.CBN_SELENDOK):
                w.send_command(gui.GetParent(combo),win32api.MAKELONG(2767,event),combo)
            require(gt.readtext(combo)==SHAPE and gui.SendMessage(check,wc.BM_GETCHECK,0,0)==0,
                    "形状或状态联动变化")
        confirm(w,panel)
        w.guard()
    finally:
        if gui.IsWindow(panel):
            with suppress(Exception):
                gt.confirm_dialog(panel,False)


def set_text(w,panel,c):
    override = gt.child(panel,"Button",8954)
    require(gui.SendMessage(override,wc.BM_GETCHECK,0,0)==1,"未启用独立注释属性")
    if c.field.endswith("对齐"):
        ids=(4798,4797,4799) if c.field=="水平对齐" else (4800,4801,4802)
        buttons=[gt.child(panel,"Button",i) for i in ids]
        def current():
            checked=[i for i,btn in enumerate(buttons) if gui.SendMessage(btn,wc.BM_GETCHECK,0,0)==1]
            return TEXT_OPTIONS[c.field][checked[0]] if len(checked)==1 else None
        require(current()==c.before,"对齐方式原值不符")
        w.post(buttons[TEXT_OPTIONS[c.field].index(c.after)],wc.BM_CLICK,0,0)
        gt.pause_until(lambda:current()==c.after,2,interval=.04)
    else:
        combo=gt.child(panel,"ComboBox",24376 if c.field=="字号" else 8558)
        require(gt.readtext(combo)==c.before and gui.IsWindowEnabled(combo),"字体或字号原值不符")
        idx=gui.SendMessage(combo,wc.CB_FINDSTRINGEXACT,-1,c.after)
        require(idx>=0 and gui.SendMessage(combo,wc.CB_SETCURSEL,idx,0)==idx,"无此字体或字号")
        w.send_command(gui.GetParent(combo),win32api.MAKELONG(gui.GetDlgCtrlID(combo),wc.CBN_SELCHANGE),combo)
        require(gt.readtext(combo)==c.after,"字体字号选择失败")
    notify_text(w,panel)


def font_restore_plan(before, after, rows, changes):
    """Only undo Designer's automatic HQ flags for explicitly edited references."""
    import native_gt
    allowed={}
    for c in changes:
        if c.field=="字体" and changed(c):
            _,group,number=target(rows[c.screen],c)
            allowed.setdefault("C"+str(int(group)),set()).add((int(number),c.after[:2]))
    restore={}
    for key,ids in allowed.items():
        require(key in before["tables"] and key in after["tables"],"字体关联组缺失")
        original=before["tables"][key]
        a,_,numbers=native_gt.parse(key[1:],original)
        b,_,other=native_gt.parse(key[1:],after["tables"][key])
        if a==b:
            continue
        require(numbers==other and a[:6]==b[:6],"共享注释结构变化")
        for number,size in ids:
            require(number in numbers,"字体注释号未定位")
            i=numbers[number]
            for j,label in enumerate(a[5]):
                if label in (f"[{size}dot HQ Gothic]",f"[{size}dot HQ Mincho]"):
                    require(a[i][j] in ("0","1") and b[i][j] in ("0","1"),"字形标志异常")
                    b[i][j]=a[i][j]
        require(a==b,"检测到字形以外的共享变化")
        restore[key]=original
    native_gt.verify(after,restore,before)
    return restore
