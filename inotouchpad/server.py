"""Local, copy-only MCP for the InoTouchPad 1.8.1.0-5 editor."""
import os, sys, json, hashlib, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
V = 'V1R8C01SPC0Beta'
D = Path(os.environ.get('ITP18_HOME', r'C:\Program Files (x86)\Inovance Control\InoTouchPad')).resolve()
OUT = Path(os.environ.get('ITP18_OUTPUT', ROOT.parent / 'ITP18-Projects')).resolve()
os.environ['ITP_VENDOR_DIR'] = str(D)
os.environ['ITP_DATA_DIR'] = str(OUT.parent / '.itp18-cache')
from itpeasy.app import file_ops as api

HASH = {'InoTouchPad.exe':'e0e1ad1a39ca1da0302e16230cd2fd5a54f7e9404a4b726b54addce8ccc0c5be',
        'sqlite3.dll':'7eb3b33aefbb55485deeccd7ab40994d03e758723c31ea8bacb9a8b9458f8e48'}
def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def doctor():
    match={k:(D/k).is_file() and digest(D/k)==v for k,v in HASH.items()}
    return dict(ok=all(match.values()),target=V,build='1.8.1.0-5',matches=match,
                home=str(D),output=str(OUT),backend='ITPEasy 0.7.9 offline',python=sys.version.split()[0])

S={'type':'string','minLength':1}
I={'type':'integer','minimum':0}
P={'project':dict(S,description='本机已保存的 .hmiproj 绝对路径，写入前请关闭源工程。')}
def obj(props,req):
    return dict(type='object',properties=props,required=req,additionalProperties=False)
W=obj(dict(type={'enum':['text','button','card']},name=S,x=I,y=I,width=dict(I,minimum=1),
           height=dict(I,minimum=1),text=S,variant=S),['type','name','x','y','width','height'])
WS=dict(type='array',items=W,minItems=1,maxItems=200)
TOOLS={}
def tool(n,desc,props,req,write=False):
    TOOLS[n]=dict(name=n,description=desc,inputSchema=obj(props,req),
                  annotations=dict(readOnlyHint=not write,destructiveHint=False,openWorldHint=False))
tool('itp18_doctor','核验 V1R8C01SPC0Beta 主程序与数据库组件。',{},[])
tool('itp18_inspect','读取设备、画面 ID 和变量。可按名称搜索变量。',P|dict(query=S,offset=I,limit=dict(I,minimum=1,maximum=500)),['project'])
tool('itp18_screen','按 screen_list_id 导出单画面控件 JSON，检查 report 中的遗漏。',P|dict(screen_id=I),['project','screen_id'])
tool('itp18_add_screen','在新工程副本中添加普通画面。像素坐标，按钮无动作。',P|dict(name=S,widgets=WS),['project','name','widgets'],True)
tool('itp18_add_widgets','在新副本中向已有普通画面追加静态控件，screen 为画面名。',P|dict(screen=S,widgets=WS),['project','screen','widgets'],True)
tool('itp18_edit','在新副本中修改现有控件文字或位置，或重命名画面。按原名称定位。',P|dict(screen=S,control=S,text=S,x=I,y=I,new_name=S),['project','screen'],True)

def validate(a,s,path='arguments'):
    if 'enum' in s:
        if a not in s['enum']: raise ValueError(path+' 可选 '+str(s['enum']))
        return
    t=s['type']
    if type(a) is not {'object':dict,'string':str,'integer':int,'array':list}[t]: raise ValueError(path+' 需要 '+t)
    if t=='object':
        props=s['properties']
        bad=(set(s['required'])-a.keys())|(a.keys()-props.keys())
        if bad: raise ValueError(path+' 缺失或多余字段 '+str(bad))
        for k,v in a.items(): validate(v,props[k],path+'.'+k)
    elif t=='array':
        if not 1<=len(a)<=200: raise ValueError('控件数量应为 1 到 200')
        for i,v in enumerate(a): validate(v,s['items'],f'{path}[{i}]')
    elif t=='integer':
        if not s['minimum']<=a<=s.get('maximum',2147483647): raise ValueError(path+' 超出范围')
    elif not a.strip() or len(a)>4096 or '\0' in a: raise ValueError(path+' 字符串无效')

def origin(c,p,info):
    # Beta stores ordinary screens in the middle of a 3x3 scene.
    markers=c.query(p,"SELECT name FROM sqlite_master WHERE type='table' AND name IN ('LabelTagSetting','DBFieldList','IoMonitorList')")
    if len(markers)==3:
        return tuple(info['device']['screen_size'])
    if markers: raise ValueError('未知工程结构，请先用指定 Beta 版本另存工程')
    return 0,0

def read_screen(c,p,sid,offset):
    data=api.export_hmiproj_spec(p,screen_id=sid,include_provenance=False,include_engineering_data=False,codec=c)
    for w in data.get('spec',{}).get('widgets',[]):
        for k,v in zip(('x','y','x2','y2'),offset*2):
            if w.get(k) is not None: w[k]-=v
    data['scene_origin']=offset
    return data

