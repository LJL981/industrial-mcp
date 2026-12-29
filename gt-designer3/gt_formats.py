"""Explicit GTY data/display formats. Only new objects in the private editor job."""
import ctypes
import time
from gt_checks import require

DATA={"int16":"有符号BIN16","REAL":"实数(32位)"}
DISPLAY={"int16":"有符号10进制数","REAL":"实数"}


def supported(item):
    n=item.number_spec
    if not n:
        return True
    if n.input_configuration:
        from gt_numeric_input import supported as input_supported
        return input_supported(item)
    if (item.kind!="数值显示" or item.string_spec or n.word_order or n.minimum is not None or
            n.maximum is not None or any(getattr(n,key) is not None for key in
            ("enabled_bit","complete_bit","ack_bit","cancel_bit","completion_source","timeout_ms"))):
        return False
    return ((n.format=="int16" and n.decimals is None) or
            (n.format=="REAL" and n.display_only and n.decimals in (0,2)))


def expected(item):
    n=item.number_spec
    require(n and supported(item),"未适配的数值显示格式")
    fields={"数据格式":DATA[n.format],"显示格式":DISPLAY[n.format]}
    if n.decimals is not None:
        fields["小数位数"]=str(n.decimals)
    if n.input_configuration:
        fields.update({"显示/动作触发类型":"ON中","显示/动作触发软元件":n.enabled_bit,
                       "显示/隐藏":"无","偏置功能":"无","运算/脚本":"无"})
    return fields


def readback(item,fields):
    required=expected(item)
    require(all(fields.get(k)==v for k,v in required.items()),
            "数值显示的数据格式、显示格式或小数位不符")
    return required


def _focus(w,h):
    import layout_gt as gt
    from gt_background import _ThreadInfo
    info=_ThreadInfo()
    info.size=ctypes.sizeof(info)
    tid=gt.win32process.GetWindowThreadProcessId(h)[0]
    require(ctypes.windll.user32.GetGUIThreadInfo(tid,ctypes.byref(info)) and info.focus,
            "未取得私有属性表焦点")
    gt.check_editor_window(info.focus,w.pid)
    return info.focus


def _key(w,h,key):
    import layout_gt as gt
    code=(ctypes.windll.user32.MapVirtualKeyW(key,0)<<16)|1
    w.post(h,gt.wc.WM_KEYDOWN,key,code)
    w.post(h,gt.wc.WM_KEYUP,key,code|0xc0000000)
    time.sleep(.28)


def _device_field(label):
    return label.endswith("软元件...") or label in ("控制软元件","触发软元件")


