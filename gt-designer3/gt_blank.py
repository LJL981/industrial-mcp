"""Build on an explicit, empty GOT3000 screen set. Never clear a caller's project."""
from pathlib import Path
import hashlib
import re

from pydantic import BaseModel, ConfigDict, Field

from gt_checks import require

_LIMIT = 64 * 1024 * 1024


class EmptyTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    path: str = Field(min_length=1,max_length=4096)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def read(spec):
    try:
        return _read(spec)
    except OSError as exc:
        raise ValueError("无法读取模板，请检查本地路径和权限") from exc


def _read(spec):
    path = Path(spec.path)
    require(path.is_absolute() and not path.drive.startswith("\\\\") and ".." not in path.parts and
            path.suffix.lower()==".gty" and ":" not in str(path)[2:] and
            not any(p.is_junction() or p.is_symlink() for p in (path,*path.parents))
            and path.is_file() and 0 < path.stat().st_size <= _LIMIT,
            "空白模板须为本地普通 GTY 文件（不超过 64 MiB）")
    with path.open("rb") as f:
        data = f.read(_LIMIT+1)
    require(0 < len(data) <= _LIMIT and hashlib.sha256(data).hexdigest()==spec.sha256,
            "模板文件大小或 SHA256 不符")
    return data


def data_format(item):
    if item.kind.startswith("数值"):
        return "有符号BIN16"
    if item.kind.startswith("字符串"):
        return "无符号BIN16"


def object_box(item):
    if item.kind=="文本":
        from gt_builder import gty_text_width
        return gty_text_width(item.text),30
    if item.width is not None:
        return item.width,item.height
    if item.number_spec and item.number_spec.format=="REAL" and item.number_spec.decimals==2:
        return 400,80
    width=280 if item.kind.startswith("数值") else 240 if item.kind.startswith("字符串") else 80
    return width,80


def supported_item(plan,page,item):
    from gt_fresh import supports
    if plan.page_creation:
        from gt_reference_controls import KINDS,gaps
        if item.kind in KINDS:
            return not gaps(plan,item)
    return ((item.kind=="文本" and (item.font or plan.font)=="UDP明朝")
            or supports(plan,page,item))


class UnsupportedPageItem(ValueError):
    """Identify an unsupported adapter without hiding an unrelated screen's diagnostics."""
    def __init__(self,page,index,item):
        super().__init__(f"{page.screen} {item.kind} ({item.x},{item.y}) 超出空页构建范围，逐项见 native_limits")
        self.location=dict(screen=page.screen,item=index,kind=item.kind,x=item.x,y=item.y,
                           code="unsupported_empty_page_control")


def validate_contents(plan):
    require(plan.series==3000 and plan.model in ("GT37**-X","GT37**-WX") and plan.plc=="iQ-F",
            "空页模板限 GT37**-X / WX 和 iQ-F")
    require(plan.pages and not (plan.groups or plan.got_ip or plan.edits or
            plan.native_copy or plan.checkpoint_pages), "空页构建需要完整清单，不支持注释组、编辑、复制或恢复")
    for page in plan.pages:
        require(len(page.title.encode("utf-16le"))<=48,"标题超过 24 个 UTF-16 单元")
        if page.screen.startswith("W-"):
            require(page.width and page.height,"模板窗口须明确指定原厂尺寸")
        for index,i in enumerate(page.items,1):
            if not supported_item(plan,page,i):
                raise UnsupportedPageItem(page,index,i)
            if i.width is None and i.kind!="文本":
                width,height=object_box(i)
                require(i.x+width<=(page.width or plan.width) and i.y+height<=(page.height or plan.height),
                        f"{page.screen} {i.kind} 默认尺寸越界")


def validate(plan):
    validate_contents(plan)
    read(plan.empty_template)


def screen_table(rows):
    require(len(rows)>=5 and len(set(rows[4]))==len(rows[4]), "原厂画面表头缺失或重复")
    require(rows[2]==["搜索范围:全部画面"],"画面表必须覆盖全部画面")
    cols = rows[4]
    require(all(k in cols for k in ("种类","画面","标题")), "原厂画面表字段不全")
    found = {}
    for r in rows[5:]:
        if not any(r):
            continue
        require(len(r)==len(cols),"原厂画面表行不完整")
        d = dict(zip(cols,r))
        k = d["画面"]
        require(k not in found and re.fullmatch(r"[BW]-[1-9][0-9]{0,3}",k),
                "画面重复或存在未声明的画面种类")
        require(d["种类"]==("基本画面" if k.startswith("B-") else "窗口画面"),"编号与画面种类不符")
        found[k]=d["标题"]
    return found


