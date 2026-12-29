"""Offline regression of private GTY settings and data contracts."""
from copy import deepcopy
from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import patch
import gt_builder as b
import gt_switching as sw
import gt_formats as fmt
from gt_contracts import engineering_preflight, Frame, inspect_frames, compare_rows
from test_v0995 import plan, value, window, txt
import server


def channel(**kwargs):
    defaults=dict(channel="overlap_1",before="GD101",control_word="D21",hidden_number=0)
    return sw.ScreenSwitch(**{**defaults,**kwargs})


def pair():
    p=plan(txt(),pages=[dict(screen="W-1",items=[txt()])])
    p.screen_switch=channel()
    return p


class Settings(TestCase):
    def test_source_and_roundtrip(self):
        disabled=dict(value=None,enabled=False)
        before=dict(scope="project",basic=dict(value="GD100",enabled=True),
                    overlap=[dict(value="GD101",enabled=True)]+[disabled]*4,
                    superimpose=[disabled]*2,format="BIN",hidden_number=0,
                    overlap_1_position_explicit=False,runtime_feedback_verified=False)
        spec=channel()
        selected=sw.expected(spec,before)
        self.assertEqual(before["overlap"][0]["value"],"GD101")
        change=dict(channel=spec.channel,scope="project",before=before,selected=selected)
        proof=sw.verify(spec,change,selected)
        self.assertEqual(sw.verify(spec,proof,selected),proof)
        self.assertFalse(proof["runtime_feedback_verified"])
        for k,v in (("hidden_number",1),("format","BCD"),("overlap",before["overlap"])):
            with self.assertRaises(ValueError):
                sw.verify(spec,proof,dict(selected,**{k:v}))
        for k,v in (("channel","second"),("scope","page")):
            with self.assertRaises(ValueError):
                sw.verify(spec,dict(change,**{k:v}),selected)
        with self.assertRaises(ValueError):
            sw.expected(spec,dict(before,superimpose=[dict(value="GD102",enabled=True),disabled]))

    def test_parameters_are_explicit(self):
        for args in (dict(control_word="D8000"),dict(control_word="GD1"),dict(before="GD2"),
                     dict(hidden_number=False),dict(hidden_number=0.0),dict(channel="superimpose"),
                     dict(feedback_word="D7")):
            with self.subTest(args=args),self.assertRaises(ValueError):
                channel(**args)
        for changes in (dict(plc="MX"),dict(overlays=window().overlays),dict(checkpoint_pages=1)):
            with self.assertRaises(ValueError):
                b.compile_plan(pair().model_copy(update=changes))

    def test_span_overlap(self):
        for d in (value(device="D21",font="UD明朝"),value(number_spec=dict(format="REAL",decimals=2,display_only=True),font="UD明朝"),
                  value("字符串显示",string_spec=dict(words=2))):
            p=plan(d)
            p.screen_switch=channel()
            errors=engineering_preflight(p)[-1]
            self.assertTrue(any(e.get("address")=="D21" and "conflict" in e for e in errors))

    def test_screen_samples(self):
        result=inspect_frames(pair(),[Frame(words={"D21":v}) for v in [0,1,9]]+[Frame(words={"D20":0})])
        self.assertEqual(result["counts"],dict(decoded=2,unmapped=1,missing=1))
        self.assertEqual(result["rows"][1]["target"],"W-1")
        self.assertFalse(any(r["feedback_verified"] for r in result["rows"]))


