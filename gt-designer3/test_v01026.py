"""GOT3000 numeric confirmation and system information. Only caller-supplied samples."""
from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import patch
import server
from gt_contracts import Frame,engineering_preflight,inspect_frames
from gt_input_review import InputConfirmation,InputTarget,review
from gt_plan_review import BuildReview
from test_v0106 import input_plan
from test_v0995 import window


def config(**kw):
    return InputConfirmation(**{**dict(signal_2_1="D101",signal_1_1="D102",input_id_word="D103",
        targets=[dict(screen="B-1",item=1,device="D20",user_id=42)]),**kw})


def snap(signal=0,read=0,number=0,base="B-1",done=False,ack=False,**overrides):
    words=dict(D20=0,D21=0,D101=signal|8,D102=read|1,D103=number)
    words.update(overrides)
    return Frame(words={k:v for k,v in words.items() if v is not None},base=base,
                 bits=dict(M1=True,M2=done,M3=ack,M4=False))


def cycle(uid=42):
    return [snap(),snap(16,0,uid),snap(16,16,uid),snap(0,16),snap()]


def check(frames,cfg=None,plan=None):
    p=plan or input_plan(timeout_ms=None)
    e=engineering_preflight(p,frames)[2]
    return review(p,cfg or config(),frames,e)


def input_window():
    p=window()
    p.pages[2].items=input_plan(timeout_ms=None).pages[0].items
    c=config()
    c.targets[0].screen="W-3"
    f=cycle()
    for row in f:row.words.update(D7=3,D8=3)
    return p,c,f


class Handshake(TestCase):
    def test_moving_signal_and_id_with_unrelated_bits(self):
        rows=cycle()
        r=check(rows+rows[:2]+rows[3:])
        self.assertEqual((r["status"],r["confirmed_cycles"]),("matched",2))
        self.assertEqual(r["cycles"][0]["read_reset"],4)
        self.assertEqual(r["cycles"][1]["cleared"],7)
        self.assertFalse(any(r[k] for k in ("plc_ack_verified","native_verified","user_id_binding_verified",
                          "runtime_verified","dispatch","delivery_ready")))

    def test_partial_and_interrupted_handshakes(self):
        a,b,c,d,e=cycle()
        for frames,reason in [
            ([b,c,d,e],"no_idle_baseline"),([a,c,d,e],"simultaneous_read"),
            ([a,b,d],"awaiting_read_reset"),([a,b,e],"unobserved_clear"),
            ([a,b,snap(D101=None),d,e],"missing_system_word"),
            ([a,b,c],"incomplete_handshake"),([a,snap(16,0,12),e],"unmapped_user_id"),
            ([a,snap(16,0,42,None),d,e],"missing_base")]:
            with self.subTest(reason=reason):
                r=check(frames)
                self.assertEqual(r["status"],"unknown")
                self.assertEqual(r["confirmed_cycles"],0)
                self.assertEqual(r["issues"][0]["reason"],reason)

    def test_conflicting_ids_and_order(self):
        a,b,c,d,e=cycle()
        for frames,reason in [
            ([a,d],"read_without_input"),([a,snap(16)],"signal_id_inconsistent"),
            ([a,b,snap(16,0,7),d,e],"user_id_changed"),([a,b,c,b,d,e],"early_read_reset"),
            ([a,b,d,b],"input_before_read_reset"),([a,b,snap(0,16,42)],"uncleared_id"),
            ([a,b,snap(0,16,0,"B-2"),e],"different_base")]:
            with self.subTest(reason=reason):
                r=check(frames)
                self.assertEqual(r["status"],"mismatch")
                self.assertEqual(r["issues"][0]["reason"],reason)
                self.assertFalse(r["cycles"])

    def test_input_position_and_identity(self):
        for kw in [dict(item=2),dict(screen="B-2"),dict(device="D23")]:
            target=config().targets[0].model_copy(update=kw)
            with self.assertRaises(ValueError):check(cycle(),config(targets=[target]))
        for uid in [0,65536,True]:
            with self.assertRaises(ValueError):InputTarget(screen="B-1",item=1,device="D20",user_id=uid)
        with self.assertRaises(ValueError):check(cycle(),config(targets=config().targets*2))
        for kw in (dict(signal_1_1="D101"),dict(input_id_word="D21"),dict(signal_2_1="D8000")):
            with self.assertRaises(ValueError):check(cycle(),config(**kw))
        _,_,report,errors=engineering_preflight(input_plan(),[])
        self.assertNotIn("samples",report)
        self.assertTrue(any(b["field"]=="samples" for b in errors))
        with self.assertRaises(ValueError):check([])
        with self.assertRaises(ValueError):check([snap(D101=65536)])
        with self.assertRaises(ValueError):check(cycle()*7)

    def test_batch_requires_every_user_id(self):
        p=input_plan(timeout_ms=None)
        p.pages[0].items.append(p.pages[0].items[0].model_copy(update=dict(x=420,device="D24")))
        c=config()
        c.targets.append(InputTarget(screen="B-1",item=2,device="D24",user_id=65535))
        r=check(cycle(),c,p)
        self.assertEqual((r["status"],r["unobserved_user_ids"]),("unknown",[65535]))
        self.assertEqual(check(cycle()+cycle(65535),c,p)["status"],"matched")

    def test_window_must_match_feedback_and_request(self):
        p,c,frames=input_window()
        self.assertEqual(check(frames,c,p)["status"],"matched")
        for k in ("D7","D8"):
            old=frames[2].words.pop(k)
            self.assertEqual(check(frames,c,p)["status"],"unknown")
            frames[2].words[k]=1
            self.assertEqual(check(frames,c,p)["status"],"mismatch")
            frames[2].words[k]=old
        p.overlays[0].feedback_word=None
        self.assertEqual(check(frames,c,p)["status"],"unknown")

    def test_changed_window_does_not_confirm_pending_ack(self):
        p,c,frames=input_window()
        frames[1].bits["M2"]=True
        frames[3].bits["M3"]=True
        self.assertIn("acknowledged",inspect_frames(p,frames)["transitions"]["counts"])
        frames[2].words.update(D7=1,D8=1)
        x=inspect_frames(p,frames)["transitions"]
        self.assertEqual(x["counts"]["ack_context_unconfirmed"],1)
        self.assertNotIn("acknowledged",x["counts"])
        self.assertEqual(next(e["context"] for e in x["events"] if e["event"]=="ack_context_unconfirmed"),
                         "different_window")

    def test_raw_ack_does_not_complete_system_sequence(self):
        rows=[snap(),snap(done=True),snap(ack=True)]
        p=input_plan(timeout_ms=None)
        self.assertIn("acknowledged",inspect_frames(p,rows)["transitions"]["counts"])
        self.assertEqual(check(rows)["status"],"unknown")
        rows[2].base=None
        self.assertIn("ack_context_unconfirmed",inspect_frames(p,rows)["transitions"]["counts"])


