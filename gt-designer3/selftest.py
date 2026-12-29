"""Run a local stdio handshake and an offline GOT1000 address lookup. No editor writes."""
import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


async def verify():
    with TemporaryDirectory(prefix="gt_mcp_smoke_") as tmp:
        cfg = StdioServerParameters(command=sys.executable, args=["-B","-X","utf8",str(ROOT/"server.py")],
                                    env={**os.environ,"LOCALAPPDATA":tmp})
        async with stdio_client(cfg) as (r,w), ClientSession(r,w) as c:
            await c.initialize()
            async def call(name,**kw):
                result = await c.call_tool(name, kw)
                require(not result.isError, name + " failed: " + str(result.content)[:250])
                return result.structuredContent or json.loads(result.content[0].text)
            st=await call("gt_status")
            if (ROOT/"OFFLINE_ONLY").is_file():
                require(st.get("offline_only") is True and st.get("native_session_ready") is False,
                        "Offline-only marker was not applied")
            names={t.name for t in (await c.list_tools()).tools}
            require(st.get("version")=="0.10.28", "Unexpected MCP version")
            require(len(names)==53 and {"gt_gtx_patch","gt_project_export","gt_xref"} <= names, "Tool mismatch")
            bad = await call("gt_gtx_patch", path=str(Path(tmp)/"missing.GTX"),
                             output=str(Path(tmp)/"unused"),expected_sha256="0"*64,
                             changes=[dict(screen="B-1",id=10000,field="OFF图形库配色",before="蓝色",after="红色")])
            require(bad.get("ok") is False and bad.get("stage")=="preflight" and
                    len(bad.get("call_id",""))==32 and bad.get("error_code"),"Patch diagnostic missing")
            visible=await call("gt_project_sample",output=str(Path(tmp)/"demo.GTY"),visible_label=True)
            sample=await call("gt_project_info",path=visible["project_file"])
            require(visible["visible_label"] and visible["output_project_id"]==sample["project_id"]
                    and visible["sha256"]==sample["sha256"],"GTY sample registration failed")
            demo=Path(tmp)/"demo.GTW"
            csv=Path(tmp)/"objects.csv"
            await call("gt_project_sample",output=str(demo))
            table=await call("gt_project_export",path=str(demo),output=str(csv),mode="objects")
            require(table["execution"]=="offline" and table["screens"]==2,"GTW export failed")
            windows=await call("gt_check",project_id=str(csv),mode="window_instances")
            require(windows.get("ok") and "definitions" in windows,"Window route unavailable")
            hits=await call("gt_xref",path=str(csv),screen="B-2",device="M100")
            require(hits["total"]==1 and hits["items"][0]["label"]=="MCP_TEST_100","GTW lookup failed")
            print(json.dumps(dict(version=st["version"],tools=len(names),execution=table["execution"],
                                  screen="B-2",M100=hits["total"],label=hits["items"][0]["label"],
                                  installed=st.get("installed",{}),status_error=bool(st.get("error"))),
                             ensure_ascii=False))
            if st.get("error"):
                print("Warning: native editor window status unavailable. Check Windows PowerShell.")