class Grid:
    def __init__(self,w):
        import layout_gt as gt
        gt.require_private(clipboard=True)
        self.w=w
        w.guard()
        self.h=gt.only(gt.children(gt.child(w.h,'XTPPropertyGrid',4249),'ListBox'))
        gt.check_editor_window(self.h,w.pid)
        require(gt.shown(self.h),"未找到原厂属性表")

    def value(self,j):
        import layout_gt as gt
        from gt_page_editor import _accessible
        gt.check_editor_window(self.h,self.w.pid)
        count=gt.gui.SendMessage(self.h,gt.wc.LB_GETCOUNT,0,0)
        require(0<=j<count<=100,"属性表行号越界")
        return self._cell(_accessible(self.h),j)

    @staticmethod
    def _cell(a,j):
        import pythoncom
        obj=a.Invoke(-5002,0,pythoncom.DISPATCH_PROPERTYGET,True,j+1)
        return tuple(obj.Invoke(t,0,pythoncom.DISPATCH_PROPERTYGET,True,0) for t in (-5003,-5004))

    def read_fields(self,indices):
        """Read just the named indices in one accessibility snapshot. Never cache across changes."""
        import layout_gt as gt
        from gt_page_editor import _accessible
        gt.check_editor_window(self.h,self.w.pid)
        count=lambda:gt.gui.SendMessage(self.h,gt.wc.LB_GETCOUNT,0,0)
        n=count()
        require(0<=n<=100 and indices and all(type(j) is int and 0<=j<100 for j in indices),
                "属性行数或所选字段无效")
        if n<=max(indices):
            return {}
        table=_accessible(self.h)
        values={j:self._cell(table,j) for j in indices}
        return values if count()==n else {}

    def expect(self,expected,context,*,timeout=1.6):
        """An MDI page change can precede property refresh. Only poll. Never repeat the edit."""
        require(expected and all(type(k) is int and 0<=k<100 for k in expected),"缺少原厂属性约束")
        end=time.monotonic()+timeout
        while True:
            actual=self.read_fields(tuple(expected))
            if actual==expected:
                return
            if time.monotonic()>=end:
                diffs=[]
                for idx,(key,value) in expected.items():
                    if actual.get(idx)==(key,value):continue
                    reason="行未就绪" if idx not in actual else "行名不符" if actual[idx][0]!=key else "值不符"
                    diffs.append(f"{idx} {key} {reason}")
                raise ValueError(context+"，"+"、".join(diffs))
            time.sleep(.09)

    def rows(self):
        """Take a bounded snapshot. Expanding a group changes all following row numbers."""
        import layout_gt as gt
        gt.check_editor_window(self.h,self.w.pid)
        n=gt.gui.SendMessage(self.h,gt.wc.LB_GETCOUNT,0,0)
        require(0<n<=100,"原厂属性行数异常")
        from gt_page_editor import _accessible
        table=_accessible(self.h)
        rows=[self._cell(table,j) for j in range(n)]
        require(gt.gui.SendMessage(self.h,gt.wc.LB_GETCOUNT,0,0)==n,"属性表读取期间发生变化")
        return rows

    def expand(self,j,label,*,before=None,nested=False):
        """Open a verified collapsed property group in the private window station."""
        import layout_gt as gt
        before=self.rows() if before is None else before
        require(0<=j<len(before) and before[j]==(label,""),"属性分组不匹配")
        require(self.value(j)==before[j],"展开前属性分组发生变化")
        self.point(j,top=True,expand=True,nested=nested)
        after=self.rows()
        require(len(after)>len(before) and after[:j+1]==before[:j+1] and
                after[j+1+len(after)-len(before):]==before[j+1:],
                f"原厂属性分组 {label} 展开未确认")
        return after

    def group(self,j,label,first):
        """Open a known, non-empty group without an expensive whole-grid enumeration."""
        require(self.value(j)==(label,""),"属性分组不符 "+label)
        if self.value(j+1)[0]!=first:
            self.point(j,top=True,expand=True)
        require(self.value(j+1)[0]==first,"展开属性后首行不符 "+label)

    def select(self,j,label,initial,*,top=False):
        import layout_gt as gt
        require(self.value(j)==(label,initial),f"属性表 {label} 原值不符")
        self.point(j,top=top,device=_device_field(label))
        require(gt.gui.SendMessage(self.h,gt.wc.LB_GETCURSEL,0,0)==j,"原厂属性行未选中")

    def reselect(self):
        """GT rebuilds dependent fields after reselecting the same new control."""
        import layout_gt as gt
        from gt_patch import esc
        w=self.w
        w.guard()
        box=tuple(map(int,gt.geometry(w.h)))
        require(len(box)==4 and min(box[2:])>0,"刷新属性表前没有选中控件")
        esc(w)
        gt.pause_until(lambda:gt.geometry(w.h)==[""]*4,2,interval=.02)
        w.pick(box,100)
        time.sleep(.36)
        require(tuple(map(int,gt.geometry(w.h)))==box,"刷新后选择框不符")
        self.h=Grid(w).h

    def point(self,j,*,top=False,expand=False,nested=False,device=False):
        import layout_gt as gt
        import struct
        ui,c,h=gt.gui,gt.wc,self.h
        gt.check_editor_window(h,self.w.pid)
        ui.SendMessage(h,c.LB_SETTOPINDEX,j if top else max(0,j-3),0)
        time.sleep(.08)
        top=ui.SendMessage(h,c.LB_GETTOPINDEX,0,0)
        buf=ui.PyMakeBuffer(16)
        require(ui.SendMessage(h,c.LB_GETITEMRECT,j,buf)!=-1,"无法读取属性行矩形")
        left,y1,right,y2=struct.unpack("<4i",buf)
        width=ui.GetClientRect(h)[2]
        # GTDDeviceEdit ends before the two device-selection buttons.
        x=(24 if nested else 8) if expand else width*2//3 if device else width-36
        y=(y1+y2)//2
        require(left<=x<right and 0<=y1<y<y2 and y<ui.GetClientRect(h)[3],
                f"属性行不可见，目标 {j}，首行 {top}，行范围 {y1}-{y2}，可见高度 {ui.GetClientRect(h)[3]}")
        for msg,btn in ((512,0),(513,1),(514,0)):
            self.w.post(h,msg,btn,gt.win32api.MAKELONG(x,y))
            time.sleep(.06)
        time.sleep(.2)

    def edit(self,j,label,initial,desired,*,digits=False):
        """Use an in-place editor only after the exact row and original value match."""
        import layout_gt as gt
        ui,c=gt.gui,gt.wc
        self.select(j,label,initial,top=True)
        kinds=("Edit","GTDDeviceEdit") if _device_field(label) else ("Edit",)
        editor=gt.only([h for kind in kinds for h in gt.children(ui.GetParent(self.h),kind)
                        if gt.shown(h) and ui.IsWindowEnabled(h)])
        gt.check_editor_window(editor,self.w.pid)
        require(gt.readtext(editor)==initial and ui.IsWindowEnabled(editor),"属性编辑原值不符")
        for msg,btn in ((513,1),(514,0)):
            self.w.post(editor,msg,btn,gt.win32api.MAKELONG(10,8))
            time.sleep(.07)
        require(_focus(self.w,self.h)==editor,"未取得私有属性焦点")
        ui.SendMessage(editor,c.EM_SETSEL,0,-1)
        # WM_CHAR carries UTF-16 code units, including paired surrogates.
        raw=desired.encode("utf-16-le")
        for start in range(0,len(raw),2):
            char=chr(int.from_bytes(raw[start:start+2],"little"))
            if digits:
                require(char in "0123456789","编号须为数字")
                _key(self.w,editor,ord(char))
            else:
                self.w.post(editor,c.WM_CHAR,ord(char),1)
                time.sleep(.04)
        require(gt.readtext(editor)==desired and _focus(self.w,self.h)==editor,"原厂属性输入不符")
        # The text property accepts embedded line breaks. Commit it by
        # leaving the cell, keeping Enter for single-line page properties.
        _key(self.w,editor,c.VK_TAB if label in ("文本","字符串") else c.VK_RETURN)
        time.sleep(.32)
        require(ui.IsWindowEnabled(self.w.h),"原厂属性提交后出现模态窗口")
        actual=self.value(j)
        require(actual==(label,desired),f"原厂属性提交不符，行 {j}，原值保留={actual==(label,initial)}，"
                f"行名一致={actual[0]==label}，回读长度={len(actual[1] or '')}")

    def choose(self,j,label,initial,desired):
        import layout_gt as gt
        ui,c=gt.gui,gt.wc
        # A newly docked property pane can be only three rows tall.
        self.select(j,label,initial,top=True)
        v=_focus(self.w,self.h)
        require(v!=self.h and ui.GetClassName(v)=="ListBox" and gt.shown(v)
                and ui.GetWindowLong(v,c.GWL_STYLE)&c.LBS_HASSTRINGS,"未确认原厂属性列表")
        n=ui.SendMessage(v,c.LB_GETCOUNT,0,0)
        current=ui.SendMessage(v,c.LB_GETCURSEL,0,0)
        # Text fonts may include the installed system families. Other numeric
        # selectors retain the smaller bound of the validated format lists.
        limit=2048 if label=="字体" else 60
        require(0<=current<n<=limit,f"下拉选项数量或原值不符，行 {j}，选中 {current}，共 {n}")
        def read_choice(idx):
            length=ui.SendMessage(v,c.LB_GETTEXTLEN,idx,0)
            require(0<=length<100,"属性选项长度异常")
            buf=ui.PyMakeBuffer(204)
            size=ui.SendMessage(v,c.LB_GETTEXT,idx,buf)
            require(0<=size<=length,"属性选项读取失败")
            return bytes(buf)[:size*2].decode('utf-16le')
        if label=="字体":
            # Native list search wraps at the end. A second search after the
            # first hit must wrap back to the same, exactly spelled family.
            index=ui.SendMessage(v,c.LB_FINDSTRINGEXACT,-1,desired)
            require(0<=index<n and ui.SendMessage(v,c.LB_FINDSTRINGEXACT,index,desired)==index
                    and read_choice(current)==initial and read_choice(index)==desired,
                    "原厂字体原值或精确字族不符")
        else:
            choices=[read_choice(idx) for idx in range(n)]
            require(choices[current]==initial and choices.count(desired)==1,"属性列表无唯一目标或原值不符")
            index=choices.index(desired)
        ui.SendMessage(v,c.LB_SETCURSEL,index,0)
        require(ui.SendMessage(v,c.LB_GETCURSEL,0,0)==index and _focus(self.w,self.h)==v,
                "属性值未选中")
        _key(self.w,v,c.VK_RETURN)
        require((not ui.IsWindow(v) or not gt.shown(v)) and self.value(j)==(label,desired),
                "属性值未提交")


