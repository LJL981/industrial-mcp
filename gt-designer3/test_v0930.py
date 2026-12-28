"""Paired native PNGs, compact replies and parameter boundaries. No editor is launched."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from PIL import Image

import gt_background
import gt_diagnostics as diag
import gt_profiles
import layout_gt
from gt_context import Store, digest, error
from gt_response import bounded_result
from gt_verification import preview_pairs
import server
from test_v0928 import Fixtures, edit


class PreviewTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.plan = [{"screen":"W-5"}, {"screen":"B-7"}, {"screen":"W-5"}]
        for n, part in enumerate(("before_preview", "preview")):
            (self.root / part).mkdir()
            for page in ("W-5", "B-7"):
                Image.new("RGB", (10, 7), (n, 0, 0)).save(self.root / part / (page + ".png"))
        self.after = self.root / "preview/W-5.png"

    def test_pair_order_unique_paths_and_digests(self):
        result = preview_pairs(self.root, self.plan)
        self.assertEqual([x["screen"] for x in result], ["W-5", "B-7"])
        for pair in result:
            self.assertEqual(pair["size"], (10, 7))
            for name, part in (("before", "before_preview"), ("after", "preview")):
                item = pair[name]
                self.assertEqual(item["file"], part + "/" + pair["screen"] + ".png")
                self.assertEqual(item["sha256"], digest(self.root / item["file"]))
            self.assertNotEqual(pair["before"]["sha256"], pair["after"]["sha256"])

    def test_missing_truncated_and_disguised_files(self):
        self.after.unlink()
        with self.assertRaises(ValueError):
            preview_pairs(self.root, self.plan)
        Image.new("RGB",(10,7)).save(self.after,format="BMP")
        with self.assertRaises(ValueError):
            preview_pairs(self.root,self.plan)
        self.after.write_bytes((self.root / "preview/B-7.png").read_bytes()[:-14])
        with self.assertRaises((OSError, SyntaxError)):
            preview_pairs(self.root, self.plan)

    def test_dimensions_and_path_validation(self):
        Image.new("RGB", (11, 7)).save(self.after)
        with self.assertRaisesRegex(ValueError, "尺寸"):
            preview_pairs(self.root, self.plan)
        for page in ("../preview/W-5", "W-5.png", "B-0", "B-0001", "B-1/../W-5"):
            with self.assertRaisesRegex(ValueError, "清单无效"):
                preview_pairs(self.root, [{"screen":page}])


class CompactReplies(Fixtures, TestCase):
    def test_timeout_last_gate_without_window_data_or_automatic_restart(self):
        fixture = self.folder / "fixture.GTX"
        fixture.touch()
        def once(check, seconds, *, start_phase):
            self.assertFalse(check())
            raise gt_background.EditorStartTimeout(start_phase)
        with patch.object(layout_gt, "require_private"), \
             patch.object(layout_gt, "editor", return_value=(2000, None)), \
             patch.object(layout_gt.active_gt, "windows", return_value=[]), \
             patch.object(layout_gt.active_gt, "owners", side_effect=[[], [17]]), \
             patch.object(layout_gt.subprocess, "Popen") as launch, \
             patch.object(layout_gt, "main_window", return_value=42), \
             patch.object(layout_gt.gui, "GetWindowText", return_value="private_title"), \
             patch.object(layout_gt, "pause_until", side_effect=once), \
             self.assertRaises(gt_background.EditorStartTimeout) as raised:
            layout_gt.open_private(fixture, "")
        launch.assert_called_once()
        data = error(raised.exception)
        self.assertEqual(data["startup_wait"], "project_title")
        self.assertNotIn("private_title", str(data))
        self.assertFalse(data["retryable"])
        for phase, wait in [("window","unknown"),("report_panel","file_owner")]:
            self.assertNotIn("startup_wait", error(gt_background.EditorStartTimeout(phase,wait)))

    def reduce(self, data, budget):
        with patch.dict(os.environ, GT_MCP_RESPONSE_CHARS=str(budget)):
            blocks, result = bounded_result(([], data), "lite", {})
        self.assertLessEqual(len(blocks[0].text), budget)
        self.assertEqual(json.loads(blocks[0].text), result)
        path = Path(result["result_file"])
        self.assertEqual(digest(path), result["result_sha256"])
        self.assertEqual(json.loads(path.read_bytes()), data)
        return result

    def test_interval_counts_and_complete_saved_breakdown(self):
        start = diag.snapshot()["timing_summary"]["snapshot_id"]
        for name in sorted(diag.CHECK_MODES):
            diag.record("lite", "gt_check", "OK", diag.time.perf_counter(), arguments={"mode":name})
        for tool in sorted(gt_profiles.LITE):
            diag.record("lite", tool, "OK", diag.time.perf_counter())
        data = dict(diag.snapshot(start), ok=True, version="0.9.30", profile="lite", tools=len(gt_profiles.LITE))
        for budget in (2000, 4000):
            view = self.reduce(data, budget)
            self.assertEqual(view["timing_summary"], data["timing_summary"])
            delta = view["timing_delta"]
            self.assertEqual(delta["from_snapshot_id"], start)
            self.assertEqual(delta["summary"],data["timing_delta"]["summary"])
            self.assertEqual(delta["checks_count"], len(diag.CHECK_MODES))
            self.assertEqual(delta["tools_count"], len(gt_profiles.LITE))

    def test_blocking_receipt_not_lost_when_items_are_large(self):
        evidence = dict(available=True, csv="evidence/check.csv", sha256="f"*64,
                        target_warnings=0, summary_file="evidence/summary.json", source_sha256="e"*64,
                        by_code={"GT_W00002":1}, errors=0, warnings=1, allow_existing_eligible=True)
        data = dict(ok=True, ready=False, prepared=False, dry_run=True, call_id="1"*32,
                    authorization_required={"parameter":"allow_existing"}, check_evidence=evidence,
                    items=[dict(screen="B-7", id=n, eligible=True) for n in range(10000,10160)])
        for budget in (2000,4000):
            view = self.reduce(data,budget)
            self.assertFalse(view["ready"])
            self.assertEqual(view["check_evidence"], evidence)
            self.assertEqual(view["authorization_required"], data["authorization_required"])
            self.assertNotIn("next_args",view)

    def test_only_known_worker_failure_prefixes(self):
        for prefix in ("", "RuntimeError: "):
            for table in ("check","objects","screens"):
                data = error(RuntimeError(prefix + f"[csv:{table}:save_dialog] missing"))
                self.assertEqual(data["csv_failure"], dict(table=table,step="save_dialog"))
                self.assertFalse(data["retryable"])
        for exc in (ValueError("[csv:objects:menu]"),RuntimeError("text [csv:check:menu]"),
                    RuntimeError("[csv:invalid:menu]"), RuntimeError("[csv:check:unknown]")):
            self.assertNotIn("csv_failure",error(exc))


class ClientContract(Fixtures, IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.source = self.folder / "fixture.GTX"
        self.source.write_bytes(b"sample")
        self.pid = Store().info(self.source)["project_id"]
        self.app = server.EngineeringMCP("contract-test")
        self.app.add_tool(server._endpoints["gt_gtx_patch"])
        gt_profiles.configure(self.app, "full", server.SCOPE)
        self.worker = self.enterContext(patch.object(gt_background, "execute", new_callable=AsyncMock))
        self.table = self.enterContext(patch.object(Store, "table", new_callable=AsyncMock))

    async def test_preview_opt_in_survives_preflight_without_implicit_permission(self):
        args = dict(project_id=self.pid, dry_run=True, changes=[edit()], auto_route=True)
        for previews in (False, True):
            self.worker.return_value = dict(ready=True, dry_run=True)
            _, result = await self.app.call_tool("gt_modify", dict(args, previews=previews))
            self.assertEqual(result["preview_plan"]["requested"], previews)
            self.assertEqual(result["preview_plan"]["screens"],1)
            self.assertEqual(result["next_args"].get("previews",False),previews)
            self.assertFalse(result["next_args"]["allow_existing"])
            self.assertFalse(self.worker.await_args.args[1]["allow_existing"])
        self.worker.return_value = dict(ready=False, dry_run=True, check_evidence={"available":True})
        _, result = await self.app.call_tool("gt_modify", dict(args, previews=True))
        self.assertNotIn("next_args",result)
        self.assertFalse(result["retryable"])
        self.assertTrue(result["check_evidence"]["available"])

    async def test_incompatible_arguments_block_before_read(self):
        for tool, args in (("gt_compare", dict(original_id=self.pid, modified_id=self.pid,
                                               changes=[edit()],linked_states=True)),
                           ("gt_check", dict(project_id=self.pid, mode="addresses",reported_addresses=["M1"]))):
            _, result = await self.app.call_tool(tool, args)
            self.assertEqual(result["error_code"], "INVALID_INPUT")
            self.assertFalse(result["retryable"])
        self.table.assert_not_called()
        self.worker.assert_not_called()

    async def test_full_palette_and_output_guards(self):
        for changes, extra, key in (([edit("OFF图形库配色","蓝色","红色")],dict(previews=True),"previews"),
                                    ([edit()],dict(output="unexpected"),"output")):
            _, data = await self.app.call_tool("gt_gtx_patch", dict(path=str(self.source),
                expected_sha256=digest(self.source), dry_run=True, changes=changes, **extra))
            self.assertEqual(data["field"], key)
            self.assertFalse(data["dispatched"])
            self.assertFalse(data["write_attempted"])
        self.worker.assert_not_called()
