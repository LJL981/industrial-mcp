"""Read-only GX3 supplement for the GXWorks Agent stdio server. Python >=3.11."""
import sys,json,re,threading,subprocess,zipfile,sqlite3,contextlib
from pathlib import Path
from xml.etree import ElementTree as ET

TOOLS={}
def register(name,desc,**fields):
    props={'path':{'type':'string','description':'已保存的本机 .gx3 文件绝对路径'},
           'offset':{'type':'integer','minimum':0},'limit':{'type':'integer','minimum':1,'maximum':100},
           **{k:{'type':'string','minLength':1} for k in fields}}
    TOOLS[name]={'name':name,'description':desc+' 只读磁盘快照，按 next_offset 翻页。',
      'annotations':{'readOnlyHint':True,'destructiveHint':False,'openWorldHint':False},
      'inputSchema':{'type':'object','properties':props,'required':['path',*fields],'additionalProperties':False}}
register('gx3_inline_st','按梯形图内嵌 ST 引用 ID 关联正文，返回来源、存储位置和分段代码。')
register('gx3_ladder_symbols','还原 LD 内部标签和指令符号；保留原始表顺序，不能作为执行图。')
register('gx3_find_usage','按 query 文本查 ST、内嵌 ST 和梯形图符号。标注简单直接赋值，其余命中需复核。',query=True)
register('gx3_case_review','检查 ST 整数步序 CASE 的未定义目标和同分支末尾覆盖候选。启发式，不证明可达性。')


register('gx3_ld_paths','解析 V1 常规梯形图的触点、坐标、竖线和输出前置条件。仅支持可验证的串联及分支，未识别结构返回限制。')
register('gx3_fbd_steps','读取 FBD 引脚反相、连接及保存的 StepInfo 图形对象首个 MilID，按表内顺序列出。')
register('gx3_memory_audit','汇总软元件存储的 DevCode、范围、记录数量、非零字节。不猜测未证实的设备类型。')
register('gx3_hardware','读取 UnitConfig 模块名称、CPU.PRM 程序名线索及参数文件。')
register('gx3_indexed_io','列出 ST 变址和间接访问语句、来源行号。实际地址需结合运行索引和指针。')

def ld_paths(text,resolve):
    raw,body=text.split(':cb{',1)
    parts=raw.split(':')
    n=int(parts[1])
    words=parts[2+n:]
    if len(words)!=n or body.count('#')!=n or any(int(a)!=len(b) for a,b in zip(parts[2:2+n],words)):
        raise ValueError('符号长度不符')
    words=[re.sub(r'_lid/(\d+)/(\d+)',resolve,w) for w in words]
    links=[tuple(map(int,k)) for k in re.findall(r'v\{pos=(\d+),(\d+)\}',body)]
    cells={}; outputs=[];cur=0
    for spec,x,y in re.findall(r'e\{s=(.*?):pos=(\d+),(\d+)\}',body):
        xy=int(x),int(y)
        tokens=words[cur:cur+spec.count('#')];cur+=len(tokens)
        if not tokens or xy in cells:raise ValueError('重复或无标识')
        it=iter(tokens)
        decoded=re.sub('#',lambda m:next(it),spec)
        devices=re.findall(r'd\{s=(\w+):a=(\d+)',decoded)
        typ='contact' if 'op=ct{' in spec else 'action'
        if typ=='contact' and tokens[0] not in ['a','b']:raise ValueError('特殊触点')
        cell=dict(x=xy[0],y=xy[1],op=tokens[0],symbols=tokens[1:],devices=[v+i for v,i in devices])
        if typ=='contact':
            arg=cell['devices'][0] if devices else tokens[1]
            if 'A{a=' in spec:arg+='['+(tokens[3] if len(tokens)>3 else tokens[2])+']'
            cell['test']=('NOT ' if tokens[0]=='b' else '')+arg
        cells[xy]=cell
    if cur!=n:raise ValueError('未解析的元素')
    def path(x,y):
        seq=[]
        while x:
            if (x-1,y) in cells:
                v=cells[x-1,y]
                if 'test' not in v or (x,y) in links:raise ValueError('汇流或非串联支路')
                seq.append(v['test']);x-=1
            elif (x,y) in links and y>0:y-=1
            else:raise ValueError('未定位左侧支路')
        return list(reversed(seq))
    for (x,y),v in cells.items():
        if 'test' not in v:
            try:v['series_contacts']=path(x,y)
            except ValueError as ex:v['unresolved']=str(ex)
            outputs.append(v)
    return dict(vertical=links,actions=outputs)

