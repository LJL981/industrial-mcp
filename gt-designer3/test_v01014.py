"""Property grid dependencies for newly created GTY switches."""
from unittest import TestCase
from unittest.mock import Mock,patch,call
from gt_builder import Item
from gt_formats import _device_field
import gt_reference_controls as rc


class ConditionFields(TestCase):
    def test_size_hint_does_not_change_request(self):
        from gt_build_review import geometry
        from test_v0100 import basic
        p=basic()
        i=Item(kind="数值显示",font="UD明朝",device="D72",width=300,height=48,x=80,y=160)
        p.pages[0].items=[i]
        report,errors=geometry(p)
        self.assertFalse(errors)
        self.assertEqual(report["width_risk_count"],1)
        hint=report["boxes"][0]["width_hint"]
        self.assertEqual((hint["lower"],hint["upper"],i.width),(294,301,300))
        i.width=168
        self.assertEqual(geometry(p)[0]["width_risk_count"],0)

    def test_data_control_identity_and_font(self):
        from gt_formats import _bind_data
        for kind,n,fmt in (("字符串显示",8,"无符号BIN16"),("数值显示",5,"有符号BIN16"),("数值输入",5,"有符号BIN16")):
            i=Item(kind=kind,device="D257",x=110,y=110,font="UD明朝")
            cells={2:("种类",kind),3:("软元件...",""),4:("数据格式",fmt),n:("字体","UD黑体")}
            if n==8:
                cells.update({5:("显示位数","6"),7:("字符代码","系统语言联动")})
            grid=Mock()
            grid.value.side_effect=cells.__getitem__
            def apply(k,label,old,new):
                self.assertEqual(cells[k],(label,old))
                cells[k]=(label,new)
            grid.choose.side_effect=grid.edit.side_effect=apply
            _bind_data(grid,i)
            self.assertEqual((cells[3][1],cells[n][1]),("D257","UD明朝"))
            with self.assertRaises(ValueError):_bind_data(grid,i)
            self.assertEqual(grid.edit.call_count,1)

    def test_toolbar_width_does_not_override_mixed_text(self):
        from gt_formats import _auto_width_pending,measured_text
        from test_v0100 import basic
        i=Item(kind="文本",text="A1 参数设置画面",font="UDP明朝",x=44,y=68)
        expected=(44,68,270,30)
        p=basic()
        before=(44,68,124,30)
        self.assertTrue(_auto_width_pending(p,i,before,expected))
        self.assertFalse(measured_text(p,i,before))
        self.assertTrue(_auto_width_pending(p,i,(44,68,240,30),expected))
        for v in ((45,68,240,30),(44,68,240,32),(44,68,271,30)):
            self.assertFalse(_auto_width_pending(p,i,v,expected))
        i.width,i.height=270,30
        self.assertFalse(_auto_width_pending(p,i,before,expected))

    def setUp(self):
        self.item=Item(kind="位开关",x=64,y=64,device="M32",lamp_device="M33",action="点动",
                       enabled_when_on="M34",visible_when_on="M35")
        self.first=[("文本",""),("动作条件",""),("控制显示/隐藏","无"),("触发类型","通常")]
        self.second=self.first[:2]+[("控制显示/隐藏","有"),("控制软元件",""),("控制触发","ON中显示"),self.first[-1]]
        self.third=self.second[:3]+[("控制软元件","M35"),self.second[4],("触发类型","ON中"),("触发软元件...","")]

    def test_hidden_and_permit_editors(self):
        self.assertTrue(all(_device_field(t) for t in ("控制软元件","触发软元件...","指示灯功能:软元件...")))
        self.assertFalse(any(_device_field(t) for t in ("软元件","控制触发","触发类型")))
        grid=Mock()
        grid.rows.side_effect=[self.first,self.second,self.third]
        with patch.object(rc,"_binding") as bind:
            rc.conditions(grid,self.item)
            self.assertEqual(bind.call_args_list,[call(grid,3,"控制软元件","M35"),call(grid,6,"触发软元件...","M34")])
        self.assertEqual(grid.reselect.call_count,2)

    def test_wrong_condition_order_or_duplicate(self):
        for rows in (self.second+[self.second[3]], self.second[:3]+self.second[4:]+[self.second[3]],
                     self.second[:3]+self.second[4:]):
            grid=Mock()
            grid.rows.side_effect=[self.first,rows]
            with self.assertRaises(ValueError):
                rc.conditions(grid,self.item)
            grid.edit.assert_not_called()

    def test_request_lost_when_changing_lamp_mode(self):
        grid=Mock()
        grid.value.side_effect=[("动作设置","点动"),("指示灯功能","按键触摸状态"),("软元件...","")]
        with patch.object(rc,"_binding") as bind,self.assertRaisesRegex(ValueError,"请求"):
            rc.write_fields(grid,self.item)
        bind.assert_called_once_with(grid,2,"软元件...","M32")
