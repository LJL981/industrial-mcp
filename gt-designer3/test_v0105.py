from unittest import TestCase
from gt_contracts import Frame, inspect_frames, engineering_preflight
from gt_dynamic import DisplayMeasure
from test_v0995 import value,plan,words


def string(**extras):
    return value("字符串显示",font="UD明朝",string_spec=dict(dict(words=4,encoding="utf-16-le",
        termination="nul",mapping="direct"),**extras))


class DynamicTests(TestCase):
    def test_header_padding_and_stride(self):
        spec=string(offset_words=2,reserved_words=8,stride_words=10,index_word="D8",
                    mapping="indexed",index_base=1,count=2)
        p=plan(spec)
        frames=[Frame(words={"D8":index,"D32":ord("中"),"D33":65,"D34":0,"D35":0})
                for index in [2,0,3]]
        _,_,r,_=engineering_preflight(p,frames)
        self.assertEqual(r["address_spans"][-1]["end"],"D37")
        a=r["samples"]["rows"][0]
        self.assertEqual([a[k] for k in ("text","index","raw_index","first_word","used_bytes","usable_bytes")],
                         ["中A",1,2,"D32",4,6])
        self.assertEqual(r["samples"]["counts"],dict(decoded=1,invalid=2))
        self.assertEqual(r["dynamic"]["items"][0]["layout"]["utf16_units"],3)
        conflict=plan(spec,dict(value(device="D37"),x=480))
        self.assertTrue(any(i.get("address")=="D37" for i in engineering_preflight(conflict)[3]))

    def test_long_short_and_bad_utf16(self):
        p=plan(string())
        frames=[Frame(words=words(b)) for b in ("甲乙C".encode("utf-16-le")+bytes(2),
               b"A"+bytes(7),b"A\0\0\0C\0\0\0",b"\x00\xd8"+bytes(6))]
        r=inspect_frames(p,frames)["rows"]
        self.assertTrue(r[1]["shortened"])
        self.assertIn("残留",r[2]["reason"])
        self.assertEqual(r[-1]["status"],"invalid")

    def test_bad_parameters(self):
        for extras in (dict(offset_words=1,reserved_words=4),dict(index_base=1),dict(mapping="indexed",
                index_word="D10",count=2,stride_words=3),dict(mapping="indexed",index_word="D10",count=2,index_base=65535)):
            self.assertIn("string_layout",engineering_preflight(plan(string(**extras)))[2]["blocker_counts"])

    def test_estimates_without_placement_changes(self):
        p=plan(string(),dict(value("数值输入","D80"),x=220))
        m=DisplayMeasure(screen="B-1",item=1,full_cell_px=20,line_height_px=24,max_half_cells=25)
        frame=Frame(words=words("中A".encode("utf-16-le")+bytes(4)))
        r=engineering_preflight(p,[frame],measures=[m])[2]["dynamic"]["items"][0]
        self.assertEqual(r["touch_intersections"],[2])
        self.assertEqual(r["size_estimates"][0]["status"],"overflow")
        self.assertEqual(r["size_estimates"][1]["width_px"],30)
        self.assertEqual(p.pages[0].items[1].x,220)
        with self.assertRaises(ValueError):
            engineering_preflight(p,measures=[m,m])

    def test_format_is_not_word_order(self):
        p=plan(value(font="UD明朝",number_spec=dict(format="REAL",decimals=2,display_only=True)))
        r=engineering_preflight(p,[Frame(words={"D20":0,"D21":0})])[2]["dynamic"]["items"][0]
        self.assertTrue(r["native_writer"])
        self.assertFalse(r["word_order_verified"])
        self.assertEqual(r["samples"],dict(invalid=1))
