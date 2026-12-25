"""MCP stdio regression. Uses only new local offline samples, uses isolated editor workers."""
import asyncio
import json
from pathlib import Path
import sys
from datetime import datetime
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from native_gt import digest
from gt_recent import recent
from gtd_export import load_export

ROOT=Path(__file__).resolve().parent


async def main():
    dest=ROOT/'outputs'/'series'/datetime.now().strftime('MCP-%Y%m%d-%H%M%S')
    dest.mkdir(parents=True)
    print(dest,flush=True)
    params=StdioServerParameters(command=sys.executable,args=['-X','utf8',str(ROOT/'server.py')])
    async with stdio_client(params) as (r,w),ClientSession(r,w) as client:
        await client.initialize()
        names=[t.name for t in (await client.list_tools()).tools]
        print(len(names),'tools',flush=True)
        log={'tools':names}
        async def call(tool,**kw):
            print(tool,flush=True)
            response=await client.call_tool(tool,kw)
            assert not response.isError,str(response.content)[:1000]
            result=response.structuredContent or json.loads(response.content[0].text)
            log.setdefault(str(s),[]).append({tool:result})
            (dest/'result.json').write_text(json.dumps(log,ensure_ascii=False,indent=2),encoding='utf-8')
            return result
        for s,ext in [(1000,'.GTW'),(3000,'.GTY')]:
            if len(sys.argv)>1 and str(s) not in sys.argv[1:]:continue
            before=recent(s)
            print('GOT',s,flush=True)
            base=dest/(str(s)+ext)
            sample=await call('gt_project_sample',output=str(base))
            assert (await client.call_tool('gt_project_sample',dict(output=str(base)))).isError
            original=sample['momentary']['rect']
            args=dict(width=sample['width'],height=sample['height'],zoom=sample['zoom'])
            if s==1000:
                screens=await call('gt_screens',path=str(base))
                assert screens['total']==2 and screens['items'][1]['Title']=='MCP离线测试'
                props=await call('gt_objects',path=str(base),entry=screens['items'][1]['entry'])
                assert ['UserName','MCP_TEST_100'] in props['items'][0]['fields']
            path=base
            prev=sample['sha256']
            async def edit(operation,**kwargs):
                nonlocal path,prev
                target=dest/(str(s)+'_'+operation+ext)
                change=await call('gt_project_'+operation,path=str(path),output=str(target),screen='B-2',**kwargs)
                assert change['cold_reopen'] and change['source_sha256']==prev==digest(path.read_bytes())
                path=target
                prev=change['sha256']
                assert digest(path.read_bytes())==prev
                return change
            copied=[284,82,129,65]
            final=[284,162,160,80]
            await edit('duplicate',source=original,target=copied,**args)
            await edit('layout',moves=[dict(before=copied,after=final)],**args)
            changed=await edit('momentary',changes=[dict(rect=final,old='M100',new='M101')],zoom=100)
            assert changed['verified'][0]['address']=='M101'
            await edit('new_screen',number=3,title='MCP验证画面')
            obj=dest/f'{s}_objects.csv'
            screens=dest/f'{s}_screens.csv'
            common=dict(screen='B-3',path=str(path))
            for mode,out in [('screens',screens),('objects',obj)]:
                data=await call('gt_project_export',output=str(out),mode=mode,**common)
                assert data['source_sha256']==prev
            rows=load_export(screens)
            assert {r[rows[4].index('画面')]:r[rows[4].index('标题')] for r in rows[5:] if any(r)}=={
                'B-1':'','B-2':'MCP离线测试','B-3':'MCP验证画面'}
            inv=await call('gt_inventory',path=str(obj))
            assert inv['objects']==(2 if s==1000 else 3)
            for dev,rect in [('M100',original),('M101',final)]:
                matches=await call('gt_xref',path=str(obj),device=dev)
                assert matches['total']==1 and matches['items'][0]['screen']=='B-2'
                obj_fields=matches['items'][0]['fields']
                assert [int(obj_fields[k]) for k in ('X坐标','Y坐标','宽度','高度')]==rect
            result=await call('gt_project_check',output=str(dest/f'{s}_check.csv'),**common)
            assert result['sha256']==prev
            if s==1000:assert result['completed'] and result['errors'] is None and result['warnings'] is None
            else:assert result['errors']==result['warnings']==0
            assert sample['sha256']==digest(base.read_bytes()) and prev==digest(path.read_bytes())
            print('OK',s,'MRU preserved',before==recent(s),flush=True)
            assert before==recent(s)


if __name__=='__main__':
    asyncio.run(main())
