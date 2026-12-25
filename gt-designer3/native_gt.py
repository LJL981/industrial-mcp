"""GT Designer3 GOT2000 COM adapter. All native calls operate on disposable files."""
import base64
from gt_recent import preserve
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

APP=Path(os.environ.get("ProgramFiles(x86)",r"C:\Program Files (x86)"))/"MELSOFT/GTD3_2000/App"
CSC=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"Microsoft.NET/Framework/v4.0.30319/csc.exe"
SOURCE=Path(__file__).with_name("Bridge.cs")
_lock=threading.RLock()
_cache={}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def readfile(path):
    path=Path(path).resolve(strict=True)
    if path.suffix.lower()!='.gtx' or not path.is_file() or not 0<path.stat().st_size<=256*1024**2:
        raise ValueError("请选择非空的 GOT2000 .GTX，最大 256 MiB")
    return path,path.read_bytes()


def invoke(root, data, edits=None):
    from gt_background import require_private
    require_private()
    if not (APP/'GTD3COMServer.dll').is_file():
        raise FileNotFoundError('未找到 GOT2000 原厂 COM 组件')
    root=Path(root)
    exe=root/'Bridge.exe'
    if not exe.exists():
        subprocess.run([CSC,'/nologo','/platform:x86','/target:exe','/out:'+str(exe),
                        '/r:System.Web.Extensions.dll',SOURCE],check=True,timeout=30,
                       capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    with tempfile.TemporaryDirectory(dir=root,ignore_cleanup_errors=True) as work:
        temp=Path(work)/'working.GTX'
        temp.write_bytes(data)
        out=Path(work)/'data.json'
        env=os.environ.copy()
        env['PATH']=str(APP)+os.pathsep+env.get('PATH','')
        changes=[]
        for name,b in (edits or {}).items():
            if not re.fullmatch('[CL][0-9]+',name):
                raise ValueError('组号无效')
            (Path(work)/('in'+name+'.txt')).write_bytes(b)
            changes.append(dict(group=int(name[1:]),label=name[0]=='L'))
        params=base64.b64encode(json.dumps(changes).encode()) if edits else b''
        with preserve(temp):
            proc=subprocess.run([exe,temp,out],cwd=APP,env=env,input=params,capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW,timeout=120)
        if proc.returncode or not out.exists():
            raise RuntimeError('GT Designer3 COM 调用失败 '+str(proc.returncode)+' '+proc.stderr.decode('utf8','replace')[-500:])
        obj=json.loads(out.read_text('utf8'))
        obj['tables']={k+str(n):(Path(work)/f'{k}{n}.txt').read_bytes() for k,group in [('C','groups'),('L','labels')] for n in obj[group]}
        return obj,temp.read_bytes()


def snapshot(path):
    p,data=readfile(path)
    sha=digest(data)
    with _lock:
        if sha not in _cache:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
                obj,_=invoke(work,data)
            _cache.clear()
            _cache[sha]=obj
        return sha,_cache[sha]




import csv
import io
from pydantic import BaseModel, Field
from gtd_export import records


class CommentEdit(BaseModel):
    group: int=Field(ge=1)
    number: int=Field(ge=1)
    field: str=Field(pattern=r'^(T[1-9][0-9]?|Color)$')
    old: str
    value: str=Field(max_length=2048)


def parse(group,raw):
    if raw[:2]!=b'\xff\xfe':
        raise ValueError('导出文件非 UTF-16LE')
    table=list(csv.reader(io.StringIO(raw.decode('utf16'),newline=''),delimiter='\t',strict=True))
    if (len(table)<6 or table[1]!=['[Comment Group No.]',str(group)]
            or table[2][0]!='[Column No. / Remark]' or table[5][0]!='[Kanji Region]'):
        raise ValueError('不支持的注释组表头')
    columns={f'T{int(x.split()[0])}':i for i,x in enumerate(table[2][1:],1)}
    columns['Color']=table[5].index('[Color]')
    if len(columns)!=len(table[2]) or columns['Color']!=len(columns):
        raise ValueError('注释列号或颜色列异常')
    nums={}
    for i,row in enumerate(table[6:],6):
        if len(row)!=len(table[5]) or int(row[0]) in nums:
            raise ValueError('注释行缺列或重号')
        nums[int(row[0])]=i
    return table,columns,nums


def comment_rows(obj):
    for group in sorted(obj['groups']):
        table,cols,nums=parse(group,obj['tables']['C'+str(group)])
        for number,i in nums.items():
            yield dict(group=group,number=number,**{name:table[i][j] for name,j in cols.items()})


def impact(export):
    seen={}
    if export:
        for r in records(export):
            for f in [r['fields']]+r['fields'].get('子记录',[]):
                g=f.get('组号',r['fields'].get('组号',''))
                n=f.get('注释号','')
                if g.isdecimal() and n.isdecimal():
                    seen.setdefault((int(g),int(n)),set()).add((r['screen'],r['id'],r['row']))
    return seen


def plan(obj,changes,export=''):
    if not changes:
        raise ValueError('修改列表为空')
    edits,seen,info={},set(),[]
    uses=impact(export)
    for edit in changes:
        key='C'+str(edit.group)
        if key not in obj['tables']:
            raise ValueError('注释组不存在')
        if key not in edits:
            edits[key]=parse(edit.group,obj['tables'][key])
        table,cols,nums=edits[key]
        if edit.number not in nums or edit.field not in cols:
            raise ValueError('注释号或列号不存在')
        i,j=nums[edit.number],cols[edit.field]
        if (key,i,j) in seen or edit.old!=table[i][j] or edit.old==edit.value:
            raise ValueError('重复修改、原值不一致或没有变化')
        if edit.field=='Color' and not re.fullmatch('#[0-9A-F]{6}',edit.value):
            raise ValueError('颜色使用 #RRGGBB 大写十六进制')
        if any(c in edit.value for c in '\0\t') or re.search(r'(?<!\r)\n|\r(?!\n)',edit.value):
            raise ValueError('换行请使用 CRLF，不支持制表符及 NUL')
        seen.add((key,i,j))
        table[i][j]=edit.value
        refs=sorted(uses.get((edit.group,edit.number),[]))
        info.append(dict(**edit.model_dump(),export_refs=refs[:50] if export else None,
                         export_count=len(refs) if export else None))
    payload={}
    for key,(table,cols,nums) in edits.items():
        raw=obj['tables'][key].decode('utf16')
        lines=raw.split('\r\n',6)
        if len(lines)!=7:
            raise ValueError('未识别的换行格式')
        # Preserve the six original header records and native quoted language columns.
        def quote(v):
            return '"'+v.replace('"','""')+'"'
        body=['\t'.join(quote(v) if 0<j<cols['Color'] else v for j,v in enumerate(row)) for row in table[6:]]
        b=('\r\n'.join(lines[:6]+body)+'\r\n').encode('utf16')
        if parse(int(key[1:]),b)[0]!=table:
            raise ValueError('组表回读不一致')
        payload[key]=b
    return info,payload


def verify(before,patched,after):
    expected={**before['tables'],**patched}
    if set(expected)!=set(after['tables']) or any(before[k]!=after[k] for k in ('commentCode','labelCode')):
        raise RuntimeError('注释组或标签组列表变化')
    for key,raw in expected.items():
        test=after['tables'][key]
        if raw==test:continue
        if key.startswith('C') and parse(key[1:],raw)[0]==parse(key[1:],test)[0]:
            continue
        raise RuntimeError('存在非预期差异，未输出工程 '+key)


def save_copy(path,changes,output='',export='',expected_sha256=''):
    p,data=readfile(path)
    sha,base=snapshot(p)
    if digest(data)!=sha or (expected_sha256 and sha!=expected_sha256.lower()):
        raise ValueError('源工程版本变化')
    info,edits=plan(base,changes,export)
    result=dict(source=str(p),source_sha256=sha,changes=info,
                shared=True,note='共享注释影响所有引用。CSV 仅提供静态引用线索，动态引用及实际显示效果未检查。')
    if not output:
        return dict(result,preview=True)
    dest=Path(output).resolve()
    if dest.exists() or dest.suffix.lower()!='.gtx' or not dest.parent.is_dir():
        raise ValueError('必须指定不存在的新 .GTX 文件及已存在的目录')
    with _lock,tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        written,updated=invoke(work,data,edits)
        verify(base,edits,written)
        reopened,_=invoke(work,updated)
        verify(base,edits,reopened)
        if digest(p.read_bytes())!=sha or data==updated:
            raise ValueError('源文件变化或保存无效，未输出工程')
        with dest.open('xb') as f:
            f.write(updated)
        if dest.read_bytes()!=updated:
            raise IOError('输出字节回读失败')
    return dict(result,preview=False,output=str(dest),sha256=digest(updated),
                cold_reopen=True,verified_comment_groups=len(base['groups']),
                verified_label_groups=len(base['labels']))
