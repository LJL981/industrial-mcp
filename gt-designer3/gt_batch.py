"""GOT2000 and GOT3000 positioning by original object ID on isolated copies."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import os
import json
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from gt_checks import rect, require, check_diff
from gt_identity import index, verify_layout


def _progress(done, total, message):
    journal = os.environ.get('GT_MCP_JOURNAL')
    if journal:
        Path(journal).with_name('progress.json').write_text(
            json.dumps(dict(progress=done,total=total,message=message)),encoding='utf8')


class Placement(BaseModel):
    model_config = ConfigDict(extra='forbid')
    screen: str = Field(pattern=r'^[BW]-[1-9][0-9]{0,4}$')
    id: int = Field(ge=1,le=2147483647,strict=True)
    before: tuple[int,int,int,int]
    after: tuple[int,int,int,int]


def prepare(items, changes, width, height):
    require(1<=len(changes)<=160,'每批需要 1 至 160 项')
    if any(c.screen.startswith('W-') for c in changes):
        require(len({c.screen for c in changes})==1, "窗口修改每批仅限一个窗口，请传窗口实际尺寸")
    catalog = index(items)
    positions = Counter((i['screen'],rect(i['fields'])) for i in items if i['screen'].startswith(('B-','W-')))
    touched = set()
    todo = defaultdict(dict)
    targets = {}
    for c in changes:
        key = c.screen,str(c.id)
        label = f'{c.screen} 对象 {c.id}'
        require(key in catalog and key not in targets and int(c.screen[2:])<=32767,
                f'{label} 不存在或重复')
        require(c.before!=c.after,f'{label} 位置和尺寸未变化')
        for box in (c.before,c.after):
            x,y,w,h = box
            # A right-edge switch may extend one pixel past the panel. Accept
            # that original rectangle only when the destination fits in full.
            right = width + int(box==c.before and catalog[key]['kind']=='画面切换开关')
            require(min(x,y)>=0 and min(w,h)>=2 and x<width and x+w<=right and y+h<=height,
                    f'{label} 超出声明的画面范围')
            require((c.screen,box) not in touched, f'{label} 与本批其他矩形冲突')
            touched.add((c.screen,box))
        current = rect(catalog[key]['fields'])
        require(current in (c.before,c.after), f'{label} 当前矩形 {current} 与计划不一致')
        require(positions[c.screen,current]==1, f'{label} 无法唯一选中')
        targets[key] = c.after
        if current!=c.after:
            require(not positions[c.screen,c.after], f'{label} 目标矩形已占用')
            todo[c.screen][current] = c
    return dict(todo),targets


def _key(window, control, vk, scan):
    import win32con as wc
    window.post(control,wc.WM_KEYDOWN,vk,scan)
    window.post(control,wc.WM_KEYUP,vk,scan|0xc0000000)


def _submit(window, controls, change):
    """Queue one rectangle on the editor's GUI thread, shrinking before moving."""
    import win32con as wc
    import win32gui as gui
    slots = [i for i in range(4) if change.before[i]!=change.after[i]]
    slots.sort(key=lambda i:0 if i>=2 and change.after[i]<change.before[i] else 1)
    require(all(gui.IsWindowEnabled(controls[i]) for i in slots),
            f'{change.screen} 对象 {change.id} 坐标栏不可用')
    for i in slots:
        control = controls[i]
        window.post(control,wc.WM_LBUTTONDOWN,wc.MK_LBUTTON,0x50005)
        window.post(control,wc.WM_LBUTTONUP,0,0x50005)
        window.post(control,wc.EM_SETSEL,0,-1)
        for digit in str(change.after[i]):
            window.post(control,wc.WM_CHAR,ord(digit),1)
        _key(window,control,wc.VK_RETURN,0x1c0001)


def _wait_rect(read, expected, label, seconds=2):
    """Wait for two matching snapshots. Never replay a partially accepted write."""
    end = time.monotonic()+seconds
    while True:
        observed = read()
        if observed==expected:
            time.sleep(.012)
            observed = read()
            if observed==expected:
                return
        if time.monotonic()>=end:
            raise ValueError(f'{label} 矩形未确认，期望 {expected}，当前 {observed}')
        time.sleep(.009)


