"""Short property snapshots and precise readback errors."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
from gt_builder import Item
from gt_formats import Grid,cold_characters
from gt_numeric_input import cold_inputs
from gt_background import IsolationError
from gt_build_trace import PHASES
from test_v0100 import basic


class Sequences(TestCase):
    def setUp(self):
        self.p=basic()
        self.items=self.p.pages[1].items=[
            Item(kind="位开关",x=72,y=80+80*j,width=120,height=52,action="点动",device=f"M{16+4*j}",
                 lamp_device=f"M{17+4*j}",enabled_when_on=f"M{18+4*j}",font="UDP明朝",text="运行")
            for j in range(4)]

    def groups(self):
        from gt_contracts import engineering_preflight
        v=engineering_preflight(self.p)[2]["repeated_layouts"]
        self.assertFalse(v["dispatch"])
        return v

    def test_role_deltas_preserve_plan(self):
        initial=self.p.model_dump_json()
        r=self.groups()
        self.assertEqual((r["items"],r["additional_items"]),(4,3))
        group,=r["groups"]
        self.assertEqual(group["increments"],dict(device=4,lamp_device=4,enabled_when_on=4))
        self.assertEqual(group["items"],[1,2,3,4])
        self.assertEqual(self.p.model_dump_json(),initial)

    def test_no_guessing_or_overlap(self):
        for name,obj in (("enabled_when_on","M53"),("font","UD明朝"),("text","停"),("y",83),("x",82)):
            with patch.object(self.items[1],name,obj):
                self.assertEqual(self.groups()["items"],0)
        for i in self.items:
            i.kind="字开关"
        self.assertEqual(self.groups()["groups"],[])

    def test_unicode_horizontal_series(self):
        self.p.pages[1].items=[Item(kind="字符串显示",x=50+j*140,y=90,device=f"D{100+64*j}",
                  width=120,height=24,font="UD明朝",display_digits=10,character_code="Unicode") for j in range(3)]
        group,=self.groups()["groups"]
        self.assertEqual((group["dx"],group["dy"],group["increments"]),(140,0,{"device":64}))
        self.p.pages[1].items[2].display_digits=8
        self.assertFalse(self.groups()["groups"])


class BatchRead(TestCase):
    def setUp(self):
        self.expected={2:("种类","字符串显示"),3:("软元件...","D52"),5:("显示位数","12")}
        self.grid=Grid.__new__(Grid)
        self.grid.w=SimpleNamespace(pid=10)
        self.grid.h=5

    @patch("gt_page_editor._accessible")
    @patch("layout_gt.check_editor_window")
    @patch("layout_gt.gui.SendMessage")
    def test_one_accessible_per_snapshot(self,send,check,acc):
        send.side_effect=[7,7,7,8,4]
        self.grid._cell=Mock(side_effect=lambda a,j:self.expected[j])
        self.assertEqual(self.grid.read_fields(tuple(self.expected)),self.expected)
        acc.assert_called_once_with(5)
        self.assertEqual(self.grid.read_fields(tuple(self.expected)),{})
        self.assertEqual(self.grid.read_fields(tuple(self.expected)),{})
        self.assertEqual(acc.call_count,2)
        self.assertEqual(check.call_count,3)

    def test_wait_for_refresh_without_edit(self):
        self.grid.read_fields=Mock(side_effect=[{},self.expected])
        self.grid.edit=Mock()
        self.grid.expect(self.expected,"W-2")
        self.grid.edit.assert_not_called()
        self.assertEqual(self.grid.read_fields.call_count,2)
        self.grid.read_fields=Mock(return_value={2:("文本","标签"),3:("软元件...","D53"),5:("显示位数","12")})
        with self.assertRaisesRegex(ValueError,"行名不符.*值不符") as result:
            self.grid.expect(self.expected,"W-2",timeout=0)
        self.assertNotIn("D53",str(result.exception))
        self.assertNotIn("显示位数",str(result.exception))
        self.grid.read_fields.side_effect=IsolationError("stop")
        with self.assertRaises(IsolationError):
            self.grid.expect(self.expected,"W-2")

    @patch("gt_page_editor.open_page")
    @patch("gt_formats.character",side_effect=ValueError("显示位数"))
    def test_phase_and_item(self,read,op):
        p=basic()
        p.pages[1].items.append(Item(x=15,y=26,kind="字符串显示",font="UD明朝",device="D20",character_code="Unicode"))
        with patch("gt_build_trace.phase") as phase,self.assertRaisesRegex(ValueError,"冷开 B-10 第 2 项.*显示位数"):
            cold_characters(Mock(),p,[])
        phase.assert_called_once_with("cold_text","B-10")
        self.assertTrue({"cold_text","cold_input"}<=PHASES)
        read.assert_called_once()

    @patch("gt_page_editor.open_page")
    @patch("gt_numeric_input.configure",side_effect=ValueError("条件"))
    def test_input_failure_location(self,read,op):
        p=basic()
        p.pages[1].items=[Item(x=35,y=40,kind="数值输入",font="UD明朝",device="D22",number_spec={
            "format":"REAL","decimals":2,"input_configuration":"permit_and_notify","enabled_bit":"M1",
            "complete_bit":"M2","completion_source":"got_event"})]
        with patch("gt_build_trace.phase") as phase,self.assertRaisesRegex(ValueError,"冷开 B-10 第 1 项.*条件"):
            cold_inputs(Mock(),p,[])
        phase.assert_called_once_with("cold_input","B-10")
        read.assert_called_once()
