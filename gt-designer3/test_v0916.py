"""Offline MCP response limits, pagination, and candidate detection."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import gt_analysis
from gt_context import Store, digest
from gt_profiles import response_chars
from gt_response import bounded_result
import server


class Responses(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=tmp.name, GT_MCP_RESPONSE_CHARS=""))

    def response(self, data, offset=0, profile="lite"):
        blocks, result = bounded_result(([], data), profile, {"offset":offset})
        self.assertLessEqual(len(blocks[0].text), response_chars(profile))
        self.assertEqual(result, json.loads(blocks[0].text))
        if result.get("result_file"):
            path = Path(result["result_file"])
            self.assertEqual(path.parent, Store().root / "responses")
            self.assertEqual(digest(path), result["result_sha256"])
            self.assertEqual(json.loads(path.read_text("utf8")), data)
        return result

    def test_limits_and_complete_rows(self):
        rows = [dict(id=i, text="甲乙丙" * 20) for i in range(1100)]
        for profile, capacity in (("lite",4000),("standard",12000),("full",24000)):
            self.assertEqual(response_chars(profile), capacity)
            offset, collected = 0, []
            while offset is not None:
                page = self.response(gt_analysis.page(rows, offset, 1000), offset, profile)
                self.assertTrue(page["items"])
                collected.extend(page["items"])
                offset = page["next_offset"]
                self.assertTrue(offset is None or offset == len(collected))
            self.assertEqual(collected, rows)

    def test_override(self):
        for val in ("bad","-5","1999","1000001","10000000000"):
            os.environ["GT_MCP_RESPONSE_CHARS"] = val
            self.assertEqual(response_chars("standard"), 12000)
        os.environ["GT_MCP_RESPONSE_CHARS"] = "2000"
        for name in ("standard", "lite", "full"):
            self.assertEqual(response_chars(name), 2000)
            self.response(dict(errors=0, items=["测试"*2000], total=1, next_offset=None), profile=name)

    def test_inventory(self):
        a, b = [str(i)*40 for i in range(93)], [dict(id=i) for i in range(257)]
        offset, out_a, out_b = 0, [], []
        while offset is not None:
            args = dict(summary=dict(objects=300, pages=a, kind_count=22),
                        addresses=gt_analysis.page(a,offset,1000),
                        navigation=dict(gt_analysis.page(b,offset,1000),by_screen={"B-1":b}),
                        next_offset=None)
            page = self.response(args, offset)
            self.assertEqual(page["summary"]["kind_count"],22)
            out_a.extend(page["addresses"]["items"])
            out_b.extend(page["navigation"]["items"])
            offset = page["next_offset"]
            self.assertTrue(offset is None or offset == len(out_b))
        self.assertEqual((out_a,out_b),(a,b))

    def test_oversize_row_and_failed_spill(self):
        data = gt_analysis.page(["a"*9000, "b"], 0, 1)
        result = self.response(data)
        self.assertTrue(result["file_only"])
        self.assertEqual(result["next_offset"],1)
        self.assertEqual(result["items"],[])
        with patch("gt_response._persist",side_effect=OSError):
            failure = self.response(dict(data, state="done", ok=True, task_id="T1234"))
            self.assertIsNone(failure["result_file"])
            self.assertEqual(failure["response_error"], "RESULT_FILE_UNAVAILABLE")
            self.assertEqual((failure["task_id"],failure["state"],failure["ok"]),("T1234","done",True))

    def test_safety_fields_and_atomic_next_args(self):
        data = dict(ok=False, error_code="DEMO", message="无法完成", retryable=False,
                    next_args={"changes":["edit"] * 1500}, ready=False, blockers=["stop"]*200,
                    verified={"review_sizes":[{"width":100,"height":50}]*100, "unexpected_fields":3},
                    delivery_ready=False, review_required=True, review_count=100, verification="review_required")
        result = self.response(data)
        for key in ("ok","message","error_code","retryable","delivery_ready","review_count","verification"):
            self.assertEqual(result[key],data[key])
        self.assertEqual(result["verified"]["unexpected_fields"], 3)
        self.assertEqual(result["verified"]["review_sizes_count"],100)
        self.assertTrue(result["next_args_in_file"])
        self.assertNotIn("next_args",result)

    def test_retain_short_plan(self):
        data = dict(ok=True, ready=True, dry_run=True, diagnosed=["details"]*1500,
                    next_args={"changes":[{"screen":"B-1","id":i} for i in range(32)]})
        result = self.response(data)
        self.assertEqual(data["next_args"],result["next_args"])
        self.assertNotIn("next_args_in_file",result)

    async def test_ambiguity_even_if_one_row_visible(self):
        rows = [dict(screen="B-1", id=str(i), kind="位开关", devices=["M100"], fields={},
                     label="按钮", xy=[i,0], size=[20,10], action="M100") for i in (10000,10002)]
        self.assertEqual(gt_analysis.summary(rows)["kind_count"],1)
        with patch.object(Store, "table", return_value="fixture"),patch("gt_compact.records",return_value=rows):
            _, result = await server.app.call_tool("gt_lookup",dict(project_id="demo", keyword="m100",
                                                                  device=True,limit=1,detail="summary"))
            self.assertEqual((result["total"],result["match_status"]), (2,"ambiguous"))
            self.assertEqual(result["items"][0]["xy"],[10000,0])
            self.assertEqual(result["next_offset"],1)
            rows.pop()
            _, result = await server.app.call_tool("gt_lookup",dict(project_id="demo",keyword="M100",device=True))
            self.assertEqual(result["match_status"],"unique")
            _, result = await server.app.call_tool("gt_lookup",dict(project_id="demo",keyword="M1",device=True))
            self.assertEqual(result["match_status"],"none")
