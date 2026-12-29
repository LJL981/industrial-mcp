"""Manual 22.7 and 30.5, no native editor required."""
import struct
from unittest import TestCase
from unittest.mock import patch

from gt_builder import Item
from gt_contracts import Frame,compare_rows,engineering_preflight
from gt_build_review import compare_sequences
from gt_reference_controls import expected
from test_v0100 import basic


def mapped(j,digits=12,step=64):
    return Item(kind="字符串显示",x=32+220*j,y=60,device=f"D{200+step*j}",font="UD明朝",
        width=14*digits,height=28,display_digits=digits,character_code="Unicode",
        string_spec=dict(words=digits,reserved_words=64,mapping="direct",encoding="utf-16-le",termination="nul"))


class Width(TestCase):
    def read(self,*texts,fixed=False):
        p=basic()
        i=mapped(0)
        if fixed:i.string_spec.termination="fixed"
        p.pages[1].items=[i]
        frames=[]
        for text in texts:
            words=struct.unpack("<12H",text.encode("utf-16-le").ljust(24,b"\0"))
            frames.append(Frame(words={f"D{200+j}":word for j,word in enumerate(words)}))
        _,_,review,errors=engineering_preflight(p,frames)
        self.assertFalse(errors)
        return review["dynamic"]["items"][0]["unicode_capacity"]

    def test_display_limit_independent_of_storage(self):
        c=self.read("输送机气缸01","输送机气缸011","","ABCDEFGHIJK","汉"*7)
        self.assertEqual((c["usable_units"],c["display_half_cells"]),(11,12))
        a,b,empty,latin,wide=c["rows"]
        self.assertEqual((a["half_cells"],a["word_margin"],a["display_margin"]),(12,4,0))
        self.assertEqual((b["status"],b["display_margin"]),("overflow",-1))
        self.assertEqual((latin["word_margin"],latin["display_margin"]),(0,1))
        self.assertEqual(wide["status"],"overflow")
        self.assertEqual(empty["words_including_terminator"],1)
        self.assertFalse(c["render_verified"])

    def test_unconfirmed_or_invalid_width(self):
        c=self.read("A\u0301","𠀀","A\rB","Ω","ABC\x00DEF","123456789012")
        self.assertEqual(c["counts"],{"unknown":6})
        self.assertEqual(c["rows"][1]["utf16_units"],2)
        self.assertEqual(c["rows"][-1]["sample_status"],"invalid")
        x=self.read("123456789012",fixed=True)["rows"][0]
        self.assertEqual((x["status"],x["word_margin"]),("fits_estimate",0))