def run(n,a):
    validate(a,TOOLS[n]['inputSchema'])
    status=doctor()
    if n=='itp18_doctor': return status
    if not status['ok']: raise ValueError('本机版本或组件不匹配，请运行 itp18_doctor')
    p=Path(a['project'])
    if not p.is_absolute() or p.drive.startswith('\\') or p.suffix.lower()!='.hmiproj' or not p.is_file():
        raise ValueError('请指定本机 .hmiproj 绝对路径')
    p=p.resolve()
    c=api.NativeSqliteCodec(vendor_dir=D)
    if n=='itp18_screen':
        info=api.inspect_hmiproj(p,include_tags=False,codec=c)
        s=next((s for s in info['screens'] if s['screen_list_id']==a['screen_id']),None)
        if not s or s['kind']!='normal': raise ValueError('需要普通画面 ID')
        return read_screen(c,p,a['screen_id'],origin(c,p,info))
    if n=='itp18_inspect':
        info=api.inspect_hmiproj(p,tag_query=a.get('query'),tag_offset=a.get('offset',0),tag_limit=a.get('limit',50),codec=c)
        info.pop('info',None)
        info['scene_origin']=origin(c,p,info)
        return info
    if OUT.is_relative_to(p.parent): raise ValueError('源工程目录不能包含输出根目录')
    before=digest(p)
    info=api.inspect_hmiproj(p,include_tags=False,codec=c)
    ox,oy=origin(c,p,info)
    screens={s['name']:s for s in info['screens'] if s['visible'] and s['kind']=='normal'}
    if 'screen' in a and a['screen'] not in screens: raise ValueError('未找到画面 '+a['screen'])
    if a.get('name',a.get('new_name')) in screens: raise ValueError('画面重名')
    out=OUT/uuid.uuid4().hex[:16]
    dst=out/p.name
    if n=='itp18_edit':
        ops=[]
        target=dict(screen=a['screen'],control=a.get('control'))
        if 'new_name' in a:
            if len(a)!=3: raise ValueError('重命名画面请单独调用')
            ops=[dict(op='rename_screen',screen=a['screen'],new_name=a['new_name'])]
        else:
            if not target['control']: raise ValueError('需要 control')
            if 'text' in a: ops.append(dict(op='set_control_text',**target,text=a['text']))
            if 'x' in a or 'y' in a:
                if not {'x','y'}<=a.keys(): raise ValueError('需要 x 和 y')
                s=read_screen(c,p,screens[a['screen']]['screen_list_id'],(ox,oy))
                current=next(i for i in s['spec']['widgets'] if i['name']==a['control'])
                w,h=info['device']['screen_size']
                if a['x']+current['width']>w or a['y']+current['height']>h: raise ValueError('位置超出画面')
                ops.append(dict(op='move_control',**target,dx=a['x']-current['x'],dy=a['y']-current['y']))
        if not ops: raise ValueError('未指定改动')
        OUT.mkdir(parents=True,exist_ok=True)
        r=api.patch_hmiproj(p,dst,ops,codec=c)
    else:
        w,h=info['device']['screen_size']
        items=a['widgets']
        if len({i['name'] for i in items})!=len(items): raise ValueError('控件重名')
        for i in items:
            if i['x']+i['width']>w or i['y']+i['height']>h: raise ValueError(i['name']+' 超出画面')
        args=dict(action='widgets',target=a.get('screen'),widgets=items)
        if 'name' in a: args=dict(action='screen',screen=dict(screen_name=a['name'],screen_key='mcp_'+out.name,widgets=items))
        OUT.mkdir(parents=True,exist_ok=True)
        from itpeasy.backend.file.append import scene_origin
        token=scene_origin.set((ox,oy))
        try: r=api.append_hmiproj_spec(p,out,codec=c,**args)
        finally: scene_origin.reset(token)
    if not r.get('ok') or not r.get('audit',{}).get('passed'): raise ValueError(str(r)[:1200])
    if digest(p)!=before: raise RuntimeError('源文件在处理期间变化，请勿使用此结果')
    check=api.inspect_hmiproj(dst,include_tags=False,codec=c)
    name=a.get('name') or a.get('new_name') or a['screen']
    screen=next(s for s in check['screens'] if s['name']==name)
    return dict(ok=True,project=str(dst),screen=screen,audit=True,source_sha256=before,
                warnings=r.get('warnings',[]),note='离线副本，需在编辑器复核并重新编译。')

def rpc(m):
    method=m.get('method')
    params=m.get('params',{})
    if 'id' not in m: return
    response=dict(jsonrpc='2.0',id=m['id'])
    if method=='initialize':
        v=params.get('protocolVersion')
        result=dict(protocolVersion=v if v in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25') else '2025-06-18',
                    capabilities={'tools':{'listChanged':False}},serverInfo=dict(name='inotouchpad-v18',version='1.0.0'))
    elif method=='ping': result={}
    elif method=='tools/list': result=dict(tools=list(TOOLS.values()))
    elif method=='tools/call':
        try: data=run(params['name'],params.get('arguments',{}))
        except Exception as e: data=dict(ok=False,error=str(e))
        result=dict(isError=data.get('ok') is False,content=[dict(type='text',text=json.dumps(data,ensure_ascii=False,default=str))])
    else: return response|{'error':dict(code=-32601,message='Method not found')}
    return response|dict(result=result)

if __name__=='__main__':
    for line in sys.stdin.buffer:
        try: reply=rpc(json.loads(line))
        except Exception as e: reply=dict(jsonrpc='2.0',id=None,error=dict(code=-32600,message=str(e)))
        if reply is not None: print(json.dumps(reply),flush=True)
