"""Blocked GTX preflight evidence. Editor and station calls are test doubles."""
from contextlib import contextmanager, nullcontext
import csv
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch
from uuid import uuid4

import gt_background as bg
import gt_preflight
import gt_prepared
from gt_context import Store, digest
from gt_patch_native import PropertyChange
from test_patch import change


def native_csv(issues):
    data = io.StringIO(newline="")
    writer = csv.writer(data)
    writer.writerows([["数据检查一览表"], ["对象画面:全部画面"], [],
                      ["信息号","种类","画面","内容","对象ID"], *issues,
                      ["","","","数据检查结束。",""]])
    return data.getvalue().encode("utf16")


class BlockedCheck(IsolatedAsyncioTestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source = self.base/"sample.GTX"
        self.source.write_bytes(b"source")
        self.args = dict(path=str(self.source), expected_sha256=digest(self.source), dry_run=True,
                         in_place=True, allow_existing=False, changes=[change()])
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.base), GT_MCP_RESPONSE_CHARS=""))
        self.enterContext(patch.object(gt_prepared, "_entry", None))
        self.enterContext(patch.object(bg, "JOB_LOCK", "Local\\GTTest_"+uuid4().hex))
        self.enterContext(patch.object(bg, "_job", self.fake_job))
        self.enterContext(patch.object(bg, "supervisor_session", return_value=(0,0)))
        self.enterContext(patch.object(bg.InputGuard,"sample"))
        wait = bg.event.WaitForSingleObject
        self.enterContext(patch.object(bg.event, "WaitForSingleObject",
                                       side_effect=lambda h,t: bg.wc.WAIT_OBJECT_0 if h==42 else wait(h,t)))
        self.enterContext(patch.object(bg.proc, "GetExitCodeProcess", return_value=0))
        self.enterContext(patch("gt_patch.session", return_value=nullcontext(Mock(screen="B-1"))))
        self.enterContext(patch("gt_display.read_display", return_value={}))
        self.enterContext(patch("gt_patch.protected", return_value={}))
        self.enterContext(patch("gt_patch.reports", self.reports))
        self.enterContext(patch.object(gt_preflight, "inspect_plan",
                                       return_value=[dict(eligible=True, method="in_place")]))
        self.issues = [["GT_W00001","警告","B-8","越界",""],
                       ["GT_W00002","警告","W-2","重叠\n第二行","10001"]]
        self.corrupt = self.changed_source = False

    def reports(self, w, folder, timer, stage):
        folder.mkdir()
        report = folder/"result1.csv"
        report.write_bytes(native_csv(self.issues))
        counts = dict(errors=sum(r[1]=="错误" for r in self.issues),
                      warnings=sum(r[1]=="警告" for r in self.issues))
        return [], counts, folder/"objects.csv", report

    @contextmanager
    def fake_job(self, folder, station, *, monitor=None):
        self.assertTrue(station)
        self.worker_dir = folder
        audit = folder/"inspection"
        audit.mkdir()
        private = nullcontext((self.source, None, audit, digest(self.source), None))
        with patch.object(gt_preflight, "gettempdir", return_value=str(folder)), \
                patch("gt_patch.private_project", return_value=private):
            result = gt_preflight.run(self.source, self.args["expected_sha256"],
                                      [PropertyChange.model_validate(c) for c in self.args["changes"]],
                                      self.args["allow_existing"], in_place=self.args["in_place"])
        if self.corrupt:
            (folder/"preflight_check.csv").write_bytes(native_csv(self.issues[::-1]))
        if self.changed_source:
            self.source.write_bytes(b"changed")
        from test_background import mock_proof
        result["isolation"]=mock_proof(station)
        (folder/"out.json").write_text(json.dumps(dict(result=result)), encoding="utf8")
        yield 42

    async def test_unapproved_report_is_durable_and_never_prepares_a_write(self):
        self.issues.append(self.issues[0])
        data = await bg.execute("gt_gtx_patch", self.args)
        self.assertFalse(data["ready"] or data["prepared"] or self.worker_dir.exists())
        self.assertIsNone(gt_prepared._entry)
        self.assertEqual(data["blockers"][0]["code"],"CHECK_BLOCKED")
        self.assertEqual(data["authorization_required"]["parameter"], "allow_existing")
        self.assertNotIn("_blocked_check_sha256", data)
        self.assertNotIn("output_project_id", data)
        self.assertNotIn("next_args", data)
        ev = data["check_evidence"]
        self.assertTrue(ev["available"] and ev["allow_existing_eligible"])
        self.assertEqual(ev["by_code"], {"GT_W00001":2, "GT_W00002":1})
        self.assertEqual((ev["warnings"],ev["errors"],ev["target_warnings"]), (3,0,0))
        self.assertEqual(ev["source_sha256"], digest(self.source))
        report = Path(ev["csv"])
        self.assertEqual(report, Store().root/"preflight"/data["call_id"]/"check.csv")
        self.assertEqual(report.read_bytes(), native_csv(self.issues))
        self.assertEqual(digest(report), ev["sha256"])
        metadata = json.loads(Path(ev["summary_file"]).read_text("utf8"))
        self.assertEqual(metadata["call_id"], data["call_id"])
        self.assertEqual(metadata["sha256"], ev["sha256"])
        self.assertEqual(metadata["targets"], ["B-7"])
        self.assertNotIn("GTjob_", json.dumps([data,metadata]))
        self.assertEqual(set(report.parent.iterdir()), {report, Path(ev["summary_file"])})
        self.assertEqual(list(self.base.rglob("*.GTX")), [self.source])
        self.args.update(in_place=False, changes=[change().model_dump(mode="json")])
        again = await bg.execute("gt_gtx_patch", self.args)
        self.assertNotEqual(again["check_evidence"]["csv"], ev["csv"])
        self.assertEqual(digest(report), ev["sha256"])

    async def test_target_unknown_and_errors_do_not_offer_authorization(self):
        for issue in (["GT_W00001","警告","B-7","越界","10000"],
                      ["GT_W00002","警告","B-7","重叠","10000"],
                      ["GT_W00999","警告","B-8","未知",""],
                      ["GT_E00001","错误","B-7","错误",""]):
            with self.subTest(issue=issue):
                self.issues = [issue]
                data = await bg.execute("gt_gtx_patch", self.args)
                ev = data["check_evidence"]
                self.assertTrue(ev["available"])
                self.assertFalse(data["ready"] or ev["allow_existing_eligible"])
                self.assertIsNone(data["authorization_required"])
                self.assertEqual(ev["target_errors"], int(issue[1]=="错误"))
                self.assertEqual(ev["target_warnings"], int(issue[1]=="警告" and issue[2]=="B-7"))

    async def test_ready_produces_no_blocked_report(self):
        self.args["allow_existing"] = True
        data = await bg.execute("gt_gtx_patch", self.args)
        self.assertTrue(data["ready"])
        self.assertNotIn("check_evidence", data)
        self.assertFalse((Store().root/"preflight").exists())

    async def test_altered_handoff_never_published(self):
        self.corrupt = True
        data = await bg.execute("gt_gtx_patch", self.args)
        self.assertFalse(data["ready"] or data["check_evidence"]["available"])
        self.assertFalse(list(Store().root.rglob("*.csv")))

    async def test_stale_project_never_published(self):
        self.changed_source = True
        with self.assertRaisesRegex(RuntimeError, "源工程版本"):
            await bg.execute("gt_gtx_patch", self.args)
        self.assertFalse((Store().root/"preflight").exists())

    async def test_failed_publication_preserves_block(self):
        with patch.object(bg, "_publish", side_effect=PermissionError):
            data = await bg.execute("gt_gtx_patch", self.args)
        self.assertFalse(data["ready"] or data["check_evidence"]["available"])
        self.assertEqual(data["blockers"][0]["code"],"CHECK_BLOCKED")
        self.assertNotIn("csv", data["check_evidence"])
        self.assertFalse(list(Store().root.rglob("*.csv")))

    def test_incomplete_or_mismatched_table_rejected(self):
        report = self.base/"check.csv"
        raw = native_csv(self.issues)
        for payload in (raw[:-12], native_csv(self.issues[:1]), raw.replace("警告".encode("utf-16le"),
                                                                         "错误".encode("utf-16le"))):
            report.write_bytes(payload)
            with self.assertRaises(ValueError):
                gt_preflight.check_summary(report, dict(errors=0,warnings=2), {"B-7"})
