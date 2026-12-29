import struct
from unittest import TestCase
from gt_contracts import Frame, inspect_frames, engineering_preflight
from test_v0995 import value,plan


def input_plan(**kwargs):
    spec=dict(format="REAL",word_order="low_first",decimals=2,minimum=-10,maximum=10,
              enabled_bit="M1",complete_bit="M2",ack_bit="M3",cancel_bit="M4",
              completion_source="got_event",timeout_ms=100)
    spec.update(kwargs)
    return plan(value("数值输入",font="UD明朝",number_spec=spec))


def sample(t,bits="1000",v=3.5):
    low,high=struct.unpack("<HH",struct.pack("<f",v))
    return Frame(time_ms=t,words=dict(D20=low,D21=high),
                 bits={"M"+str(j+1):x=="1" for j,x in enumerate(bits)})


def events(*frames):
    return inspect_frames(input_plan(),list(frames))["transitions"]


class Events(TestCase):
    def test_duration_and_source(self):
        r=events(sample(0),sample(20,"1100"),sample(120,"1010"))
        self.assertEqual(r["counts"],{"completion":1,"acknowledged":1})
        self.assertEqual(r["events"][1]["elapsed_ms"],100)
        self.assertEqual(r["events"][0]["completion_source"],"got_event")
        self.assertFalse(r["runtime_verified"])
        c=engineering_preflight(input_plan())[2]
        self.assertEqual(c["blocker_counts"],{"number_spec":1})
        self.assertEqual(c["address_spans"][0]["end"],"D21")
        self.assertFalse(c["dynamic"]["items"][0]["input"]["native_event_verified"])

    def test_rejects_bad_samples_and_cycles(self):
        for code,frames in [
            ("timeout",[sample(121,"1010")]),("invalid_value",[sample(30,v=12)]),
            ("staging_changed",[sample(30,"1010",4.5)]),("incomplete_sample",[sample(30,"10")]),
            ("cancelled",[sample(30,"1001")]),("ambiguous_cancel",[sample(30,"1011")]),
            ("new_completion_before_ack",[sample(28),sample(32,"1100")])]:
            with self.subTest(code=code):
                c=events(sample(0),sample(20,"1100"),*frames,sample(128,"1010"))["counts"]
                self.assertIn(code,c)
                self.assertNotIn("acknowledged",c)
        for bits in ["0100","1110","1101"]:
            self.assertNotIn("completion",events(sample(0),sample(20,bits))["counts"])
        self.assertIn("initial_high",events(sample(0,"1100"))["counts"])

    def test_time_and_missing_fields(self):
        with self.assertRaises(ValueError):
            events(sample(0),sample(0))
        with self.assertRaises(ValueError):
            events(sample(None),sample(10))
        self.assertIn("missing_time",events(sample(None))["counts"])
        p=input_plan(enabled_bit=None,completion_source=None,cancel_bit=None)
        self.assertEqual({e["attribute"] for e in engineering_preflight(p)[3] if e["field"]=="events"},
                         {"enabled_bit","completion_source","cancel_bit"})
        self.assertFalse(engineering_preflight(input_plan(cancel_bit="M3"))[2]["contract_valid"])
