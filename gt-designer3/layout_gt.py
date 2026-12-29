"""Chinese GT Designer3 coordinate toolbar adapter. Only target a verified copy."""
from contextlib import contextmanager
from pathlib import Path
import time
import ctypes
import win32api
import win32gui as gui
import win32con as wc
import win32process
import active_gt
from gt_background import EditorStartTimeout, IsolationError, require_private, start_editor, check_editor_window
import re
from native_gt import APP

MELSOFT=APP.parent.parent
EDITORS={1000:(MELSOFT/'GTD3/GTD3.exe',(1,410,0,1)),
         2000:(APP/'GTD3_2000.exe',(1,410,0,3)),
         3000:(MELSOFT/'GTD3_3000/App/GTD3_3000.exe',(1,411,0,0))}


def editor(path):
    series=active_gt.SERIES.get(Path(path).suffix.lower())
    if series is None:raise ValueError('仅支持单文件 GTW、GTX 或 GTY')
    exe,expected=EDITORS[series]
    info=win32api.GetFileVersionInfo(str(exe),'\\')
    version=tuple(n for k in ('FileVersionMS','FileVersionLS') for n in divmod(info[k],65536))
    if version!=expected:raise ValueError(f'未适配 GOT{series} 文件版本 {version}')
    return series,exe


def shown(hwnd):
    # IsWindowVisible can be false for every window on a non-interactive station.
    # Still exclude hidden tabs by checking WS_VISIBLE along the child chain.
    for _ in range(64):
        style=gui.GetWindowLong(hwnd,wc.GWL_STYLE)
        if not style & wc.WS_VISIBLE:return False
        if not style & wc.WS_CHILD:return True
        hwnd=gui.GetParent(hwnd)
        if not hwnd:return False
    return False


def children(hwnd,cls):
    result=[]
    def inspect(h,_):
        if gui.GetClassName(h)==cls and shown(h):
            result.append(h)
        return True
    gui.EnumChildWindows(hwnd,inspect,None)
    return result


def only(values):
    if len(values)!=1:
        raise RuntimeError('无法唯一定位编辑器控件')
    return values[0]


def readtext(hwnd, capacity=128):
    b=ctypes.create_unicode_buffer(capacity)
    n=ctypes.c_size_t()
    if not ctypes.windll.user32.SendMessageTimeoutW(hwnd,wc.WM_GETTEXT,len(b),b,2,2000,ctypes.byref(n)):
        raise RuntimeError('编辑器读取超时')
    return b.value


def fields(hwnd):
    toolbar=only([h for h in children(hwnd,'XTPToolBar') if gui.GetWindowText(h)=='坐标·尺寸'])
    edits=sorted(children(toolbar,'RICHEDIT50W')+children(toolbar,'RichEdit20W'),key=lambda h:gui.GetWindowRect(h)[0])
    if len(edits)!=4:raise RuntimeError('未显示坐标工具栏')
    return edits


def geometry(hwnd):
    return [readtext(h) for h in fields(hwnd)]


def main_window(pid, *, pending=False):
    matches=[]
    def check(hwnd,_):
        if win32process.GetWindowThreadProcessId(hwnd)[1]==pid and active_gt.TITLE.match(gui.GetWindowText(hwnd)):
            matches.append(hwnd)
        return True
    gui.EnumWindows(check,None)
    if pending and not matches:
        return None
    hwnd=only(matches)
    check_editor_window(hwnd,pid)
    return hwnd


def canvas(hwnd,screen):
    mdi=only(children(hwnd,'MDIClient'))
    frame=gui.SendMessage(mdi,wc.WM_MDIGETACTIVE,0,0)
    if not frame or not gui.GetWindowText(frame).startswith(screen+':'):
        raise ValueError('测试副本当前画面不匹配')
    return only(children(frame,'AfxFrameOrView140u')+children(frame,'AfxFrameOrView90u'))


def pause_until(check,seconds=4,*,interval=.12,start_phase=None):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        v=check()
        if v:return v
        time.sleep(interval)
    if start_phase:
        raise EditorStartTimeout(start_phase)
    raise RuntimeError('未收到编辑器预期反馈')


def thumbnail_prompt(pid, main, update=False):
    """Acknowledge only the verified Chinese thumbnail question on this worker."""
    require_private()
    panel=dialog(pid,"MELSOFT GT Designer3 (GOT3000)")
    if not panel or gui.IsWindowEnabled(main) or not gui.IsWindowEnabled(panel):
        return False
    if win32process.GetWindowThreadProcessId(main)[1]!=pid:
        raise RuntimeError("保存窗口进程不符")
    labels=[readtext(c).splitlines()[0] for c in children(panel,"Static")
            if gui.GetDlgCtrlID(c)==21577 and readtext(c)]
    if labels!=["更新引用创建功能中显示的缩略图信息吗？"]:
        raise RuntimeError("保存遇到未识别的原厂对话框，未确认")
    button=child(panel,"Button",6 if update else 7)
    if not gui.IsWindowEnabled(button) or not readtext(button).startswith("是" if update else "否"):
        raise RuntimeError("缩略图按钮不匹配")
    gui.PostMessage(button,wc.BM_CLICK,0,0)
    pause_until(lambda:not gui.IsWindow(panel),12)
    return True


def _wait_saved(path, old, window=None):
    """Require the new non-empty file to settle before checking ownership again."""
    last=None
    handled=False
    def stable():
        nonlocal last,handled
        if window and not gui.IsWindowEnabled(window.h):
            if not handled:
                handled=thumbnail_prompt(window.pid,window.h)
            return False
        try:
            st=path.stat()
        except FileNotFoundError:
            last=None
            return False
        current=(st.st_mtime_ns,st.st_size)
        ready=current==last and st.st_mtime_ns!=old and st.st_size>0
        last=current
        return ready
    pause_until(stable,20,interval=.09)