def _state_fields(grid,group):
    """Resolve the text group's linked OFF label, not the similarly named style group."""
    require(grid.value(group)==("文本",""),"目标控件的文本组不符")
    def open_group(index,name,first,nested=False):
        if grid.value(index+1)[0]!=first:
            require(grid.value(index)==(name,""),"属性分组发生变化")
            grid.point(index,top=True,expand=True,nested=nested)
        require(grid.value(index+1)[0]==first,"无法展开属性分组 "+name)
    open_group(group,"文本","全部...")
    require(grid.value(group+2)==("标签种类","直接标签") and
            grid.value(group+3)==("OFF=ON","有") and grid.value(group+4)==("条件 OFF",""),
            "开关或指示灯必须为直接标签且两状态联动")
    off=group+4
    open_group(off,"条件 OFF","字体",nested=True)
    require(grid.value(off+8)==("字符串","") and grid.value(off+13)==("条件 ON",""),
            "新控件的标签非空或状态顺序变化")
    return off+1,off+8


def linked_label(grid,group,family,text):
    """A linked-state write still requires two independent exported rows."""
    require(family in ("UDP明朝","UD明朝"),"未声明支持的字族")
    font,content=_state_fields(grid,group)
    grid.choose(font,"字体","UDP黑体",family)
    if text:
        grid.edit(content,"字符串","",text)
    require(grid.value(group+3)==("OFF=ON","有") and grid.value(font)==("字体",family)
            and grid.value(content)==("字符串",text),"联动标签或字体未保留")


