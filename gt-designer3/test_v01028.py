"""Isolated page walk with a non-CSV superimpose position. No real editor."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
import gt_overlay as ov
import gt_property_pass as walk
from gt_contracts import Overlay
from gt_builder import Page
import test_v01027 as prior


class Position(TestCase):
    def setUp(self):
        case=prior.Walk()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.case=case
        self.p=case.p
        self.p.pages.append(Page(screen="W-7",width=1280,height=800,items=[]))
        spec=Overlay(base="B-10",control_word="D7",targets=["W-7"],close_value=0,configuration_only=True)
        self.p.overlays=[spec]
        data=dict(environment=ov._environment("D7"),marker=ov._point(spec))
        self.proof=ov.checked(self.p,dict(before=ov._environment(),selected=data["environment"],
                              before_save=data,cold=deepcopy(data)))
        self.pos=tuple(data["marker"]["box"])
        case.boxes.append(self.pos)
        case.seq=[4,0,3,2,1]

    def run_scan(self):
        case=self.case
        def read(w,i,*args,**kw):
            self.assertTrue(kw["selected"])
            self.assertFalse(kw.get("write",False))
            self.assertIs(i,case.page.items[case.now])
            f=prior.before(case.page,i)
            return f.get("input_before_save") or f["character_before_save"]
        with patch("gt_property_pass._index",return_value={"B-10":set(case.boxes[:4])}), \
                patch("gt_page_editor.open_page"),patch("gt_formats.character",side_effect=read), \
                patch("gt_numeric_input.configure",side_effect=read):
            return walk.cold_pass(case.w,self.p,case.changes,[],overlay_proof=self.proof)

    def test_verified_marker_is_not_an_object(self):
        page,=walk.describe(self.p)["pages"]
        self.assertEqual(page["objects"],4)
        self.assertEqual(page["position_object"]["type_codes"],[65,65])
        a,b,log=self.run_scan()
        self.assertEqual(len(a)+len(b),3)
        self.assertEqual(log,[dict(screen="B-10",items=[4,3,2],tabs=5,position_step=1)])
        self.assertEqual(self.case.keys,[27,9,9,9,9,9,27])

    def test_position_later_or_not_encountered(self):
        self.case.seq=[1,2,4,3,0]
        self.assertEqual(self.run_scan()[2][0]["position_step"],3)
        self.case.seq=[1,2,3,4,0]
        self.assertEqual(self.run_scan()[2],[dict(screen="B-10",items=[2,3,4],tabs=3)])

    def test_must_verify_before_traversal(self):
        trusted=self.proof
        for key,value in (("screen","B-2"),("type_codes",[63,63]),("box",[False,0,1,1]),("channel","other")):
            self.proof=deepcopy(trusted)
            self.proof["cold"]["marker"][key]=value
            with self.assertRaises(ValueError):self.run_scan()
        self.proof=None
        with self.assertRaises(ValueError):self.run_scan()
        self.assertFalse(self.case.keys)

    def test_fail_on_repeated_wrong_or_unregistered_selection(self):
        self.case.seq=[4,1,4,0]
        with self.assertRaisesRegex(ValueError,"遍历重复"):self.run_scan()
        self.case.seq=[4,0]
        self.case.boxes[4]=(0,1,1,1)
        with self.assertRaisesRegex(ValueError,"未登记"):self.run_scan()
        self.case.boxes[4]=self.pos
        self.case.seq=[4,0]
        self.p.overlays=[]
        self.proof=None
        with self.assertRaisesRegex(ValueError,"未登记"):self.run_scan()

    def test_ambiguous_csv_or_inconsistent_steps(self):
        known={self.pos,*self.case.boxes[1:4]}
        with self.assertRaisesRegex(ValueError,"冲突"):
            list(walk._walk(self.case.w,self.case.page,known,self.case.targets,position=self.pos))
        entry=dict(screen="B-10",items=[2,3,4],tabs=5,position_step=1)
        for override in (dict(tabs=3),dict(tabs=6),dict(position_step=True),dict(position_step=5),
                         dict(position_step=0),dict(extra=0)):
            with self.assertRaises(ValueError):walk.verify_log(self.p,[dict(entry,**override)])
        self.p.overlays[0].configuration_only=False
        self.assertNotIn("position_object",walk.describe(self.p)["pages"][0])
        with self.assertRaises(ValueError):walk.verify_log(self.p,[entry])
