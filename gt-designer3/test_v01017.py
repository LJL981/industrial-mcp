from unittest import TestCase

from gt_builder import Item
from gt_contracts import Frame,engineering_preflight
from gt_dynamic import string_evidence
from gt_recheck import _settings
from test_v0100 import basic


class DirectWords(TestCase):
    def plan(self,**kw):
        p=basic()
        s=dict(words=12,reserved_words=64,mapping="direct",encoding="utf-16-le",termination="nul")
        p.pages[0].items=[Item(kind="字符串显示",font="UD明朝",x=60,y=90,width=180,height=30,
                             device="D800",display_digits=12,character_code="Unicode",string_spec={**s,**kw})]
        return p

    def test_declared_data_separate_from_native_words(self):
        p=self.plan()
        def sample(text):
            return Frame(words={"D"+str(j+800):ord(c) for j,c in enumerate(text.ljust(12,chr(0)))})
        _,_,info,errors=engineering_preflight(p,[sample("取件A"),sample("短")])
        self.assertFalse(errors)
        self.assertTrue(info["samples"]["rows"][1]["shortened"])
        self.assertEqual(info["address_spans"][0]["end"],"D863")
        self.assertEqual(info["dynamic"]["items"][0]["monitored_words"],12)
        p.pages[1].items=[Item(kind="数值显示",x=100,y=128,font="UD明朝",device="D863")]
        self.assertTrue(any(r.get("address")=="D863" for r in engineering_preflight(p)[3]))

    def test_no_implicit_address_or_protocol(self):
        for option in (dict(words=64),dict(encoding="gbk"),dict(offset_words=2),
                       dict(mapping="unconfirmed"),dict(reserved_words=11),dict(termination=None)):
            self.assertTrue(engineering_preflight(self.plan(**option))[3])
        p=self.plan(words=2)
        i=p.pages[0].items[0]
        i.display_digits,i.x,i.width=2,1220,40
        self.assertTrue(any("初始编辑框" in r["reason"] for r in engineering_preflight(p)[3]))

    def test_receipt_does_not_certify_plc(self):
        p=self.plan()
        item=p.pages[0].items[0]
        observed=dict(screen="B-1",kind=item.kind,x=60,y=90,device="D800",code="Unicode",display_digits=12,
                      protocol_verified=False,input_terminator=None,**string_evidence(item))
        receipt=dict(font_changes=[dict(character_before_save=observed)],character_codes=[dict(observed)])
        self.assertEqual(_settings(p,receipt)[0]["byte_order"],"low_first")
        for key,val in (("byte_order","high_first"),("termination_verified",True),("offset_enabled",True)):
            with self.assertRaises(ValueError):
                _settings(p,dict(receipt,character_codes=[{**observed,key:val}]))
