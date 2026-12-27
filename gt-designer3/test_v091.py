"""Offline regression coverage for the read-only patch planner."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock
import server
from gt_preflight import inspect_plan
from test_patch import group, row, change


class Preflight(IsolatedAsyncioTestCase):
    def setUp(self):
        self.rows=[row("注释显示(简单)","10000")]

    def test_rgb(self):
        buf=group()
        old=bytes(buf)
        self.assertTrue(inspect_plan(self.rows,[change()],lambda p:buf,None)[0]["eligible"])
        self.assertEqual(buf,old)

    def test_batch_failure(self):
        buf=group()
        buf[90]=0
        capture=Mock(return_value=buf)
        result=inspect_plan(self.rows,[change(),change(id=10001)],capture,None)
        self.assertEqual([r["code"] for r in result],["NONCONTIGUOUS_IDS","INVALID_TARGET"])
        capture.assert_called_once_with("B-7")

    def test_duplicate(self):
        capture=Mock()
        result=inspect_plan(self.rows,[change(),change()],capture,None)
        self.assertTrue(all(r["code"]=="INVALID_TARGET" for r in result))
        capture.assert_not_called()

    def test_output_required_on_write(self):
        with self.assertRaisesRegex(ValueError,"新输出目录"):
            server.gt_gtx_patch(path="missing.GTX",expected_sha256="0"*64,changes=[change()])

    def test_schema(self):
        for name in ("gt_compare","gt_check","gt_screen_list","gt_screen_read","gt_lookup",
                     "gt_address_summary","gt_navigation_check","gt_geometry_check","gt_audit_compare"):
            self.assertIn("auto_page", server.app._tool_manager.get_tool(name).parameters["properties"])
        for name in ("gt_modify","gt_gtx_patch"):
            self.assertFalse(server.app._tool_manager.get_tool(name).parameters["properties"]["dry_run"]["default"])
