"""Offline regression cases for shared and literal text measurement."""
from unittest import TestCase
import gt_text_metrics as tm
from test_analysis import obj


def sample(width=40,height=20):
    return obj(10000,w=width,高度=str(height),组号="1",注释号="2",字体="16点阵标准",
               **{"文本/数值尺寸(宽)":"1","文本/数值尺寸(高)":"1"})


def measure(row,text="一二",lang="all"):
    return tm.measure([row],"B-1","",0,lang,[dict(group=1,number=2,T1=text,T2="ABC")])


class ReferenceText(TestCase):
    def test_dot(self):
        a,b=measure(sample())[0]
        self.assertEqual((a["reference_width"],b["reference_width"]),(32,24))
        self.assertEqual(a["margin"],8)

    def test_independent_multipliers(self):
        row=sample()
        row["fields"]["文本/数值尺寸(高)"]="2"
        item=measure(row)[0][0]
        self.assertEqual((item["margin"],item["height_margin"]),(8,-12))

    def test_subrow_inherits_group(self):
        row=sample()
        row["fields"]["子记录"]=[{"种类":"条件 ON","注释号":"2"}]
        data=measure(row,lang="T2")[0]
        self.assertEqual([v["state_index"] for v in data],[0,1])

    def test_multiline(self):
        x=measure(sample(),text="AB\r\n一二\n")[0][0]
        self.assertEqual((x["reference_width"],x["height_margin"]),(32,-28))

    def test_outline(self):
        row=sample()
        row["fields"].update({"字体":"轮廓","文本/数值尺寸(高)":"16"})
        a=measure(row)[0][0]
        self.assertEqual(a["pixel_size"],16)
        self.assertGreater(a["reference_width"],0)

    def test_bad_parameters(self):
        for args in [("../a",1,"T1"),("",-1,"direct"),("",0,"Color")]:
            with self.assertRaises(ValueError):
                tm.validate(*args)

    def test_missing_reference(self):
        row=sample()
        row["fields"]["注释号"]="9"
        data,skipped=measure(row)
        self.assertFalse(data)
        self.assertEqual(skipped["missing_reference"],1)

    def test_missing_font(self):
        row=sample()
        del row["fields"]["字体"]
        self.assertEqual(measure(row)[1]["unknown_size_or_font"],2)

    def test_baseline(self):
        fresh=measure(sample(30))
        old=measure(sample())
        r=tm.report(fresh,old,issues_only=True)
        self.assertEqual(r["total"],1)
        self.assertEqual(r["items"][0]["margin_delta"],-10)
        self.assertEqual(r["transitions"]["new_negative"],1)
        self.assertEqual(tm.report(old,fresh)["transitions"]["cleared"],1)

    def test_changed_resource(self):
        v=tm.report(measure(sample(),"一二三"),measure(sample()),changes_only=True)
        self.assertTrue(v["items"][0]["text_changed"])
        self.assertEqual(v["total"],1)

    def test_no_guessed_match(self):
        row=sample()
        row["id"]=""
        v=tm.report(measure(row),measure(row))
        self.assertEqual(v["unmatched_before"],2)
        self.assertEqual(v["status_counts"],{"unmatched":2})

    def test_paging(self):
        r=tm.report(measure(sample()),limit=1)
        self.assertEqual(r["next_offset"],1)
        self.assertEqual(r["measured"],{"T1":1,"T2":1})
