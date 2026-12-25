"""Isolated editor regression on a dedicated MXF lab copy. Never transfer these generated test files."""
import asyncio
import json
import sys
import tempfile
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from test_native import base,root,source,expected
from native_gt import digest
from gt_recent import recent


async def run(folder):
    assert digest(source.read_bytes())==expected
    params=StdioServerParameters(command=sys.executable,args=['-X','utf8',str(base/'server.py')])
    before=recent()
    async with stdio_client(params) as (r,w),ClientSession(r,w) as session:
        await session.initialize()
        print('tools',len((await session.list_tools()).tools),flush=True)
        async def test(name,filename,**kw):
            res=await session.call_tool(name,dict(screen='B-1000',output=str(folder/filename),**kw))
            assert not res.isError,str(res.content)[:500]
            obj=res.structuredContent or json.loads(res.content[0].text)
            assert obj['cold_reopen']
            print(name,obj['verified'],flush=True)
        await test('gt_gtx_new_screen','base.GTX',path=str(source),number=1903,title='MCP离线验证')
        await test('gt_gtx_duplicate','duplicate.GTX',path=str(source),source=[18,323,105,45],target=[318,372,105,45])
        await test('gt_gtx_momentary','lab.GTX',path=str(folder/'duplicate.GTX'),changes=[
            dict(rect=[318,372,105,45],old='M100',new='M101'),dict(rect=[168,323,105,45],old='M100',new='M102')])
        print('MRU preserved',before==recent(),flush=True)
    assert digest(source.read_bytes())==expected


if __name__=='__main__':
    from pathlib import Path
    with tempfile.TemporaryDirectory(dir=root,ignore_cleanup_errors=True) as folder:
        asyncio.run(run(Path(folder)))
