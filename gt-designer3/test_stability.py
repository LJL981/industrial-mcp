"""Stability and privacy checks. No live editor."""
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from gt_context import Store, Problem, digest, key
from gt_diagnostics import record
import server


class Stability(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "data")
        self.source = Path(__file__).parent / "samples/Sample1000.GTW"
        self.pid = self.store.info(self.source)["project_id"]

    async def test_sweep(self):
        cache = await self.store.table(self.pid)
        index = cache.with_suffix(".cache")
        now = time.time()
        unowned = cache.parent / "customer.csv"
        unowned.write_bytes(b"keep")
        os.utime(index, (now, now-8*86400))
        with self.store.cache_lock(self.pid):
            self.store.sweep()
        self.assertTrue(cache.exists())
        self.store.sweep()
        self.assertFalse(cache.exists())
        self.assertFalse(index.exists())
        self.assertEqual(unowned.read_bytes(), b"keep")
        self.assertEqual(self.store.get(self.pid)["series"], 1000)

    async def test_corrupt_index_and_unowned_data(self):
        cache = await self.store.table(self.pid)
        index = cache.with_suffix(".cache")
        index.write_bytes(b"{")
        self.assertEqual(await self.store.table(self.pid), cache)
        cache.write_bytes(b"do not sweep")
        os.utime(index,(1,1))
        self.store.sweep()
        self.assertEqual(cache.read_bytes(), b"do not sweep")

    async def test_audit_seeds_cache(self):
        async def audit(tool, params, **kw):
            dest = Path(params["output"])
            dest.mkdir()
            output = dest/"objects.csv"
            server.gt_project_export(str(output),path=params["path"])
            return dict(source_sha256=digest(self.source),export=str(output))
        with patch("gt_background.execute",side_effect=audit) as worker:
            result = await self.store.run(self.pid,"gt_project_audit",{})
            self.assertTrue(result["ok"])
            for _ in range(100):
                table = await self.store.table(self.pid)
                self.assertEqual(server.gt_xref(str(table),"M100")["total"],1)
            self.assertEqual(worker.await_count,1)

    async def test_upgrade_receipt_identity(self):
        with patch("gt_background.execute",side_effect=ValueError("reject")):
            result = await self.store.run(self.pid,"gt_gtx_patch",{})
            self.assertEqual(result["task_id"],key("T","0.7.4",self.pid,"gt_gtx_patch",{}))

    async def test_diagnostics_redact(self):
        with patch.dict(os.environ,LOCALAPPDATA=str(self.root),GT_MCP_DIAGNOSTICS="0"):
            record("lite","gt_lookup","OK",time.perf_counter())
            out = self.root/"GTDesigner3-MCP"/"diagnostics"
            self.assertFalse(out.exists())
            os.environ["GT_MCP_DIAGNOSTICS"]="1"
            for name in ("SECRET","gt_lookup"):
                with self.assertRaises(Exception):
                    await server.app.call_tool(name,{"SECRET":"SECRET"})
            data = next(out.glob("*.jsonl")).read_text("utf8")
            self.assertNotIn("SECRET",data)
            self.assertEqual([json.loads(line)["code"] for line in data.splitlines()],
                             ["UNKNOWN_TOOL","INVALID_ARGUMENTS"])

    async def test_missing_export_never_cached(self):
        async def bad(tool, params):
            Path(params["output"]).write_bytes(b"partial")
            return dict(source_sha256="different")
        with patch("gt_background.execute",side_effect=bad):
            with self.assertRaises(Problem):
                await self.store.table(self.pid)
        self.assertFalse(list(self.store.root.glob("*.csv")))
