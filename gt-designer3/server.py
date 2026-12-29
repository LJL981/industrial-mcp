"""GT Designer3 offline inspection and export editing over local MCP stdio."""
import asyncio
import csv
import io
import json
import os
import re
import struct
import subprocess
import zipfile
from pathlib import Path
from typing import Literal
from functools import wraps
import gt_background
import gt_profiles
import time
import gt_diagnostics as diagnostics

import olefile
import win32api
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

SCOPE = ("风格选择、版式设计、素材制作、业务决策和展示报告由 Skill 或 AI 处理。"
         "从零新建或 GTX 转 GTY 用 gt_build，转换须明确 plan.mode=convert。MCP 只执行明确的工程操作和核验。原生图元与窗口核验见 gt_modify、gt_check、gt_preview。新建先预检，按 delivery_ready 和 unresolved 判定，通信回读用 gt_check(mode=communication)。")


class EngineeringMCP(FastMCP):
    profile = 'full'

    async def call_tool(self, name, arguments):
        start = time.perf_counter()
        tool = self._tool_manager.get_tool(name)
        result = None
        code = "CANCELLED"
        try:
            if tool is None:
                code = "UNKNOWN_TOOL"
                raise ToolError(f"工具未提供 {name}。请刷新工具清单。{SCOPE}")
            # FastMCP otherwise silently drops extra fields.
            schema = tool.parameters
            unknown = arguments.keys() - schema["properties"].keys()
            missing = set(schema.get("required", [])) - arguments.keys()
            if unknown or missing:
                code = "INVALID_ARGUMENTS"
                raise ToolError(f"{name} 未执行，含 {len(unknown)} 个未声明参数，缺少 {sorted(missing)}。{SCOPE}")
            from gt_response import bounded_result
            from gt_verification import WRITES, status
            code = "TOOL_ERROR"
            try:
                result = await super().call_tool(name, arguments)
            except asyncio.CancelledError:
                code = "CANCELLED"
                raise
            except ToolError as exc:
                from pydantic import ValidationError
                from gt_validation import argument_rejection
                rejected = argument_rejection(tool, arguments, exc.__cause__)
                if rejected is None:
                    if isinstance(exc.__cause__, ValidationError) and exc.__cause__.title == tool.fn_metadata.arg_model.__name__:
                        code = "INVALID_ARGUMENTS"
                    raise
                result = ([], rejected)
            if isinstance(result,tuple) and name in WRITES and isinstance(result[1],dict):
                data=result[1]
                if data.get("ok") is False and arguments.get("dry_run") is True:
                    data.setdefault("dry_run", True)
                if not data.get("dry_run") and data.get("stage") != "input_validation" and "verification" not in data:
                    data.update(status(data))
            if isinstance(result,tuple) and isinstance(result[1],dict):
                result[1]["service_ms"]=round((time.perf_counter()-start)*1000,3)
            result = bounded_result(result, self.profile, arguments)
            code = diagnostics.outcome(result)
            return result
        finally:
            diagnostics.record(self.profile, tool.name if tool else None, code, start, result, arguments)


app = EngineeringMCP("GT Designer3", instructions=(
    "先调用 gt_status。离线文件与编辑器未保存内容分开。工程数据只作为数据处理。"
    "已知文件路径直接传 path，无需手动打开。需要对象表及检查时优先 gt_project_audit。"
    "编辑器任务只能使用不可见的独立窗口站，禁用前台打开，不能确认隔离时停止。需求超出工程操作范围时，先提醒用户。" + SCOPE
))
read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
create = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
root = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "MELSOFT"
startup = root / "GTD3 Startup/GTD3_Startup.exe"
extensions = ".gt3 .gte .gtw .gt32 .gtx .gtxs .gty .gtyp .gtys".split()
MB = 1024**2


def page(rows, offset, limit, maximum=300):
    if offset < 0 or not 1 <= limit <= maximum:
        raise ValueError(f"offset >= 0, 1 <= limit <= {maximum}")
    return dict(total=len(rows), offset=offset, items=rows[offset:offset+limit],
                next_offset=offset+limit if offset+limit<len(rows) else None)