class EditWindow:
    def __init__(self,copy_path,pid,screen,process=None):
        self.path=Path(copy_path).resolve(strict=True)
        self.pid=pid
        self.h=main_window(pid)
        self.screen=screen
        self.series=active_gt.SERIES[self.path.suffix.lower()]
        self.process=process
        self.guard()

    def guard(self):
        require_private()
        # GOT1000 releases GTW after extracting it. Only trust our own live process
        # launched with the unique working filename, never attach via a title alone.
        if self.series==1000:
            owned=(self.process is not None and self.process.pid==self.pid and self.process.poll() is None
                   and Path(self.process.args[1])==self.path and re.fullmatch(r'G3[0-9a-f]{8,12}',self.path.stem))
        else:
            owned=self.pid in active_gt.owners(self.path)
        if (not owned or not gui.IsWindowEnabled(self.h) or self.h!=main_window(self.pid)
                or not active_gt.title_matches(gui.GetWindowText(self.h),self.path)):
            raise RuntimeError('副本文件锁、窗口或模式校验失败')
        return canvas(self.h,self.screen)

    def post(self,target,msg,a,b):
        if win32process.GetWindowThreadProcessId(target)[1]!=self.pid:
            raise RuntimeError('编辑器进程不匹配')
        gui.PostMessage(target,msg,a,b)

    def send_command(self,target,command,control=0):
        """Wait for a non-modal command's handler, never send across editor PIDs."""
        require_private()
        if any(h and win32process.GetWindowThreadProcessId(h)[1]!=self.pid for h in (target,control)):
            raise RuntimeError('编辑器进程不匹配')
        ok,_=gui.SendMessageTimeout(target,wc.WM_COMMAND,command,control,wc.SMTO_ABORTIFHUNG,10000)
        if not ok:
            raise RuntimeError('未确认编辑器命令完成')

    def pick(self,rect,zoom,*,readers=None,slow=False):
        view=self.guard()
        x,y,w,h=rect
        point=(round((x+w/2+18)*zoom/100),round((y+h/2+18)*zoom/100))
        if any(a<=0 or a>=b for a,b in zip(point,gui.GetClientRect(view)[2:])):
            raise ValueError('控件在当前画布视口外')
        require_private()
        if self.guard()!=view:
            raise RuntimeError('目标画布已变化')
        expected = tuple(map(str,rect))
        controls = fields(self.h)
        if readers is not None:
            owner=win32process.GetWindowThreadProcessId(view)
            if (owner[1]!=self.pid or len(set(controls))!=4 or
                any(win32process.GetWindowThreadProcessId(h)!=owner for h in controls)):
                raise RuntimeError('画布与坐标栏所属线程不一致')
        def selected():
            if readers is not None:
                return tuple(readers.map(readtext,controls))
            return tuple(readtext(h) for h in controls)
        # Designer checks the global pointer for mouse hit testing. Its native
        # Tab traversal operates on the target canvas even without input focus.
        seen = []
        previous = selected()
        if previous == expected:
            return list(previous)
        if self.series==3000:
            # Editing a GTY toolbar field can leave Tab traversal on the field.
            # Return to a confirmed empty selection before searching the canvas.
            from gt_batch import _key
            _key(self,view,wc.VK_ESCAPE,0x10001)
            pause_until(lambda:selected()==("","","",""),2,interval=.035)
            previous=selected()
        deadline = time.monotonic()+(45 if slow else 18)
        for step in range(512):
            if time.monotonic()>deadline:
                break
            self.post(view,wc.WM_KEYDOWN,wc.VK_TAB,0x000f0001)
            self.post(view,wc.WM_KEYUP,wc.VK_TAB,0xc00f0001)
            end = time.monotonic()+(.44 if slow else .14)
            while True:
                time.sleep(.055 if self.series==3000 else (.038 if slow else .012))
                current = selected()
                if current!=previous or time.monotonic()>end:break
            if current==expected:
                time.sleep(.04)
                if self.guard()==view and selected()==expected:
                    return list(current)
                current = selected()
            seen.append(current)
            if len(seen)>=8 and seen[:4]==seen[-4:] and all(r[0] for r in seen[-4:]):break
            previous = current
        raise ValueError(f'后台遍历未匹配 {rect}，已检查 {len(seen)} 次选择，未使用鼠标')

    def resize(self,before,after,zoom):
        self.pick(before,zoom)
        current=list(before)
        if self.series==1000 and tuple(before[2:])==tuple(after[2:]) and sum(abs(after[i]-before[i]) for i in (0,1))<=128:
            # GTW can leave its coordinate editor in a modal state. For short
            # translations use canvas nudges with readback after every batch.
            for axis,keys in enumerate(((wc.VK_LEFT,wc.VK_RIGHT),(wc.VK_UP,wc.VK_DOWN))):
                delta = after[axis]-current[axis]
                view = self.guard()
                key = keys[int(delta>0)]
                scan = 1 | ((0x100 | win32api.MapVirtualKey(key,0))<<16)
                for _ in range(abs(delta)):
                    self.post(view,wc.WM_KEYDOWN,key,scan)
                    self.post(view,wc.WM_KEYUP,key,scan|0xc0000000)
                current[axis]=after[axis]
                pause_until(lambda:geometry(self.h)==list(map(str,current)),3)
            return self.pick(after,zoom)
        for i,value in enumerate(after):
            if value==current[i]:continue
            self.guard()
            control=fields(self.h)[i]
            if not gui.IsWindowEnabled(control) or geometry(self.h)!=list(map(str,current)):
                raise RuntimeError('对象已改变或坐标不可编辑')
            pos=win32api.MAKELONG(5,5)
            self.post(control,wc.WM_LBUTTONDOWN,wc.MK_LBUTTON,pos)
            self.post(control,wc.WM_LBUTTONUP,0,pos)
            time.sleep(.12)
            self.post(control,wc.EM_SETSEL,0,-1)
            for digit in str(value):
                self.post(control,wc.WM_CHAR,ord(digit),1)
            time.sleep(.12)
            if readtext(control)!=str(value):raise RuntimeError('输入数值未确认')
            self.post(control,wc.WM_KEYDOWN,wc.VK_RETURN,0x1c0001)
            self.post(control,wc.WM_KEYUP,wc.VK_RETURN,0xc01c0001)
            time.sleep(.35)
            current[i]=value
        return self.pick(after,zoom)



    def save(self):
        self.guard()
        old=self.path.stat().st_mtime_ns
        self.post(self.h,wc.WM_COMMAND,0x2D7,0)  # GOT2000 1.410, Satellite accelerator table 1143, Ctrl+S
        try:
            if self.series in (2000,3000):
                _wait_saved(self.path,old,self if self.series==3000 else None)
            else:
                pause_until(lambda:self.path.exists() and self.path.stat().st_mtime_ns!=old,20)
                time.sleep(.6)
        except RuntimeError as exc:
            raise RuntimeError('未收到副本保存确认') from exc
        self.guard()

    def close(self):
        self.guard()
        self.post(self.h,wc.WM_CLOSE,0,0)
        try:
            pause_until(lambda:not gui.IsWindow(self.h),12)
        except RuntimeError as exc:
            h=dialog(self.pid,f'MELSOFT GT Designer3 (GOT{self.series})')
            message=' '.join(readtext(item)[:100] for item in children(h,'Static')[:3]) if h else ''
            raise RuntimeError(f'副本未正常关闭 {message}') from exc
        self.wait_closed()

    def wait_closed(self):
        # Some versions flush Recent File List after the window and file lock are gone.
        if self.process and self.process.pid==self.pid:
            self.process.wait(timeout=20)
        pause_until(lambda:self.pid not in active_gt.owners(self.path),10)



