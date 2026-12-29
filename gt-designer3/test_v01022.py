from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import patch
import struct
import server
from gt_builder import Item
from gt_contracts import Frame,engineering_preflight,inspect_frames
from gt_plan_review import SampleOrder,BuildReview
from test_v0995 import plan,value,window,words


def displays():
    n=dict(format="REAL",display_only=True,decimals=2)
    return plan(value(font="UD明朝",number_spec=n),
                dict(value(device="D22",font="UD明朝",number_spec=n),x=560))


def sample():
    return Frame(words=words(struct.pack("<f",3.25)+struct.pack("<f",-6.5)[2:]+struct.pack("<f",-6.5)[:2]))


def orders():
    return [SampleOrder(screen="B-1",item=i,device=d,word_order=k)
            for i,d,k in ((1,"D20","low_first"),(2,"D22","high_first"))]


class Samples(TestCase):
    def test_no_native_word_order(self):
        p=displays()
        before=p.model_dump_json()
        _,_,r,errors=engineering_preflight(p,[sample()],sample_orders=orders())
        self.assertEqual(errors,[])
        self.assertEqual([v["value"] for v in r["samples"]["rows"]],[3.25,-6.5])
        self.assertEqual(p.model_dump_json(),before)
        self.assertEqual(inspect_frames(p,[sample()])["counts"],dict(invalid=2))
        for v in r["dynamic"]["items"]:
            self.assertIsNone(v["word_order"])
            self.assertFalse(v["word_order_verified"])
        self.assertEqual(r["dynamic"]["items"][1]["sample_word_order"],"high_first")

    def test_missing_address_and_no_implicit_defaults(self):
        p=displays()
        a,b=orders()
        frame=sample()
        del frame.words["D21"]
        obs=inspect_frames(p,[frame],sample_orders=[a])
        self.assertEqual(obs["counts"],dict(missing=1,invalid=1))
        for missing in ([],None):
            self.assertEqual(engineering_preflight(p,missing,sample_orders=[a])[3][-1]["field"],"samples")
        for invalid in ([a,a],[a.model_copy(update={"device":"D22"})],[b.model_copy(update={"screen":"W-1"})]):
            with self.assertRaises(ValueError):inspect_frames(p,[sample()],sample_orders=invalid)
        p.pages[0].items[0].kind="数值输入"
        with self.assertRaises(ValueError):inspect_frames(p,[sample()],sample_orders=[a])


class Overlap(TestCase):
    def report(self,p):
        return engineering_preflight(p)[2]["window_layout"]["layouts"][0]

    def test_offset_and_border_touch(self):
        p=window(x=100,y=40,targets=["W-1"])
        p.pages[1].width,p.pages[1].height=700,480
        p.pages[1].items=[Item(kind="位开关",device="M0",x=50,y=30,width=40,height=40)]
        p.pages[0].items=[Item(kind="位开关",device="M1",x=190,y=70,width=40,height=40)]
        layout=self.report(p)
        self.assertEqual(layout["base_touches"],[1])
        self.assertEqual(layout["cross_page_touches"]["pair_count"],0)
        p.pages[0].items[0].x=180
        report=self.report(p)["cross_page_touches"]
        self.assertEqual(report["counts"],dict(both_touch=1))
        self.assertEqual(report["pairs"][0]["intersection_xywh"],[180,70,10,40])
        self.assertFalse(report["runtime_verified"])

    def test_non_input_and_unknown_shape(self):
        p=window()
        p.pages[1].items.append(Item(kind="位开关",device="M2",x=450,y=100,width=100,height=40))
        p.pages[0].items=[Item(kind="数值输入",device="D4",x=0,y=0,width=80,height=40),
                          Item(kind="位指示灯",device="M3",x=460,y=105,width=20,height=20)]
        r=self.report(p)["cross_page_touches"]
        self.assertEqual(r["counts"],dict(base_touch=1,window_touch=1))
        p.pages[1].items[-1].width=p.pages[1].items[-1].height=None
        self.assertEqual(self.report(p)["cross_page_touches"]["unknown_pairs"],2)

    def test_limit_keeps_total(self):
        p=window()
        for pg in p.pages[:2]:
            pg.items=[Item(kind="位开关",device="M2",x=j,y=0,width=50,height=50) for j in range(15)]
        r=self.report(p)["cross_page_touches"]
        self.assertEqual(r["pair_count"],225)
        self.assertTrue(r["truncated"])
        self.assertEqual(len(r["pairs"]),128)


class Review(IsolatedAsyncioTestCase):
    async def test_preflight_only(self):
        fn=server.app._tool_manager.get_tool("gt_build").fn
        opts=dict(plan=displays(),comparison=BuildReview(sample_orders=orders()),samples=[sample()])
        with patch("gt_background.session_readiness",return_value=True),patch("gt_build_jobs.run") as run:
            result=await fn(**opts)
            self.assertTrue(result["ready"])
            self.assertEqual(result["engineering"]["samples"]["counts"],dict(decoded=2))
            self.assertFalse(result["executable"])
            self.assertNotIn("next_args",result)
            self.assertFalse((await fn(dry_run=False,**opts))["ok"])
            run.assert_not_called()
