from copy import deepcopy
from unittest import TestCase
from gt_browser_rows import HEADER,ROW,identity,match_report
from gt_recheck import compare_stages,load_export
from gt_contracts import compare_export
from test_v0103 import fixture,write_table,spec


def snapshot(values,header=False):
    return [[129,"Report Header" if header else "Report Row","","25" if header else "28","0"],list(values)]


class BrowserIdentity(TestCase):
    def setUp(self):
        self.p,self.file,_,self.rows=fixture(self)
        self.header=snapshot(HEADER,True)
        self.lines=[snapshot([row["fields"].get(k,"") for k in ROW]) for row in self.rows]

    def test_identity_is_page_local_and_sort_independent(self):
        a=identity(self.rows)
        self.assertTrue(a["unique"])
        self.assertEqual((a["masters"],a["child_records"]),(3,3))
        self.assertEqual(self.rows[0]["id"],self.rows[1]["id"])
        r=match_report(self.rows,self.header,self.lines[::-1])
        self.assertEqual([k["csv_row"] for k in r["rows"]],[10,8,6])
        self.assertFalse(r["editable_verified"] or r["dispatch"])
        self.assertEqual(r["fields_per_row"],22)

    def test_two_controls_same_device_different_ids(self):
        rows=deepcopy(self.rows[:1])
        other=deepcopy(rows[0])
        other.update(id="11990",row=8)
        other["fields"].update(对象ID="11990",X坐标="450")
        rows.append(other)
        lines=[snapshot([i["fields"].get(k,"") for k in ROW]) for i in rows]
        self.assertEqual(match_report(rows,self.header,lines)["matched"],2)
        with self.assertRaises(ValueError):match_report(rows,self.header,lines[:1]*2)
        lines[-1][1][12]="4"
        with self.assertRaisesRegex(ValueError,"常数"):match_report(rows,self.header,lines)

    def test_wrong_order_and_unknown_columns(self):
        head=deepcopy(self.header)
        head[1][0],head[1][1]=head[1][1],head[1][0]
        with self.assertRaises(ValueError):match_report(self.rows,head,self.lines)
        for i,value in ((0,"99"),(3,"25")):
            lines=deepcopy(self.lines)
            lines[-1][0][i]=value
            with self.assertRaises(ValueError):match_report(self.rows,self.header,lines)
        for k in (0,1,2,6,7,8,12,19):
            lines=deepcopy(self.lines)
            lines[0][1][k]="?"
            with self.assertRaises(ValueError):match_report(self.rows,self.header,lines)

    def test_unkeyed_text_and_child_id(self):
        row=self.rows[0]
        row["id"]=row["fields"]["对象ID"]=""
        self.assertEqual(identity([row])["issues"],dict(missing_id=1))
        row["kind"]=row["fields"]["种类"]="文本"
        del row["fields"]["子记录"]
        self.assertTrue(identity([row])["unique"])
        self.rows[1]["fields"]["子记录"][0]["对象ID"]="12000"
        self.assertEqual(identity(self.rows)["issues"],dict(state_identity=1))

    def test_same_bad_id_twice_is_not_proof(self):
        first=self.file.with_name("before_save.csv")
        last=self.file.with_name("objects.csv")
        data=load_export(first)
        col=data[4].index("对象ID")
        data[9][col]=data[7][col]
        for f in (first,last):write_table(f,data)
        result=compare_stages(self.p,spec(first),spec(last))
        self.assertTrue(result["rows_identical"] and result["after_reopen"]["fields_match"])
        self.assertFalse(result["consistent"])
        checked=compare_export(self.p,spec(first))["row_identity"]
        self.assertEqual(checked["issues"],dict(duplicate_page_id=1))
        self.assertEqual(checked["details"][0]["csv_rows"],[8,10])