def switch_grid(grid,target):
    import re
    require(re.fullmatch(r"[BW]-[1-9][0-9]{0,3}",target),"非法切换目标")
    kind="基本" if target.startswith("B-") else "重叠窗口1"
    require(grid.value(1)==("切换目标设置","") and grid.value(2)==("切换画面种类","基本")
            and grid.value(3)==("切换目标指定","固定值") and grid.value(4)==("画面编号","1"),
            "新切换开关的默认目标不符")
    if kind!="基本":
        grid.choose(2,"切换画面种类","基本",kind)
        grid.reselect()
        require(grid.value(2)==("切换画面种类",kind) and grid.value(3)==("切换目标指定","固定值")
                and grid.value(4)==("画面编号","1"),"刷新后窗口切换默认目标不符")
    if target[2:]!="1":
        grid.edit(4,"画面编号","1",target[2:],digits=True)
    require(grid.value(2)==("切换画面种类",kind) and grid.value(3)==("切换目标指定","固定值")
            and grid.value(4)==("画面编号",target[2:]),"切换种类、模式或编号未保留")


_DATA_PROPS={"数值显示":(5,280,"有符号BIN16"),"数值输入":(5,280,"有符号BIN16"),
             "字符串显示":(8,240,"无符号BIN16")}


def _bind_data(grid,item):
    font,_,fmt=_DATA_PROPS[item.kind]
    require(grid.value(2)==("种类",item.kind) and grid.value(3)==("软元件...","")
            and grid.value(4)==("数据格式",fmt) and grid.value(font)==("字体","UD黑体"),
            "新数据控件类型、空地址、格式或字族未确认")
    if item.kind.startswith("字符串"):
        require(grid.value(5)==("显示位数","6") and grid.value(font-1)==("字符代码","系统语言联动"),
                "新字符串控件的默认位数或编码发生变化")
    grid.edit(3,"软元件...","",item.device)
    grid.choose(font,"字体","UD黑体","UD明朝")
    require(grid.value(3)==("软元件...",item.device) and grid.value(4)==("数据格式",fmt)
            and grid.value(font)==("字体","UD明朝"),"新数据控件的地址、格式或字族未保留")


