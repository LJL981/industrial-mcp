from unittest import TestCase
from unittest.mock import patch
import gt_page_creation as pc
from gt_contracts import native_constraints
from test_v0108 import independent


class Window(TestCase):
    def test_size_bounds(self):
        def request(w,h):
            return pc._size_request(["318","176"],["16～1280","2～800"],[w,h])
        self.assertEqual(request(1280,800),["1280","800"])
        for value in ((15,480),(1281,800),(640,801),(640,1),(True,500)):
            with self.assertRaises(ValueError):request(*value)
        with self.assertRaises(ValueError):
            pc._size_request(["318","176"],["?","2～800"],[640,480])

    def test_no_fallback_or_size_guess(self):
        p=independent(self)
        with patch.object(pc,"NATIVE_SIZES",((1280,800),)),patch.object(pc,"SWITCH_TARGETS",("B","W")):
            self.assertFalse(native_constraints(p))
            p.pages[-1].width=640
            e,=native_constraints(p)
            self.assertEqual(e["requested_size"],[640,800])
            self.assertEqual(e["reason"],pc.NATIVE_PENDING)
            self.assertIsNone(p.page_creation.window_source)
