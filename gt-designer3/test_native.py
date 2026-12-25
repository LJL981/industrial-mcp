"""Integration test for the MXF fixture. Pass --editor to run editor checks in an isolated desktop."""
import asyncio
import sys
import json
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from gt_recent import recent

base=Path(__file__).resolve().parent
root=base/'outputs'
source=root/'MXF-V02.GTX'
expected='fc22bde125098932b90e7639efbf67537a9d0ca01617d0f834f1c35e62c1d609'


async def main():
    params=StdioServerParameters(command=sys.executable,args=['-X','utf8',str(base/'server.py')])
    prev=recent()
    async with stdio_client(params) as (r,w),ClientSession(r,w) as client:
        await client.initialize()
        print('tools',len((await client.list_tools()).tools),flush=True)
        async def call(tool,fail=False,**kwargs):
            res=await client.call_tool(tool,kwargs)
            assert res.isError==fail,str(res.content)[:600]
            if not fail:return res.structuredContent or json.loads(res.content[0].text)
        current=await call('gt_connect_current')
        print('connected',[(item['screen'],item['evidence']) for item in current['windows']],flush=True)
        p=str(source)
        info=await call('gt_gtx_comments',path=p,keyword='正转')
        assert info['sha256']==expected and sum(info['counts'].values())==928
        assert any(row['group']==500 and row['number']==12 and row['T2']=='Forward' for row in info['items'])
        edits=[dict(group=400,number=n,field='T1',old=f'XXX{n}轴',value=f'测试{n}轴') for n in [1,2]]
        edits.append(dict(group=400,number=1,field='Color',old='#FFFFFF',value='#FFFF00'))
        draft=await call('gt_gtx_edit',changes=edits,path=p,export=str(root/'MXF-data.csv'))
        assert draft['preview'] and draft['changes'][0]['export_count']==1
        await call('gt_gtx_edit',True,path=p,changes=edits,output=p)
        await call('gt_gtx_edit',True,path=p,changes=edits+edits)
        await call('gt_gtx_edit',True,path=p,changes=[dict(edits[0],old='冲突')])
        await call('gt_gtx_edit',True,path=p,changes=edits,expected_sha256='0'*64)
        new=root/'MXF-V03-text.GTX'
        if not new.exists():
            result=await call('gt_gtx_edit',path=p,changes=edits,output=str(new),expected_sha256=expected)
            assert result['cold_reopen'] and result['verified_comment_groups']==11
            print('cold COM pass',flush=True)
        test=new
        if '--editor' in sys.argv:
            test=root/'MXF-V03-demo.GTX'
            moves=[dict(before=[18,323,105,45],after=[22,323,101,45]),dict(before=[168,323,105,45],after=[172,325,101,43])]
            result=await call('gt_gtx_layout',path=str(new),output=str(test),screen='B-1000',moves=moves)
            assert result['cold_reopen']
            print('reopened rectangles',result['rectangles'],flush=True)
        diff=await call('gt_gtx_compare',original=p,modified=str(test))
        assert diff['total']==2 and diff['items'][0]['after']['Color']=='#FFFF00'
        print('comments diff',diff['total'],'MRU unchanged',prev==recent(),flush=True)


if __name__=='__main__':
    asyncio.run(main())
