from pathlib import Path
from unittest import TestCase,IsolatedAsyncioTestCase
from PIL import Image
from gt_context import digest
from gt_plan_review import BuildReview,compare,compare_plans
from test_v0995 import plan,window
from test_v0999 import make
import server


class Scope(TestCase):
    def test_role_changes_although_address_set_is_equal(self):
        p=plan(dict(kind="位开关",action="点动",x=40,y=30,device="M4",enabled_when_on="M5",lamp_device="M6"))
        q=p.model_copy(deep=True)
        i=q.pages[0].items[0]
        i.enabled_when_on,i.lamp_device=i.lamp_device,i.enabled_when_on
        d=compare_plans(q,p)
        self.assertEqual(d["binding_roles"]["matched"],1)
        self.assertEqual({x["address"] for x in d["binding_roles"]["missing"]},{"M5","M6"})
        self.assertEqual(len(d["item_changes"][0]["fields"]),2)
        self.assertFalse(d["only_overlays_changed"])

    def test_resource_multiplicity(self):
        item=dict(kind="位图",x=0,y=0,width=40,height=25,image="absent.png",image_sha256="a"*64)
        p=plan(item,dict(item,x=90))
        d=compare_plans(plan(item),p)
        self.assertEqual(d["bitmap_refs"]["removed"],{"a"*64:1})
        self.assertEqual(d["item_changes"][0]["change"],"removed")

    def test_image_sizes_and_reedit_table(self):
        p,receipt,_=make(self)
        path=receipt.parent/"example.png"
        Image.new("RGB",(80,60)).save(path)
        csv=receipt.parent/"objects.csv"
        spec=BuildReview(captures=[dict(screen="B-1",path=str(path),sha256=digest(path))],
                         reedit_export=dict(path=str(csv),sha256=digest(csv)))
        r=compare(p,spec,{})
        self.assertFalse(r["captures"]["files"]["B-1"]["dimensions_match"])
        self.assertIn("captures",r["incomplete_comparisons"])
        self.assertNotIn("reedit_fields",r["incomplete_comparisons"])
        self.assertIn("editor_reedit",r["not_verified"])
        with self.assertRaisesRegex(ValueError,"复用"):
            compare(p,spec,{},[spec.reedit_export])
        path.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError,"截图"):
            compare(p,spec,{})


class Review(IsolatedAsyncioTestCase):
    async def test_blocked_comparison_survives(self):
        p=window()
        fn=server.app._tool_manager.get_tool("gt_build").fn
        r=await fn(plan=p,comparison=BuildReview(baseline=p.model_copy(update={"overlays":[]})))
        self.assertTrue(r["comparison_summary"]["only_overlays_changed"])
        self.assertEqual(r["comparison_summary"]["extra_bindings"],4)
        self.assertFalse(r["executable"])
        self.assertIn("window_configuration",r["comparison_summary"]["incomplete"])
