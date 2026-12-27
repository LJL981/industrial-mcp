"""Audit generations, cache provenance and per-mode diagnostics without an editor."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import gt_background as bg
import gt_compact
import gt_context as ctx
import gt_diagnostics as diag
import gt_profiles
import server


class AuditFixture:
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.root),
                                     GT_MCP_DIAGNOSTICS="0", GT_MCP_RESPONSE_CHARS=""))
        self.project = self.root / "private_test.GTX"
        self.project.write_bytes(b"unchanged project")
        self.store = ctx.Store()
        self.pid = self.store.info(self.project)["project_id"]
        self.worker = self.enterContext(patch.object(bg, "execute", side_effect=self.audit))

    async def audit(self, operation, params, **kwargs):
        self.assertEqual(operation, "gt_project_audit")
        out = Path(params["output"])
        out.mkdir()
        export = out / "objects.csv"
        export.write_text(
            "画面,种类,对象ID,动作设置,监视软元件,偏置软元件,X坐标,Y坐标,宽度,高度\n"
            f"B-1,位开关,10000,,M{self.worker.await_count},,8,4,20,20\n", "utf8")
        check = out / "check.csv"
        check.write_text("check", "utf8")
        return dict(source_sha256=ctx.digest(self.project), export=str(export), check=str(check),
                    display={"logical_resolution": [800, 480]}, startup_screen="B-1",
                    errors=0, warnings=0, elapsed_seconds=10.625)

    def run_audit(self, **kwargs):
        return ctx.Store().run(self.pid, "gt_project_audit", {}, **kwargs)


class AuditGenerations(AuditFixture, IsolatedAsyncioTestCase):
    async def test_refresh_persists_and_preserves_prior_receipts(self):
        first = await self.run_audit()
        self.assertEqual(first["state"], "done", first)
        prior = Path(first["export"]).read_bytes()
        self.assertTrue((await self.run_audit())["replayed"])
        second = await self.run_audit(refresh=True)
        third = await self.run_audit(refresh=True)
        self.assertEqual(len({row["task_id"] for row in (first, second, third)}), 3)
        self.assertEqual(self.worker.await_count, 3)
        newest = await self.run_audit()
        self.assertTrue(newest["replayed"])
        self.assertEqual(newest["task_id"], third["task_id"])
        self.assertEqual(self.worker.await_count, 3)
        for row in (first, second, third):
            self.assertEqual(self.store.task(row["task_id"]), row)
        self.assertEqual(Path(first["export"]).read_bytes(), prior)
        latest = self.store.cache_info(self.pid)
        self.assertEqual(latest["object_table_origin"], "audit")
        self.assertEqual(latest["object_table_sha256"], ctx.digest(Path(third["export"])))
        self.assertNotEqual(latest["object_table_sha256"], ctx.digest(Path(first["export"])))
        self.assertGreaterEqual(latest["object_table_age_seconds"], 0)

    async def test_refresh_does_not_bypass_cooldown_or_attempt_limit(self):
        success = await self.run_audit(refresh=True)
        self.worker.side_effect = bg.EditorStartTimeout("window")
        with patch.object(ctx.time, "time_ns", return_value=1_000_000_000) as clock:
            failed = await self.run_audit(refresh=True)
            self.assertNotEqual(failed["task_id"], success["task_id"])
            self.assertEqual(failed["attempt_count"], 1)
            self.assertEqual(failed["error_code"], "EDITOR_START_TIMEOUT")
            for kwargs in ({}, {"refresh": True}, {"resume": True}):
                early = await self.run_audit(**kwargs)
                self.assertTrue(early["replayed"])
                self.assertEqual(early["task_id"], failed["task_id"])
                self.assertEqual(early["retry_after_ms"], ctx.RETRY_DELAY_MS)
            clock.return_value += ctx.RETRY_DELAY_MS * 1_000_000
            self.assertTrue((await self.run_audit(refresh=True))["replayed"])
            last = await self.run_audit(resume=True)
            self.assertEqual(last["attempt_count"], ctx.MAX_ATTEMPTS)
            for kwargs in ({"refresh": True}, {"resume": True}, {}):
                blocked = await self.run_audit(**kwargs)
                self.assertEqual(blocked["next_action"], "retry_limit")
                self.assertFalse(blocked["retryable"])
                self.assertTrue(blocked["replayed"])
                self.assertEqual(blocked["task_id"], last["task_id"])
        self.assertEqual(self.worker.await_count, 1 + ctx.MAX_ATTEMPTS)
        self.assertEqual(self.store.task(success["task_id"]), success)

    async def test_no_refresh_for_writes_previews_or_resume(self):
        for operation in (*ctx.WRITES, "gt_design_preview"):
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                await self.store.run(self.pid, operation, {}, refresh=True)
        with self.assertRaises(ValueError):
            await self.run_audit(resume=True, refresh=True)
        self.worker.assert_not_called()
        self.assertFalse(list(self.store.root.glob("T*")))

    async def test_latest_receipt_rechecks_artifacts_and_source(self):
        original = await self.run_audit()
        second = await self.run_audit(refresh=True)
        Path(second["check"]).write_bytes(b"changed")
        with self.assertRaises(ctx.Problem) as changed:
            await self.run_audit()
        self.assertEqual(changed.exception.data["error_code"], "OUTPUT_CHANGED")
        self.assertEqual(self.store.task(original["task_id"]), original)
        self.project.write_bytes(b"modified source")
        with self.assertRaises(ctx.Problem) as stale:
            await self.run_audit(refresh=True)
        self.assertEqual(stale.exception.data["error_code"], "STALE_PROJECT")
        self.assertEqual(self.worker.await_count, 2)

    async def test_legacy_cache_origin_and_invalid_generation(self):
        first = await self.run_audit()
        index = self.store.root / (self.pid + ".cache")
        meta = ctx.read(index)
        meta.pop("origin")
        ctx.save(index, meta)
        self.assertEqual(self.store.cache_info(self.pid)["object_table_origin"], "legacy")
        marker = self.store.root / (first["task_id"] + ".latest")
        for generation in (-1, True, "1"):
            ctx.save(marker, generation)
            with self.assertRaises(ctx.Problem) as invalid:
                await self.run_audit(refresh=True)
            self.assertEqual(invalid.exception.data["error_code"], "OUTPUT_CHANGED")
        self.worker.assert_awaited_once()


class AuditTools(AuditFixture, IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(diag, "STATS", {}))
        self.enterContext(patch.object(diag, "CHECK_STATS", {}))
        self.app = server.EngineeringMCP("audit-test")
        self.app.add_tool(server.gt_status)
        gt_profiles.configure(self.app, "lite", server.SCOPE)
        self.enterContext(patch.object(server, "app", self.app))
        self.enterContext(patch.object(self.app, "get_context",
                                      return_value=SimpleNamespace(report_progress=AsyncMock())))
        self.enterContext(patch.object(server, "root", self.root))
        self.enterContext(patch.object(server.subprocess, "run",
                                      return_value=SimpleNamespace(returncode=0, stdout=b"[]", stderr=b"")))

    async def call(self, name="gt_check", **args):
        if name == "gt_check":
            args["project_id"] = self.pid
        _, data = await self.app.call_tool(name, args)
        return data

    async def test_native_execution_receipt_lookup_and_refresh(self):
        with patch.object(ctx.time, "time_ns", return_value=1_700_000_000_000_000_000) as clock:
            first = await self.call()
            self.assertTrue(first["ok"], first)
            self.assertEqual(first["cache_source"], "execution")
            self.assertEqual(first["cache_age_seconds"], 0)
            self.assertEqual(first["startup_screen"], "B-1")
            clock.return_value += 2_500_000_000
            with patch.object(gt_compact, "time") as timer:
                timer.time_ns.return_value = clock.return_value
                timer.perf_counter.side_effect = [100.0, 100.003]
                cached = await self.call(mode="native")
            self.assertEqual(cached["cache_source"], "receipt")
            self.assertEqual(cached["current_call_ms"], 3)
            self.assertEqual(cached["task_elapsed_seconds"], 10.625)
            self.assertEqual(cached["cache_age_seconds"], 2.5)
            self.assertEqual(first["completed_utc"], cached["completed_utc"])
            updated = await self.call(refresh=True)
            self.assertEqual(updated["cache_source"], "execution")
            self.assertNotEqual(updated["task_id"], first["task_id"])
            old = await self.call("gt_task", task_id=first["task_id"])
            self.assertEqual(old["cache_source"], "task_lookup")
            self.assertEqual(old["cache_age_seconds"], 2.5)
        summary = await self.call(mode="summary")
        self.assertEqual(summary["object_table_origin"], "audit")
        self.assertEqual(summary["object_table_sha256"], ctx.digest(Path(updated["export"])))
        self.assertEqual(self.worker.await_count, 2)

    async def test_unsupported_refresh_combinations_are_blocked_before_dispatch(self):
        for args in (dict(mode="languages"), dict(mode="manifest"), dict(resume=True)):
            blocked = await self.call(refresh=True, **args)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["error_code"], "INVALID_INPUT")
        self.worker.assert_not_called()

    async def test_status_timings_exclude_current_call_and_count_replays_once(self):
        await self.call()
        await self.call()
        await self.call(mode="summary")
        await self.call(mode="summary", refresh=True)
        status = await self.call("gt_status", timings=True)
        self.assertTrue(status["timing_summary"]["excludes_current_call"])
        self.assertEqual(status["timing_summary"]["calls"], 4)
        self.assertNotIn("gt_status", status["timings"])
        modes = status["check_timings"]
        self.assertEqual(set(modes), {"summary", "native"})
        self.assertEqual((modes["native"]["calls"], modes["native"]["replays"]), (2, 1))
        self.assertEqual((modes["summary"]["calls"], modes["summary"]["failures"]), (2, 1))
        for field in ("calls", "failures", "replays", "total_ms"):
            self.assertEqual(sum(row[field] for row in modes.values()), status["timings"]["gt_check"][field])
            self.assertEqual(status["timing_summary"][field], status["timings"]["gt_check"][field])
        after = await self.call("gt_status", timings=True)
        self.assertEqual(after["timing_summary"]["calls"], 5)
        self.assertEqual(after["timings"]["gt_status"]["calls"], 1)
        self.assertNotIn("timings", await self.call("gt_status"))

    def test_diagnostics_count_limited_and_cached_errors_without_user_data(self):
        secret = "private_label_7654"
        with patch.dict(os.environ, GT_MCP_DIAGNOSTICS="1"):
            for mode in ("inventory", "languages", secret, [secret]):
                data = dict(error=secret, result_file=str(self.project), response_limited=True,
                            ok=False, replayed=True)
                diag.record("lite", "gt_check", diag.outcome(data), diag.time.perf_counter(), data,
                            dict(mode=mode, project_id=self.pid, screen=secret))
        summary = diag.snapshot()
        self.assertEqual(summary["timing_summary"]["cached_failures"], 4)
        self.assertEqual(summary["timing_summary"]["limited"], 4)
        self.assertEqual(summary["timing_summary"]["failures"], 0)
        self.assertEqual(summary["check_timings"]["invalid"]["calls"], 2)
        folder = self.root / "GTDesigner3-MCP" / "diagnostics"
        lines = (folder / (diag.SESSION + ".jsonl")).read_text("utf8").splitlines()
        events = [json.loads(line) for line in lines]
        self.assertEqual([e["mode"] for e in events], ["inventory", "languages", "invalid", "invalid"])
        for forbidden in (secret, self.pid, self.project.name):
            self.assertNotIn(forbidden, json.dumps([summary, events]))