def check_screens(plan, rows):
    found = screen_table(rows)
    expected = {p.screen:p.title for p in plan.pages}
    require(found==expected and len(expected)==len(plan.pages),
            f"模板画面编号或标题不匹配，期望 {list(expected)[:32]}，实际 {list(found)[:32]}")
    return found


def compare_screens(plan, rows):
    found = screen_table(rows)
    expected = {p.screen:p.title for p in plan.pages} or {"B-1":""}
    require(len(expected)==(len(plan.pages) or 1),"清单画面号重复")
    return dict(scope="screen_numbers_types_titles_only",native_check=False,delivery_ready=False,
                matched=expected==found,missing=sorted(expected.keys()-found.keys()),
                extra=sorted(found.keys()-expected.keys()),
                titles=[dict(screen=k,expected=title,actual=found[k]) for k,title in expected.items()
                        if k in found and title!=found[k]],
                sizes_verified=False,object_count_verified=False)


def inventory(w, plan, file):
    import layout_gt as gt
    from gt_display import read_display
    from gt_native87 import window_sizes
    from gt_page_editor import open_page

    w.guard()
    model=read_display(w)
    require(model.get("model")==plan.model and model.get("logical_resolution")==[plan.width,plan.height],
            "空白模板的机型或逻辑分辨率不符")
    rows,_=gt._export_open(w,file,"screens",3000,batch=True)
    pages=check_screens(plan,rows)
    # Check the native screen tree as well as the active canvas for every page.
    tree=gt.child(w.h,"SysTreeView32",1008)
    gt.check_editor_window(tree,w.pid)
    import pythoncom
    from gt_page_editor import _select
    pythoncom.CoInitialize()
    try:
        for screen in pages:
            require(_select(tree,screen)==screen,"画面树未确认")
        _select(tree,"B-1")
    finally:
        pythoncom.CoUninitialize()
    for screen,title in pages.items():
        open_page(w,screen)
        require(gt.active_gt.current_page(w.h)==screen+":"+title,"活动画面或标题不符")
    open_page(w,"B-1")
    sizes=window_sizes(w,plan)
    return dict(pages=pages,tree_verified=True,active_pages_verified=True,window_sizes=sizes,
                display=model)


def object_count(w):
    """The browser can report zero even when exporting an empty CSV is unavailable."""
    import layout_gt as gt
    w.guard()
    cp=gt.browser_controls(w)
    require(cp and gt.shown(cp[1004]),"空白模板检查缺少原厂数据浏览器")
    for hwnd in cp.values():
        gt.check_editor_window(hwnd,w.pid)
    previous=gt.profile(w,cp,"MCP_All",batch=True)
    try:
        def unfiltered():
            return (gt.readtext(cp[1012])=="全部画面" and not gt.readtext(cp[1003])
                    and gt.readtext(gt.gui.GetDlgItem(gt.gui.GetParent(cp[1004]),24998))=="MCP_All")
        require(unfiltered() and gt.gui.IsWindowEnabled(cp[1004]),"原厂对象统计存在筛选或尚未就绪")
        ok,_=gt.gui.SendMessageTimeout(cp[1004],gt.wc.BM_CLICK,0,0,gt.wc.SMTO_ABORTIFHUNG,40000)
        require(ok,"原厂对象统计未完成")
        last=None
        def stable():
            nonlocal last
            v=gt.readtext(cp[1008])
            ready=(v.isdecimal() and v==last and gt.gui.IsWindowEnabled(cp[1004])
                   and gt.gui.IsWindowEnabled(w.h))
            last=v
            return ready
        gt.pause_until(stable,10,interval=.08)
        require(unfiltered(),"原厂对象统计筛选发生变化")
        w.guard()
        return int(last)
    finally:
        if previous and gt.gui.IsWindowEnabled(w.h):
            gt.profile(w,cp,previous,batch=True)


def zero_objects(w):
    require(object_count(w)==0,"模板已有对象或筛选发生变化，未写入")
    return 0


def start(plan, tmp):
    import layout_gt as gt
    from gt_fast import write
    from gt_native87 import communication
    from gt_builder import PLC
    gt.require_private(clipboard=True)
    write(tmp,read(plan.empty_template))
    w=gt.open_private(tmp,"B-1",report_ready=True)
    result=inventory(w,plan,tmp.with_suffix(".screens.csv"))
    result["initial_objects"]=zero_objects(w)
    link=communication(w)
    require(link.get("plc")==PLC[plan.plc] and link.get("interface")=="以太网",
            "模板的 PLC 类型或接口不匹配")
    result.update(source_sha256=plan.empty_template.sha256,created_pages=False,
                  scope="existing_pages_and_exported_objects",other_settings_verified=False)
    return w,result