def open_private(path,screen,*,report_ready=False):
    require_private()
    path=Path(path).resolve(strict=True)
    series,exe=editor(path)
    launcher=MELSOFT/'GTD3 Startup/GTD3_Startup.exe' if series==2000 else exe
    if active_gt.owners(path):raise RuntimeError('已在使用测试文件')
    before={item['pid'] for item in active_gt.windows(path.parent)}
    proc=start_editor(launcher,path)
    wait = "file_owner"
    started=time.monotonic()
    polls=0
    idle=None
    recover=None
    def find():
        nonlocal wait,polls,idle,recover
        polls+=1
        pids=[proc.pid] if series!=2000 else [p for p in active_gt.owners(path) if p not in before]
        wait = "file_owner"
        for pid in pids:
            wait = "main_window"
            try:
                h=main_window(pid)
                wait = "project_title"
                if not active_gt.title_matches(gui.GetWindowText(h),path):
                    continue
                wait = "window_enabled"
                if not gui.IsWindowEnabled(h):
                    continue
                wait = "active_page"
                if re.match(r'^[BW]-\d+:',active_gt.current_page(h)):
                    return pid
                if series==3000 and not active_gt.current_page(h) and pid in active_gt.owners(path):
                    if idle is None:
                        idle=time.monotonic()
                    elif time.monotonic()-idle>=1.5:
                        recover=h
                        return pid
                else:
                    idle=None
            except RuntimeError:pass
    try:
        pid=pause_until(find,30,start_phase="window")
    except EditorStartTimeout as exc:
        # Only expose the last unmet condition. Never forward a window title or restart the job.
        raise EditorStartTimeout("window", wait, round((time.monotonic()-started)*1000),polls) from exc
    if recover:
        from gt_page_editor import open_initial
        if pid not in active_gt.owners(path) or not active_gt.title_matches(gui.GetWindowText(recover),path):
            raise RuntimeError("无活动页的副本身份已变化")
        open_initial(pid,recover,screen)
    if report_ready and series==2000:
        # The initial MDI title may precede the docking panes. Wait for the
        # current editor's empty check panel, required by the report workflow.
        def ready():
            h=main_window(pid)
            cp=check_panel(h)
            return (gui.IsWindowEnabled(h) and set(cp)=={24744,24753,24746}
                    and readtext(cp[24746])=='-' and active_gt.current_page(h))
        pause_until(ready,8,interval=.06,start_phase="report_panel")
    elif report_ready and series==3000:
        def ready_3000():
            h=main_window(pid)
            return gui.IsWindowEnabled(h) and active_gt.current_page(h) and len(fields(h))==4
        pause_until(ready_3000,8,interval=.06,start_phase="report_panel")
    else:
        time.sleep(1.2)
    main=main_window(pid)
    if not shown(main):
        gui.ShowWindow(main,wc.SW_SHOWMAXIMIZED)
        time.sleep(.3)
    current=active_gt.current_page(main_window(pid)).partition(':')[0]
    window=EditWindow(path,pid,current,proc)
    if screen and current!=screen:
        window.close()
        raise ValueError(f'启动画面是 {current}，请核对参数 {screen}')
    return window


from pydantic import BaseModel, Field
from native_gt import digest, _lock
from gt_recent import preserve
from uuid import uuid4


class Move(BaseModel):
    before: tuple[int,int,int,int]
    after: tuple[int,int,int,int]


def check_moves(moves,width,height):
    if not moves or len(moves)>40:
        raise ValueError('一次选择 1 至 40 个对象')
    visited=set()
    for m in moves:
        if m.before==m.after or m.before in visited or m.after in visited:
            raise ValueError('坐标重复、无变化或有冲突')
        visited.update([m.before,m.after])
        for x,y,w,h in [m.before,m.after]:
            if min(x,y)<0 or min(w,h)<2 or x+w>width or y+h>height:
                raise ValueError('矩形超出声明的画面尺寸')


def layout_copy(source,output,screen,moves,zoom,width,height):
    if not screen:raise ValueError('坐标编辑必须明确指定目标画面号')
    check_moves(moves,width,height)
    def edit(w):
        for m in moves:w.pick(m.before,zoom)
        for m in moves:w.resize(m.before,m.after,zoom)
        for m in moves:w.pick(m.after,zoom)
    def verify(w):
        return [list(map(int,w.pick(m.after,zoom))) for m in moves]
    output_info=run_editor(source,output,screen,edit,verify)
    output_info['rectangles']=output_info['verified']
    return output_info

def dialog(pid,title):
    matches=[]
    def check(h,_):
        if (win32process.GetWindowThreadProcessId(h)[1]==pid and shown(h)
               and gui.GetClassName(h)=='#32770' and gui.GetWindowText(h)==title):
            matches.append(h)
        return True
    gui.EnumWindows(check,None)
    return matches[0] if len(matches)==1 else None


def child(h,cls,ident):
    found=[]
    def inspect(e,_):
        if gui.GetDlgCtrlID(e)==ident and gui.GetClassName(e)==cls and shown(e):
            found.append(e)
        return True
    gui.EnumChildWindows(h,inspect,None)
    return only(found)


