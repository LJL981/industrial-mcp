from pathlib import Path
import sys,os,subprocess,json,tempfile,shutil,hashlib
base=Path(__file__).resolve().parent
vendor=Path(os.environ.get('ITP18_HOME',r'C:\Program Files (x86)\Inovance Control\InoTouchPad'))
tmp=Path(tempfile.mkdtemp(prefix='itp18_check_'))
source=Path(sys.argv[1]) if len(sys.argv)>1 else vendor/'examples/button/button.hmiproj'
shutil.copytree(source.parent,tmp/'sample',ignore=shutil.ignore_patterns('Backups','*.bak*','*.bk','*.upload'))
p=tmp/'sample'/source.name
before=hashlib.sha256(p.read_bytes()).digest()
proc=subprocess.Popen([sys.executable,'-B','-X','utf8',str(base/'server.py')],env=dict(os.environ,ITP18_OUTPUT=str(tmp/'results')),stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8')
def req(method,**params):
    print(json.dumps(dict(jsonrpc='2.0',id=1,method=method,params=params)),file=proc.stdin,flush=True)
    return json.loads(proc.stdout.readline())['result']
def call(n,fail=False,**kw):
    r=req('tools/call',name='itp18_'+n,arguments=kw)
    d=json.loads(r['content'][0]['text'])
    assert r['isError']==fail,str(d)[:1000]
    print(n,'rejected' if fail else 'OK',str(d.get('screen',''))[:130],flush=True)
    return d
try:
    print(tmp,req('initialize',protocolVersion='2025-06-18'))
    assert len(req('tools/list')['tools'])==6
    call('doctor')
    call('inspect',project=str(p))
    title=dict(type='text',name='BetaTitle',text='测试标题',x=20,y=20,width=340,height=40)
    call('add_screen',True,project=str(p),name='越界',widgets=[dict(title,x=99999)])
    a=call('add_screen',project=str(p),name='MCP测试',widgets=[title])
    b=call('add_widgets',project=a['project'],screen='MCP测试',widgets=[dict(title,type='button',name='StaticBtn',text='示例',y=90),dict(title,type='card',name='BgCard',y=180)])
    c=call('edit',project=b['project'],screen='MCP测试',control='BetaTitle',text='回读验证',x=32,y=24)
    d=call('edit',project=c['project'],screen='MCP测试',new_name='已验证')
    s=call('screen',project=d['project'],screen_id=d['screen']['screen_list_id'])
    ws=s['spec']['widgets']
    print([(w['name'],w['text'],w['x'],w['y']) for w in ws])
    assert len(ws)==3 and any(w['text']=='回读验证' and w['x']==32 and w['y']==24 for w in ws)
    assert hashlib.sha256(p.read_bytes()).digest()==before
    print('PASS',d['project'])
finally:
    proc.stdin.close()
    proc.wait(timeout=15)