class Sequences(TestCase):
    def setUp(self):
        self.p=basic()
        self.p.pages[1].items=[Item(kind="位开关",x=48,y=50+82*j,width=130,height=60,
            device=f"M{50-4*j}",action="点动",lamp_device=f"M{100+2*j}",
            enabled_when_off="M221",visible_when_on=f"M{101+2*j}",text="选择") for j in range(4)]

    def plan(self):
        return engineering_preflight(self.p)[2]["repeated_layouts"]

    def rows(self):
        result=[]
        for j,i in enumerate(self.p.pages[1].items,1):
            state={"字体":self.p.font,"文本(中)":i.text}
            f={**expected(i),**state,"种类":"位开关 [条件 OFF]","子记录":[dict(state,种类="条件 ON")],
               "X坐标":str(i.x),"Y坐标":str(i.y),"宽度":str(i.width),"高度":str(i.height)}
            result.append(dict(screen="B-10",id=str(j),row=7+j,kind=i.kind,action=f["动作设置"],
                     fields=f,devices=[i.device,i.enabled_when_off,i.lamp_device,i.visible_when_on]))
        return result

    def check(self,rows):
        report=compare_sequences(self.plan(),compare_rows(self.p,rows)["checks"],rows)
        self.assertFalse(report["native_verified"] or report["dispatch"])
        return report

    def test_each_member_and_signed_delta(self):
        g,=self.plan()["groups"]
        self.assertEqual((g["count_including_source"],g["source_item"],g["axis"],g["gap"]),(4,1,"y",22))
        self.assertEqual(g["increments"],dict(device=-4,lamp_device=2,enabled_when_off=0,visible_when_on=2))
        self.assertEqual(g["members"][-1]["bindings"]["device"],"M38")
        self.assertEqual(self.check(self.rows()[::-1])["counts"],dict(matched=4))

    def test_role_swap_and_wrong_state_do_not_pass(self):
        rows=self.rows()
        f=rows[2]["fields"]
        a,b="显示/隐藏软元件","指示灯功能软元件"
        f[a],f[b]=f[b],f[a]
        rows[3]["fields"]["子记录"][0]["字体"]="UD黑体"
        report=self.check(rows)
        self.assertEqual(report["counts"],dict(matched=2,mismatch=2))
        self.assertEqual(set(report["members"][2]["differences"]),{a,b})
        self.assertIn("state_font",report["members"][3]["differences"])

    def test_missing_or_duplicate(self):
        rows=self.rows()
        for test in (rows[:-1],rows+[rows[-1]]):
            self.assertEqual(self.check(test)["members"][-1]["differences"],["matching_objects"])

    def test_invalid_layout_and_unsupported_role(self):
        self.p.pages[1].items=[mapped(j,step=12) for j in range(3)]
        self.assertEqual(self.plan()["excluded"],"invalid_plan")
        self.p.pages[1].items=[mapped(j) for j in range(3)]
        for i in self.p.pages[1].items:i.enabled_when_on="M5"
        self.assertEqual(self.plan()["groups"],[])

    def test_gap_and_writer_limits(self):
        with patch("gt_reference_controls.VERIFIED_KINDS",()):
            self.assertEqual(self.plan()["groups"],[])
        for j,i in enumerate(self.p.pages[1].items):
            i.x,i.y=10+400*j,20
            i.width=99
        self.p.pages[1].items.pop()
        self.assertEqual(self.plan()["groups"],[])
        for i in self.p.pages[1].items:i.width=100
        self.assertEqual(self.plan()["groups"][0]["gap"],300)

    def test_exact_multiple_selection_and_unintended_neighbor(self):
        self.p.pages[1].items.extend(Item(kind="位指示灯",x=265,y=65+82*j,width=20,height=24,
                                        device=f"M{400+4*j}") for j in range(4))
        group,=self.plan()["batches"]
        self.assertEqual(group["placements"],[[1,5],[2,6],[3,7],[4,8]])
        self.assertEqual(group["address_increments"]["M400"],4)
        self.assertEqual((group["count_x"],group["count_y"],group["gap"]),(1,4,22))
        self.p.pages[1].items.append(Item(kind="位指示灯",x=205,y=246,width=24,height=24,device="M522"))
        self.assertEqual([b["source_items"] for b in self.plan()["batches"]],[[1],[5]])

    def test_same_source_device_with_conflicting_increments(self):
        self.p.pages[1].items.extend(Item(kind="位指示灯",x=265,y=65+82*j,width=20,height=24,
                                        device=f"M{50+4*j}") for j in range(4))
        sizes=[len(g["source_items"]) for g in self.plan()["batches"]]
        self.assertEqual(sizes,[1,1])

    def test_both_csv_stages_and_single_export(self):
        from gt_contracts import compare_export
        from gt_recheck import compare_stages,load_export
        from test_v0103 import fixture,spec,write_table
        p,file,_,_=fixture(self)
        before=file.with_name("before_save.csv")
        after=file.with_name("objects.csv")
        tab=load_export(before)
        p.pages[0].items[0].value=1
        tab[5][tab[4].index("动作设置")]="字设置 D72 + 1"
        tab[5][tab[4].index("常数")]="1"
        lamp=p.pages[1].items[-1]
        first=tab[-2]
        for j in (1,2):
            x=lamp.x+70*j
            device=f"M{75+j}"
            p.pages[1].items.append(lamp.model_copy(update=dict(x=x,device=device)))
            row=first.copy()
            for key,value in (("X坐标",str(x)),("监视软元件",device),("对象ID",str(10001+j))):
                row[tab[4].index(key)]=value
            tab.extend([row,tab[-1]])
        layouts=engineering_preflight(p)[2]["repeated_layouts"]
        write_table(before,tab)
        tab[-2][tab[4].index("监视软元件")]="M72"
        write_table(after,tab)
        result=compare_stages(p,spec(before),spec(after),layouts=layouts)
        self.assertFalse(result["consistent"])
        self.assertEqual(result["before_save"]["sequence_comparison"]["counts"],{"matched":3})
        self.assertEqual(result["after_reopen"]["sequence_comparison"]["counts"],{"matched":2,"mismatch":1})
        self.assertEqual(compare_export(p,spec(after),layouts=layouts)["sequence_comparison"],
                         result["after_reopen"]["sequence_comparison"])

    def test_no_claim_for_missing_csv_character_fields(self):
        self.p.pages[1].items=[mapped(j) for j in range(3)]
        rows=[]
        for j,i in enumerate(self.p.pages[1].items):
            f={"X坐标":str(i.x),"Y坐标":str(i.y),"宽度":str(i.width),"高度":str(i.height),
               "字体":i.font,"显示位数":"12","监视软元件":i.device,"数据格式":"无符号BIN16"}
            rows.append(dict(screen="B-10",id=str(j),row=7+j,kind=i.kind,fields=f,devices=[i.device]))
        self.assertEqual(self.check(rows)["counts"],dict(unknown=3))
        rows[-1]["devices"].append("D13")
        rows[0]["fields"]["数据格式"]="有符号BIN16"
        self.assertEqual(self.check(rows)["counts"],dict(unknown=1,mismatch=2))
