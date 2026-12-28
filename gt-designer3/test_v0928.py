"""MCP input rejection, dispatch boundaries and timing attribution. No native editor."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError

import gt_background as bg
import gt_diagnostics as diag
import gt_profiles
import server
from gt_context import Store, digest
from gt_validation import argument_rejection


def edit(field="文本颜色", before="白", after="#00AAFF", **kwargs):
    return dict(screen="B-7", id=10001, field=field, before=before, after=after, **kwargs)


class Fixtures:
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.folder),
                                     GT_MCP_RESPONSE_CHARS="", GT_MCP_DIAGNOSTICS="0"))
        for name in ("STATS", "CHECK_STATS", "SNAPSHOTS"):
            self.enterContext(patch.object(diag, name, {}))


class InputTests(Fixtures, IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.source = self.folder / "source.GTX"
        self.source.write_bytes(b"example only")
        self.pid = Store().info(self.source)["project_id"]
        app = server.EngineeringMCP("validation-test")
        app.add_tool(server._endpoints["gt_gtx_patch"])
        gt_profiles.configure(app, "full", server.SCOPE)
        self.enterContext(patch.object(server, "app", app))
        self.worker = self.enterContext(patch.object(bg, "execute", new_callable=AsyncMock))
        self.enterContext(patch.object(server.app, "get_context",
                                      return_value=SimpleNamespace(report_progress=AsyncMock())))

    async def call(self, name, **kwargs):
        if name == "gt_modify":
            kwargs.setdefault("project_id", self.pid)
        if name == "gt_gtx_patch":
            kwargs.update(path=str(self.source), expected_sha256=digest(self.source))
        blocks, data = await server.app.call_tool(name, kwargs)
        self.assertEqual(json.loads(blocks[0].text), data)
        return data

    def assert_rejected(self, data, code, path):
        self.assertEqual(data["error_code"], code, data)
        self.assertEqual(data["field"], path)
        self.assertEqual(data["stage"], "input_validation")
        for k in ("ok", "dispatched", "write_attempted", "retryable"):
            self.assertIs(data[k], False)
        self.assertNotIn("verification", data)
        self.assertNotIn("next_args", data)
        self.assertLess(len(json.dumps(data, ensure_ascii=False)), 600)
        self.worker.assert_not_called()
        self.assertEqual(self.source.read_bytes(), b"example only")
        self.assertFalse(list(Store().root.glob("T*")))

    async def test_collision_same_field_preflight_and_formal(self):
        for name in ("gt_modify", "gt_gtx_patch"):
            for dry in (True, False):
                items = [edit("字号", "16", value) for value in ("20", "22")]
                data = await self.call(name, dry_run=dry, in_place=True, changes=items)
                self.assert_rejected(data, "INVALID_INPUT", "changes[1].field")
                self.assertEqual(data["conflicts_with"], "changes[0].field")
                self.assertIs(data["dry_run"], dry)
                self.assertFalse(data["ready"])

    async def test_bad_rgb_one_cause_before_any_operation(self):
        for name in ("gt_modify", "gt_gtx_patch"):
            for value, channel, number in (("RGB(256,0,0)", "R", 256), ([0,-1,0], "G", -1),
                                           ("0,0,514", "B", 514)):
                items = [edit("字号", "16", "20"), edit(after=value, before="private_label")]
                data = await self.call(name, dry_run=True, changes=items, in_place=True)
                self.assert_rejected(data, "INVALID_COLOR", "changes[1].after")
                self.assertEqual((data["channel"], data["actual"]), (channel, number))
                self.assertEqual((data["minimum"], data["maximum"]), (0, 255))
                self.assertTrue(data["dry_run"])
                self.assertNotIn("private_label", str(data))
        summary = diag.snapshot()["timing_summary"]
        self.assertEqual((summary["calls"], summary["failures"], summary["input_rejections"]), (6,6,6))
        self.assertEqual(summary["execution_failures"], 0)

    async def test_full_patch_guards_run_before_background(self):
        for field, args in [
            ("allow_unrelated", dict(changes=[edit()], allow_unrelated=True, dry_run=True)),
            ("in_place", dict(changes=[edit("字号","16","20")], dry_run=True)),
            ("output", dict(changes=[edit()])),
            ("changes", dict(changes=[edit("OFF图形库配色","蓝色","红色"), edit()], dry_run=True)),
            ("changes[0].after", dict(changes=[edit("字号","16","99")], dry_run=True)),
        ]:
            data = await self.call("gt_gtx_patch", **args)
            self.assert_rejected(data, "INVALID_INPUT", field)
        with self.assertRaises(server.ToolError) as raised:
            await self.call("gt_gtx_patch", changes=[edit()], private_param="private_value")
        self.assertNotIn("private", str(raised.exception))
        self.worker.assert_not_called()

    async def test_private_fields_never_echo_and_invalid_comparison_rejected(self):
        with patch.dict(os.environ, GT_MCP_DIAGNOSTICS="1"):
            for changes in ([edit(after="private_value")], [edit(private_param="private_value")],
                            [edit(field=["private_value"])], [edit(after=[False, 3, 7])]):
                data = await self.call("gt_modify", dry_run=True, changes=json.dumps(changes))
                self.assertFalse(data["ok"])
                self.assertNotIn("private", str(data))
                self.assertFalse(data["dispatched"])
            data = await self.call("gt_compare", original_id=self.pid, modified_id=self.pid,
                                   changes=[edit(after=[0,256,0])])
            self.assert_rejected(data, "INVALID_COLOR", "changes[0].after")
            self.assertNotIn("dry_run", data)
            log = next(self.folder.rglob("*.jsonl")).read_text("utf8")
            for secret in ("private", self.pid, "白", "B-7", '"id"'):
                self.assertNotIn(secret, log)

    async def test_distinct_valid_changes_preserve_order_and_dispatch_once(self):
        self.worker.return_value = dict(ready=True, dry_run=True)
        changes = [edit("字号", "16", "20"), edit(), edit("OFF图形颜色", "白", [0,255,255])]
        changes[-1]["id"] = 10002
        data = await self.call("gt_modify", dry_run=True, changes=changes, in_place=True, previews=True)
        self.assertTrue(data.get("ready"), data)
        self.worker.assert_awaited_once()
        self.assertEqual([c["field"] for c in data["next_args"]["changes"]], [c["field"] for c in changes])
        self.assertTrue(data["next_args"]["previews"])

    async def test_worker_error_keeps_dispatch_trace_and_never_becomes_input_rejection(self):
        exc = ValueError("worker result rejected")
        exc.patch_trace = dict(stage="cold_reopen", call_id="a"*32)
        self.worker.side_effect = exc
        data = await self.call("gt_gtx_patch", in_place=True, changes=[edit()], output="unused")
        self.assertEqual(data["stage"], "cold_reopen")
        self.assertNotIn("dispatched", data)
        self.assertNotIn("write_attempted", data)
        self.assertEqual(data["verification"], "failed")
        self.assertEqual(diag.snapshot()["timing_summary"]["execution_failures"], 1)
        # Even if a handler raises an exception from a same-named model later, the
        # original valid request does not justify marking the call as undispatched.
        tool = server.app._tool_manager.get_tool("gt_modify")
        with self.assertRaises(ValidationError) as raised:
            tool.fn_metadata.arg_model.model_validate({})
        self.assertIsNone(argument_rejection(tool, dict(project_id=self.pid, changes=[edit()]), raised.exception))

    async def test_status_lite_delta_start_included_end_excluded(self):
        app = server.EngineeringMCP("timing-test")
        app.add_tool(server.gt_status)
        gt_profiles.configure(app, "lite", server.SCOPE)
        with patch.object(server, "app", app), patch.object(server, "root", self.folder), \
             patch.object(server.subprocess, "run",
                          return_value=SimpleNamespace(returncode=0, stdout=b"[]", stderr=b"")) as proc:
            _, invalid = await app.call_tool("gt_status", dict(timing_since="x"))
            self.assertFalse(invalid["ok"])
            proc.assert_not_called()
            _, start = await app.call_tool("gt_status", dict(timings=True))
            since = start["timing_summary"]["snapshot_id"]
            await app.call_tool("gt_check", dict(project_id=self.pid, mode="summary", refresh=True))
            _, end = await app.call_tool("gt_status", dict(timings=True, timing_since=since))
            delta = end["timing_delta"]
            self.assertTrue(delta["ok"])
            self.assertEqual(delta["summary"]["calls"], 2)
            self.assertEqual(delta["tools"]["gt_status"]["calls"], 1)
            self.assertEqual(delta["tools"]["gt_check"], delta["checks"]["summary"])
            self.assertEqual(delta["summary"]["input_rejections"], 1)
            self.assertEqual(end["timing_summary"]["calls"], 3)
            self.assertEqual(diag.snapshot()["timing_summary"]["calls"], 4)
            self.worker.assert_not_called()


class TimingTests(Fixtures, TestCase):
    def record(self, name, response, ms):
        with patch.object(diag.time, "perf_counter", return_value=ms/1000):
            diag.record("lite", name, diag.outcome(response), 0, response, {"mode":"native"})

    def test_execution_cached_and_query_have_separate_counts_and_no_peak_subtraction(self):
        self.record("gt_check", {"ok":True}, 900)
        start = diag.snapshot()
        marker = start["timing_summary"]["snapshot_id"]
        start["timings"]["gt_check"]["calls"] = 700
        failure = dict(ok=False, state="failed", error_code="OPERATION_FAILED")
        self.record("gt_check", dict(failure, cache_source="execution"), 70)
        self.record("gt_check", dict(failure, replayed=True, cache_source="receipt"), 2)
        self.record("gt_task", dict(failure, cache_source="task_lookup"), 1)
        self.record("gt_task", dict(ok=False, error_code="UNKNOWN_TASK"), 1)
        self.record("gt_check", dict(ok=True, replayed=True), 2)
        end = diag.snapshot(marker)
        delta = end["timing_delta"]
        self.assertEqual(end["timings"]["gt_check"]["max_ms"], 900)
        self.assertNotIn("max_ms", delta["checks"]["native"])
        self.assertEqual(delta["summary"]["total_ms"], 76)
        self.assertEqual(delta["summary"]["calls"], 5)
        self.assertEqual(delta["summary"]["failures"], 2)
        self.assertEqual(delta["summary"]["execution_failures"], 2)
        self.assertEqual(delta["summary"]["cached_failures"], 1)
        self.assertEqual(delta["summary"]["replays"], 1)
        self.assertEqual(delta["summary"]["failed_task_lookups"], 1)
        self.assertEqual(delta["tools"]["gt_task"]["failures"], 1)

    def test_expiry_and_session_boundary_do_not_subtract(self):
        first = diag.snapshot()["timing_summary"]["snapshot_id"]
        for _ in range(32):
            diag.snapshot()
        self.assertEqual(len(diag.SNAPSHOTS), 32)
        for marker, reason in ((first,"expired_or_unknown"), ("other-123","different_session")):
            d = diag.snapshot(marker)["timing_delta"]
            self.assertFalse(d["ok"])
            self.assertEqual(d["error_code"], "TIMING_SNAPSHOT_UNAVAILABLE")
            self.assertEqual(d["reason"], reason)
            self.assertNotIn("summary", d)
            self.assertNotIn("tools", d)