class FixedWord(TestCase):
    def test_indirect_requires_export_column_and_empty_operand(self):
        import gt_reference_controls as rc
        from gt_builder import Item
        from test_v0100 import basic
        p=basic()
        item=Item(kind="字开关",device="D5",value=1,x=60,y=60,width=100,height=54)
        p.pages[1].items=[item]
        data=[[],[],["搜索范围:全部画面"],[],sorted(rc.COLUMNS-{"间接软元件"}),[]]
        with self.assertRaises(ValueError):
            rc.check_columns(p,data)
        data[4].append("间接软元件")
        rc.check_columns(p,data)
        fields=rc.expected(item)
        fields.update({"种类":"字开关 [条件 OFF]","字体":"UDP明朝",
                       "子记录":[{"种类":"条件 ON","字体":"UDP明朝"}]})
        row=dict(screen="B-10",fields=fields,devices=["D5"],action=fields["动作设置"])
        rc.verify(p,item,row)
        for state in (fields,fields["子记录"][0]):
            # Also reject nonempty text that cannot be parsed into a device reference.
            with patch.dict(state,{"间接软元件":"??"}),self.assertRaises(ValueError):
                rc.verify(p,item,row)


class Route(IsolatedAsyncioTestCase):
    async def test_review_only(self):
        fn=server.app._tool_manager.get_tool("gt_build").fn
        opts=dict(plan=input_plan(timeout_ms=None),comparison=BuildReview(input_confirmation=config()))
        with patch("gt_build_jobs.run") as run:
            r=await fn(**opts,samples=cycle())
            self.assertFalse(r["executable"] or r["delivery_ready"])
            self.assertEqual(r["comparison_summary"]["input_confirmation"]["status"],"matched")
            self.assertNotIn("next_args",r)
            self.assertFalse((await fn(**opts,samples=cycle(),dry_run=False))["ok"])
            self.assertFalse((await fn(**opts))["ok"])
            r=await fn(**opts,samples=cycle()[:-1])
            self.assertIn("input_confirmation",r["comparison_summary"]["incomplete"])
            run.assert_not_called()