async def profiles():
    with TemporaryDirectory(prefix="gt_profiles_") as folder:
        for mode,count in [("lite",11),("standard",27),("full",53)]:
            cfg=StdioServerParameters(command=sys.executable, args=["-B","-X","utf8",str(ROOT/"server.py"),"--profile",mode],
                env={**os.environ, "LOCALAPPDATA":folder, "GT_MCP_DIAGNOSTICS":"1"})
            async with stdio_client(cfg) as (r,w), ClientSession(r,w) as c:
                init=await c.initialize()
                tools=(await c.list_tools()).tools
                require(len(tools)==count and "gt_project_info" in init.instructions,mode)
                async def query(name, **kw):
                    result=await c.call_tool(name,kw)
                    require(not result.isError, str(result.content)[:300])
                    return result.structuredContent or json.loads(result.content[0].text)
                st=await query("gt_status",timings=True)
                require(st["profile"]==mode and st["tools"]==count,mode)
                require(st["version"]=="0.10.28" and st["response_chars"]>=2000,"Status mismatch")
                require("gt_build" in {t.name for t in tools},"Missing build entry")
                planned=await query("gt_build",plan=dict(series=2000,model="GT25**-W",width=800,height=480,
                                   font="轮廓黑体",plc="iQ-F"))
                require(planned.get("state")=="validated" and not planned["native_check"],"Build preflight failed")
                require("geometry_summary" in planned and "execution_conditions" in planned,"Incomplete engineering preflight")
                if (ROOT/"OFFLINE_ONLY").is_file():
                    require(planned.get("offline_only") is True and planned.get("native_session_ready") is False
                            and planned.get("native_build")=="wizard_blocked","Unexpected native build readiness")
                params=next(t.inputSchema["properties"] for t in tools if t.name=="gt_modify")
                require({"previews","linked_states"}<=params.keys(),"Stale tool schema")
                schemas={t.name:t.inputSchema["properties"] for t in tools}
                build_schema=next(t.inputSchema for t in tools if t.name=="gt_build")
                require({"empty_template","page_creation"} <= build_schema["$defs"]["Plan"]["properties"].keys(),"Missing page schema")
                require({"native","reference"}==set(build_schema["$defs"]["PageCreation"]["properties"]["method"]["enum"])
                        and {"reserved_words","stride_words","offset_words"}<=build_schema["$defs"]["StringSpec"]["properties"].keys()
                        and {"completion_source","cancel_bit","timeout_ms"}<=build_schema["$defs"]["NumberSpec"]["properties"].keys(),
                        "Missing dynamic data or window fields")
                require("timing_since" in schemas["gt_status"]
                        and {"comparison","samples","object_export","screen_export","before_save_export","evidence_receipt"}<=schemas["gt_build"].keys()
                        and not planned.get("executable") and "next_args" not in planned
                        and "manifest" in schemas["gt_check"]["reported_addresses"]["description"]
                        and "GTX" in schemas["gt_compare"]["linked_states"]["description"]
                        and not params["previews"]["default"], "Client parameter guidance missing")
                require({"refresh","include_languages","reported_addresses","output"} <= schemas["gt_check"].keys()
                        and {"changes","linked_states"} <= schemas["gt_compare"].keys(), "Verification schema missing")
                if mode=="full":
                    require("auto_page" in schemas["gt_gtx_compare"] and "changes" in schemas["gt_design_verify"]
                            and "visible_label" in schemas["gt_project_sample"], "Full schema missing")
                project=await query("gt_project_info",path=str(ROOT/"samples/Sample1000.GTW"))
                pid=project["project_id"]
                summary=await query("gt_check",project_id=pid,mode="summary")
                require(summary["resolution"]==[640,480] and summary["recognized_screens"]==2,str(summary))
                manifest=await query("gt_check",project_id=pid,mode="manifest",reported_addresses=["M100"])
                require(manifest.get("complete") and manifest["address_check"]["match"] and
                        Path(manifest["manifest"]).is_file(),str(manifest))
                invalid_color=await query("gt_modify",project_id=pid,dry_run=True,
                    changes=[dict(screen="B-2",id=10000,field="文本颜色",before="白",after="RGB(256,0,0)")])
                require(invalid_color.get("error_code")=="INVALID_COLOR" and
                        invalid_color.get("dispatched") is False and invalid_color.get("write_attempted") is False,
                        "Expected rejection before dispatch")
                status=await query("gt_status",timings=True,timing_since=st["timing_summary"]["snapshot_id"])
                if status.get("result_file"):
                    from hashlib import sha256
                    raw=Path(status["result_file"]).read_bytes()
                    require(sha256(raw).hexdigest()==status["result_sha256"],"Status digest mismatch")
                    status=json.loads(raw)
                delta=status["timing_delta"]
                require(delta["ok"] and delta["summary"]["input_rejections"]==1 and
                        delta["summary"]["execution_failures"]==0 and delta["checks"]["manifest"]["calls"]==1,
                        "Interval statistics mismatch")
                require(status["check_timings"]["manifest"]["calls"]==1
                        and status["timing_summary"]["excludes_current_call"],"Manifest timing missing")
                if mode!="lite":
                    addresses=await query("gt_address_summary",source=pid)
                    require(addresses["total"]==1,str(addresses))
                    timing=await query("gt_status",timings=True)
                    require(timing["timings"]["gt_address_summary"]["calls"]==1,"missing statistics")
                listing=await query("gt_screen_list",project_id=pid)
                require(listing["total"]==2,str(listing))
                hit=await query("gt_lookup",project_id=pid,keyword="M100",device=True)
                require(hit["total"]==1 and hit["items"][0]["screen"]=="B-2",str(hit))
                miss=await query("gt_lookup",project_id=pid,keyword="M10",device=True)
                require(miss["total"]==0,str(miss))
                empty=await query("gt_screen_read",project_id=pid,screen="B-999")
                require(not empty["ok"] and empty["next_tool"]=="gt_screen_list",str(empty))
                unchanged=await query("gt_compare",original_id=pid,modified_id=pid)
                require(unchanged["total"]==0,str(unchanged))
                denied=await query("gt_preview",project_id=pid,screen="B-1")
                require(denied["error_code"]=="UNSUPPORTED", str(denied))
                sample=await query("gt_project_info",path=str(ROOT/"samples/Sample3000.GTY"))
                require(sample["series"]==3000, "GTY extension")
                invalid=await c.call_tool("gt_lookup", {"project_id":pid,"keyword":"SECRET","unlisted":True})
                require(invalid.isError,"unexpected argument accepted")
                if mode=="lite":
                    blocked=await c.call_tool("gt_open_copy",{})
                    require(blocked.isError, "hidden tool callable")
                log = Path(folder)/"GTDesigner3-MCP"/"diagnostics"
                lines = [line for file in log.glob("*.jsonl") for line in file.read_text("utf8").splitlines()]
                codes = {json.loads(line)["code"] for line in lines if json.loads(line)["profile"]==mode}
                require({"INVALID_ARGUMENTS","NO_OBJECTS","UNSUPPORTED","OK"} <= codes and "SECRET" not in str(lines),str(codes))
                print(mode, count, "schema bytes",len(json.dumps([t.model_dump(mode="json",exclude_none=True) for t in tools],ensure_ascii=False).encode()))


if __name__=="__main__":
    asyncio.run(asyncio.wait_for(verify(),timeout=75))
    asyncio.run(asyncio.wait_for(profiles(),timeout=90))
