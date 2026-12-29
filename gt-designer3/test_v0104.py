from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
from gt_contracts import engineering_preflight, Frame, inspect_frames
from gt_plan_review import BuildReview, compare
from test_v0995 import window, txt, plan
import gt_background
import server


class OverlayTests(TestCase):
    def test_independent_observations(self):
        p=window()
        q=p.model_copy(update={"overlays":[]})
        observed=p.overlays[0].model_dump(exclude={"content_zone"})
        r=compare(p,BuildReview(baseline=q,before_save_windows=[observed],
                    cold_windows=[dict(observed,targets=["W-3"],feedback_word=None,close_value=3)]),{})
        self.assertTrue(r["baseline"]["overlay_added_only"])
        self.assertEqual(r["before_save"]["status"],"matched")
        self.assertEqual(r["cold_reopen"]["counts"],dict(matched=3,mismatch=2,unknown=1))
        self.assertFalse(r["native_verified"])
        q=q.model_copy(deep=True)
        q.pages[1].title="有改动"
        self.assertFalse(compare(p,BuildReview(baseline=q),{})["baseline"]["only_overlays_changed"])
        self.assertEqual(compare(p,BuildReview(cold_windows=[]),{})["cold_reopen"]["status"],"mismatch")

    def test_geometry_and_gaps(self):
        p=window(content_zone=[80,40,200,100])
        from gt_builder import Item
        p.pages[0].items.append(Item(kind="位开关",x=60,y=40,width=70,height=50,device="M1"))
        r=engineering_preflight(p)[2]
        self.assertEqual(r["windows"][0]["mapping"],{"0":None,"1":"W-1","3":"W-3"})
        for row in r["window_layout"]["layouts"]:
            self.assertEqual(row["base_touches"],[2])
            self.assertEqual(row["outside_content"],[1])
            self.assertEqual(row["window_xywh"],[0,0,1280,800])
        p=window(content_zone=[5,0,4,40],feedback_word=None)
        self.assertEqual(engineering_preflight(p)[2]["blocker_counts"]["content_zone"],2)
        self.assertIn("feedback_word",engineering_preflight(p)[2]["blocker_counts"])

    def test_base_change_does_not_complete(self):
        r=inspect_frames(window(),[Frame(base=a,words={"D7":1,"D8":b})
                                    for a,b in (("B-1",0),("B-2",1),("B-1",1),("B-1",9))])
        self.assertEqual([i["status"] for i in r["rows"]],["mismatch","inactive","matched","unmapped_feedback"])
        self.assertNotIn("feedback_matched",r["transitions"]["counts"])


class OfflineOnly(IsolatedAsyncioTestCase):
    async def test_comparison_cannot_run(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        p=plan(txt())
        spec=BuildReview(baseline=p)
        with patch("gt_background.session_readiness",return_value=True),patch("gt_background.offline_only",return_value=False),patch("gt_build_jobs.run") as run:
            res=await build(plan=p,comparison=spec)
            self.assertTrue(res["ready"])
            self.assertFalse(res["executable"])
            self.assertNotIn("next_args",res)
            self.assertFalse((await build(plan=p,comparison=spec,dry_run=False))["ok"])
            run.assert_not_called()
            with self.assertRaisesRegex(ValueError,"只读"):
                await gt_background.execute("gt_build",dict(plan=p,comparison=spec))
