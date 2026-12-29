"""New GTY controls, tested without starting an editor."""
from unittest import TestCase
from unittest.mock import Mock, patch
from gt_formats import Grid, _selected_text_box
import gt_page_creation as pc
from gt_contracts import native_constraints
from test_v0100 import basic,paired


class NewPages(TestCase):
    def test_mixed_width_only(self):
        expected=(64,56,330,30)
        for width in (124,323,330):
            self.assertEqual(_selected_text_box(["64","56",str(width),"30"],expected),(64,56,width,30))
        for v in (["64","56","0","30"],["64","55","323","30"],["64","56","323","29"],
                  ["","","",""],["64","56","323"],["64","56","-20","30"]):
            with self.assertRaises(ValueError):
                _selected_text_box(v,expected)

    def test_basic_target_acceptance(self):
        self.assertIn("B",pc.SWITCH_TARGETS)
        self.assertFalse(native_constraints(basic()))
        p=paired(self)
        with patch.object(pc,"SWITCH_TARGETS",("B",)):
            meta=pc.capability()["reference_switch"]
            self.assertEqual(meta["pending_targets"],["W"])
            self.assertEqual(meta["reason"],pc.SWITCH_PENDING)
            self.assertEqual([x["writer_available"] for x in pc.declarations(p)["fixed_switches"]],[True,False])
            self.assertEqual([x["screen"] for x in native_constraints(p)],["B-10"])

    def test_mixed_label_bound_and_export(self):
        from gt_contracts import compare_rows
        from gt_formats import measured_text
        from gt_builder import Item
        p=basic()
        i=Item(kind="文本",text="AB测试",font="UDP明朝",x=24,y=20)
        p.pages[0].items=[i]
        p.pages=p.pages[:1]
        fields={"X坐标":"24","Y坐标":"20","宽度":"98","高度":"30","字体":"UDP明朝","文本(中)":i.text,
                "字体大小":"30","字体宽度/字体大小(宽)":"100"}
        row=dict(row=6,id="",screen="B-1",kind="文本",fields=fields)
        def width():
            return next(v for v in compare_rows(p,[row])["checks"] if v["field"]=="width")
        self.assertEqual(width()["basis"],"vendor_auto_width")
        self.assertEqual(width()["expected"]["maximum"],120)
        self.assertTrue(measured_text(p,i,(24,20,98,30),fields))
        for key,bad in (("宽度","1"),("宽度","121"),("字体大小","28"),("高度","31"),("字体","UD黑体"),
                        ("文本(中)","AB测"),("字体宽度/字体大小(宽)","80")):
            with patch.dict(fields,{key:bad}):
                self.assertEqual(width()["status"],"mismatch")
        i.width,i.height=110,30
        self.assertEqual(width()["status"],"mismatch")

    def test_device_editor_is_distinct_from_selector(self):
        grid=Mock(h=7)
        with patch("layout_gt.gui.SendMessage",return_value=2):
            for key,device in (("软元件...",True),("指示灯功能:软元件...",True),("字体",False)):
                grid.value.return_value=(key,"")
                Grid.select(grid,2,key,"",top=True)
                grid.point.assert_called_with(2,top=True,device=device)
