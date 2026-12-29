"""New-project REAL input configuration does not claim PLC handshaking."""
from unittest import TestCase
from gt_builder import Item
from gt_contracts import engineering_preflight,native_constraints
from gt_formats import expected,readback
from gt_numeric_input import proof,verify_receipt
from test_v0100 import basic


class Numeric(TestCase):
    def plan(self,**kw):
        p=basic()
        spec=dict(format="REAL",decimals=2,input_configuration="permit_and_notify",completion_source="got_event",
                  enabled_bit="M10",complete_bit="M11")
        p.pages[1].items=[Item(kind="数值输入",font="UD明朝",device="D20",x=32,y=96,width=200,height=40,
                              number_spec=spec|kw)]
        return p

    def test_separate_addresses(self):
        p=self.plan()
        _,_,report,errors=engineering_preflight(p)
        self.assertFalse(errors)
        self.assertFalse(native_constraints(p))
        self.assertEqual(report["address_spans"][0]["end"],"D21")
        i=p.pages[1].items[0]
        f=expected(i)
        self.assertEqual(f["显示/动作触发软元件"],"M10")
        for key in ("显示/动作触发类型","显示/动作触发软元件","数据格式","偏置功能","显示格式","小数位数"):
            with self.assertRaises(ValueError):
                readback(i,{**f,key:""})

    def test_native_only(self):
        for opt in (dict(complete_bit="M10"),dict(enabled_bit="D10"),dict(completion_source="external"),
                    dict(complete_bit=None),dict(input_configuration=None),dict(ack_bit="M33"),
                    dict(timeout_ms=250),dict(word_order="high_first"),dict(minimum=0,maximum=100)):
            with self.subTest(opt=opt):
                self.assertTrue(engineering_preflight(self.plan(**opt))[-1])
        p=self.plan()
        p.page_creation=None
        self.assertTrue(engineering_preflight(p)[-1])

    def test_notification_not_exported(self):
        p=self.plan()
        first=proof("B-10",p.pages[1].items[0])
        receipt=dict(font_changes=[dict(input_before_save=first)],input_settings=[first])
        verify_receipt(p,receipt)
        for key,wrong in (("complete_bit","M4"),("write_complete_action","OFF"),
                          ("ack_verified",True),("runtime_verified",True),("interlock_verified",True)):
            with self.assertRaises(ValueError):
                verify_receipt(p,dict(receipt,input_settings=[{**first,key:wrong}]))
        with self.assertRaises(ValueError):
            verify_receipt(p,dict(receipt,font_changes=[]))
