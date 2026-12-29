"""Plan diagnostics in all profiles. Does not require an editor."""
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch

import gt_builder as b
import gt_background as bg
import server
from gt_contracts import engineering_preflight,native_constraints
from gt_build_review import matrix,geometry,PAIR_LIMIT
from test_v0995 import plan,txt
from test_v0100 import basic


class Geometry(TestCase):
    def test_all_text_overflows(self):
        p=basic()
        p.pages[1].items=[b.Item(kind="文本",x=1245,y=n*60,text="𠀀") for n in range(7)]
        _,_,review,errors=engineering_preflight(p)
        self.assertEqual(review["blocker_counts"],dict(geometry=7))
        self.assertEqual([e["item"] for e in errors],list(range(1,8)))
        self.assertTrue(all(e["width"]==60 and e["over_right"]==25 and
                            e["screen"]==p.pages[1].screen for e in errors))

    def test_different_errors_and_defaults(self):
        p=basic()
        p.pages[1].items=[b.Item(kind="数值显示",device="D52",x=1140,y=760),
                          b.Item(kind="字符串显示",device="D3",x=100,y=200),
                          b.Item(kind="位开关",device="X1",x=105,y=200,width=35,height=70)]
        _,_,review,errors=engineering_preflight(p)
        problem,=[e for e in errors if e["field"]=="geometry"]
        self.assertEqual((problem["over_right"],problem["over_bottom"]),(140,40))
        self.assertEqual(review["blocker_counts"]["font"],2)
        self.assertIn("输入 X",next(e["reason"] for e in errors if e["field"]=="item"))
        pair,=review["geometry"]["overlaps"]
        self.assertEqual(pair["items"],[2,3])
        self.assertEqual(pair["intersection"],[105,200,35,70])
        self.assertEqual(native_constraints(p)[0]["adapter_font"],"UD明朝")

    def test_no_duplicate_default_overflow(self):
        p=basic()
        p.pages[1].items=[b.Item(kind="数值显示",device="D1",font="UD明朝",x=1010,y=760)]
        self.assertEqual(engineering_preflight(p)[2]["blocker_counts"],dict(geometry=1))

    def test_overlap_is_not_a_layout_decision(self):
        p=plan(*[dict(kind="矩形",x=x,y=0,width=20,height=20) for x in (0,20,21)])
        _,_,review,errors=engineering_preflight(p)
        self.assertEqual(errors,[])
        self.assertEqual(review["geometry"]["overlap_count"],1)
        self.assertEqual(review["geometry"]["overlaps"][0]["items"],[2,3])
        p=plan(*[dict(kind="矩形",x=x,y=0,width=128,height=10) for x in range(128)])
        report,_=geometry(p)
        self.assertEqual(report["overlap_count"],128*127//2)
        self.assertEqual(len(report["overlaps"]),PAIR_LIMIT)
        self.assertTrue(report["overlaps_truncated"])

    def test_collects_independent_errors_on_one_object(self):
        p=plan(dict(kind="位开关",device="X2",action="点动",x=1281,y=12,
                    lamp_device="M8300",visible_when_on="bad",enabled_when_off="D25",value=5))
        errors=engineering_preflight(p)[-1]
        self.assertEqual({e["attribute"] for e in errors if e["field"]=="item"},
                         {"device","lamp_device","visible_when_on","enabled_when_off","value"})
        self.assertEqual(sum(e["field"]=="geometry" for e in errors),1)
        with self.assertRaises(ValueError):b.compile_plan(p)

    def test_unknown_and_partial_are_distinct(self):
        p=plan(dict(kind="位开关",x=15,y=20,device="M10"),
               dict(kind="矩形",x=21,y=38,height=1))
        report,problems=geometry(p)
        self.assertEqual([r["basis"] for r in report["boxes"]],["unknown","incomplete"])
        self.assertEqual(len(problems),1)
        self.assertEqual(report["overlap_count"],0)
        self.assertEqual(matrix(2000)["fonts"],["轮廓黑体"])
        self.assertEqual(matrix(3000)["checked_page_fonts"]["字符串输入"],"UD明朝")
        self.assertFalse(matrix(3000)["automatic_substitution"])


class Tools(IsolatedAsyncioTestCase):
    async def test_blocked_even_on_non_dry_call(self):
        p=plan({**txt(),"x":1270})
        fn=server.app._tool_manager.get_tool("gt_build").fn
        with patch.object(bg,"session_readiness",return_value=True),patch.object(bg,"execute") as dispatch:
            result=await fn(plan=p,dry_run=False,output="unused")
            dispatch.assert_not_called()
        self.assertFalse(result["executable"])
        self.assertFalse(result["execution_conditions"]["plan_valid"])
        self.assertEqual(result["geometry_summary"]["invalid_count"],1)
        self.assertNotIn("next_args",result)