def write_data_grid(w,item,plan):
    """Configure the selected new object without replacing it via the clipboard."""
    import layout_gt as gt
    import pythoncom
    import gt_fresh
    gt.require_private(clipboard=True)
    w.guard()
    page=gt.only([p for p in plan.pages if p.screen==w.screen])
    require(plan.page_creation and plan.model=="GT37**-WX" and w.series==3000 and
            item.kind in _DATA_PROPS and gt_fresh.supports(plan,page,item)
            and gt.active_gt.current_page(w.h)==page.screen+":"+page.title,"新数据控件的工程或画面不匹配")
    time.sleep(.32)
    box=tuple(map(int,gt.geometry(w.h)))
    require(box[2:]==(_DATA_PROPS[item.kind][1],80) and abs(box[0]-item.x)<=1 and abs(box[1]-item.y)<=1,
            "新数据控件未定位")
    pythoncom.CoInitialize()
    try:
        _bind_data(Grid(w),item)
    finally:
        pythoncom.CoUninitialize()
    w.guard()
    require(tuple(map(int,gt.geometry(w.h)))==box,"数据控件选择框发生变化")
    return dict(screen=w.screen,x=item.x,y=item.y,kind=item.kind,before="UD黑体",requested="UD明朝",
                method="new_native_object",writer="data_grid",initial_box=list(box))


def write_switch_grid(w,item,plan):
    import layout_gt as gt
    import pythoncom
    import gt_fresh
    gt.require_private(clipboard=True)
    page=gt.only([p for p in plan.pages if p.screen==w.screen])
    require(plan.page_creation and plan.model=="GT37**-WX" and w.series==3000 and
            item.kind=="画面切换开关" and gt_fresh.supports(plan,page,item)
            and gt.active_gt.current_page(w.h)==page.screen+":"+page.title,"切换开关目标页或工程未确认")
    w.guard()
    time.sleep(.32)
    box=tuple(map(int,gt.geometry(w.h)))
    require(box[2:]==(80,80) and abs(box[0]-item.x)<=1 and abs(box[1]-item.y)<=1,"新切换开关未定位")
    pythoncom.CoInitialize()
    try:
        grid=Grid(w)
        switch_grid(grid,item.target)
        linked_label(grid,12,item.font or plan.font,item.text)
        require(grid.value(4)==("画面编号",item.target[2:]),"标签设置后切换编号变化")
    finally:
        pythoncom.CoUninitialize()
    w.guard()
    require(tuple(map(int,gt.geometry(w.h)))==box,"切换开关选择框已变化")
    return dict(screen=w.screen,x=item.x,y=item.y,kind=item.kind,before="UDP黑体",
                requested=item.font or plan.font,method="new_native_object",writer="switch_grid",
                initial_box=list(box),target=item.target)