def _edit_page(window, page, pending, rows, readers):
    import win32con as wc
    import win32process
    import layout_gt as gt
    from gt_page_editor import open_page

    view = open_page(window,page,interval=.035)
    controls = gt.fields(window.h)
    thread = win32process.GetWindowThreadProcessId(view)
    require(thread[1]==window.pid and len(set(controls))==4 and
            all(win32process.GetWindowThreadProcessId(c)==thread for c in controls),
            f'{page} 坐标栏不属于副本画布线程')
    remaining = dict(pending)
    order = [rect(row['fields']) for row in rows]
    reads = 0

    def read():
        nonlocal reads
        reads += 1
        # Four read-only WM_GETTEXT requests can be served in one UI wakeup.
        # map preserves x, y, width, height order. All writes stay serialized.
        return tuple(readers.map(gt.readtext,controls))

    def clear():
        _key(window,view,wc.VK_ESCAPE,0x10001)
        _wait_rect(read,('','','',''),page+' 取消选择')

    clear()
    # Export order is only a hint. Do not edit during a multi-Tab jump until
    # the predicted object appears or the queue has had time to drain.
    jump = min(order.index(box) for box in remaining)+1
    first = tuple(map(str,order[jump-1]))
    for _ in range(jump):
        _key(window,view,wc.VK_TAB,0xf0001)
    end = time.monotonic()+min(3,.20+.020*jump)
    current = read()
    while current!=first and time.monotonic()<end:
        time.sleep(.012)
        current = read()

    tabs = jump
    for _ in range(2*len(rows)+2):
        if all(v.isdecimal() for v in current):
            box = tuple(map(int,current))
            if box in remaining:
                change = remaining[box]
                require(window.guard()==view, f'{page} 画布变化')
                confirmed = read()
                if confirmed!=current:
                    current = confirmed
                    continue
                _submit(window,controls,change)
                current = tuple(map(str,change.after))
                _wait_rect(read,current,f'{page} 对象 {change.id}')
                del remaining[box]
                if not remaining:
                    clear()
                    return dict(tabs=tabs,snapshots=reads)
        _key(window,view,wc.VK_TAB,0xf0001)
        tabs += 1
        end = time.monotonic()+.24
        previous = current
        while True:
            time.sleep(.012)
            current = read()
            if current!=previous or time.monotonic()>=end:
                break
    raise ValueError(f'{page} 定位未确认，未处理编号 {[c.id for c in remaining.values()]}')


def verify_window(window, page, width, height, work):
    from gt_display import read_display
    from gt_patch import capture
    from PIL import Image
    home = window.screen
    panel = read_display(window).get("logical_resolution")
    require(home.startswith("B-") and panel, "无法核验窗口预览比例")
    folder = Path(work)/"window_size"
    capture(window,[home,page],folder)
    with Image.open(folder/(home+".png")) as ref, Image.open(folder/(page+".png")) as image:
        require(ref.width*panel[1]==ref.height*panel[0] and
                all(abs(a*panel[0]-b*ref.width)<panel[0] for a,b in zip(image.size,(width,height))),
                "窗口声明尺寸与原厂预览比例不符")
    return folder


def _layout_evidence(dest, pages, before, after):
    """Stage only the final native reports and the requested pages, never intermediate exports."""
    from gt_fast import write
    from PIL import Image

    sizes = {}
    dest.mkdir()
    for stage, previews, (objects, check, images) in (
            ("before", "before_preview", before), ("after", "preview", after)):
        report_dir = dest / stage
        report_dir.mkdir()
        write(report_dir / "objects.csv", objects.read_bytes())
        write(report_dir / "check.csv", check.read_bytes())
        image_dir = dest / previews
        image_dir.mkdir()
        for page in pages:
            png = images / (page + ".png")
            with Image.open(png) as image:
                require(image.format == "PNG" and image.size == sizes.setdefault(page, image.size),
                        f"{page} 原厂截图格式或前后尺寸不一致")
                image.verify()
            write(image_dir / png.name, png.read_bytes())


