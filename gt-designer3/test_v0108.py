from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import patch
import copy
import gt_background
import gt_builder as b
import gt_page_creation as creation
from gt_contracts import engineering_preflight,native_constraints
from gt_recheck import load_export,review
from test_v0100 import example,paired,basic
from test_v0999 import seal
import server


def independent(test):
    p=paired(test)
    p.page_creation=creation.PageCreation(method="native")
    return p


class Origin(TestCase):
    @patch.object(creation,"NATIVE_SIZES",())
    def test_source_exclusion(self):
        p=independent(self)
        with patch("gt_page_creation.read") as read:
            b.compile_plan(p)
            read.assert_not_called()
        self.assertEqual(engineering_preflight(p)[2]["build_path"]["method"],"wizard_native")
        self.assertEqual(native_constraints(p)[0]["reason"],"native_window_pending")
        p.pages[-1].width=640
        p.pages[-1].height=480
        b.compile_plan(p)
        p.pages[-1].height=None
        with self.assertRaises(ValueError):
            b.compile_plan(p)
        for p in [basic(),paired(self)]:
            p.page_creation.method="native"
            with self.assertRaisesRegex(ValueError,"独立建窗"):
                b.compile_plan(p)

    def test_creation_requires_native_delta(self):
        p,f,r=example(self)
        p.page_creation=creation.PageCreation(method="native")
        table=load_export(f.parent/"screens.csv")
        with self.assertRaises(ValueError):
            creation.verify_creation(p,r,table,table)
        r.update(plan=p.model_dump(),build_origin="wizard_native",external_window_source=False)
        entry=dict(source="native_window",suggested="W-1",screen="W-101",title="测试",size=[1280,800],
                   pages={"B-1":"","W-101":"测试"},initial_objects=0)
        r["creation_check"].update(window_source=None,added=[entry])
        creation.verify_creation(p,r,table,table)
        for delta in [dict(suggested="B-2"),dict(source_sha256="a"*64),dict(size=[640,480]),dict(pages={}),
                      dict(initial_objects=False),dict(source="W-1"),dict(screen="W-2")]:
            altered=copy.deepcopy(r)
            altered["creation_check"]["added"][0].update(delta)
            with self.assertRaises(ValueError):
                creation.verify_creation(p,altered,table,table)
        r["isolation"]["monitor"]=dict(window_guard_verified=True,job_drained=True,launcher_started=True,
                first_anomaly=None,input_samples=7,coverage="no_input_observed")
        proof=review(p,seal(f,r))
        self.assertTrue(proof["consistent"])
        self.assertEqual(proof["build_origin"],"wizard_native")
        self.assertFalse(proof["external_window_source"])


class Pending(IsolatedAsyncioTestCase):
    @patch.object(creation,"NATIVE_SIZES",())
    async def test_cannot_dispatch(self):
        p=independent(self)
        fn=server.app._tool_manager.get_tool("gt_build").fn
        with patch.object(gt_background,"session_readiness",return_value=True),patch.object(gt_background,"_job") as worker:
            for dry in (True,False):
                r=await fn(plan=p,dry_run=dry)
                self.assertFalse(r["executable"])
                self.assertEqual(r["build_origin"],"wizard_native")
                self.assertFalse(r["external_window_source"])
                self.assertNotIn("next_args",r)
            with self.assertRaisesRegex(ValueError,"native_window"):
                await gt_background.execute("gt_build",dict(plan=p))
            worker.assert_not_called()