def _selected_text_box(values,expected):
    """Mixed-width labels can cause GT to recalculate the width on commit."""
    require(len(values)==4 and all(v.isascii() and v.isdecimal() for v in values),
            "提交文本后无完整选择框")
    box=tuple(map(int,values))
    require(box[:2]==expected[:2] and box[3]==expected[3] and box[2]>0,
            f"文本起点或高度改变，请求 {expected}，实读 {box}")
    return box


def measured_text(plan,item,box,fields=None):
    """GT sizes proportional mixed strings. Never accept a different explicit size."""
    if (not plan.page_creation or plan.series!=3000 or plan.model!="GT37**-WX"
            or item.kind!="文本" or item.width is not None or item.height is not None
            or (item.font or plan.font)!="UDP明朝" or not any(ch.isascii() for ch in item.text)):
        return False
    from gt_builder import gty_text_width
    x,y,width,height=box
    minimum=sum(8 if c.isascii() else 30 for c in item.text)
    if (x,y,height)!=(item.x,item.y,30) or not minimum<=width<=gty_text_width(item.text):
        return False
    if fields is None:
        return True
    return (fields.get("文本(中)")==item.text and fields.get("字体")=="UDP明朝"
            and fields.get("字体大小")=="30" and fields.get("字体宽度/字体大小(宽)")=="100"
            and not fields.get("子记录"))


def _auto_width_pending(plan,item,initial,expected):
    # Grid edits can leave the toolbar showing the original EnterText box
    # until the new text loses selection. Resizing then scales the typeface.
    return (initial[:2]==expected[:2] and initial[3]==expected[3] and
            measured_text(plan,item,expected) and
            (initial[2]==124 or measured_text(plan,item,initial)))


def write_text_grid(w,item,plan):
    """Edit only a newly drawn default on the verified GTY canvas. No cut or paste."""
    import layout_gt as gt
    import pythoncom
    from gt_batch import _wait_rect
    from gt_builder import gty_text_width
    gt.require_private(clipboard=True)
    page=gt.only([p for p in plan.pages if p.screen==w.screen])
    family=item.font or plan.font
    require(plan.series==w.series==3000 and plan.model=="GT37**-WX" and item.kind=="文本" and
            family in ("UD明朝","UDP明朝") and gt.active_gt.current_page(w.h)==page.screen+":"+page.title,
            "新文本属性表的工程、页或字族不匹配")
    w.guard()
    _wait_rect(lambda:gt.geometry(w.h),list(map(str,(item.x,item.y,124,30))),w.screen+" 新文本")
    time.sleep(.35)
    pythoncom.CoInitialize()
    try:
        grid=Grid(w)
        require(grid.value(2)==("文本","EnterText") and grid.value(5)==("字体","UDP黑体")
                and grid.value(6)==("字体大小","30") and grid.value(7)==("字体宽度(%)","100"),
                "新文本原厂默认属性不符")
        grid.choose(5,"字体","UDP黑体",family)
        grid=Grid(w)
        require(grid.value(5)==("字体",family),"新文本字族未改变")
        if item.text!="EnterText":
            grid.edit(2,"文本","EnterText",item.text)
        require(grid.value(2)==("文本",item.text) and grid.value(5)==("字体",family)
                and grid.value(6)==("字体大小","30") and grid.value(7)==("字体宽度(%)","100"),
                "新文本内容、字体或字号未保留")
    finally:
        pythoncom.CoUninitialize()
    w.guard()
    expected=(item.x,item.y,gty_text_width(item.text),30)
    # A label may retain the default width or be auto-sized by the editor.
    # The object must still have the verified origin, height, family and text.
    initial=_selected_text_box(gt.geometry(w.h),expected)
    if _auto_width_pending(plan,item,initial,expected):
        # Preserve GT's own layout. The pre-save table and cold-open table must
        # agree to the pixel, including the font size and width percentage.
        _wait_rect(lambda:gt.geometry(w.h),list(map(str,initial)),w.screen+" 原厂自动定宽文本")
        return
    if expected!=initial:
        from gt_batch import _submit
        from types import SimpleNamespace
        require(gt.geometry(w.h)==list(map(str,initial)),"调整文本宽度前选择已变化")
        _submit(w,gt.fields(w.h),SimpleNamespace(before=initial,after=expected,screen=w.screen,id=item.kind))
    _wait_rect(lambda:gt.geometry(w.h),list(map(str,expected)),w.screen+" 属性表文本")