def apply_layout(source, output, changes, width, height, expected_sha256, previews=False):
    import pythoncom
    from gt_background import require_private
    from gt_fast import gt, session, reports, write, preserve, digest, Timing, _lock
    from gt_page_editor import open_page

    require_private(clipboard=True)
    timer = Timing()
    bundle = {}
    if previews:
        from gt_patch import capture
        pages = list(dict.fromkeys(c.screen for c in changes))
        require(1 <= len(pages) <= 64, "合并截图每批需 1 至 64 个不同的画面")
        dest = Path(output).resolve()
        require(not dest.suffix and not dest.exists() and dest.parent.is_dir(), "请指定新的无扩展名目录")
        project = "project" + Path(source).suffix.upper()
        path,data,target = gt._ready(source,dest/project,'')
        bundle.update(project=project, screens=pages)
    else:
        path,data,dest = gt._ready(source,output,'')
        target = dest
    sha = digest(data)
    series=gt.editor(path)[0]
    require(series in (2000,3000) and sha==expected_sha256.lower(),
            '需要匹配预期 SHA-256 的 GTX 或 GTY')
    if series==3000:
        require(all(c.screen.startswith("B-") for c in changes),"GTY 批量布局仅适配基本画面")
    with _lock, TemporaryDirectory(ignore_cleanup_errors=True) as work:
        temp = Path(work)/('G3'+uuid4().hex[:8]+path.suffix.upper())
        write(temp,data)
        with preserve(temp):
            total = len(changes)+2
            _progress(0,total,'原厂导出与修改前检查')
            with session(temp,'') as window:
                home = window.screen
                from gt_display import read_display
                display=read_display(window)
                if series==3000:
                    require(display.get("logical_resolution")==[width,height],"GTY 画布尺寸与原厂状态栏不符")
                timer.mark('open')
                base,old,original_csv,first = reports(window,Path(work)/'before',timer,'before')
                require(old['errors']==0,'原厂检查存在错误，未修改')
                todo,targets = prepare(base,changes,width,height)
                if changes[0].screen.startswith("W-"):
                    # Window-size verification already captures this exact page.
                    original_images = verify_window(window, changes[0].screen, width, height, work)
                elif previews:
                    original_images = Path(work)/'before_preview'
                    capture(window,pages,original_images)
                if previews:
                    timer.mark('before_preview')
                durations,stats = {},{}
                done = len(changes)-sum(map(len,todo.values()))+1
                pythoncom.CoInitialize()
                try:
                    with ThreadPoolExecutor(max_workers=4,initializer=require_private) as readers:
                        for name, moves in todo.items():
                            _progress(done,total,f'正在调整 {name}，共 {len(moves)} 个控件')
                            start = time.perf_counter()
                            stats[name] = _edit_page(window,name,moves,[i for i in base if i['screen']==name],readers)
                            durations[name] = round(time.perf_counter()-start,3)
                            done += len(moves)
                    open_page(window,home,interval=.035)
                finally:
                    pythoncom.CoUninitialize()
                timer.mark('layout')
                if todo:
                    window.save()
                timer.mark('save')
            _progress(total-1,total,'关闭重开，核对全部画面')
            saved = temp.read_bytes() if previews else None
            with session(temp,home) as window:
                timer.mark('cold_reopen')
                after,new,updated_csv,second = reports(window,Path(work)/'after',timer,'after')
                verified = verify_layout(base,after,targets)
                diff = check_diff(first,second)
                require(new['errors']==0 and not diff['added'], f"新增检查项，未发布 {diff['added'][:3]}")
                if previews:
                    updated_images = Path(work)/'preview'
                    capture(window,pages,updated_images)
                    timer.mark('preview')
        updated = temp.read_bytes()
        require(path.read_bytes()==data and (not todo or data!=updated),'源文件变化或副本未保存')
        if previews:
            require(updated==saved, "冷重开或截图期间副本发生变化")
            _layout_evidence(dest, pages, (original_csv, first, original_images),
                             (updated_csv, second, updated_images))
        write(target,updated)
        timer.mark('verify_output')
        edited = sum(map(len,todo.values()))
        return dict(series=series,display=display,output=str(dest),source_sha256=sha,sha256=digest(updated),startup_screen=home,
                    before=old,after=new,edited=edited,already_applied=len(targets)-edited,
                    verified=verified,checks=diff,opens=2,saves=int(bool(todo)),cold_reopen=True,
                    page_seconds=durations,page_stats=stats,**bundle,**timer.report(),
                    note='仅核验导出属性和计划矩形。调用尺寸差异单列，触摸范围、脚本、联锁和现场行为仍需复核。')
