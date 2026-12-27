import unittest
from copy import deepcopy
from test_patch import row,change,group
from gt_patch_native import prepare
from gt_project_data import verify
from gt_inplace import proof,validate


class MultipleFields(unittest.TestCase):
    def setUp(self):
        self.r=row("注释显示(简单)","10000")
        self.r["fields"].update({"组号":"1","注释号":"2","文本/数值尺寸(高)":"24","字体":"轮廓"})
        self.changes=[change(),change(field="字号",before="24",after="26")]

    def test_only_explicit_fields(self):
        targets=prepare([self.r],self.changes,multi=True)
        new=deepcopy(self.r)
        new["fields"].update({"文本颜色":"255, 0, 0","文本/数值尺寸(高)":"26"})
        self.changes[0].after="ff0000"
        self.assertEqual(verify([self.r],[new],["B-7"],targets)["changed_fields"],2)
        new["fields"]["注释号"]="3"
        with self.assertRaises(ValueError):
            verify([self.r],[new],["B-7"],targets)

    def test_duplicates_blocked(self):
        with self.assertRaises(ValueError):
            prepare([self.r],self.changes)
        for run in (validate, lambda x:prepare([self.r],x,multi=True)):
            with self.assertRaises(ValueError):
                run(self.changes*2)

    def test_masks_compose(self):
        buf=group()
        buf[68+206]=24
        original=proof("B-7",buf,[self.r],self.changes)
        buf[68+206]=26
        buf[68+238:68+241]=bytes.fromhex(self.changes[0].after)
        self.assertEqual(original,proof("B-7",buf,[self.r],self.changes,saved=True))
        buf[68+193]^=1
        self.assertNotEqual(original,proof("B-7",buf,[self.r],self.changes,saved=True))
