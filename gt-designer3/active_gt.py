"""Read-only discovery of running GT Designer3 files from visible titles and Windows file ownership."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import os
import re

import win32gui
import win32process
import win32con

SERIES={'.gtw':1000,'.gtx':2000,'.gty':3000}
TITLE=re.compile(r'^MELSOFT GT Designer3 \(GOT([123]000)\) ')
PATH=re.compile(r'GOT([123]000)\)\s+\*?(.+?\.gt[wxy])(?:\s*\*?\s*(?: - \[|$))',re.I)


def title_matches(title,path,*,editor_series=None):
    m=PATH.search(title)
    if not m or (editor_series or SERIES.get(path.suffix.lower()))!=int(m[1]):return False
    name=m[2].casefold()
    full=str(path).casefold()
    head,dots,tail=name.partition('...')
    return name==full or bool(dots and full.startswith(head) and full.endswith(tail)
                              and tail.endswith('\\'+path.name.casefold()))


def current_page(hwnd):
    mdi=win32gui.FindWindowEx(hwnd,0,'MDIClient',None)
    if not mdi:return ''
    try:
        _,frame=win32gui.SendMessageTimeout(mdi,win32con.WM_MDIGETACTIVE,0,0,2,800)
        if frame and win32gui.IsChild(mdi,frame):
            return re.sub(r'\((?:前面\+背面|全部图层|前面|背面)\)$','',win32gui.GetWindowText(frame))
    except win32gui.error:pass
    return ''


class Process(c.Structure):
    _fields_=[('pid',w.DWORD),('time',w.FILETIME)]


class App(c.Structure):
    _fields_=[('process',Process),('name',w.WCHAR*256),('service',w.WCHAR*64),
              ('kind',w.DWORD),('status',w.DWORD),('session',w.DWORD),('restart',w.BOOL)]


def owners(path):
    rm=c.WinDLL('Rstrtmgr')
    h=w.DWORD()
    key=c.create_unicode_buffer(33)
    if rm.RmStartSession(c.byref(h),0,key):
        return []
    try:
        if rm.RmRegisterResources(h,1,(w.LPCWSTR*1)(str(path)),0,None,0,None):
            return []
        need,count,reason=w.UINT(),w.UINT(64),w.DWORD()
        apps=(App*64)()
        if rm.RmGetList(h,c.byref(need),c.byref(count),apps,c.byref(reason)):
            return []
        return [item.process.pid for item in apps[:count.value]]
    finally:
        rm.RmEndSession(h)


def candidates(title,folder):
    match=PATH.search(title)
    if not match:
        return []
    series,name=int(match[1]),match[2]
    suffix_ext=Path(name).suffix.lower()
    if SERIES.get(suffix_ext)!=series:return []
    if '...' not in name:
        p=Path(name)
        return [p] if p.is_file() else []
    prefix,suffix=name.split('...',1)
    if not folder:
        from gt_recent import recent
        paths=[Path(v) for v,t in (recent(series) or {}).values() if v.lower().startswith(prefix.lower()) and v.lower().endswith(suffix.lower()) and Path(v).is_file()]
        if len(paths)==1:return paths
    parent=Path(folder) if folder else Path(prefix).parent
    if not parent.is_dir() or parent==Path(parent.anchor):
        return []
    result=[]
    for count,(d,dirs,files) in enumerate(os.walk(parent)):
        if count>=500: break
        dirs[:]=[s for s in dirs if not (Path(d)/s).is_junction() and not (Path(d)/s).is_symlink()
                 and (str(Path(d)/s).lower().startswith(prefix.lower()) or prefix.lower().startswith(str(Path(d)/s).lower()))]
        for file in files:
            if not file.lower().endswith(suffix_ext):continue
            p=Path(d)/file
            if str(p).lower().startswith(prefix.lower()) and str(p).lower().endswith(suffix.lower()):
                result.append(p)
    return result


def windows(folder=''):
    found=[]
    def collect(hwnd,_):
        title=win32gui.GetWindowText(hwnd)
        if win32gui.IsWindowVisible(hwnd) and (model:=TITLE.match(title)):
            pid=win32process.GetWindowThreadProcessId(hwnd)[1]
            match=re.search(r'\[([BW]-\d+):([^\]]*)\]',title)
            if not match:match=re.match(r'([BW]-\d+):(.*)',current_page(hwnd))
            paths=candidates(title,folder)
            locked=[p for p in paths if pid in owners(p)]
            chosen=locked if locked else paths
            found.append(dict(pid=pid,series=int(model[1]),title=title,screen=match[1] if match else '',name=match[2] if match else '',
                              path=str(chosen[0]) if len(chosen)==1 else None,
                              evidence='file_lock' if len(locked)==1 else
                              'exact_title' if len(paths)==1 and str(paths[0]).casefold() in title.casefold()
                              else 'title_match' if len(paths)==1 else 'unresolved'))
        return True
    win32gui.EnumWindows(collect,None)
    return found


def resolve(path='',pid=0):
    if path:return str(Path(path).resolve(strict=True))
    choices=[item for item in windows() if not pid or item['pid']==pid]
    if len(choices)!=1 or choices[0]['evidence'] not in ('file_lock','exact_title'):
        raise ValueError('无法唯一匹配已打开的磁盘工程，请指定 path 或 PID')
    return choices[0]['path']
