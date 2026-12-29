"""GOT3000 screen scripts are untrusted input. No script parsing or execution."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import patch

import server
from gt_context import digest
from gt_plan_review import BuildReview
from gt_script_review import Binding,ScriptReview,ScriptSample,review
from test_v0995 import window


def binding(root,name="Sample",text="sample\r\n",encoding="utf8",**more):
    root.mkdir(exist_ok=True)
    file=root/(name+".txt")
    file.write_bytes(text.encode(encoding))
    return Binding(**{**dict(screen="W-3",order=1,number=16,trigger="通常",data_format="无符号BIN16"),
                      **more},source=dict(path=str(file),sha256=digest(file)))


def snapshot(**values):
    return ScriptSample(**{**dict(screen="W-3",order=1,base="B-1",channel="superimpose_1",gs396=1100,
                       gs398=5,gs399=1,gs158=2,gd_start=1116,words=[3,3,16,1,210,1,0,0]),**values})


class ScriptChecks(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.request=ScriptReview(expected=[binding(self.root/"in")])

    def check(self,*samples):
        self.request.samples=list(samples)
        out=review(window(),self.request)
        self.assertFalse(any(out[k] for k in ("native_verified","runtime_verified","delivery_ready",
                         "feedback_verified","dispatch","syntax_verified")))
        return out

    def test_missing_files_and_reencoding(self):
        self.assertEqual(self.check()["before_save"]["status"],"absent")
        self.request.before_save=[binding(self.root/"saved",text="sample\n",encoding="utf16")]
        self.request.cold_reopen=[binding(self.root/"cold",encoding="utf-8-sig")]
        r=self.check(snapshot())
        self.assertTrue(r["bindings_matched"])
        self.assertEqual(len(r["before_save"]["encoding_or_crlf_only"]),1)
        self.assertEqual(r["history_counts"],dict(matched=1))
        self.assertFalse(r["history"][0]["freshness_verified"])

    def test_wrong_trigger_and_same_name_different_body(self):
        self.request.cold_reopen=[binding(self.root/"cold",text="Sample\r\n",trigger="上升沿",
                                          data_format="有符号BIN16")]
        delta=self.check()["cold_reopen"]
        self.assertEqual(delta["status"],"mismatch")
        self.assertEqual(delta["changes"][0]["fields"],["trigger","data_format","body_sha256"])
        self.request.cold_reopen[0].order=2
        self.assertEqual([d["reason"] for d in self.check()["cold_reopen"]["changes"]],["missing","extra"])

    def test_import_all_and_independent_directories(self):
        self.request.before_save=self.request.expected
        with self.assertRaises(ValueError):self.check()
        self.request.before_save=[]
        self.assertEqual(self.check()["before_save"]["status"],"mismatch")
        extra=self.root/"in"/"Other.TXT"
        extra.write_bytes(b"unlisted")
        with self.assertRaisesRegex(ValueError,"未声明"):self.check()
        self.request.expected.append(binding(self.root/"in","Other",order=2))
        with self.assertRaisesRegex(ValueError,"冲突"):self.check()

    def test_changed_bytes_duplicated_ordinal_or_undeclared_screen(self):
        a=self.request.expected[0]
        self.request.expected.append(a)
        with self.assertRaises(ValueError):self.check()
        self.request.expected.pop()
        with patch.object(a,"screen","W-4"):
            with self.assertRaises(ValueError):self.check()
        Path(a.source.path).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"摘要"):self.check()

    def test_call_context_and_each_numeric_field(self):
        samples=[]
        for j in range(8):
            s=snapshot()
            s.words[j]+=1
            samples.append(s)
        samples.extend((snapshot(words=[3,3,16,1,332,1,0,0]),snapshot(gd_start=1115)))
        r=self.check(*samples)
        self.assertEqual(r["history_counts"],dict(mismatch=10))
        self.assertEqual(r["history"][4]["called_page"],"basic")
        self.assertEqual(r["history"][8]["called_page"],"window")
        self.assertEqual(r["history"][9]["differences"],["gd_start"])

    def test_limits_filters_and_latest_slot(self):
        r=self.check(snapshot(gs396=65455,gs398=20,gs158=9,gd_start=65527),
                     snapshot(gs396=65529),snapshot(gs398=65535,gs399=3),
                     snapshot(gs158=-1),snapshot(gs158=65535),snapshot(gs158=5),
                     snapshot(gs399=0),snapshot(gs399=513),snapshot(gs398=0),snapshot(gd_start=None,words=None))
        self.assertEqual(r["history_counts"],dict(matched=2,unknown=7,mismatch=1))
        a,b,c,*_=r["history"]
        self.assertEqual((a["capacity"],b["capacity"],c["capacity"]),(10,0,5000))
        self.assertTrue(c["stop_when_full"])
        self.assertEqual(r["history"][7]["reason"],"screen_filtered")

    def test_direct_basic_and_bad_samples(self):
        self.request.expected[0].screen="B-1"
        a=snapshot(screen="B-1",channel="basic",words=[2,1,16,1,200,1,0,0])
        self.assertEqual(self.check(a)["history_counts"],dict(matched=1))
        for fields in (dict(channel="overlap_1"),dict(base="B-2"),dict(words=None),dict(order=3)):
            with self.assertRaises(ValueError):self.check(a.model_copy(update=fields))
        for bad in (dict(words=[0]*7),dict(gs396=65536),dict(gs398=True),dict(words=[-1]*8)):
            with self.assertRaises(ValueError):snapshot(**bad)


class Route(IsolatedAsyncioTestCase):
    async def test_does_not_clear_overlay_blocker_or_start_job(self):
        path=Path(self.enterContext(TemporaryDirectory()))
        req=ScriptReview(expected=[binding(path)],samples=[snapshot()])
        opts=dict(plan=window(),comparison=BuildReview(screen_scripts=req))
        fn=server.app._tool_manager.get_tool("gt_build").fn
        with patch("gt_build_jobs.run") as run:
            r=await fn(**opts)
            self.assertFalse(r["executable"] or r["delivery_ready"])
            self.assertTrue(r["blocker_counts"]["overlays"])
            self.assertNotIn("next_args",r)
            self.assertEqual(r["comparison_summary"]["screen_scripts"],
                             dict(bindings_matched=False,history_counts={"matched":1},feedback_verified=False))
            self.assertFalse((await fn(**opts,dry_run=False))["ok"])
            run.assert_not_called()
