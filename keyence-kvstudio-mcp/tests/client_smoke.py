"""Optional integration check with the official MCP Python SDK."""
import asyncio, os
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def run():
    tests=Path(__file__).resolve().parent
    dll=Path(os.getenv("KV_DLL",tests.parent/"src/bin/Release/net10.0-windows/KeyenceKv.dll"))
    params=StdioServerParameters(command=os.getenv("KV_DOTNET","dotnet"),args=[str(dll)])
    if os.getenv("KV_EXE"):params=StdioServerParameters(command=os.environ["KV_EXE"],args=[])
    async with stdio_client(params) as (rx,tx), ClientSession(rx,tx) as c:
        init=await c.initialize()
        print(init.serverInfo.name,init.serverInfo.version,init.protocolVersion)
        tools=(await c.list_tools()).tools
        assert len(tools)==24
        async def call(tool,**args):
            res=await c.call_tool(tool,args)
            assert not res.isError,res.content
            print(tool,"OK")
            return res.structuredContent
        if os.getenv("KV_GOOD"):
            plan=await call("kv_project_preview",path=os.environ["KV_GOOD"],inputPath=str(tests/"batch_demo.st"))
            assert plan["programs"]==1 and plan["functionBlocks"]==1
        if os.getenv("KV_ARCHIVE"):
            table=await call("kv_variable_table",path=os.environ["KV_ARCHIVE"],module="全局",query="_SocketNum",limit=1)
            assert table["globals"]>0 and len(table["items"][0]["comments"])==8
        if os.getenv("KV_TEXT"):
            d=await call("kv_build_diagnostics",path=os.environ["KV_TEXT"],limit=2)
            assert d["errorCount"]==27 and d["nextOffset"]==2 and d["items"][0]["code"]=="214"
        st=str(tests/"demo_cylinder.st")
        assert (await call("kv_status"))["sourceReadOnly"]
        signatures=await call("kv_program_analyze",path=st,view="signatures",systemFbPaths=[str(tests/"iec_timers.st")],module="TON")
        assert signatures["total"]==4
        if os.getenv("KV_MANUAL_TEST"):
            native=await call("kv_program_analyze",path=st,view="signatures",manualCpu="KV-X520",module="MC_Jog")
            assert native["total"]==15 and native["items"][0]["source"]=="kv12_manual"
        if fixture:=os.getenv("KV_PREVIEW_SAMPLE"):
            preview=await call("kv_change_preview",path=fixture,baselinePath=str(tests/"update_before.st"),inputPath=str(tests/"update_after.st"))
            assert preview["mode"]=="compare_replace" and len(preview["diff"]["modules"])==2
        info=await call("kv_project_info",path=st)
        items=await call("kv_list_objects",path=st,kind="program")
        item=await call("kv_read_object",path=st,id=items["items"][0]["id"],fingerprint=info["source"]["fingerprint"])
        assert item["item"]["name"]=="PRG_CylDemo"
        assert (await call("kv_check_inputs",path=str(tests/"demo_cylinder.xml")))["checksPassed"]

        assert (await call("kv_program_analyze",path=st))["modules"]==2
        assert (await call("kv_call_graph",path=st))["total"]==3
        assert (await call("kv_cross_reference",path=st,symbol="bAtWork1",access="write"))["total"]==1
        assert (await call("kv_program_analyze",path=st,view="devices"))["total"]==0
        batch = await call("kv_batch_start",paths=[st,str(tests/"demo_cylinder.xml")])
        for _ in range(60):
            batch=await call("kv_batch_result",batchId=batch["batchId"])
            if batch["state"]!="running": break
            await asyncio.sleep(.1)
        assert batch["state"]=="completed" and batch["completed"]==2
        if archive := os.getenv("KV_ARCHIVE"):
            extra = await call("kv_program_analyze",path=archive,declarationPaths=[st],view="variables")
            assert extra["variables"] > 0
            summary = await call("kv_program_analyze",path=archive)
            assert summary["modules"] > 0
            for tool,key in [("kv_call_graph","calls"),("kv_cross_reference","references")]:
                result = await call(tool,path=archive,fingerprint=summary["fingerprint"],limit=1)
                if summary["nextOffset"] is None:
                    assert result["total"] == sum(row[key] for row in summary["items"])
        if os.getenv("KV_SAMPLE"):
            path=os.environ["KV_SAMPLE"]
            src=await call("kv_project_info",path=path)
            async def start():
                return (await call("kv_native_start",path=path,artifacts="all",fingerprint=src["source"]["fingerprint"]))["jobId"]
            async def wait(job,state):
                for _ in range(110):
                    await asyncio.sleep(.5)
                    r=await c.call_tool("kv_native_result",{"jobId":job,"limit":2})
                    assert not r.isError
                    v=r.structuredContent
                    if v["state"]!="running":break
                assert v["state"]==state and v["sourceUnchanged"],str(v)[:600]
                print("kv_native_result",state,v["nodeCount"],v["treeExportPath"],v["screenshot"])
                return v
            j=await start()
            await call("kv_native_cancel",jobId=j)
            await wait(j,"cancelled")
            v=await wait(await start(),"completed")
            assert v["mapping"]=="matched" and v["screenshot"]=="captured"
            r=next(r for r in v["mnemonicFiles"] if r["bodyLines"])
            part=await call("kv_mnemonic_read",jobId=v["jobId"],nodeId=r["nodeId"],limit=4)
            analysis=await call("kv_program_analyze",jobId=v["jobId"])
            assert analysis["modules"]==v["fileCount"]
            assert all(m["nodeId"] for m in analysis["items"])
            print("verified job modules",analysis["modules"])
            assert part["lines"][1]==";MODULE:"+r["name"]

asyncio.run(run())
