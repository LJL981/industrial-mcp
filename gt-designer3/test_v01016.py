"""Offline checks for the explicit superimpose channel and marker."""
from copy import deepcopy
import struct
from unittest import TestCase

import gt_overlay as ov
from gt_contracts import Overlay,engineering_preflight,native_constraints
from gt_fresh import model_marker
from test_v0100 import paired


class Channel(TestCase):
    def setUp(self):
        self.plan=paired(self)
        self.spec=Overlay(base="B-10",control_word="D7",targets=["W-101"],close_value=0,
                          configuration_only=True)
        self.plan.overlays=[self.spec]

    def test_explicit_config(self):
        _,_,report,errors=engineering_preflight(self.plan)
        self.assertFalse(errors)
        self.assertFalse(native_constraints(self.plan))
        self.assertFalse(report["windows"][0]["configuration_verified"])
        self.assertEqual(report["address_spans"][0]["role"],"window_control")
        for edit in (dict(feedback_word="D9"),dict(close_value=12),dict(configuration_only=False),
                     dict(control_word="GD101"),dict(targets=["W-2"]),dict(x=1)):
            self.plan.overlays=[self.spec.model_copy(update=edit)]
            self.assertTrue(engineering_preflight(self.plan)[-1])
            self.assertTrue(native_constraints(self.plan))

    def test_no_implicit_feedback(self):
        for flag in (True,False):
            self.spec.feedback_word="D7"
            self.spec.configuration_only=flag
            blockers=engineering_preflight(self.plan)[-1]
            self.assertEqual({q["field"] for q in blockers},{"feedback_word","overlays"})

    def test_marker_type_and_source(self):
        raw=bytearray(128)
        raw[9:49]=bytes.fromhex("fffeff05")+"1.411".encode("utf-16le")+bytes.fromhex("0100ffffe8031200")+b"CGTDWindowPosition"
        raw[65:77]=struct.pack("<I",10)+bytes.fromhex("fffeff02")+"测试".encode("utf-16le")
        raw[85:99]=model_marker(self.plan.model)
        struct.pack_into("<II",raw,119,65,65)
        self.assertEqual(ov.marker(raw,self.spec,"测试",self.plan.model)["box"],[0,0,1,1])
        for offset,value in [(65,1),(119,63),(123,64),(103,2),(31,88),(73,32)]:
            bad=bytearray(raw)
            bad[offset]=value
            with self.assertRaises(ValueError):
                ov.marker(bad,self.spec,"测试",self.plan.model)

    def test_all_stages_and_other_channels(self):
        stage=dict(environment=ov._environment("D7"),marker=ov._point(self.spec))
        proof=ov.checked(self.plan,dict(before=ov._environment(),selected=stage["environment"],
                                       before_save=stage,cold=deepcopy(stage)))
        ov.verify_receipt(self.plan,dict(overlay_configuration=proof))
        for change in (lambda d:d["cold"]["marker"].update(screen="B-1"),
                       lambda d:d["cold"]["environment"]["overlap"][0].update(value="D7"),
                       lambda d:d.update(runtime_feedback_verified=True),
                       lambda d:d["before_save"]["marker"].update(box=[False,0,1,1]),
                       lambda d:d.pop("selected")):
            bad=deepcopy(proof)
            change(bad)
            with self.assertRaises(ValueError):
                ov.verify_receipt(self.plan,dict(overlay_configuration=bad))