def window_target(w,item,box):
    """Overlap 1 has its own destination. Confirm that property on the new switch."""
    import pythoncom
    import layout_gt as gt
    from gt_patch import esc
    gt.require_private(clipboard=True)
    require(w.series==3000 and item.kind=="画面切换开关" and item.target.startswith("W-")
            and box[:2]==(item.x,item.y),"窗口切换开关未定位")
    w.pick(box,100)
    time.sleep(.4)
    require(tuple(map(int,gt.geometry(w.h)))==box,"切换开关原厂位置不符")
    pythoncom.CoInitialize()
    try:
        grid=Grid(w)
        require(grid.value(2)==("切换画面种类","重叠窗口1") and grid.value(3)==("切换目标指定","固定值"),
                "原厂切换类型或固定值未确认")
        grid.edit(4,"画面编号","1",item.target[2:],digits=True)
    finally:
        pythoncom.CoUninitialize()
    w.guard()
    esc(w)


def apply(w,item,box):
    import layout_gt as gt
    from gt_patch import esc
    import pythoncom
    require(w.series==3000 and supported(item),"原厂数值格式不支持")
    gt.require_private(clipboard=True)
    w.pick(box,100)
    time.sleep(.35)
    require(tuple(map(int,gt.geometry(w.h)))==box,"数值格式修改前对象位置不符")
    pythoncom.CoInitialize()
    try:
        grid=Grid(w)
        require(grid.value(2)==("种类",item.kind) and grid.value(3)==("软元件...",item.device)
                and grid.value(5)==("字体","UD明朝"),"属性表对象不符")
        grid.choose(4,"数据格式",DATA["int16"],DATA["REAL"])
        grid.choose(10,"显示格式",DISPLAY["int16"],DISPLAY["REAL"])
        if item.number_spec.decimals:
            # Reselect after changing the display type. GT rebuilds the grid
            # (inserts a rounding row). The old editor only changes its text.
            esc(w)
            w.pick(box,100)
            time.sleep(.38)
            grid=Grid(w)
            require(grid.value(3)==("软元件...",item.device) and grid.value(10)==("显示格式","实数")
                    and grid.value(16)==("小数部位数","固定值"),"实数属性尚未刷新")
            grid.select(17,"小数部位数:固定值","0",top=True)
            ui,c=gt.gui,gt.wc
            edit=gt.only([h for h in gt.children(ui.GetParent(grid.h),"Edit") if gt.shown(h)])
            gt.check_editor_window(edit,w.pid)
            require(ui.IsWindowEnabled(edit) and gt.readtext(edit)=="0","小数位原值未知")
            for msg,btn in ((513,1),(514,0)):
                w.post(edit,msg,btn,gt.win32api.MAKELONG(10,8))
                time.sleep(.07)
            require(_focus(w,grid.h)==edit,"小数位编辑框未获得私有焦点")
            digits=str(item.number_spec.decimals)
            ui.SendMessage(edit,c.EM_SETSEL,0,-1)
            _key(w,edit,ord(digits))
            require(gt.readtext(edit)==digits,"小数位未写入")
            _key(w,edit,c.VK_RETURN)
            require(grid.value(17)==("小数部位数:固定值",digits),"小数位提交失败")
    finally:
        pythoncom.CoUninitialize()
    w.guard()
    esc(w)


