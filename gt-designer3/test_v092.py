"""Offline synthetic geometry regressions. No editor or live project needed."""
import random
import unittest
from itertools import combinations
from gt_clearance import check
from gt_analysis import INPUTS
from test_analysis import obj


class Geometry(unittest.TestCase):
    def test_strict_gap_and_touch(self):
        for x,threshold,expected in [(13,4,1),(13,3,0),(10,1,1),(10,0,0)]:
            result=check([obj(1),obj(2,x)],INPUTS,threshold)
            self.assertEqual(result["total"],expected)
            if expected:
                self.assertEqual(result["items"][0]["current"]["distance"],x-10)

    def test_diagonal(self):
        rows=[obj(1),obj(2,13,Y坐标="14")]
        self.assertEqual(check(rows,None,5)["total"],0)
        self.assertEqual(check(rows,None,6)["items"][0]["current"]["distance"],5)

    def test_containment(self):
        hit=check([obj(1),obj(2,1,3,高度="4")],None,0)["items"][0]["current"]
        self.assertEqual((hit["area"],hit["right_fraction"],hit["left_fraction"]),(12,1,.12))

    def test_window(self):
        rows=[dict(obj(i,5+99*i,96),screen="W-2") for i in range(8)]+[obj(4)]
        result=check(rows,INPUTS,4,"w-2",limit=2,offset=4)
        self.assertEqual(result["current_counts"],{"gap":7})
        self.assertEqual(result["next_offset"],6)
        self.assertEqual(len(result["items"]),2)

    def test_unnumbered(self):
        label=dict(obj(5,kind="文本"),id="")
        a,b=[label,obj(1,15)],[obj(1,8),label]
        self.assertEqual(check(b,INPUTS,0)["total"],0)
        self.assertEqual(check(b,None,0,baseline=a)["status_counts"],{"new_overlap":1})
        self.assertEqual(check(a,None,0,baseline=b)["status_counts"],{"resolved":1})

    def test_ambiguous(self):
        label=dict(obj(5,kind="文本"),id="")
        result=check([obj(2,5),label],None,0,baseline=[obj(2,50),label,label])
        self.assertEqual(result["status_counts"],{"unmatched":1,"unmatched_before":1})

    def test_filter(self):
        a=[obj(1),obj(2,12)]
        z=check(a,None,4,baseline=a,changes_only=True)
        self.assertEqual(z["total"],0)
        self.assertEqual(z["status_counts"],{"unchanged":1})
        z=check([obj(1),obj(2,8)],None,4,baseline=a)
        self.assertEqual(z["status_counts"],{"new_overlap":1})

    def test_invalid(self):
        for kwargs in (dict(min_gap=-1),dict(min_gap=0,changes_only=True),
                       dict(min_gap=0,screen="W-8"),dict(min_gap=2,limit=0)):
            with self.assertRaises(ValueError):
                check([obj(1)],None,**kwargs)
        z=check([obj(1,w=0),obj(2,kind="画面调用")],None,0)
        self.assertEqual(z["skipped"],{"invalid":1,"calls":1})

    def test_sweep_against_all_pairs(self):
        gen=random.Random(92)
        boxes=[(gen.randrange(-8,90),gen.randrange(90),gen.randrange(1,20),gen.randrange(1,20))
               for _ in range(90)]
        rows=[obj(i,x,w,Y坐标=str(y),高度=str(h)) for i,(x,y,w,h) in enumerate(boxes)]
        for threshold in (0,1,4,10):
            expected=0
            for (x,y,w,h),(a,b,u,v) in combinations(boxes,2):
                dx,dy=max(x-a-u,a-x-w),max(y-b-v,b-y-h)
                expected+=int((dx<0 and dy<0) or max(0,dx)**2+max(0,dy)**2<threshold**2)
            self.assertEqual(check(rows,None,threshold)["total"],expected)