def set_edit(h,value):
    if not gui.IsWindowEnabled(h):raise RuntimeError('字段不可编辑')
    gui.SendMessage(h,wc.WM_SETTEXT,0,str(value))
    # WM_GETTEXT counts UTF-16 units. Leave room for a trailing mismatch and NUL.
    capacity = max(128, len(str(value).encode('utf-16-le'))//2 + 2)
    if readtext(h,capacity)!=str(value):raise RuntimeError('编辑器回读不符')


def fill_screen(pid,n,title):
    h=pause_until(lambda:dialog(pid,'画面的属性') or dialog(pid,'基本画面的属性'))
    if gui.GetWindowText(h)=='画面的属性' and readtext(child(h,'Edit',3647))!='基本画面':
        raise RuntimeError('不是基本画面')
    set_edit(child(h,'Edit',3641),str(n))
    set_edit(child(h,'Edit',3640),title)
    ok=child(h,'Button',1)
    if readtext(ok)!='确定':raise RuntimeError('确认按钮不匹配')
    gui.PostMessage(ok,wc.BM_CLICK,0,0)
    pause_until(lambda:not gui.IsWindow(h))
    time.sleep(.5)
    frame=main_window(pid)
    if active_gt.current_page(frame)!=f'B-{n}:{title}':
        raise RuntimeError('新建画面标题不匹配')


def confirm_dialog(h,yes=True,*,fast=False):
    btn=child(h,'Button',1 if yes else 2)
    if readtext(btn)!=('确定' if yes else '取消') or not gui.IsWindowEnabled(btn):
        raise RuntimeError('对话框按钮不匹配')
    if fast:
        pid=win32process.GetWindowThreadProcessId(h)[1]
        check_editor_window(h,pid)
        require_private()
        gui.PostMessage(gui.GetParent(btn),wc.WM_COMMAND,gui.GetDlgCtrlID(btn),btn)
    else:
        gui.PostMessage(btn,wc.BM_CLICK,0,0)
    try:
        pause_until(lambda:not gui.IsWindow(h),6,interval=.02 if fast else .12)
    except RuntimeError as exc:
        if not fast:raise
        details=[]
        def inspect(handle,_):
            if win32process.GetWindowThreadProcessId(handle)[1]==pid and shown(handle) and gui.GetClassName(handle)=="#32770":
                details.append((gui.GetWindowText(handle),gui.IsWindowEnabled(handle),
                                [gui.GetDlgCtrlID(t) for t in children(handle,"Button")][:8]))
            return True
        gui.EnumWindows(inspect,None)
        raise RuntimeError(f"属性确认未完成，当前对话框 {details[:4]}") from exc
    time.sleep(.055 if fast else .22)


def bit_action(w,rect,zoom,old,new=None):
    w.pick(rect,zoom)
    view=w.guard()
    x,y,width,height=rect
    point=(round((x+width/2+18)*zoom/100),round((y+height/2+18)*zoom/100))
    require_private()
    pos=win32api.MAKELONG(*point)
    w.post(view,wc.WM_LBUTTONDBLCLK,1,pos)
    w.post(view,wc.WM_LBUTTONUP,0,pos)
    if w.series in (1000,3000):
        panel=pause_until(lambda:dialog(w.pid,'位开关'),8)
        dev=child(panel,'Edit',1001) if w.series==1000 else child(panel,'GTDDeviceEdit',2543)
        mode=child(panel,'Button',4551)
        observed=readtext(dev)
        if readtext(mode) not in ('点动','点动(&M)') or gui.SendMessage(mode,wc.BM_GETCHECK,0,0)!=1 or observed!=old:
            confirm_dialog(panel,False)
            raise ValueError(f'点动类型或地址不符，读取到 {observed}')
        if new is not None:set_edit(dev,new)
        confirm_dialog(panel,new is not None)
        w.guard()
        return observed
    panel=pause_until(lambda:dialog(w.pid,'开关'),8)
    edit=child(panel,'Button',7555)
    if not gui.IsWindowEnabled(edit) or '编辑' not in readtext(edit):
        raise ValueError('当前开关无可编辑动作')
    w.post(edit,wc.BM_CLICK,0,0)
    action=pause_until(lambda:dialog(w.pid,'动作(位)'))
    dev=child(action,'GTDDeviceEdit',2709)
    observed=readtext(dev)
    mode=child(action,'Button',4531)
    if readtext(mode)!='点动' or gui.SendMessage(mode,wc.BM_GETCHECK,0,0)!=1 or observed!=old:
        confirm_dialog(action,False)
        confirm_dialog(panel,False)
        raise ValueError(f'点动类型或地址不符，读取到 {observed}')
    if new is not None:
        set_edit(dev,new)
    confirm_dialog(action,new is not None)
    confirm_dialog(panel,new is not None)
    time.sleep(.35)
    w.guard()
    return observed


class BitChange(BaseModel):
    rect: tuple[int,int,int,int]
    old: str=Field(pattern=r'^M[0-9]{1,6}$')
    new: str=Field(pattern=r'^M[0-9]{1,6}$')


def _ready(path,output,screen):
    p=Path(path).resolve(strict=True)
    editor(p)
    if screen and not re.fullmatch(r'[BW]-[0-9]+',screen):
        raise ValueError('启动画面号格式错误')
    if not p.is_file() or not 0<p.stat().st_size<=256*1024**2:
        raise ValueError('需要非空的单文件工程，最大 256 MiB')
    dest=Path(output).resolve()
    if dest.exists() or dest.suffix.lower()!=p.suffix.lower():
        raise ValueError('请提供同扩展名的未使用文件名')
    return p,p.read_bytes(),dest


def run_editor(path,output,screen,edit,verify):
    p,data,dest=_ready(path,output,screen)
    from tempfile import gettempdir
    require_private()
    temp=Path(gettempdir())/('G3'+uuid4().hex[:10]+p.suffix.upper())
    with _lock,preserve(temp):
        with temp.open('xb') as f:f.write(data)
        try:
            window=open_private(temp,screen)
            startup_screen=window.screen
            edit(window)
            window.save()
            window.close()
            reopened=open_private(temp,window.screen)
            try:
                result=verify(reopened)
            finally:
                reopened.close()
            updated=temp.read_bytes()
            if data==updated or p.read_bytes()!=data:
                raise RuntimeError('源文件变化或副本未保存')
            with dest.open("xb") as f:f.write(updated)
        except Exception as exc:
            raise RuntimeError(f'未发布输出。{exc}') from exc
    return dict(output=str(dest),startup_screen=startup_screen,screen=window.screen,cold_reopen=True,verified=result,
                source_sha256=digest(data),sha256=digest(updated),
                note='仅验证列出的编辑器属性，未核验对象 ID、PLC 运行逻辑或现场设备。')


def create_base(path,output,screen,number,title):
    if not (1<=number<=32767 and 0<len(title)<=24) or any(c in title for c in '\t\r\n[]\0'):
        raise ValueError('画面号或标题无效')
    def edit(w):
        w.guard()
        w.post(w.h,wc.WM_COMMAND,0x2e2,0)
        fill_screen(w.pid,number,title)
        w.screen=f'B-{number}'
        w.guard()
    def verify(w):
        if active_gt.current_page(w.h)!=f'B-{number}:{title}':
            raise RuntimeError('重开后画面标题不符')
        return dict(number=number,title=title)
    return run_editor(path,output,screen,edit,verify)


def duplicate(path,output,screen,source,target,zoom,width,height):
    if not screen:raise ValueError('坐标编辑必须明确指定目标画面号')
    check_moves([Move(before=source,after=target)],width,height)
    def edit(w):
        w.pick(source,zoom)
        w.guard()
        w.post(w.h,wc.WM_COMMAND,0x80f9,0)
        time.sleep(.7)
        fresh=tuple(map(int,geometry(w.h)))
        if fresh!=(source[0]+16,source[1]+16,*source[2:]):
            raise RuntimeError('复制后的坐标或尺寸不符合预期')
        if fresh!=tuple(target):w.resize(fresh,target,zoom)
        w.pick(source,zoom)
        w.pick(target,zoom)
    def verify(w):
        return dict(original=w.pick(source,zoom),duplicate=w.pick(target,zoom))
    return run_editor(path,output,screen,edit,verify)


def update_bits(path,output,screen,changes,zoom):
    if not screen:raise ValueError('坐标编辑必须明确指定目标画面号')
    if not 1<=len(changes)<=20 or len(set(c.rect for c in changes))!=len(changes):
        raise ValueError('需 1 至 20 个不同矩形')
    if any(c.old==c.new or min(c.rect)<0 or min(c.rect[2:])<2 or max(c.rect)>8192 for c in changes):
        raise ValueError('地址没有变化或矩形无效')
    def edit(w):
        for c in changes:bit_action(w,c.rect,zoom,c.old,c.new)
        for c in changes:bit_action(w,c.rect,zoom,c.new)
    def verify(w):
        return [dict(rect=c.rect,address=bit_action(w,c.rect,zoom,c.new)) for c in changes]
    return run_editor(path,output,screen,edit,verify)




def check_panel(hwnd):
    containers=[]
    def inspect(h,_):
        if gui.GetClassName(h)=='XTPDockingPaneTabbedContainer' and gui.GetWindowText(h)=='数据检查一览表':
            containers.append(h)
        return True
    gui.EnumChildWindows(hwnd,inspect,None)
    if not containers:return {}
    controls={}
    def collect(h,_):
        ident=gui.GetDlgCtrlID(h)
        if ident in (24744,24753,24746):
            controls[ident]=h
        return True
    gui.EnumChildWindows(only(containers),collect,None)
    return controls


@contextmanager
def _csv_step(kind,stage):
    """Retain the table and step across worker boundaries without copying dialog contents."""
    try:
        yield
    except (OSError,gui.error) as exc:
        code=getattr(exc,'winerror',None) or getattr(exc,'errno',None)
        raise RuntimeError(f'[csv:{kind}:{stage}] Win32 {code}') from exc
    except (RuntimeError,ValueError) as exc:
        raise RuntimeError(f'[csv:{kind}:{stage}] {exc}') from exc


@contextmanager
def _finish_report(cleanup):
    """A pending modal dialog can also block cleanup. Retain the first diagnosis."""
    try:
        yield
    except BaseException as original:
        try:
            cleanup()
        except Exception as secondary:
            original.add_note(f'清理报告窗口时另有异常 {type(secondary).__name__}')
        raise
    else:
        cleanup()


def _popup_windows(pid):
    windows=[]
    def scan(hwnd,_):
        try:
            if (win32process.GetWindowThreadProcessId(hwnd)[1]==pid
                    and gui.GetClassName(hwnd)=='#32768' and shown(hwnd)):
                windows.append(hwnd)
        except gui.error as exc:
            if exc.winerror!=1400:raise  # a transient popup was destroyed
        return True
    gui.EnumWindows(scan,None)
    return windows


def _option_command(w,btn,kind,command):
    """A popup HWND may precede its items and dispatch loop. Poll only, send once."""
    if _popup_windows(w.pid) or dialog(w.pid,'另存为'):
        raise RuntimeError('已有菜单或另存为窗口，停止发送命令')
    pause_until(lambda:gui.IsWindowEnabled(btn),3,interval=.035)
    w.post(btn,wc.BM_CLICK,0,0)
    previous=None
    reason='未显示菜单'
    def ready():
        nonlocal previous,reason
        last,previous=previous,None
        windows=_popup_windows(w.pid)
        if len(windows)!=1:
            reason=f'可见菜单数 {len(windows)}'
            return
        menu=windows[0]
        ok,hm=gui.SendMessageTimeout(menu,0x1e1,0,0,wc.SMTO_ABORTIFHUNG,500)  # MN_GETHMENU
        if not ok or not hm:
            reason='菜单句柄未就绪'
            return
        count=gui.GetMenuItemCount(hm)
        if count<=0:
            reason='菜单项尚未加载'
            return
        if kind=='check':
            if count!=2 or [gui.GetMenuItemID(hm,i) for i in range(2)]!=[24748,24749]:
                reason='检查选项菜单不匹配'
                return
        elif gui.GetMenuItemID(hm,count-1)!=40105:
            reason='数据浏览器导出菜单不匹配'
            return
        if command=='x' and gui.GetMenuState(hm,count-1,wc.MF_BYPOSITION)&(wc.MF_DISABLED|wc.MF_GRAYED):
            reason='导出菜单项不可用'
            return
        previous=(menu,hm,count)
        reason='菜单仍在初始化'
        if previous==last:return menu
    try:
        # The data browser may still be opening its animated menu after
        # two rapid polls. Require the same enabled menu across a longer interval.
        interval=.48 if kind!='check' else .035
        menu=pause_until(ready,4 if kind=='check' else 10,interval=interval)
    except RuntimeError as exc:
        raise RuntimeError(f'选项菜单未就绪，{reason}') from exc
    if kind!='check':
        # Do not depend on a locale-specific menu mnemonic. Select without
        # invoking, then require an enabled highlight on this exact command.
        target=previous
        gui.SendMessageTimeout(menu,0x1e5,target[2]-1,0,wc.SMTO_ABORTIFHUNG,500)  # MN_SELECTITEM
        def selected():
            if ready()!=menu or previous!=target:
                raise RuntimeError("导出菜单在选择期间发生变化")
            flags=gui.GetMenuState(target[1],target[2]-1,wc.MF_BYPOSITION)
            return flags & wc.MF_HILITE and not flags & (wc.MF_DISABLED|wc.MF_GRAYED)
        try:
            pause_until(selected,3,interval=.035)
            time.sleep(.12)
            if not selected():raise RuntimeError("导出菜单高亮未稳定")
        except RuntimeError as exc:
            raise RuntimeError("菜单选择未确认，未发送导出命令") from exc
        w.post(menu,wc.WM_KEYDOWN,wc.VK_RETURN,0x1c0001)
        # Under load Windows may consume Enter while completing an animated
        # popup. Only a still-tracking, unchanged popup can receive its mnemonic.
        # Neither command is sent to the editor frame or to the Save As dialog.
        deadline=time.monotonic()+2.0
        while time.monotonic()<deadline:
            if not gui.IsWindow(menu) or not shown(menu):return
            time.sleep(.06)
        if gui.IsWindow(menu) and shown(menu) and not dialog(w.pid,'另存为') and selected():
            w.post(menu,wc.WM_CHAR,ord(command),1)
    else:
        w.post(menu,wc.WM_CHAR,ord(command),1)


def _csv_controls(h):
    return child(h,'ComboBox',1136),child(h,'Edit',1148),child(h,'Button',1)


def _csv_dialog(pid):
    reason='未打开 CSV 另存为窗口'
    def ready():
        nonlocal reason
        h=dialog(pid,'另存为')
        if not h or not gui.IsWindowEnabled(h):
            reason='未打开可用的 CSV 另存为窗口'
            return
        try:
            combo,edit,ok=_csv_controls(h)
        except RuntimeError:
            reason='另存为控件尚未唯一就绪'
            return
        file_type=readtext(combo)
        if '.csv' not in file_type.lower():
            reason='另存为文件类型未识别为 CSV'
            return
        caption=readtext(ok)
        if not gui.IsWindowEnabled(edit) or '保存' not in caption:
            reason='文件名或保存按钮未就绪'
            return
        return h,combo,edit,ok,file_type,caption
    try:
        return pause_until(ready,10,interval=.035)
    except RuntimeError as exc:
        raise RuntimeError(f'{reason}，可见菜单数 {len(_popup_windows(pid))}') from exc


def save_export(pid,dest,*,kind='objects',batch=False):
    dest=Path(dest).resolve()
    if dest.suffix.lower()!='.csv' or dest.exists():raise ValueError('需要新的 CSV')
    require_private()
    with _csv_step(kind,'save_dialog'):
        h,combo,edit,ok,file_type,caption=_csv_dialog(pid)
    with _csv_step(kind,'save_path'):
        if readtext(edit):raise ValueError('目标路径非空')
        set_edit(edit,str(dest))
    with _csv_step(kind,'save_confirm'):
        pause_until(lambda:gui.IsWindowEnabled(ok),3,interval=.035)
        # The dialog can rebuild controls or restore its previous file name
        # while enabling Save. Recheck the exact destination immediately before the click.
        capacity=max(128,len(str(dest).encode('utf-16-le'))//2+2)
        if (dialog(pid,'另存为')!=h or not gui.IsWindowEnabled(h)
                or _csv_controls(h)!=(combo,edit,ok)
                or any(win32process.GetWindowThreadProcessId(ctrl)[1]!=pid for ctrl in (combo,edit,ok))
                or not gui.IsWindowEnabled(edit) or not gui.IsWindowEnabled(ok)
                or readtext(combo)!=file_type or readtext(ok)!=caption
                or readtext(edit,capacity)!=str(dest) or dest.exists()):
            raise RuntimeError('另存为目标已变化，停止导出')
        gui.PostMessage(ok,wc.BM_CLICK,0,0)
    with _csv_step(kind,'file_ready'):
        pause_until(lambda:not gui.IsWindow(h) and dest.exists() and dest.stat().st_size>0,20,interval=.035)
        if not batch:time.sleep(.35 if kind=='check' else .4)
        _wait_export_closed(dest)


def check_options(w,cp,command):
    require_private()
    with _csv_step('check','settings' if command=='s' else 'menu'):
        btn=gui.GetDlgItem(gui.GetParent(cp[24744]),24745)
        if '选项' not in readtext(btn):raise RuntimeError('检查选项按钮不匹配')
        _option_command(w,btn,'check',command)


def all_screens(w,cp,*,batch=False):
    interval=.035 if batch else .12
    h=pause_until(lambda:dialog(w.pid,'检查项目设置'),interval=interval)
    combo=child(h,'ComboBox',24766)
    gui.SendMessage(combo,wc.CB_SETCURSEL,0,0)
    if batch:
        w.send_command(h,win32api.MAKELONG(24766,wc.CBN_SELCHANGE),combo)
    else:
        w.post(h,wc.WM_COMMAND,win32api.MAKELONG(24766,wc.CBN_SELCHANGE),combo)
        time.sleep(.15)
    if readtext(combo)!='全部画面':
        raise ValueError('检查范围不匹配')
    w.post(child(h,'Button',24763),wc.BM_CLICK,0,0)
    time.sleep(.1)
    if batch:
        ok=child(h,'Button',1)
        if readtext(ok)!='确定' or not gui.IsWindowEnabled(ok):
            raise RuntimeError('对话框按钮不匹配')
        w.post(ok,wc.BM_CLICK,0,0)
        pause_until(lambda:not gui.IsWindow(h) and gui.IsWindowEnabled(w.h)
                    and gui.IsWindowEnabled(cp[24744]),6,interval=interval)
    else:
        confirm_dialog(h)
    w.post(cp[24744],wc.BM_CLICK,0,0)
    def result():
        if readtext(cp[24753])=='全部画面' and '警告' in readtext(cp[24746]):
            return readtext(cp[24746])
    return pause_until(result,30,interval=interval)


def close_after_check(w):
    w.guard()
    w.post(w.h,wc.WM_CLOSE,0,0)
    dismissed=None
    def closed():
        nonlocal dismissed
        if not gui.IsWindow(w.h):return True
        d=dialog(w.pid,f'MELSOFT GT Designer3 (GOT{w.series})')
        if d and d!=dismissed and '保存当前' in readtext(child(d,'Static',24426)) and Path(readtext(child(d,'Edit',6264)))==w.path:
            no=child(d,'Button',7504)
            if '否' in readtext(no):
                w.post(no,wc.BM_CLICK,0,0)
                dismissed=d
        return False
    pause_until(closed,12,interval=.04)
    w.wait_closed()


def classic_check(w):
    w.guard()
    w.post(w.h,wc.WM_COMMAND,0x302,0)
    panel=pause_until(lambda:dialog(w.pid,'数据检查'),8)
    choices=child(panel,'SysListView32',4217)
    count=gui.SendMessage(choices,0x1004,0,0)
    if not 1<=count<=128 or any(gui.SendMessage(choices,0x102c,i,0xf000)!=0x2000 for i in range(count)):
        confirm_dialog(panel,False)
        raise ValueError('需在 GOT1000 数据检查中勾选全部检查项')
    scope=child(panel,'Button',13101)
    if '全部画面' not in readtext(scope):raise ValueError('检查范围异常')
    w.post(scope,wc.BM_CLICK,0,0)
    pause_until(lambda:gui.SendMessage(scope,wc.BM_GETCHECK,0,0)==1)
    w.post(child(panel,'Button',2229),wc.BM_CLICK,0,0)
    result=pause_until(lambda:dialog(w.pid,'MELSOFT GT Designer3 (GOT1000)'),40)
    message=only([readtext(c) for c in children(result,'Static') if readtext(c).strip()])
    ok=child(result,'Button',2)
    if '数据检查结束' not in message or readtext(ok)!='确定':
        raise RuntimeError('未确认检查完成 '+message)
    w.post(ok,wc.BM_CLICK,0,0)
    pause_until(lambda:not gui.IsWindow(result))
    confirm_dialog(panel,False)
    return dict(scope='全部画面',checked_items=count,completed=True,errors=None,warnings=None,
                message=message,note='GOT1000 只确认检查结束，错误及警告数未知。')


def _wait_export_closed(path):
    """The Save dialog can close before the CSV writer releases the file."""
    import win32file
    def ready():
        try:
            handle=win32file.CreateFile(str(path),wc.GENERIC_READ,wc.FILE_SHARE_READ,
                                        None,wc.OPEN_EXISTING,0,None)
        except win32file.error as exc:
            if exc.winerror in (2,32,33):
                return False
            raise
        try:
            return win32file.GetFileSize(handle)>0
        finally:
            handle.Close()
    pause_until(ready,10,interval=.035)


def _check_open(w,folder,*,batch=False):
    from gtd_export import load_export
    cp=check_panel(w.h)
    if not cp and w.series==3000:
        w.post(w.h,wc.WM_COMMAND,0x302,0)
        cp=pause_until(lambda:check_panel(w.h),10)
        pause_until(lambda:'警告' in readtext(cp[24746]),30)
    elif not cp or readtext(cp[24746])!='-':
        raise RuntimeError('数据检查面板缺失或已有历史结果')
    check_options(w,cp,'s')
    with _csv_step('check','settings'):
        status=all_screens(w,cp,batch=batch)
    for attempt in range(4):
        if batch and not attempt:
            # Require the final counters to stabilize, then still check the
            # completion marker and count every row in the exported report.
            def settled():
                nonlocal status
                current=readtext(cp[24746])
                ok=current==status and len(re.findall(r'\d+',current))==2
                status=current
                return ok
            time.sleep(.12)
            pause_until(settled,5)
        else:
            time.sleep(1+attempt)
        report=Path(folder)/f'result{attempt}.csv'
        check_options(w,cp,'x')
        save_export(w.pid,report,kind='check',batch=batch)
        rows=load_export(report)
        totals=re.findall(r'\d+',readtext(cp[24746]))
        if (len(totals)!=2 or len(rows)<5 or rows[1]!=['对象画面:全部画面']
            or '数据检查结束' not in str(rows[-1])):continue
        errors,warnings=map(int,totals)
        details=rows[4:-1]
        if (sum(r[1]=='错误' for r in details)==errors and sum(r[1]=='警告' for r in details)==warnings
            and len(details)==errors+warnings):break
    else:raise RuntimeError('检查结果尚未完成或明细受显示上限截断')
    return report,errors,warnings,rows[3],details


def data_check(path,screen,output=''):
    import tempfile
    if output and (Path(output).exists() or Path(output).suffix.lower()!='.csv'):
        raise ValueError('请指定不存在的 CSV 文件')
    with _lock,tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        temp=Path(folder)/('G3'+uuid4().hex[:8]+Path(path).suffix.upper())
        p,data,_=_ready(path,temp,screen)
        with preserve(temp):
            temp.write_bytes(data)
            w=open_private(temp,screen)
            with _finish_report(lambda:close_after_check(w)):
                if w.series==1000:
                    from gt_display import read_display
                    display=read_display(w)
                    summary=classic_check(w)
                    if p.read_bytes()!=data:raise RuntimeError('检查期间源文件发生变化')
                    if output:
                        import csv
                        with Path(output).open('x',encoding='utf-8-sig',newline='') as f:
                            csv.writer(f).writerows([['检查范围','检查项数','结果','错误','警告'],
                                [summary['scope'],summary['checked_items'],summary['message'],'未知','未知']])
                    return dict(summary,display=display,startup_screen=w.screen,sha256=digest(data),output=output)
                report,errors,warnings,columns,details=_check_open(w,folder)
        if p.read_bytes()!=data:raise RuntimeError('检查期间源文件发生变化')
        if output:
            with Path(output).open('xb') as file:file.write(report.read_bytes())
        return dict(scope='全部画面',startup_screen=w.screen,sha256=digest(data),errors=errors,warnings=warnings,
                    output=output,columns=columns,items=details[:100])


def browser_controls(w):
    controls={}
    def each(h,_):
        if gui.GetDlgCtrlID(h)==1004 and gui.GetClassName(h)=='Button' and (
                '一览表更新' in readtext(h) or (w.series==3000 and readtext(h)=='更新(&U)')):
            parent=gui.GetParent(h)
            if w.series==3000 and not gui.GetDlgItem(parent,24998):return True
            for k in (1003,1004,1005,1008,1012):
                controls[k]=gui.GetDlgItem(parent,k)
        return True
    gui.EnumChildWindows(w.h,each,None)
    return controls


def request_export(w,cp,kind='objects'):
    require_private()
    with _csv_step(kind,'menu'):
        btn=cp[1005]
        if w.series!=3000 and '选项' not in readtext(btn):raise RuntimeError('数据浏览器不匹配')
        _option_command(w,btn,kind,'x')


def profile(w,cp,name,*,batch=False):
    parent=gui.GetParent(cp[1004])
    combo=gui.GetDlgItem(parent,24998)
    prev=readtext(combo)
    if prev==name:return prev
    index=gui.SendMessage(combo,wc.CB_FINDSTRINGEXACT,-1,name)
    if index<0:raise ValueError(f'请先在 GOT3000 数据浏览器中创建或恢复显示设置 {name}')
    gui.SendMessage(combo,wc.CB_SETCURSEL,index,0)
    if batch:
        w.send_command(parent,win32api.MAKELONG(24998,wc.CBN_SELCHANGE),combo)
        pause_until(lambda: readtext(combo)==name and gui.IsWindowEnabled(w.h)
                    and gui.IsWindowEnabled(cp[1004]),8,interval=.035)
    else:
        w.post(parent,wc.WM_COMMAND,win32api.MAKELONG(24998,wc.CBN_SELCHANGE),combo)
        time.sleep(.65)
    if readtext(combo)!=name:raise RuntimeError('显示设置切换失败')
    return prev


def _export_open(w,report,mode,series,*,batch=False):
    from gtd_export import load_export,records
    prev=''
    def restore_profile():
        if prev and gui.IsWindowEnabled(w.h):profile(w,cp,prev,batch=batch)
    with _finish_report(restore_profile):
        cp=browser_controls(w)
        if not cp or not shown(cp[1004]):
            w.post(w.h,wc.WM_COMMAND,28955,0)
            if not batch:time.sleep(.8)
            def visible_browser():
                controls=browser_controls(w)
                if controls and (not batch or shown(controls[1004])):
                    return controls
            cp=pause_until(visible_browser,12)
        if series==3000:prev=profile(w,cp,'Screen' if mode=='screens' else 'MCP_All',batch=batch)
        if readtext(cp[1012])!='全部画面' or readtext(cp[1003]):
            raise ValueError('数据浏览器需设为全部画面且无筛选')
        if batch:
            # A synchronous refresh prevents an old count from being accepted
            # before the editor processes the button message.
            if win32process.GetWindowThreadProcessId(cp[1004])[1]!=w.pid:
                raise RuntimeError('更新按钮所属进程已变化')
            gui.SendMessageTimeout(cp[1004],wc.BM_CLICK,0,0,2,40000)
            previous=None
            def finished():
                nonlocal previous
                count=readtext(cp[1008]).strip()
                ok=(count.isdecimal() and count==previous and gui.IsWindowEnabled(cp[1004])
                    and gui.IsWindowEnabled(cp[1005]) and gui.IsWindowEnabled(w.h))
                previous=count
                return ok
            pause_until(finished,40,interval=.04)
        else:
            w.post(cp[1004],wc.BM_CLICK,0,0)
            pause_until(lambda:readtext(cp[1008]).strip().isdecimal(),40)
            time.sleep(1)
        request_export(w,cp,mode)
        save_export(w.pid,report,kind=mode,batch=batch)
        rows=load_export(report)
        if mode=='screens':
            if not {'画面','标题','种类'}.issubset(rows[4]):raise ValueError('画面列缺失')
            items=[dict(screen=r[rows[4].index('画面')]) for r in rows[5:] if any(r)]
            if len(items)>=1000:raise ValueError('画面清单可能已截断')
        else:
            items=records(report)
            if len(rows[4])!={2000:106,3000:109}[series]:raise ValueError('请设置全部显示字段')
        if len(items)!=int(readtext(cp[1008])) or len(items)>=10000 or '全部画面' not in str(rows[2]):
            raise ValueError('结果可能截断或字段不全，请检查显示上限和全选字段设置')
    return rows,items


def export_objects(path,screen,output,mode='objects'):
    from tempfile import TemporaryDirectory
    dest=Path(output).resolve()
    if dest.exists() or dest.suffix.lower()!='.csv':
        raise ValueError('需要新的 CSV 路径')
    series=editor(path)[0]
    if series==1000 or (mode=='screens' and series!=3000):
        raise ValueError('此格式请使用 gt_project_export 支持的导出类型')
    with _lock,TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        temp=Path(folder)/('G3'+uuid4().hex[:8]+Path(path).suffix.upper())
        p,data,_=_ready(path,temp,screen)
        report=Path(folder)/'browser.csv'
        with preserve(temp):
            temp.write_bytes(data)
            w=open_private(temp,screen)
            with _finish_report(lambda:close_after_check(w)):
                from gt_display import read_display
                display = read_display(w)
                rows,items=_export_open(w,report,mode,series)
        if p.read_bytes()!=data:raise RuntimeError('导出时源工程发生变化')
        with dest.open('xb') as f:f.write(report.read_bytes())
        return dict(output=str(dest),startup_screen=w.screen,source_sha256=digest(data),mode=mode,display=display,
                    objects=len(items) if mode=='objects' else None,columns=len(rows[4]),
                    screens=len(set(i['screen'] for i in items)),categories=rows[1][0])