def character(w,item,*,write=False,selected=False):
    import layout_gt as gt
    import pythoncom
    from gt_blank import object_box
    from gt_patch import esc
    gt.require_private(clipboard=write or selected)
    require(not (selected and write),"批量核对不能写入字符属性")
    require(w.series==3000 and item.kind in ("字符串显示","字符串输入") and item.character_code=="Unicode",
            "仅核对原生新字符串的字符代码")
    digits=item.display_digits or 6
    target=(item.x,item.y,*object_box(item))
    resize=write and digits!=6
    box=(item.x,item.y,(item.width//digits)*6,item.height) if resize else target
    if not selected:
        w.pick(box,100)
        time.sleep(.35)
    require(tuple(map(int,gt.geometry(w.h)))==box,"字符串控件位置不符")
    pythoncom.CoInitialize()
    try:
        grid=Grid(w)
        index=7 if item.kind=="字符串显示" else 9
        props={2:("种类",item.kind),3:("软元件...",item.device),4:("数据格式","无符号BIN16"),
               5:("显示位数","6" if write else str(digits)),index+1:("字体","UD明朝")}
        if not write:
            props[index]=("字符代码",item.character_code)
            if index==9:
                props[8]=("输入字符串终端","空格")
        grid.expect(props,f"{w.screen} {item.kind} ({item.x},{item.y}) 字符串属性表对象或位数不符")
        require(tuple(map(int,gt.geometry(w.h)))==box,"属性刷新期间选择框变化")
        if write:
            grid.choose(index,"字符代码","系统语言联动",item.character_code)
            if resize:
                grid.edit(5,"显示位数","6",str(digits),digits=True)
                esc(w)
                gt.pause_until(lambda:gt.geometry(w.h)==[""]*4,2,interval=.03)
                w.pick(target,100)
                time.sleep(.35)
                grid=Grid(w)
            props[5]=("显示位数",str(digits))
            props[index]=("字符代码",item.character_code)
            if index==9:
                props[8]=("输入字符串终端","空格")
            grid.expect(props,"Unicode 更新后字符代码、终端或位数不符")
        from gt_dynamic import string_evidence
        extra=string_evidence(item)
        if extra:
            grid.group(21,"扩展功能","安全(显示)")
            grid.expect({**props,23:("偏置功能","无"),24:("高位-->低位的顺序显示","无"),
                         25:("汉字圈","中文(简体)")},"字符串的字节顺序、偏置或汉字圈不匹配")
        require(tuple(map(int,gt.geometry(w.h)))==target,"字符串最终选择框不符")
    finally:
        pythoncom.CoUninitialize()
    if not selected:
        esc(w)
    return dict(screen=w.screen,x=item.x,y=item.y,kind=item.kind,device=item.device,
                code=item.character_code,display_digits=digits,protocol_verified=False,
                input_terminator="空格" if index==9 else None,**extra)


def cold_characters(w,plan,changes):
    from gt_page_editor import open_page
    from gt_build_trace import phase
    proof=[]
    for p in plan.pages:
        for idx,i in enumerate(p.items,1):
            if not i.character_code:
                continue
            phase("cold_text",p.screen)
            open_page(w,p.screen)
            try:
                cold=character(w,i)
            except ValueError as exc:
                raise ValueError(f"冷开 {p.screen} 第 {idx} 项 {i.kind} ({i.x},{i.y}) {exc}") from exc
            require(sum(c.get("character_before_save")==cold for c in changes)==1,
                    "字符代码在保存前与冷开不一致")
            proof.append(cold)
    if proof:
        open_page(w,"B-1")
    return proof
