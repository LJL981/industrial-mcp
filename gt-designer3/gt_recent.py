"""Undo a GT helper's insertion into Recent File List, preserving concurrent user changes."""
from contextlib import contextmanager
import winreg

def key(series):
    return r'Software\Mitsubishi\SWnDN-GTD3'+{1000:'',2000:'_2000',3000:'_3000'}[series]+r'\Recent File List'


def recent(series=2000):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key(series)) as h:
            return {n:(v,t) for n,v,t in (winreg.EnumValue(h,i) for i in range(winreg.QueryInfoKey(h)[1]))
                    if n.startswith('File') and n[4:].isdecimal() and t==winreg.REG_SZ}
    except OSError:
        return None


def restore(path,series,before):
    now=recent(series)
    if not now or now.get('File1',('',))[0].casefold()!=str(path).casefold():
        return
    # Recognize only the exact native prepend, including an initially absent list.
    if len(now) not in {len(before),len(before)+1}:
        return
    if not all(v==before.get('File'+str(int(k[4:])-1)) for k,v in now.items() if k!='File1'):
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,key(series),0,winreg.KEY_SET_VALUE) as h:
            if recent(series)==now:
                for k,(v,t) in before.items():
                    winreg.SetValueEx(h,k,0,t,v)
                for k in now.keys()-before.keys():
                    winreg.DeleteValue(h,k)
    except OSError:
        pass


@contextmanager
def preserve(path):
    from pathlib import Path
    import os,json
    series={'.gtw':1000,'.gtx':2000,'.gty':3000}[Path(path).suffix.lower()]
    before=recent(series) or {}
    journal=os.environ.get('GT_MCP_JOURNAL')
    if journal:
        with Path(journal).open('a',encoding='utf8') as stream:
            print(json.dumps([str(path),series,before]),file=stream)
    try:
        yield
    finally:
        restore(path,series,before)
