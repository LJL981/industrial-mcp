from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from test_patch import row,change
from gt_gty import plan,verify,available,SHAPE
from gt_analysis import editable,capabilities


def switch():
    r=row("位开关","10000")
    r["row"]=6
    linked=dict(字体="UDP黑体",字体大小="16",文本颜色="#FFFFFF")
    r["fields"].update(**linked,图形=SHAPE+"0",名称="T",动作设置="点动 M9",监视软元件="M9",
                       子记录=[dict(**linked,种类="条件 ON",图形=SHAPE+"1")])
    r["fields"]["OFF=ON"]="有"
    return r


class Linked(TestCase):
    def setUp(self):
        self.row=switch()
        self.items=[self.row]
        self.changes=[change(field="字号",before="16",after="20"),change(before="#FFFFFF",after="ffa000")]

    def test_verified_both(self):
        t=plan(self.items,self.changes)
        modified=deepcopy(self.items)
        f=modified[0]["fields"]
        f.update(字体大小="20",文本颜色="#FFA000")
        with self.assertRaises(ValueError):
            verify(self.items,modified,t)
        f["子记录"][0].update(字体大小="20",文本颜色="#FFA000")
        self.assertEqual(verify(self.items,modified,t)["changed_fields"],2)
        f["动作设置"]="置位 M9"
        with self.assertRaises(ValueError):
            verify(self.items,modified,t)

    def test_duplicates_original_shape_and_link(self):
        for edits in (self.changes*2,[change(before="#FFFFFF",field="OFF图形颜色")],[change(before="白")]):
            with self.assertRaises(ValueError):
                plan(self.items,edits)
        for key,value in (("图形","unknown"),("OFF=ON","无"),("字体","其他"),("监视软元件","M1")):
            r=deepcopy(self.row)
            r["fields"][key]=value
            self.assertFalse(available([r],r))
        self.assertFalse(available(self.items*2,self.row))

    def test_candidates(self):
        self.assertTrue(capabilities(self.items,"B-7",10000,3000)["in_place_preflight"]["linked_states"])
        self.assertEqual(editable(self.items,3000,"",0,1)["items"][0]["before"],{"文本颜色":"#FFFFFF","字号":"16"})

    def test_requires_protected_desktop(self):
        from gt_gty import apply
        with patch("gt_background.location",return_value=("WinSta0","Default")):
            with self.assertRaises(RuntimeError):
                apply("in.GTY","out","0"*64,self.changes)