def extra(name,z,db,rows,resolve):
    members=sorted(z.namelist())
    if name=='gx3_fbd_steps':
        ids={}; steps={}
        for s in members:
            if not s.endswith('_StepInfo.db'):continue
            with db(s) as c:
                for pos,bid in c.execute('select Pos,BlockID from T_Block'):
                    ids[bid]=(s,pos)
                for bid,mid,txt in c.execute("select BlockID,MilID,SourcePosition from T_SourcePos where SourcePosition like 'GraphicObjectId=%' order by MilID"):
                    steps.setdefault((bid,txt),mid)
        for s in members:
            if not s.endswith('_FBDDB.db'):continue
            with db(s) as c:
                for uid,xml in c.execute('select id,data from worksheet'):
                    bid='{'+uid.split('/')[-1].upper()+'}'
                    src,pos=ids.get(bid,('',None))
                    root=ET.fromstring(xml)
                    for canvas in root:
                        names={t.get('localId'):t.findtext('expression') or t.get('instanceName') for t in canvas}
                        for b in canvas.findall('block'):
                            key=b.get('localId')
                            pins=[]
                            for p in b.findall('inputVariables/variable'):
                                for w in p.findall('connectionPointIn/connection'):
                                    var=w.get('refLocalId')
                                    pins.append([p.get('formalParameter'),names.get(var),p.get('negated')=='true'])
                            rows.append(dict(source=s,step_source=src,worksheet_pos=pos,first_mil=steps.get((bid,'GraphicObjectId='+key)),instance=b.get('instanceName'),inputs_name_source_negated=pins))
        rows.sort(key=lambda r:(r['step_source'],r['worksheet_pos'] or 0,r['first_mil'] if r['first_mil'] is not None else 1e10))
    if name=='gx3_hardware':
        if 'UnitConfig.dat' in members:
            with db('UnitConfig.dat') as c:
                for k,t,x in c.execute('select ObjectID,ObjectName,ObjectPointX from Object order by ObjectPointX'):
                    rows.append(dict(object_id=k,model=t,layout_x=x))
        for s in members:
            if s.endswith(('.PRM','.w3pa')):
                r=dict(source=s,size=z.getinfo(s).file_size)
                if s=='CPU.PRM' and r['size']<2000000:
                    r['text_markers']=re.findall(r'[A-Za-z_][A-Za-z_0-9]{3,}',z.read(s).decode('utf-16le','ignore'))[:40]
                rows.append(r)
    for s in members:
        if name=='gx3_memory_audit' and s.endswith('_DM.db'):
            with db(s) as c:
                data={}
                for seq,code,ext,no,start,size,blob in c.execute('select MemorySEQ,DevCode,ExtCode,ExtNo,DevNo,MemSize,MemData from MEMORY_DATA order by DevCode,DevNo'):
                    item=data.setdefault((code,ext,no),dict(source=s,dev_code=code,ext=ext,ext_no=no,segments=[],nonzero_bytes=0))
                    item['segments'].append([seq,start,size])
                    item['nonzero_bytes']+=len(blob)-blob.count(b'\0')
                rows.extend(data.values())
        if name=='gx3_ld_paths' and s.endswith('_LDDB.db'):
            with db(s) as c:
                for pos,t in c.execute('select pos,data from LadderBlocks order by pos'):
                    row=dict(source=s,pos=pos)
                    if ':cb{' in t and 'es=[' in t:
                        try:row.update(ld_paths(t,resolve))
                        except (ValueError,IndexError,StopIteration) as ex:row['unresolved']=str(ex)
                    elif ':fbcs{' in t:
                        head,body=t.split(':fbcs{',1)
                        fields=head.split(':');words=fields[2+int(fields[1]):]
                        if len(words)!=body.count('#'):row['unresolved']='FB 引脚标识数不一致'
                        else:
                            it=iter(words)
                            row['fb_pin_graph']=re.sub(r'_lid/(\d+)/(\d+)',resolve,re.sub('#',lambda m:next(it),body))
                    else:continue
                    rows.append(row)
        if name=='gx3_indexed_io' and s.endswith(('_STDB.db','_LDDB.db')):
            with db(s) as c:
                table='StBlocks' if s.endswith('_STDB.db') else 'IstBlocks'
                for block,t in c.execute('select id,data from '+table):
                    code=re.sub(r'//[^\n]*|\(\*.*?\*\)',lambda m:'\n'*m.group().count('\n'),t or '',flags=re.S)
                    for line,v in enumerate(code.split('\n'),1):
                        if re.search(r'@\w+|\b(?:[A-Z]+\d+)?Z\d+\b|\bD7998\b',v,re.I):
                            rows.append(dict(source=s,block=block,line=line,text=v.strip()[:600]))


