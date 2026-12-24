"""Verify native exports against the two local MXF fixtures, in foreground."""
import asyncio
import json
import sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from test_native import base,root,source
from gtd_export import load_export
from gt_recent import recent


async def main():
    params=StdioServerParameters(command=sys.executable,args=['-X','utf8',str(base/'server.py')])
    prev=recent()
    async with stdio_client(params) as (r,w),ClientSession(r,w) as session:
        await session.initialize()
        print('tools',len((await session.list_tools()).tools),flush=True)
        async def call(tool,path,target):
            result=await session.call_tool(tool,dict(path=str(path),screen='B-1000',output=str(target)))
            assert not result.isError,str(result.content)[:500]
            return result.structuredContent or json.loads(result.content[0].text)
        for name,path in [('base',source),('demo',root/'MXF-V03-demo.GTX')]:
            report=root/f'MXF-V03-{name}-objects.csv'
            check=root/f'MXF-V03-{name}-check.csv'
            if not report.exists():
                data=await call('gt_gtx_export',path,report)
                print(name,data['objects'],data['columns'],flush=True)
            if not check.exists():
                info=await call('gt_gtx_check',path,check)
                print(name,info['errors'],info['warnings'],flush=True)
        def diff(which):
            a,b=(load_export(root/f'MXF-V03-{name}-{which}.csv') for name in ['base','demo'])
            assert len(a)==len(b)
            return [(i,a[4][j],u,v) for i,(x,y) in enumerate(zip(a,b)) for j,(u,v) in enumerate(zip(x,y)) if u!=v]
        assert not diff('check')
        print('differences',str(diff('objects'))[:800])
        print('MRU preserved',prev==recent())


if __name__=='__main__':
    asyncio.run(main())