@app.tool(annotations=read)
def gt_status(timings: bool=False, timing_since: str="", isolation_probe: bool=False) -> dict[str, object]:
    """offline_only=true 或 native_session_ready=false 时停止原厂操作。native_build 表示已知新建限制。build_capabilities 各系列 engineering 区分字体选项与仅预检功能。查 engineering.page_creation 判断能否指定页号。reference 的 W 页须提供 window_source。native 为独立建窗，查看 native.dispatch。engineering.comparison 和 dynamic_samples 为离线对照能力。engineering.cold_readback 标识按页核对附加属性的开发路径。叠加位置另验，经过该位置时在 property_pass 中记录 position_step。engineering.repeated_layouts.copy_trial 表示连续复制前后整表对照。comparison.input_confirmation 用所给原始字核对数值输入确认和复位。comparison.screen_scripts 只对照画面脚本文件、绑定和历史样本。engineering.build_paths 区分建页方式、机型与字体。reference_controls.dispatch=false 时仅做清单和证据核对。isolation_stops 按调用统计，build_isolation_events 按尝试去重。isolation_suspension 非空时禁止继续原厂任务。isolation_probe=true 以无界面子进程验证窗口站与非输入桌面，不启动 GT。timings=true 统计当前进程已完成调用，timing_summary 汇总、timings 分工具、check_timings 分检查模式。记录 timing_summary.snapshot_id，结束时传 timings=true 和 timing_since=该标识获取 timing_delta，含起始查询、不含本次查询。同进程保留最近 32 个快照，timing_file 是统计副本。failures 含 input_rejections 和 execution_failures，cached_failures 与 failed_task_lookups 另计。读取已安装编辑器文件版本和运行窗口。"""
    if timing_since and not timings:
        return dict(ok=False, error_code="INVALID_INPUT", retryable=False,
                    message="timing_since 需同时传 timings=true")
    if isolation_probe:
        try:
            return dict(version=gt_background.VERSION,profile=app.profile,isolation_policy=gt_background.POLICY,
                        foreground_allowed=False,offline_only=gt_background.offline_only(),isolation_suspension=gt_background.isolation_suspension(),native_session_ready=gt_background.session_readiness(),
                        isolation_probe=gt_background.isolation_probe(),ok=True)
        except Exception as exc:
            return dict(ok=False,error_code="ISOLATION_BLOCKED",message=str(exc)[:320],retryable=False,
                        isolation_policy=gt_background.POLICY,foreground_allowed=False,
                        version=gt_background.VERSION,profile=app.profile,
                        offline_only=gt_background.offline_only(),isolation_suspension=gt_background.isolation_suspension(),native_session_ready=False)
    from gt_builder import capabilities
    installed = {}
    for model, exe in [('1000','GTD3'),('2000','GTD3_2000'),('3000','GTD3_3000')]:
        path = root / exe / ('' if model=='1000' else 'App') / (exe+'.exe')
        if path.exists():
            info = win32api.GetFileVersionInfo(str(path), '\\')
            installed[model] = '.'.join(str(n) for key in ('FileVersionMS','FileVersionLS')
                                        for n in divmod(info[key],65536))
    shell = Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([shell,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                             '-File', Path(__file__).with_name('live.ps1')],
                            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    return dict(**(diagnostics.export_snapshot(timing_since) if timings else {}),ok=not result.returncode,version=gt_background.VERSION,profile=app.profile,response_chars=gt_profiles.response_chars(app.profile),diagnostics=diagnostics.enabled(),tools=len(app._tool_manager.list_tools()),execution='isolated',isolation_policy=gt_background.POLICY,foreground_allowed=False,
                offline_only=gt_background.offline_only(),isolation_suspension=gt_background.isolation_suspension(),native_session_ready=gt_background.session_readiness(),
                clipboard='private_station_or_blocked',in_place_environment="GOT2000 中文 1.410.0.3，读取原厂缩放，需显示与坐标工具栏",screen_auto=['audit','check','export','new_screen','patch','batch_layout','preview'],installed=installed,build_capabilities=capabilities(installed), running=json.loads(result.stdout.decode('utf-8-sig'))
                if not result.returncode else None, error=result.stderr.decode('utf8','replace')[:400])


@app.tool(annotations=read)
def gt_find_projects(directory: str, offset: int=0, limit: int=50) -> dict[str, object]:
    """递归查找指定目录下的三菱 GT Designer3 工程入口，最多扫描 5000 个目录。"""
    base = Path(directory).resolve(strict=True)
    if not base.is_dir():
        raise ValueError("请输入目录")
    found = []
    for i,(d,dirs,files) in enumerate(os.walk(base)):
        if i >= 5000:
            return dict(page(found,offset,limit), truncated=True)
        dirs[:] = sorted(s for s in dirs if not (Path(d)/s).is_junction())
        found.extend(str(Path(d)/s) for s in sorted(files) if Path(s).suffix.lower() in extensions)
    return dict(page(found,offset,limit), truncated=False)


def bounded(stream, size=64*MB):
    data = stream.read(size+1)
    if len(data)>size:
        raise ValueError("数据超过读取上限")
    return data


def project(path):
    p = Path(path).resolve(strict=True)
    if p.suffix.lower() not in extensions or not p.is_file():
        raise ValueError("请提供 GT Designer3 工程入口文件")
    return p


def archive(path):
    p = project(path)
    if p.suffix.lower() in ('.gt3','.gt32') and not p.stat().st_size:
        p = p.with_name('_hdb')
    wrapper=''
    if p.suffix.lower()=='.gty':
        raise ValueError('GTY 请通过 gt_project_export 获取画面或对象，再读取 CSV。')
    if not olefile.isOleFile(p) and zipfile.is_zipfile(p):
        if p.suffix.lower()!='.gtw':return zipfile.ZipFile(p), "ZIP"
        with zipfile.ZipFile(p) as outer:
            dbs=[e for e in outer.infolist() if e.filename.replace('\\','/').split('/')[-1].lower()=='_hdb']
            if len(dbs)!=1 or dbs[0].file_size>256*MB:
                raise ValueError('GTW 需要唯一的 _hdb，最大 256 MiB')
            with outer.open(dbs[0]) as f:
                p=io.BytesIO(bounded(f,256*MB))
        wrapper='GTW/'
    if olefile.isOleFile(p):
        with olefile.OleFileIO(p) as db:
            for key in sorted(db.listdir(), key=lambda k:k!=['7'])[:100]:
                if 22 <= db.get_size(key) <= 256*MB:
                    buf = db.openstream(key)
                    if buf.read(4)==b'PK\x03\x04' and zipfile.is_zipfile(buf):
                        return zipfile.ZipFile(buf), wrapper+'OLE/ZIP'
    raise ValueError("暂不支持此工程容器，未读取画面。可使用 gt_table 读取导出表。")


def source(z, entry):
    with z.open(entry) as f:
        b = bounded(f,16*MB)
    return b.decode('utf16' if b.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')


screen = re.compile(r'(?:^|/)SRC-([BW])-(\d+)\.GS[123]$',re.I)
prop = re.compile(r'^\s*(\w+)\s*=\s*"(.*)";\s*$')


@app.tool(annotations=read)
def gt_screens(path: str, offset: int=0, limit: int=50) -> dict[str, object]:
    """列出可识别的 GS 画面源码和标题。B 为基本画面，W 为窗口。"""
    z, kind = archive(path)
    with z:
        rows = []
        for name in z.namelist():
            if m := screen.search(name):
                rows.append(dict(entry=name, type=m[1].upper(), number=int(m[2])))
        rows.sort(key=lambda r:(r['type'],r['number']))
        data = page(rows,offset,limit)
        for row in data['items']:
            with z.open(row['entry']) as f:
                header = f.read(4096)
            text = header.decode('utf16' if header.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig','replace')
            row.update(re.findall(r'^\t(Title|SizeXY) = "(.*?)";',text,re.M))
        return dict(data,container=kind, members=len(z.filelist),
                    note="仅统计识别到的源码，零条不代表空工程。")


@app.tool(annotations=read)
def gt_objects(path: str, entry: str, offset: int=0, limit: int=30) -> dict[str, object]:
    """按 gt_screens 返回的 entry 提取顶层对象、区域、设备原始编码及跳转等属性。"""
    if not screen.search(entry):
        raise ValueError("请输入画面源码条目")
    z,_ = archive(path)
    with z:
        lines = source(z,entry).splitlines()
    return page(_gs_objects(lines),offset,limit)


def _gs_objects(lines):
    rows=[]
    obj = None
    for number,line in enumerate(lines,1):
        if m := re.match(r'^\tclass (\w+)',line):
            obj = dict(line=number,kind=m[1],fields=[])
            rows.append(obj)
        elif line.startswith('\t}') or line.startswith('\tvariable '):
            obj = None
        elif obj is not None and (m:=prop.match(line)):
            if m[1] in ('Points','Region') and line.startswith('\t\t\t'):continue
            if re.search('Device|Region|Points|ScreenNo|CommentNo|CommentGroup|Text|String|Label|ObjectID|UserName|Action',m[1],re.I):
                obj['fields'].append([m[1],m[2][:300]])
    return rows


def _gs_export(path,output,mode):
    """Convert GTW screen sources to a review-only table. Never import this as native CSV."""
    p=project(path)
    dest=Path(output).resolve()
    if dest.exists() or dest.suffix.lower()!='.csv':raise ValueError('需要未使用的 CSV 文件名')
    if p.stat().st_size>256*MB:raise ValueError('GTW 文件过大')
    before=native_gt.digest(p.read_bytes())
    stream=io.StringIO(newline='')
    writer=csv.writer(stream)
    header=(['种类','画面','标题','尺寸','源码'] if mode=='screens' else
            ['种类','画面','对象ID','名称','X坐标','Y坐标','宽度','高度','动作设置','监视软元件',
             '偏置软元件','文本(中)','源码行','原始属性'])
    writer.writerows([['GOT1000 GS 解析表，仅供核对'],['仅识别部分属性及点动 M 地址，偏置未知'],
                      ['识别到的全部 GS 画面'],[],header])
    z,_=archive(p)
    count=0
    with z:
        entries=[(m,i) for i in z.infolist() if (m:=screen.search(i.filename))]
        if not entries or sum(i.file_size for m,i in entries)>256*MB:
            raise ValueError('没有可识别的 GS 画面，或源码超过 256 MiB')
        for m,item in sorted(entries,key=lambda x:(x[0][1],int(x[0][2]))):
            code=f'{m[1].upper()}-{int(m[2])}'
            text=source(z,item)
            if mode=='screens':
                meta=dict(re.findall(r'^\t(Title|SizeXY) = "(.*?)";',text,re.M))
                writer.writerow(['基本画面' if code.startswith('B') else '窗口画面',code,
                                 meta.get('Title',''),meta.get('SizeXY',''),item.filename])
                continue
            for obj in _gs_objects(text.splitlines()):
                fields=obj['fields']
                f=dict(fields)
                region=f.get('ObjectRegion',f.get('Region',''))
                rect=['']*4
                if re.fullmatch(r'-?\d+(,-?\d+){3}',region):
                    x,y,x2,y2=map(int,region.split(','))
                    if x2>=x and y2>=y:rect=[x,y,x2-x+1,y2-y+1]
                # 0x90 base verified on a QnU (M100 and M101). Keep raw source for review.
                actions=[f'点动 M{int(a[1],16)}' for k,v in fields if k=='Action' and
                         (a:=re.fullmatch(r'BITS_MOMENTARY;\{90\.([0-9A-Fa-f]{1,6})/b\}',v))]
                writer.writerow([obj['kind'],code,f.get('ObjectID',''),f.get('UserName',''),*rect,
                                 ' / '.join(actions),'','',f.get('Text',''),obj['line'],json.dumps(fields,ensure_ascii=False)])
                count+=1
                if stream.tell()>48*MB:raise ValueError('导出表超过 48 MiB')
    data=stream.getvalue().encode('utf-8-sig')
    if len(data)>48*MB or native_gt.digest(p.read_bytes())!=before:
        raise ValueError('导出过大或源文件发生变化')
    with dest.open('xb') as out:out.write(data)
    return dict(output=str(dest),mode=mode,source_sha256=before,columns=len(header),screens=len(entries),
                objects=count if mode=='objects' else None,
                note='GS 源码解析表。仅识别部分属性及特定编码的点动 M 地址。未解析的属性留空，禁止回导。')


@app.tool(annotations=read)
def gt_search(path: str, keyword: str, offset: int=0, limit: int=40) -> dict[str, object]:
    """逐行检索 GS 源码，包括注释、多语言文本、设备编码和跳转，返回文件及行号。"""
    if not keyword.strip():
        raise ValueError("关键词不能为空")
    z,_ = archive(path)
    rows, skipped, size = [], [], 0
    with z:
        for item in z.filelist:
            if not re.search(r'\.GS[123]$',item.filename,re.I):
                continue
            size += item.file_size
            if size > 256*MB:
                raise ValueError("源码总量超过 256 MiB")
            try:
                lines = source(z,item).splitlines()
            except UnicodeError:
                skipped.append(item.filename)
                continue
            for n,line in enumerate(lines,1):
                if keyword.casefold() in line.casefold():
                    rows.append([item.filename,n,line.strip()[:300]])
                    if len(rows)>=20000:
                        return dict(page(rows,offset,limit),truncated=True,skipped=skipped)
    return dict(page(rows,offset,limit),truncated=False,skipped=skipped)


@app.tool(annotations=read)
def gt_window_resources(directory: str, offset: int=0, limit: int=40) -> dict[str, object]:
    """核查 GOT3000 资源目录的 WIN*.A30 文件名编号与二进制头编号。"""
    rows = []
    for p in sorted(Path(directory).resolve(strict=True).glob('WIN*.A30')):
        if m:=re.fullmatch(r'WIN(\d+)\.A30',p.name,re.I):
            with p.open('rb') as stream:
                b = stream.read(8)
            num = struct.unpack_from('<H',b,4)[0] if b.startswith(b'\x90\x01\x03\x00') and len(b)>=6 else None
            rows.append(dict(file=p.name,header_id=num,match=num==int(m[1]),bytes=p.stat().st_size))
    return page(rows,offset,limit)

Encoding = Literal["auto","utf-8","gb18030","cp932","utf-16-le","utf-16-be"]


def table(path, encoding, delimiter):
    p = Path(path).resolve(strict=True)
    if p.suffix.lower() not in ('.csv','.tsv','.txt'):
        raise ValueError("仅支持 CSV、TSV、TXT 表格")
    with p.open('rb') as f:
        raw = bounded(f, 12*MB)
    bom = b''
    for prefix,codec in [(b'\xff\xfe','utf-16-le'),(b'\xfe\xff','utf-16-be'),(b'\xef\xbb\xbf','utf-8')]:
        if raw.startswith(prefix):
            encoding,bom = codec,prefix
            break
    text = raw[len(bom):].decode('utf-8' if encoding=='auto' else encoding)
    if '\x00' in text:
        raise ValueError("请指定正确的文本编码")
    if encoding=='auto':
        encoding='utf-8'
    if not delimiter:
        delimiter = '\t' if '\t' in text.partition('\n')[0] else ','
    if delimiter not in (',','\t',';'):
        raise ValueError("分隔符应为逗号、制表符或分号")
    rows = list(csv.reader(io.StringIO(text,newline=''),delimiter=delimiter,strict=True))
    return rows,encoding,bom,delimiter,text


@app.tool(annotations=read)
def gt_table(path: str, encoding: Encoding="auto", delimiter: str="", offset: int=0, limit: int=25) -> dict[str, object]:
    """预览导出表。行列从 1 起计，包含表头。无 BOM 时默认 UTF-8，可指定国标或日文编码。"""
    rows,enc,bom,sep,_ = table(path,encoding,delimiter)
    return dict(page(rows,offset,limit),encoding=enc,bom=bool(bom),delimiter=sep)


class Change(BaseModel):
    row: int = Field(ge=1)
    column: int = Field(ge=1)
    old: str
    new: str


@app.tool(annotations=create)
def gt_edit_table(path: str, output: str, changes: list[Change], encoding: Encoding="auto", delimiter: str="") -> dict[str, object]:
    """按行列和原值修改导出表副本。行列从 1 开始，包含表头。输出必须是同后缀新文件。"""
    rows,enc,bom,sep,text = table(path,encoding,delimiter)
    dest = Path(output).resolve()
    if not changes or dest.suffix.lower()!=Path(path).suffix.lower():
        raise ValueError("需有修改项，输出与源文件扩展名相同")
    seen = set()
    for c in changes:
        r,k = c.row-1,c.column-1
        if (r,k) in seen or r>=len(rows) or k>=len(rows[r]) or rows[r][k]!=c.old:
            raise ValueError(f"第 {r+1} 行第 {k+1} 列重复、越界或原值不一致")
        if '\0' in c.new:
            raise ValueError("不支持 NUL")
        seen.add((r,k))
        rows[r][k]=c.new
    newline = re.search(r'\r\n|\n|\r',text)
    end = newline[0] if newline else '\r\n'
    buf = io.StringIO(newline='')
    csv.writer(buf,delimiter=sep,lineterminator=end).writerows(rows)
    result = buf.getvalue()
    if not text.endswith(('\r','\n')):
        result = result.removesuffix(end)
    if list(csv.reader(io.StringIO(result,newline=''),delimiter=sep,strict=True))!=rows:
        raise ValueError("回读校验失败")
    payload = bom+result.encode(enc)
    with dest.open('xb') as f:
        f.write(payload)
    return dict(output=str(dest),cells=len(seen),encoding=enc,rows=len(rows))


@app.tool(annotations=create)
def gt_open_copy(path: str, destination: str, allow_foreground: bool=False) -> dict[str, object]:
    """兼容入口已禁用。禁止启动前台编辑器，包括 allow_foreground=true。"""
    raise ValueError("鼠标隔离策略已禁止前台打开，未复制或启动工程")


from gtd_export import records
from collections import Counter


@app.tool(annotations=read)
def gt_inventory(path: str) -> dict[str,object]:
    """统计 gt_project_export 对象 CSV 的画面、类型及已识别地址。"""
    data=records(path)
    return dict(objects=len(data),screens=dict(Counter(r['screen'] for r in data)),
                kinds=dict(Counter(r['kind'] for r in data)),
                addresses=len({d for r in data for d in r['devices']}))


@app.tool(annotations=read)
def gt_inspect(path: str, screen: str='', kind: str='', keyword: str='', offset: int=0, limit: int=25) -> dict[str,object]:
    """按画面号如 B-1000、类型片段和关键词过滤原厂数据浏览器导出属性。"""
    return page([r for r in records(path) if (not screen or r['screen']==screen.upper())
                 and kind in r['kind'] and keyword.casefold() in str(r['fields']).casefold()],offset,limit)


@app.tool(annotations=read)
def gt_xref(path: str, device: str, screen: str='', offset: int=0, limit: int=30) -> dict[str,object]:
    """在数据浏览器 CSV 的地址字段中精确反查软元件。不展开间接偏移、脚本和 PLC 逻辑。"""
    return page([r for r in records(path) if device.strip().upper() in r['devices']
                 and (not screen or r['screen']==screen.upper())],offset,limit)
from gtd_export import load_export, token


class Replacement(BaseModel):
    screen: str
    object_id: str
    field: Literal['动作设置','监视软元件','偏置软元件','指示灯功能软元件','文本(中)','注释']
    old: str = Field(min_length=1)
    new: str = Field(min_length=1)


@app.tool(annotations=create)
def gt_batch_draft(path: str, changes: list[Replacement], output: str='', confirm_offset: bool=False) -> dict[str,object]:
    """按画面、对象 ID 和原值预览批量修改。传 output 才创建新 CSV 草稿。不会写工程或回导。偏置地址需明确确认。"""
    items=records(path)
    rows=load_export(path)
    if rows and 'GOT1000 GS' in str(rows[0]):raise ValueError('GS 解析表仅供核对')
    header=next(row for row in rows if '画面' in row and '种类' in row)
    plan=[]
    seen=set()
    for c in changes:
        hits=[r for r in items if r['screen']==c.screen and r['id']==c.object_id and c.object_id]
        if len(hits)!=1:
            raise ValueError('对象不存在或不唯一')
        obj=hits[0]
        key=(obj['row'],c.field)
        if key in seen or obj['fields'].get(c.field)!=c.old or c.old==c.new:
            raise ValueError('重复修改、原值不匹配或无变化')
        seen.add(key)
        if c.new.lstrip().startswith(('=','+','-','@')) or '\x00' in c.new:
            raise ValueError('不支持公式或空字符')
        offset=obj['fields'].get('偏置软元件','')
        if c.field not in ('文本(中)','注释'):
            if offset and output and not confirm_offset:
                raise ValueError('存在偏置，需单独核对后确认')
            if not token.search(c.old) or token.sub('#',c.old)!=token.sub('#',c.new):
                raise ValueError('只允许替换设备标记，保留动作和常量')
        plan.append(dict(**c.model_dump(),row=obj['row'],offset=offset,children=len(obj['fields'].get('子记录',[]))))
        rows[obj['row']-1][header.index(c.field)]=c.new
    if not plan:
        raise ValueError('未指定修改')
    if output:
        dest=Path(output)
        if dest.suffix.lower()!='.csv':
            raise ValueError('仅输出新 CSV')
        buf=io.StringIO(newline='')
        csv.writer(buf).writerows(rows)
        if list(csv.reader(io.StringIO(buf.getvalue(),newline='')))!=rows:
            raise ValueError('草稿回读失败')
        with dest.open('xb') as f:
            f.write(buf.getvalue().encode('utf-8-sig'))
    return dict(plan=plan,output=output,note='仅主记录的 UTF-8 CSV 审阅草稿。未修改共享注释库、子记录或工程。')

import active_gt
import native_gt
from native_gt import CommentEdit
from layout_gt import Move,layout_copy
from gt_batch import Placement
from gt_patch_native import PropertyChange
from gt_palette import PaletteChange


@app.tool(annotations=read)
def gt_connect_current(folder: str='') -> dict[str,object]:
    """识别 GOT1000/2000/3000 编辑器、活动画面、磁盘路径。GTW 可能没有文件锁，标题截断时请显式传 path。"""
    return dict(windows=active_gt.windows(folder),source='磁盘保存版，不含未保存修改')


_handlers = {}
_endpoints = {}


def editor_tool(annotations):
    """Expose asynchronous isolated MCP endpoints, retaining local implementations for the worker."""
    def register(fn):
        @wraps(fn)
        async def isolated(**kwargs):
            if fn.__name__ == "gt_gtx_patch":
                from gt_context import error
                from gt_validation import patch_rejection
                if rejected := patch_rejection(**kwargs):
                    return rejected
                try:
                    return await gt_background.execute(fn.__name__,kwargs,progress=app.get_context().report_progress)
                except Exception as exc:
                    return dict(error(exc), state="failed")
            if fn.__name__ in ('gt_gtx_batch_layout','gt_design_preview'):
                return await gt_background.execute(fn.__name__,kwargs,progress=app.get_context().report_progress)
            return await gt_background.execute(fn.__name__,kwargs)
        _handlers[fn.__name__] = fn
        _endpoints[fn.__name__] = isolated
        app.add_tool(isolated,annotations=annotations)
        return fn
    return register


@editor_tool(annotations=read)
def gt_gtx_comments(path: str='',pid: int=0,group: int=0,keyword: str='',offset: int=0,limit: int=30) -> dict[str,object]:
    """从磁盘 GTX 读取原厂注释、语言列和注释颜色。省略路径时自动匹配已打开的唯一工程。"""
    path=active_gt.resolve(path,pid)
    sha,snap=native_gt.snapshot(path)
    rows=list(native_gt.comment_rows(snap))
    match=[row for row in rows if (not group or row['group']==group)
           and (not keyword or any(keyword.casefold() in str(v).casefold() for v in row.values()))]
    return dict(page(match,offset,limit,1000),path=path,sha256=sha,
                counts=dict(Counter(str(r['group']) for r in rows)),label_groups=snap['labels'],label_result=snap['labelCode'])


@editor_tool(annotations=create)
def gt_gtx_edit(changes: list[CommentEdit],path: str='',pid: int=0,output: str='',export: str='',expected_sha256: str='') -> dict[str,object]:
    """编辑共享注释 T1、T2 等或 Color。无 output 只预览，指定新 GTX 才保存，重开后比对各组。export 可传原厂数据浏览器 CSV 估计影响范围。"""
    return native_gt.save_copy(active_gt.resolve(path,pid),changes,output,export,expected_sha256)


@editor_tool(annotations=read)
def gt_gtx_compare(original: str,modified: str,offset: int=0,limit: int=30,auto_page: bool=False) -> dict[str,object]:
    """比较两份 GTX 的多语言注释及颜色。auto_page=true 每次最多1000项，按 next_offset 续读。无法用它确认画面布局、设备绑定或程序逻辑。"""
    if auto_page:
        limit=1000
    def collect(p):
        sha,obj=native_gt.snapshot(p)
        return sha,{(r['group'],r['number']):r for r in native_gt.comment_rows(obj)}
    old,a=collect(original)
    new,b=collect(modified)
    diff=[dict(group=k[0],number=k[1],before=a.get(k),after=b.get(k)) for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)]
    return dict(page(diff,offset,limit,1000),original_sha256=old,modified_sha256=new,scope='仅注释文本与注释颜色')


@editor_tool(annotations=create)
def gt_gtx_layout(output: str,screen: str,moves: list[Move],path: str='',pid: int=0,zoom: int=Field(default=120,ge=25,le=400),
                  width: int=Field(default=800,ge=1,le=8192),height: int=Field(default=480,ge=1,le=8192)) -> dict[str,object]:
    """在 GTW、GTX 或 GTY 副本中修改启动画面上可见控件的位置和尺寸，保存后重开验证。传入实际 zoom、width、height 及矩形 [X,Y,宽,高]。后台运行，须明确指定目标画面。"""
    return layout_copy(active_gt.resolve(path,pid),output,screen,moves,zoom,width,height)



from layout_gt import BitChange,create_base,duplicate,update_bits


@editor_tool(annotations=create)
def gt_gtx_new_screen(output: str,number: int,title: str,screen: str='',path: str='',pid: int=0) -> dict[str,object]:
    """在 GTW、GTX 或 GTY 副本新增空白基本画面，重开核对编号和标题。省略 screen 自动识别启动画面，传入时严格核对，number 必须未占用。"""
    return create_base(active_gt.resolve(path,pid),output,screen,number,title)


@editor_tool(annotations=create)
def gt_gtx_duplicate(output: str,screen: str,source: tuple[int,int,int,int],target: tuple[int,int,int,int],
                     path: str='',pid: int=0,zoom: int=Field(default=120,ge=25,le=400),
                     width: int=Field(default=800,ge=1,le=8192),height: int=Field(default=480,ge=1,le=8192)) -> dict[str,object]:
    """在 GTW、GTX 或 GTY 启动画面副本复制一个控件并移动。传入实际 zoom、width、height 及原矩形、空白目标 [X,Y,宽,高]。复制继承原绑定，需核对。后台运行，须明确指定目标画面。"""
    return duplicate(active_gt.resolve(path,pid),output,screen,source,target,zoom,width,height)


@editor_tool(annotations=create)
def gt_gtx_momentary(output: str,screen: str,changes: list[BitChange],path: str='',pid: int=0,
                     zoom: int=Field(default=120,ge=25,le=400)) -> dict[str,object]:
    """仅在用户指定地址映射时，修改离线 GTW、GTX 或 GTY 副本可见开关的点动 M 地址。传入实际 zoom，先核对旧值和偏置。重开读回基础地址。不会修改偏置或 PLC。"""
    return update_bits(active_gt.resolve(path,pid),output,screen,changes,zoom)



@editor_tool(annotations=create)
def gt_gtx_check(screen: str='',path: str='',pid: int=0,output: str='') -> dict[str,object]:
    """在 GTW、GTX 或 GTY 临时副本中执行原厂全部画面数据检查。GTW 仅确认检查结束，错误警告为 null。可输出 CSV。省略 screen 自动识别启动画面，传入时严格核对。"""
    from layout_gt import data_check
    return data_check(active_gt.resolve(path,pid),screen,output)

@editor_tool(annotations=create)
def gt_gtx_export(output: str='',screen: str='',path: str='',pid: int=0) -> dict[str,object]:
    """自动在 GOT2000 临时副本上刷新数据浏览器，导出全部画面对象新 CSV。沿用本机已配置的全部画面、全字段和对象类别。省略 screen 自动识别启动画面，传入时严格核对。"""
    from layout_gt import export_objects
    return export_objects(active_gt.resolve(path,pid),screen,output)


for _operation in (gt_gtx_layout,gt_gtx_new_screen,gt_gtx_duplicate,gt_gtx_momentary,gt_gtx_check):
    app.add_tool(_endpoints[_operation.__name__],name=_operation.__name__.replace('gt_gtx_','gt_project_'),annotations=create)


@editor_tool(annotations=create)
def gt_project_export(output: str='',screen: str='',path: str='',pid: int=0,
                      mode: Literal['objects','screens']='objects') -> dict[str,object]:
    """导出新 CSV。GTW 从 GS 离线提取画面或部分对象属性。GTY 经原厂 Screen 或 MCP_All，GTX 仅对象。省略 screen 自动识别启动画面，传入时严格核对。对象表可供 gt_inventory、gt_inspect 和 gt_xref 使用。"""
    from layout_gt import export_objects
    p=active_gt.resolve(path,pid)
    if Path(p).suffix.lower()=='.gtw':return _gs_export(p,output,mode)
    return export_objects(p,screen,output,mode)


@app.tool(annotations=create)
def gt_project_sample(output: str, visible_label: bool=False) -> dict[str,object]:
    """从已验证的本机离线样例生成新 GTW 或 GTY 文件。B-2 含 M100 点动开关，GTY 可指定 visible_label=true 使用含 TEST 标签的样例，禁止下载至设备。"""
    dest=Path(output).resolve()
    sample={'.gtw':('Sample1000.GTW','GT12**-V',640,480,'a5172fed4d5acbc47cb8b51e9893d2bdc18a2c38ef6e8975b84f464fc2aaef51'),
            '.gty':('Sample3000.GTY','GT3715-FHCBD',1920,1080,'0f81e15a43b7a9ab02ed0fd12449725cd1be3f9b8e7d65f921374f4b84d1b812')}.get(dest.suffix.lower())
    if not sample:raise ValueError('请选择新的 .GTW 或 .GTY 文件名')
    name,model,width,height,sha=sample
    if visible_label:
        if dest.suffix.lower()!=".gty":
            raise ValueError("可见标签样例仅支持 GTY")
        name,sha="Sample3000Visible.GTY","afbaa58bbc1efa570c36f3ee13eef6382bdaa37bae3a0425f88641e836732450"
    data=(Path(__file__).resolve().parent/'samples'/name).read_bytes()
    if native_gt.digest(data)!=sha:raise ValueError('原始样例已经发生变化，未创建副本')
    with dest.open('xb') as f:f.write(data)
    result=dict(output=str(dest),sha256=sha,model=model,width=width,height=height,visible_label=visible_label,screen='B-2',zoom=100,
                momentary=dict(rect=[82,82,129,65],address='M100'),note='从本机原厂样例复制，仅供离线测试。')
    gt_background.register_output(result,dest)
    return result

@editor_tool(annotations=create)
def gt_project_audit(output: str='',screen: str='',path: str='',pid: int=0) -> dict[str,object]:
    """只需传 path，自动识别启动画面并生成对象表和原厂检查表。GTW 只提取部分 GS 属性，原厂检查计数未知。output 可指定新目录。"""
    from gt_fast import audit
    source=active_gt.resolve(path,pid)
    if Path(source).suffix.lower()=='.gtw':
        from layout_gt import data_check
        folder=Path(output)
        folder.mkdir()
        table=_gs_export(source,str(folder/'objects.csv'),'objects')
        result=data_check(source,screen,folder/'check.csv')
        if result['sha256']!=table['source_sha256']:
            raise RuntimeError('检查期间源工程变化')
        return dict(startup_screen=result['startup_screen'],errors=None,warnings=None,
                    completed=result['completed'],checked_items=result['checked_items'],
                    objects=table['objects'],screens=table['screens'],opens=1,
                    source_sha256=table['source_sha256'],export=table['output'],check=str(result['output']),
                    display=result.get('display',{}),note=table['note']+result['note'])
    return audit(source,screen,output)


@app.tool(annotations=read)
def gt_id_review(export: str, after: str, offset: int=0, limit: int=40) -> dict[str,object]:
    """离线对比同一工程两份原厂全字段对象表。按画面和功能匹配，分别列出换号、编号被其他功能复用、矩形变化和歧义。只读，不启动编辑器。"""
    from gt_identity import review_csv
    return review_csv(export,after,offset,limit)


@editor_tool(annotations=create)
def gt_gtx_batch_layout(path: str, output: str, expected_sha256: str,
                        changes: list[Placement], width: int=Field(ge=1,le=8192),
                        height: int=Field(ge=1,le=8192), pid: int=0,previews: bool=False) -> dict[str,object]:
    """GOT3000 1.411 支持 GTY 基本画面，GOT2000 1.410 在隔离副本按基本画面或单个 W 窗口和原对象编号调整位置尺寸。窗口须传窗口自身宽高。传入源文件 SHA-256、实际分辨率和 1 至 160 条 screen、id、before、after。矩形为 [x,y,宽,高]。previews=true 时 output 为新目录，合并输出前后 PNG、对象表、检查及完整差异。使用原厂前后检查和冷重开核对，失败不发布。"""
    from gt_batch import apply_layout
    return apply_layout(active_gt.resolve(path,pid),output,changes,width,height,expected_sha256,previews)


@app.tool(annotations=read)
def gt_design_analyze(export: str, width: int | None=Field(default=None,ge=1,le=8192),
                      height: int | None=Field(default=None,ge=1,le=8192)) -> dict[str,object]:
    """离线统计原厂对象表的画面、图片矩形、控件数量和调用目标。可成对提供实际宽高以检查全屏矩形。"""
    from gt_project_data import analyze
    return analyze(records(export),width,height)


@app.tool(annotations=read)
def gt_design_verify(original: str, modified: str, screens: list[str] | None=None,
                     changes: list[PropertyChange | Placement] | None=None,
                     linked_states: bool=False) -> dict[str,object]:
    """离线核验两份原厂全部画面对象 CSV。传入原 changes 清单严格核对布局、GTX 字号/颜色等或 GTY 联动属性（linked_states=true，预期不符查 mismatches）。无清单沿用旧规则，仅允许指定页的简单注释文字色与开关主记录填充色。对齐须查原生证据。"""
    from gt_project_data import verify_export
    return verify_export(original,modified,screens,changes,linked_states)


@editor_tool(annotations=create)
def gt_gtx_patch(path: str, expected_sha256: str=Field(pattern=r"^[0-9a-fA-F]{64}$"),
                 changes: list[PropertyChange | PaletteChange]=Field(min_length=1,max_length=160),
                 output: str="",previews: bool=False,pid: int=0,allow_existing: bool=False,dry_run: bool=False,in_place: bool=False,allow_unrelated: bool=False) -> dict[str,object]:
    """GOT2000 1.410。dry_run=true 时省略 output，先检查 ready 和 items。非连续编号禁止粘贴。简单注释文字色、字号、同规格点阵字体、水平对齐、垂直对齐和固定画面切换或单动作点动 Rect_12 的 ON/OFF 图形颜色、边框色可传 in_place=true 原位修改 1 至 32 项，预检也须同参数。allow_unrelated 与 allow_existing 同时为 true 时原位模式还允许目标页其他可核实编号的越界警告；正式写入须新目录。按明确的 screen、id、field、before（对象表原值）、after（颜色可传六位 RGB、#RRGGBB、RGB(r,g,b) 或三整数数组）修改副本。发布后使用 output_project_id 核验副本。另支持单个 A1 SW_02 位开关，field=OFF图形库配色，before、after 为蓝色或红色，ON 必须为蓝色。默认组方式仅支持简单注释文本颜色、双状态 Rect_12 开关 OFF 图形颜色。组模式1至160项，每个编号仅一次。原位可同编号多属性，同字段不得重复。单独传 allow_existing=true 只接受其他画面前后完全一致的 GT_W00001/2 警告。后台失败检查 ok=false、call_id、stage、error_code，勿自动改用其他写入入口。按 RGB565 精度回读，保留 JPEG。新目录含 project.GTX、receipt.json、原厂前后检查及可选截图。"""
    from gt_validation import patch_rejection
    rejected = patch_rejection(changes, in_place=in_place, allow_existing=allow_existing,
                               allow_unrelated=allow_unrelated, output=output, dry_run=dry_run,
                               previews=previews)
    if rejected:
        raise ValueError(rejected["message"])
    if dry_run:
        from gt_preflight import run
        return run(active_gt.resolve(path,pid),expected_sha256,changes,allow_existing,in_place=in_place,allow_unrelated=allow_unrelated,previews=previews)
    if any(isinstance(c, PaletteChange) for c in changes):
        import gt_palette
        return gt_palette.apply(active_gt.resolve(path,pid),output,expected_sha256,changes[0],allow_existing)
    from gt_patch import apply
    return apply(active_gt.resolve(path,pid),output,expected_sha256,changes,previews,allow_existing,in_place=in_place,allow_unrelated=allow_unrelated)


@editor_tool(annotations=create)
def gt_design_preview(path: str, output: str, expected_sha256: str, screens: list[str] | None=None,
                      pid: int=0, asset_hashes: bool=False, native_groups: bool=False) -> dict[str,object]:
    """GTX 和 GTY 可传 asset_hashes 或 native_groups 核对图片及原生组。隔离打开 GTX 或 GTY 副本，由原厂编辑器导出画面 PNG 到新目录，含编辑器示例值，非现场状态。"""
    from gt_patch import preview
    return preview(active_gt.resolve(path,pid),output,expected_sha256,screens,asset_hashes=asset_hashes,native_groups=native_groups)


gt_profiles.configure(app, gt_profiles.parse() if __name__ == '__main__' else 'full', SCOPE)

if __name__ == '__main__':
    from gt_context import Store
    Store().sweep()
    app.run(transport="stdio")