def cases(code):
    token=re.compile(r'\bCASE\s+([a-z_]\w*)\s+OF\b|\bEND_CASE\b|(?<![\w.])(-?\d+)\s*:(?!=)|\b([a-z_]\w*)\s*:=\s*(-?\d+)\s*;',re.I)
    stack=[]
    for m in token.finditer(code):
        var,step,lhs,target=m.groups()
        line=code.count('\n',0,m.start())+1
        if var:
            stack.append([var,{},line,None,m.end()])
        elif not stack:continue
        elif step:
            stack[-1][3]=int(step)
            stack[-1][1][int(step)]=[]
        elif lhs:
            v,arms,start,arm,begin=stack[-1]
            if arm is not None and lhs.lower()==v.lower():
                arms[arm].append((int(target),line,m.start(),m.end()))
        else:
            v,arms,start,arm,begin=stack.pop()
            if not arms:continue
            for key,items in arms.items():
                for dest,ln,_,_ in items:
                    if dest not in arms:
                        yield dict(variable=v,case_line=start,step=key,line=ln,target=dest,check='目标无单独整数分支，核对范围、ELSE、结束及等待状态')
                if len(items)>1:
                    a,b=items[-2:]
                    if re.fullmatch(r'\s*(?:END_IF\s*;\s*)*',code[a[3]:b[2]],re.I):
                        yield dict(variable=v,case_line=start,step=key,line=b[1],target=b[0],previous_line=a[1],previous_target=a[0],check='连续赋值，后写可能覆盖前写')

