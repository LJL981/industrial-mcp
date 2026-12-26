"""Profile selection, durable results and concurrency without starting the editor."""
import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from configure_gt import configure
from gt_context import Store, Problem, digest, save
from gt_profiles import resolve, client_key, LITE, STANDARD
import server


class Profiles(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.store = Store(self.base / "state")
        self.path = self.base / "工程.GTX"
        self.path.write_bytes(b"fixture")
        self.pid = self.store.info(self.path)["project_id"]

    def test_profiles(self):
        self.assertEqual(resolve(), "full")
        self.assertEqual((len(LITE), len(STANDARD)), (10,26))
        names = {t.name for t in server.app._tool_manager.list_tools()}
        self.assertTrue(LITE < STANDARD < names)
        self.assertEqual(len(names),52)
        self.assertNotIn("gt_open_copy",STANDARD)
        with self.assertRaises(ValueError):
            client_key("../invalid")
        configure("A","lite",self.base)
        configure("B","full",self.base)
        configure("A",None,self.base)
        self.assertEqual(resolve(None,"A",self.base),"lite")
        self.assertEqual(resolve("full","A",self.base),"full")
        configure("A","auto",self.base)
        self.assertEqual(resolve(None,"B",self.base),"full")
        for hint,mode in [("small","lite"), ("large","full"), ("unknown","standard")]:
            with patch.dict(os.environ, GT_MCP_CAPABILITY=hint):
                self.assertEqual(resolve(None,"A",self.base),mode)
        prefix = self.base/"profiles/client-a"
        entry = json.loads(prefix.with_suffix(".mcp.json").read_text("utf8"))["mcpServers"]
        self.assertEqual(entry,tomllib.loads(prefix.with_suffix(".toml").read_text("utf8"))["mcp_servers"])

    def test_stale_file(self):
        self.path.write_bytes(b"changed")
        with self.assertRaises(Problem) as exc:
            self.store.get(self.pid)
        self.assertEqual(exc.exception.data["error_code"],"STALE_PROJECT")
        self.assertNotEqual(self.store.info(self.path)["project_id"],self.pid)
        with self.assertRaises(Problem):
            self.store.task("../state")

    async def test_cache_validation(self):
        src = Path(__file__).parent / "samples/Sample1000.GTW"
        pid = self.store.info(src)["project_id"]
        first = await self.store.table(pid)
        self.assertEqual(await self.store.table(pid),first)
        first.write_bytes(b"changed")
        again = await self.store.table(pid)
        self.assertEqual(first,again)
        self.assertEqual(server.gt_xref(str(again),"M100")["total"],1)

    async def test_replay_and_content_check(self):
        async def worker(tool,args,**kw):
            output=Path(args["output"])
            output.write_bytes(b"new")
            return dict(cold_reopen=True,source_sha256=digest(self.path),sha256=digest(output))
        with patch("gt_background.execute",side_effect=worker) as mock:
            data=await self.store.run(self.pid,"gt_gtx_batch_layout",{})
            self.assertTrue(data["ok"],data)
            new=Store(self.store.root)
            again=await new.run(self.pid,"gt_gtx_batch_layout",{})
            self.assertTrue(again["replayed"])
            self.assertEqual(again["task_id"],data["task_id"])
            Path(data["output"]).write_bytes(b"tamper")
            with self.assertRaises(Problem):
                await new.run(self.pid,"gt_gtx_batch_layout",{},True)
            self.assertEqual(mock.await_count,1)
            self.assertEqual(self.path.read_bytes(),b"fixture")

    async def test_concurrent_cancel_and_resume(self):
        started=asyncio.Event()
        release=asyncio.Event()
        async def worker(tool,args,progress,cancelled):
            await progress(1,4,"test")
            started.set()
            await release.wait()
            if cancelled():
                raise InterruptedError("cancel")
            dest=Path(args["output"])
            dest.mkdir()
            (dest/"check.csv").write_bytes(b"ok")
            return dict(source_sha256=digest(self.path))
        async def run(resume=False):
            return await self.store.run(self.pid,"gt_project_audit",{},resume)
        with patch("gt_background.execute",side_effect=worker) as mock:
            work=asyncio.create_task(run())
            await asyncio.wait_for(started.wait(),2)
            second=await run()
            self.assertEqual(second["state"],"running")
            tid=second["task_id"]
            self.assertEqual(self.store.task(tid)["progress"],1)
            self.assertTrue(self.store.task(tid,True)["cancel_requested"])
            release.set()
            self.assertEqual((await work)["state"],"cancelled")
            self.assertEqual((await run())["state"],"cancelled")
            self.assertEqual((await run(True))["state"],"done")
            self.assertEqual(mock.await_count,2)

    async def test_failure_guard(self):
        with patch("gt_background.execute",side_effect=ValueError("invalid")) as mock:
            first=await self.store.run(self.pid,"gt_project_audit",{})
            second=await self.store.run(self.pid,"gt_project_audit",{},True)
            self.assertFalse(first["retryable"])
            self.assertTrue(second["replayed"])
            self.assertEqual(mock.await_count,1)

    async def test_interrupted_after_publication(self):
        with patch("gt_background.execute",side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.store.run(self.pid,"gt_project_audit",{})
        path=next(self.store.root.glob("T*/state.json"))
        data=json.loads(path.read_text("utf8"))
        data["state"]="running"
        save(path,data)
        Path(data["output"]).mkdir()
        self.assertEqual(self.store.task(data["task_id"])["state"],"interrupted")
        with patch("gt_background.execute") as mock:
            res=await self.store.run(self.pid,"gt_project_audit",{},True)
            self.assertFalse(res["ok"])
            mock.assert_not_called()
