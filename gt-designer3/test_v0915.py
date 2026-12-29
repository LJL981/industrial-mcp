"""Failure classification and bounded explicit recovery, without a live editor."""
import asyncio
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

import gt_background as bg
import gt_context as ctx
import gt_diagnostics as diag
import layout_gt


class Recovery(IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.store = ctx.Store(root / "state")
        self.path = root / "sample.GTX"
        self.path.write_bytes(b"original")
        self.pid = self.store.info(self.path)["project_id"]
        self.ms = 1000
        self.enterContext(patch("gt_context.time.time_ns", side_effect=lambda: self.ms * 1_000_000))

    def preview(self, resume=False):
        return self.store.run(self.pid, "gt_design_preview", {"screens": ["B-3"]}, resume)

    def test_only_startup_is_classified(self):
        for phase in ("window", "report_panel"):
            with self.assertRaises(bg.EditorStartTimeout) as exc:
                layout_gt.pause_until(lambda: False, 0, start_phase=phase)
            info = ctx.error(exc.exception)
            self.assertEqual(info["error_code"], "EDITOR_START_TIMEOUT")
            self.assertEqual(info["startup_phase"], phase)
            self.assertFalse(info["retryable"])  # scope of operation still unknown
        with self.assertRaises(RuntimeError):
            layout_gt.pause_until(lambda: False, 0)
        self.assertEqual(ctx.error(TimeoutError("after save"))["error_code"], "TIMEOUT")

    def test_residual_processes_block_restart(self):
        with patch.object(bg.job, "QueryInformationJobObject", return_value={"ActiveProcesses": 2}), \
             patch.object(bg.job, "TerminateJobObject") as terminate, \
             patch.object(bg.time, "monotonic", side_effect=(0, 3.01)), \
             self.assertRaises(bg.IsolationCleanupError) as failure:
            bg._drain_job(42)
        terminate.assert_called_once_with(42, 1)
        data = ctx.error(failure.exception)
        self.assertEqual(data["error_code"], "ISOLATION_CLEANUP_FAILED")
        self.assertEqual(data["pending_processes"], 2)
        self.assertFalse(data["retryable"])

    async def test_worker_response_across_process_boundary(self):
        @contextmanager
        def timeout(folder, station, *, monitor=None):
            self.assertTrue(station)
            error = dict(error="worker text", timeout=True, editor_start_phase="report_panel")
            (folder/"out.json").write_text(json.dumps(error), "utf8")
            yield 42
        wait = bg.event.WaitForSingleObject
        with patch.object(bg, "JOB_LOCK", "Local\\GTTest_" + uuid4().hex), \
             patch.object(bg, "supervisor_session", return_value=(0,0)), \
             patch.object(bg.InputGuard, "sample"), \
             patch.object(bg, "_job", timeout), patch.object(bg.proc, "GetExitCodeProcess", return_value=0), \
             patch.object(bg.event, "WaitForSingleObject", side_effect=lambda h,t: bg.wc.WAIT_OBJECT_0 if h==42 else wait(h,t)):
            first = await self.preview()
        self.assertEqual(first["startup_phase"], "report_panel")
        self.assertEqual(first["next_tool"], "gt_preview")
        self.assertEqual(first["next_args"], dict(project_id=self.pid, screen=["B-3"], resume=True))
        self.assertFalse(Path(first["output"]).exists())
        self.assertTrue(first["retryable"])

    async def test_cooldown_replay_then_explicit_recovery(self):
        async def worker(tool, params, **kw):
            if worker_mock.await_count == 1:
                raise bg.EditorStartTimeout("window")
            out = Path(params["output"])/"preview"
            out.mkdir(parents=True)
            (out/"B-3.png").write_bytes(b"preview")
            return dict(source_sha256=ctx.digest(self.path), screens=["B-3"])
        with patch.object(bg, "execute", side_effect=worker) as worker_mock:
            first = await self.preview()
            self.ms += 500
            early = await self.preview(True)
            self.assertTrue(early["replayed"])
            self.assertEqual(early["retry_after_ms"], ctx.RETRY_DELAY_MS - 500)
            self.ms += ctx.RETRY_DELAY_MS
            cached = await self.preview()
            self.assertTrue(cached["replayed"])
            self.assertEqual(self.store.task(first["task_id"])["retry_after_ms"], 0)
            self.assertEqual(worker_mock.await_count, 1)
            done = await self.preview(True)
            self.assertEqual(done["state"], "done")
            self.assertEqual(done["attempt_count"], 2)
            self.assertNotIn("next_args", done)
            self.assertTrue((await self.preview(True))["replayed"])
            self.assertEqual(worker_mock.await_count, 2)

    async def test_attempt_limit_persists_across_clients_and_expires(self):
        def audit(resume=False):
            return ctx.Store(self.store.root).run(self.pid, "gt_project_audit", {}, resume)
        with patch.object(bg, "execute", side_effect=bg.EditorStartTimeout("window")) as worker:
            first = await audit()
            self.assertEqual(first["next_tool"], "gt_check")
            self.assertTrue(first["next_args"]["resume"])
            self.ms += ctx.RETRY_DELAY_MS
            last = await audit(True)
            self.assertFalse(last["retryable"])
            self.assertNotIn("next_args", last)
            self.assertEqual(last["next_action"], "retry_limit")
            self.ms += ctx.RESET_MS - 1
            self.assertTrue((await audit(True))["replayed"])
            self.ms += 1
            expired = await audit()
            self.assertTrue(expired["retryable"])
            self.assertTrue(expired["replayed"])
            self.assertEqual(worker.await_count, 2)
            self.assertEqual((await audit(True))["attempt_count"], 1)
            self.assertEqual(worker.await_count, 3)

    async def test_stale_or_published_results_block_resume(self):
        with patch.object(bg, "execute", side_effect=bg.EditorStartTimeout("window")) as worker:
            first = await self.preview()
            self.ms += ctx.RETRY_DELAY_MS
            Path(first["output"]).mkdir()
            guarded = await self.preview(True)
            self.assertEqual(guarded["next_action"], "inspect_output")
            self.assertNotIn("next_args", guarded)
            self.assertFalse(self.store.task(first["task_id"])["retryable"])
            self.path.write_bytes(b"changed")
            with self.assertRaises(ctx.Problem):
                await self.preview(True)
            self.assertEqual(worker.await_count, 1)

    async def test_unknown_write_outcome_does_not_resume(self):
        for i, exc in enumerate((bg.EditorStartTimeout("window"), RuntimeError("另一个 GT 后台任务"),
                                 TimeoutError("save"), InterruptedError(), asyncio.CancelledError())):
            with patch.object(bg, "execute", side_effect=exc) as worker:
                def write(resume=False):
                    return self.store.run(self.pid, "gt_gtx_patch", {"index": i}, resume)
                if isinstance(exc, asyncio.CancelledError):
                    with self.assertRaises(asyncio.CancelledError):
                        await write()
                else:
                    await write()
                self.ms += ctx.RESET_MS
                guarded = await write(True)
                self.assertTrue(guarded["replayed"])
                self.assertFalse(guarded["retryable"])
                self.assertEqual(worker.await_count, 1)

    async def test_only_explicit_pre_dispatch_busy_can_resume_write(self):
        with patch.object(bg, "execute", side_effect=bg.BackgroundBusy("busy")) as worker:
            first = await self.store.run(self.pid, "gt_gtx_patch", {})
            self.assertEqual(first["error_code"], "BUSY")
            self.assertFalse(first["dispatched"])
            self.assertTrue(first["retryable"])
            self.ms += ctx.RETRY_DELAY_MS
            second = await self.store.run(self.pid, "gt_gtx_patch", {}, True)
            self.assertFalse(second["retryable"])
            self.assertEqual(worker.await_count, 2)

    def test_replayed_failure_has_its_own_counter(self):
        with patch.object(diag, "STATS", {}), patch.object(diag, "enabled", return_value=False):
            for replay in (False, True, True):
                result = dict(ok=False, error_code="EDITOR_START_TIMEOUT", replayed=replay)
                diag.record("lite", "gt_preview", diag.outcome(([], result)), time.perf_counter())
            stats = diag.STATS["gt_preview"]
            self.assertEqual((stats["calls"], stats["failures"], stats["cached_failures"]), (3, 1, 2))
