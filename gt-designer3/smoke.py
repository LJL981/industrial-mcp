import asyncio
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from server import root


async def test():
    params = StdioServerParameters(command=sys.executable, args=['-X','utf8',str(Path(__file__).with_name('server.py').resolve())])
    async with stdio_client(params) as (r,w), ClientSession(r,w) as client:
        await client.initialize()
        print([t.name for t in (await client.list_tools()).tools])

        async def call(name, **kwargs):
            result = await client.call_tool(name, kwargs)
            assert not result.isError, result.content
            import json
            return result.structuredContent or json.loads(result.content[0].text)

        print(await call("gt_status"))
        d = root/"GTD3_3000/App/Gmdp3000/GT37FHD"
        if d.exists():
            data = await call("gt_window_resources",directory=str(d),limit=300)
            print("A30",data["total"], sum(row["match"] for row in data["items"]))
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"测试.csv"
            out = p.with_name("副本.csv")
            raw = '编号,内容\r\n1,"复位,按钮"\r\n'.encode("utf-16")
            p.write_bytes(raw)
            args = dict(path=str(p),output=str(out),changes=[dict(row=2,column=2,old="复位,按钮",new="故障复位")])
            await call("gt_edit_table",**args)
            assert (await call("gt_table",path=str(out)))["items"][1][1]=="故障复位"
            assert (await client.call_tool("gt_edit_table",args)).isError
            args["output"]=str(p.with_name("错误.csv"))
            args["changes"][0]["old"]="不匹配"
            assert (await client.call_tool("gt_edit_table",args)).isError
            assert p.read_bytes()==raw and not Path(args["output"]).exists()
            print("CSV OK")
            p.with_suffix(".gty").touch()
            assert (await call("gt_find_projects",directory=folder))["total"]==1
        if len(sys.argv)>1:
            path=sys.argv[1]
            data=await call("gt_screens",path=path,limit=1)
            print("screens",data)
            if data["items"]:
                objects=await call("gt_objects",path=path,entry=data["items"][0]["entry"],limit=1)
                print("objects",objects)
                print("references",(await call("gt_search",path=path,keyword="MonitorDevice",limit=1))["total"])
        print("OK")


if __name__=='__main__':
    asyncio.run(test())
