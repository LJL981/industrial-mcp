"""GTY screen switches. No native session or customer files."""
from unittest import TestCase
from unittest.mock import Mock,patch

from gt_formats import linked_label,switch_grid
from gt_contracts import native_constraints
from test_v0100 import paired
import gt_page_creation as pc


class Switch(TestCase):
    def setUp(self):
        self.grid=Mock()
        self.cells={1:("切换目标设置",""),2:("切换画面种类","基本"),3:("切换目标指定","固定值"),
                    4:("画面编号","1"),12:("文本",""),13:("全部...","设置"),14:("标签种类","直接标签"),
                    15:("OFF=ON","有"),16:("条件 OFF",""),17:("字体","UDP黑体"),24:("字符串",""),
                    29:("条件 ON","")}
        self.grid.value.side_effect=self.cells.__getitem__
        def set_value(j,k,b,a,**kw):
            self.assertEqual(self.cells[j],(k,b))
            self.cells[j]=k,a
        self.grid.choose.side_effect=self.grid.edit.side_effect=set_value

    def test_fixed_target_and_link(self):
        switch_grid(self.grid,"W-101")
        linked_label(self.grid,12,"UDP明朝","打开")
        self.assertEqual(self.cells[2][1],"重叠窗口1")
        self.assertEqual(self.cells[4][1],"101")
        self.assertEqual(self.cells[24][1],"打开")
        self.assertEqual(self.cells[17][1],"UDP明朝")
        self.grid.point.assert_not_called()

    def test_no_edit_on_unexpected_mode_or_unlinked_label(self):
        self.cells[3]=("切换目标指定","间接指定")
        with self.assertRaises(ValueError):switch_grid(self.grid,"B-10")
        self.cells[15]=("OFF=ON","无")
        with self.assertRaises(ValueError):linked_label(self.grid,12,"UDP明朝","打开")
        self.grid.choose.assert_not_called()
        self.grid.edit.assert_not_called()

    def test_basic_and_window_acceptance_independent(self):
        p=paired(self)
        with patch.object(pc,"SWITCH_TARGETS",("B",)):
            e,=native_constraints(p)
            self.assertEqual(e["reason"],pc.SWITCH_PENDING)
            self.assertEqual(e["screen"],"B-10")
        with patch.object(pc,"SWITCH_TARGETS",("B","W")):
            self.assertEqual(native_constraints(p),[])

    def test_preflight_destinations_and_missing_pages(self):
        from gt_contracts import engineering_preflight
        p=paired(self)
        _,_,r,errors=engineering_preflight(p)
        self.assertFalse(errors)
        plan=r["page_creation_plan"]
        self.assertEqual([q["source"] for q in plan["pages"]],["wizard","wizard_blank_copy","external_blank"])
        self.assertEqual(plan["pages"][-1]["source_sha256"],p.page_creation.window_source.sha256)
        self.assertEqual([x["action"] for x in plan["fixed_switches"]],["画面切换10 基本","画面切换101 重叠1"])
        p.pages[0].items[0].target=""
        _,_,r,errors=engineering_preflight(p)
        self.assertTrue(errors)
        switch=r["page_creation_plan"]["fixed_switches"][0]
        self.assertFalse(switch["declared_target"] or switch["writer_available"])
        self.assertIsNone(switch["action"])
        with self.assertRaises(ValueError):switch_grid(self.grid,"D-9")
        self.grid.edit.assert_not_called()
