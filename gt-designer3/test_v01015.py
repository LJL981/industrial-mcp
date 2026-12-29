"""Variable Unicode monitoring width and guarded build windows."""
from unittest import TestCase
from gt_builder import Item
from gt_contracts import engineering_preflight
from gt_build_jobs import build_deadline
from test_v0100 import basic


class StringDigits(TestCase):
    def plan(self,**kw):
        p=basic()
        spec=dict(kind="字符串显示",x=32,y=32,width=216,height=24,device="D2048",character_code="Unicode",
                  display_digits=18,font="UD明朝")
        p.pages[0].items=[Item(**{**spec,**kw})]
        return p

    def test_native_extent(self):
        for n,stop in ((6,"D2053"),(18,"D2065"),(64,"D2111")):
            p=self.plan(display_digits=n,width=n*12)
            _,_,r,errors=engineering_preflight(p)
            self.assertFalse(errors)
            span,=r["address_spans"]
            self.assertEqual((span["words"],span["end"]),(n,stop))
            d=r["dynamic"]["items"][0]
            self.assertEqual(d["monitored_words"],n)
            self.assertFalse(d["protocol_verified"])

    def test_extent_and_other_writers(self):
        for kw in (dict(device="D7990"),dict(character_code=None),dict(kind="字符串输入"),
                   dict(width=215),dict(width=None,height=None)):
            with self.subTest(kw=kw):
                self.assertTrue(engineering_preflight(self.plan(**kw))[-1])
        for n in (0,65,True):
            with self.assertRaises(ValueError):
                self.plan(display_digits=n)

    def test_timing_for_checked_pages(self):
        p=self.plan()
        counts=dict(screens=len(p.pages),objects=sum(len(q.items) for q in p.pages))
        normal=120+counts["objects"]*6+counts["screens"]*3
        self.assertGreater(build_deadline(p,counts),normal)
        p.page_creation=None
        self.assertEqual(build_deadline(p,counts),normal)