def analyze(name,args):
    p=Path(args['path'])
    if not p.is_absolute() or p.suffix.lower()!='.gx3' or str(p).startswith('\\\\'):raise ValueError('需要本机 .gx3 绝对路径')
    offset=args.get('offset',0);limit=args.get('limit',30)
    if not isinstance(offset,int) or offset<0 or not isinstance(limit,int) or not 1<=limit<=100:raise ValueError('分页参数错误')
    q=args.get('query','').strip().lower()
    if name=='gx3_find_usage' and not q:raise ValueError('请输入查询文本')
    rows=[];used=set();labels={};bound=refs=0
    with zipfile.ZipFile(p) as z:
        if z.getinfo('!!Config.xml').file_size>1000000:raise ValueError('异常配置大小')
        config=ET.fromstring(z.read('!!Config.xml').decode('utf-8-sig')).find('Config')
        if config is None or config.get('ArchiveType')!='0' or config.get('Keyword'):raise ValueError('仅支持未保护的标准 GX3 存档')
        @contextlib.contextmanager
        def db(member):
            if z.getinfo(member).file_size>128*1024*1024:raise ValueError('数据库超过读取上限')
            with contextlib.closing(sqlite3.connect(':memory:')) as c:
                c.deserialize(z.read(member))
                c.execute('pragma trusted_schema=off')
                c.execute('pragma query_only=on')
                yield c
        if 'LabelData.db' in z.namelist():
            with db('LabelData.db') as d:
                labels={(str(i),str(j)):s for i,j,s in d.execute('select LabelID,RowID,ColumnStrValue from ColumnDataTbl where ColumnID=2') if s}
        def resolve(m):
            used.add(m.groups())
            return labels.get(m.groups(),m.group())
        def emit(meta,s):
            for k in range(0,max(1,len(s)),1600):
                rows.append(dict(meta,char_offset=k,text=s[k:k+1600]))
        def st(meta,s):
            code=re.sub(r"//[^\n]*|\(\*.*?\*\)|'(?:[^']|'')*'|\"[^\"]*\"",lambda m:'\n'*m.group().count('\n'),s,flags=re.S)
            if name=='gx3_case_review':
                rows.extend(dict(meta,**hit) for hit in cases(code))
            if name=='gx3_find_usage':
                for no,line in enumerate(code.split('\n'),1):
                    if q in line.lower():
                        write=bool(re.match(re.escape(q)+r'\s*:=',line.strip(),re.I))
                        emit(dict(meta,line=no,kind='直接赋值' if write else '文本引用'),line.strip())
        for src in sorted(z.namelist()):
            if src.endswith('_LDDB.db'):
                with db(src) as c:
                    inline={i.split('/')[-1].replace('-','').lower():s or '' for i,s in c.execute('select id,data from IstBlocks')}
                    for pos,t in c.execute('select pos,data from LadderBlocks order by pos'):
                        meta=dict(source=src,pos=pos)
                        decoded=re.sub(r'_lid/(\d+)/(\d+)',resolve,t)
                        sym=re.split(r':(?:fbcs|cb|st|end)\{',decoded)[0]
                        if name=='gx3_ladder_symbols' or (name=='gx3_find_usage' and q in sym.lower()):
                            emit(dict(meta,kind='LD符号序列'),sym)
                        for key in re.findall(r'\.I\+ST([a-fA-F0-9]{32})',t):
                            key=key.lower();refs+=1
                            s=inline.get(key,'')
                            bound+=bool(s.strip())
                            origin=dict(meta,inline_id=key,matched=key in inline)
                            if name=='gx3_inline_st':emit(origin,s)
                            else:st(origin,s)
            if src.endswith('_STDB.db') and name in ('gx3_case_review','gx3_find_usage'):
                with db(src) as c:
                    for i,pos,s in c.execute('select id,pos,data from StBlocks order by pos'):
                        st(dict(source=src,pos=pos,block=i),s or '')
        extra(name,z,db,rows,resolve)
    page=[];size=0
    for row in rows[offset:offset+limit]:
        size+=len(json.dumps(row,ensure_ascii=False))
        if page and size>18000:break
        page.append(row)
    end=offset+len(page)
    return dict(cpu=config.get('Unit'),inline_refs=refs,inline_nonempty=bound,ld_labels=len(used),
                unresolved_labels=len(used-labels.keys()),total=len(rows),items=page,next_offset=end if end<len(rows) else None,
                scope='只读静态提取。pos 为存储位置。未验证扫描顺序、动态寻址、FB 图及实际执行。')

def main():
    child=subprocess.Popen(sys.argv[1:],stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    lock=threading.Lock();pending=set()
    def output(msg):
        with lock:
            sys.stdout.buffer.write(json.dumps(msg,ensure_ascii=False,separators=(',',':')).encode()+b'\n')
            sys.stdout.buffer.flush()
    def receive():
        for line in child.stdout:
            try:r=json.loads(line)
            except ValueError:continue
            if r.get('id') in pending and 'method' not in r:
                pending.discard(r['id'])
                result=r.get('result',{})
                if 'tools' in result and not result.get('nextCursor'):
                    old={t['name'] for t in result['tools']}
                    result['tools'].extend(v for k,v in TOOLS.items() if k not in old)
            output(r)
    reader=threading.Thread(target=receive,daemon=True);reader.start()
    try:
        for line in sys.stdin.buffer:
            m=json.loads(line)
            params=m.get('params') or {};name=params.get('name')
            if m.get('method')=='tools/call' and name in TOOLS:
                try:
                    data=analyze(name,params.get('arguments',{}))
                    result={'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'structuredContent':data}
                except Exception as e:
                    result={'isError':True,'content':[{'type':'text','text':str(e)}]}
                output({'jsonrpc':'2.0','id':m['id'],'result':result})
            else:
                if m.get('method')=='tools/list':pending.add(m['id'])
                child.stdin.write(line);child.stdin.flush()
    finally:
        child.stdin.close()
        try:child.wait(4)
        except subprocess.TimeoutExpired:child.terminate()
        reader.join(2)
if __name__=='__main__':main()


