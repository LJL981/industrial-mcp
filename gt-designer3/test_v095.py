"""Isolated in-place colour gates. No editor or client needed."""
import struct
import unittest
from unittest.mock import patch

import server
import gt_background
from gt_inplace import target, validate, proof
from gt_preflight import inspect_plan
from test_patch import change, group, row


class InPlace(unittest.TestCase):
    def setUp(self):
        self.c = change(id=10003)
        self.rows = [row("注释显示(简单)", "10003")]
        self.rows[0]["row"] = 6
        self.rows[0]["fields"].update(组号="3", 注释号="17")
        self.data = group()
        struct.pack_into("<I",self.data,90,10003)

    def check(self, saved=False):
        return proof("B-7", self.data, self.rows, [self.c], saved=saved)

    def test_opt_in_only(self):
        args = self.rows, [self.c], lambda page:self.data, None
        self.assertEqual(inspect_plan(*args)[0]["code"],"NONCONTIGUOUS_IDS")
        self.assertTrue(inspect_plan(*args,in_place=True)[0]["eligible"])

    def test_original_colour_required(self):
        self.data[68+238] = 255
        info = inspect_plan(self.rows,[self.c],lambda page:self.data,None,in_place=True)
        self.assertEqual(info[0]["code"],"IN_PLACE_BLOCKED")

    def test_negative_controls(self):
        for batch in ([], [self.c]*33, [change(field="图形颜色")], [change(screen="W-1"),self.c]):
            with self.assertRaises(ValueError):
                validate(batch)

    def test_ambiguous_geometry(self):
        self.rows.append(row("开关","10005"))
        with self.assertRaisesRegex(ValueError,"矩形不唯一"):
            target(self.rows,self.c)

    def test_dynamic_reference(self):
        self.rows[0]["fields"]["注释号"]="D12"
        with self.assertRaisesRegex(ValueError,"固定"):
            self.check()

    def test_unchanged_colour_fails_reopen(self):
        with self.assertRaisesRegex(ValueError,"回读不符"):
            self.check(True)

    def test_only_rgb_masked(self):
        ref = self.check()
        self.data[68+238:68+241] = bytes.fromhex(self.c.after)
        self.assertEqual(self.check(True),ref)
        self.data[68+190] ^= 1
        self.assertNotEqual(self.check(True),ref)

    def test_capability(self):
        from gt_analysis import capabilities
        info = capabilities(self.rows,"b-7",10003,2000)
        self.assertEqual(info["in_place_preflight"],dict(dry_run=True,in_place=True))
        self.assertFalse(info["native_verified"])

    def test_schema_default(self):
        for name in ("gt_modify","gt_gtx_patch"):
            tool = server.app._tool_manager.get_tool(name)
            self.assertIs(tool.parameters["properties"]["in_place"]["default"],False)

    def test_editor_must_be_isolated(self):
        import gt_inplace
        with patch.object(gt_background,"location",return_value=("WinSta0","Default")), \
             patch.object(gt_inplace,"session") as launch:
            with self.assertRaises(RuntimeError):
                gt_inplace.edit("ignored.GTX","0"*64,[self.c])
            launch.assert_not_called()