class Data(TestCase):
    def test_unicode_is_not_a_protocol_claim(self):
        for kind in ("字符串显示","字符串输入"):
            p=plan(value(kind,font="UD明朝",character_code="Unicode"))
            self.assertTrue(b.needs_private_clipboard(b.compile_plan(p)))
            p.screen_switch=channel()
            self.assertTrue(engineering_preflight(p)[-1])
        for extra in (dict(kind="数值显示"),dict(kind="字符串显示",device="D7999"),
                      dict(kind="字符串输入",string_spec=dict(words=6)),dict(kind="字符串显示",device="GD1")):
            with self.assertRaises(ValueError):
                b.compile_plan(plan(value(font="UD明朝",character_code="Unicode",**extra)))

    def test_display_formats(self):
        for n in (dict(format="int16"),dict(format="REAL",decimals=2,display_only=True)):
            p=plan(value(font="UD明朝",number_spec=n))
            item=b.compile_plan(p).pages[0].items[0]
            self.assertTrue(fmt.supported(item))
            fields={"X坐标":"30","Y坐标":"50","宽度":"400","高度":"80","监视软元件":"D20","字体":"UD明朝",**fmt.expected(item)}
            r=dict(screen="B-1",row=2,id=10000,kind=item.kind,fields=fields,devices=["D20"],action="")
            self.assertEqual(set(compare_rows(p,[r])["counts"]),{"matched"})
            self.assertEqual(b.verify(p,[r])["number_formats"][0]["fields"],fmt.expected(item))
            for k in fmt.expected(item):
                altered=deepcopy(r)
                altered["fields"][k]="0" if k=="小数位数" else "错误"
                with self.assertRaises(ValueError):
                    b.verify(p,[altered])
                self.assertEqual(compare_rows(p,[altered])["counts"]["mismatch"],1)

    def test_no_implicit_runtime_or_other_format(self):
        for n in (dict(format="REAL"),dict(format="REAL",word_order="high_first",decimals=2),
                  dict(format="REAL",display_only=True,decimals=3),dict(format="REAL",display_only=True,decimals=2,word_order="low_first"),
                  dict(format="uint16"),dict(format="int16",decimals=1),dict(format="int16",minimum=-1,maximum=2)):
            p=plan(value(font="UD明朝",number_spec=n))
            with self.subTest(n=n),self.assertRaises(ValueError):
                b.compile_plan(p)
        for changes in (dict(device="D7999"),dict(device="GD5"),dict(kind="数值输入"),dict(font="UDP明朝")):
            p=plan(value(**dict(dict(font="UD明朝",number_spec=dict(format="REAL",display_only=True,decimals=2)),**changes)))
            self.assertTrue(engineering_preflight(p)[-1])

    def test_feedback_and_interruptions(self):
        p=window()
        def trace(*frames):
            return inspect_frames(p,[Frame(words={"D7":a,**({"D8":b} if b is not None else {})}) for a,b in frames])["transitions"]
        d=trace((0,0),(1,0),(1,1),(3,1),(1,3),(1,None),(3,9),(1,0))
        self.assertFalse(d["runtime_verified"])
        self.assertEqual(d["counts"],dict(same_sample=1,feedback_matched=1,superseded=1,
                       incomplete_sample=1,unmapped=1,awaiting_feedback=1))

    def test_input_edge_trace(self):
        p=plan(value("数值输入",number_spec=dict(format="int16",enabled_bit="M1",complete_bit="M2",ack_bit="M3")))
        def trace(*cases):
            return inspect_frames(p,[Frame(words={"D20":3},bits={f"M{j}":v=="1" for j,v in enumerate(s,1)}) for s in cases])["transitions"]
        result=trace("100","110","110","111","000","010","000","001","000","111","100","110")
        self.assertEqual(result["counts"],dict(completion=2,acknowledged=1,completion_while_disabled=1,
                            ack_without_completion=1,ambiguous_ack=1,awaiting_ack=1))
        self.assertEqual(result["events"][1]["frame_delta"],2)
        self.assertNotIn("acknowledged",trace("100","110","1","101")["counts"])


class Tools(IsolatedAsyncioTestCase):
    async def test_status_and_guard(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        p=plan(txt())
        p.screen_switch=channel()
        with patch("gt_build_jobs.run") as dispatch,patch("gt_background.session_readiness",return_value=True):
            r=await build(plan=p)
            self.assertTrue(r["ready"])
            self.assertFalse(r["screen_switch"]["configuration_verified"])
            self.assertFalse((await build(plan=p,dry_run=False,resume=True))["ok"])
            dispatch.assert_not_called()
