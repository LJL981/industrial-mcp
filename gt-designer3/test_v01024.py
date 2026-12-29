"""Reordered multi-select copies, missing rows, drift, and preflight-only routing."""
from copy import deepcopy
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import server
from gt_contracts import engineering_preflight
from gt_copy_review import CopyTrial,Selection,compare_copy,project_batch
from gt_plan_review import BuildReview
from gt_recheck import load_export
from test_v0103 import fixture,spec,write_table


def prepare(test):
    p,file,_,_=fixture(test)
    seed=file.with_name("seed.csv")
    final=file.with_name("final.csv")
    t=load_export(file.with_name("objects.csv"))
    def edit(row,changes):
        for k,v in changes.items():
            row[t[4].index(k)]=str(v)
    p.pages[0].items[0].value=1
    edit(t[5],{"动作设置":"字设置 D72 + 1","常数":1})
    t[4].append("测试样式")
    for n,row in enumerate(t[5:]):
        row.append(str(n))
    write_table(seed,t)
    a,b=p.pages[1].items
    for step in (1,2):
        first,on,lamp,lit=deepcopy(t[7:11])
        y=20+step*100
        device=f"M{71-5*step}"
        feedback=f"M{72+5*step}"
        indicator=f"M{75+5*step}"
        edit(first,{"对象ID":10000+step*2,"Y坐标":y,"监视软元件":device,
                    "指示灯功能软元件":feedback,"动作设置":"点动   "+device})
        edit(lamp,{"对象ID":10001+step*2,"Y坐标":y+5,"监视软元件":indicator})
        # Neither the plan's target order nor the export row order follows the source order.
        p.pages[1].items.extend([b.model_copy(update=dict(y=y+5,device=indicator)),
                                  a.model_copy(update=dict(y=y,device=device,lamp_device=feedback))])
        t.extend([first,on,lamp,lit])
    t[5:]=t[11:]+t[5:11]
    write_table(final,t)
    layout=engineering_preflight(p)[2]["repeated_layouts"]
    trial=CopyTrial(source_export=spec(seed),batches=[Selection(screen="B-10",source_items=[2,1])])
    return p,layout,trial,seed,final


class Delta(TestCase):
    def setUp(self):
        self.p,self.layout,self.trial,self.seed,self.final=prepare(self)
        self.tab=load_export(self.final)

    def apply(self):
        write_table(self.final,self.tab)
        return compare_copy(self.p,self.layout,self.trial,(None,spec(self.final)))

    def test_plan_projection_signed_offsets_and_reordering(self):
        batch,=self.layout["batches"]
        self.assertEqual(batch["projection"]["gap_y"],20)
        self.assertEqual(batch["projection"]["derived_items"][0],dict(source=1,item=4,step=1))
        self.assertEqual(batch["address_increments"],{"M71":-5,"M72":5,"M73":0,"M74":0,"M75":5})
        report=self.apply()
        self.assertEqual((report["preserved"],report["matching_copies"],report["status"]),(3,4,"matched"))
        self.assertFalse(report["native_verified"] or report["dispatch"] or report["delivery_ready"])

    def test_projection_rejects_bad_increment_and_non_address_changes(self):
        b=deepcopy(self.layout["batches"][0])
        page=self.p.pages[1]
        for field,value in [("gap",0),("count_x",2),("dy",80),("source_box_xywh",[20,20,20,20])]:
            with self.assertRaises(ValueError):project_batch(page,{**b,field:value})
        b["address_increments"]["M72"]=-5
        with self.assertRaises(ValueError):project_batch(page,b)
        page.items[-1].text="变更"
        with self.assertRaises(ValueError):project_batch(page,self.layout["batches"][0])

    def test_hidden_child_and_existing_drift(self):
        self.tab[6][-1]="changed"
        self.tab[-5][-1]="changed"
        r=self.apply()
        self.assertEqual(r["issues"],dict(changed_copy=1,changed_existing=1))
        self.assertEqual(r["status"],"mismatch")
        self.assertNotIn("mismatch",r["plan_checks"])
        self.assertEqual(r["details"][1]["fields"],[dict(state=1,field="测试样式")])

    def test_dropped_copy_wrong_roles_and_unexpected_records(self):
        self.tab[5][self.tab[4].index("指示灯功能软元件")]="M73"
        del self.tab[7:9]
        extra=deepcopy(self.tab[-2:])
        extra[0][self.tab[4].index("对象ID")]="17000"
        extra[0][self.tab[4].index("X坐标")]="790"
        self.tab.extend(extra)
        r=self.apply()
        self.assertEqual(r["issues"],dict(changed_copy=1,missing_after=1,unexpected_after=1))
        self.assertEqual(r["matching_copies"],2)

    def test_wrong_group_reused_source_and_bad_header(self):
        with self.assertRaises(ValueError):compare_copy(self.p,self.layout,self.trial,(None,spec(self.seed)))
        with self.assertRaises(ValueError):compare_copy(self.p,self.layout,self.trial,(spec(self.seed),spec(self.final)))
        for keys in ([1],[2,2],[1,3]):
            with patch.object(self.trial.batches[0],"source_items",keys):
                with self.assertRaises(ValueError):self.apply()
        self.tab[4][-1]="新的列"
        with self.assertRaises(ValueError):self.apply()

    def test_stale_and_duplicate_source(self):
        self.trial.batches*=2
        with self.assertRaises(ValueError):self.apply()
        self.trial.batches.pop()
        write_table(self.seed,self.tab)
        with self.assertRaises(ValueError):self.apply()
        self.trial.source_export=spec(self.seed)
        self.assertEqual(self.apply()["issues"],{"unexpected_before":4})


class Route(IsolatedAsyncioTestCase):
    async def test_caller_csv_only(self):
        p,_,trial,_,final=prepare(self)
        fn=server.app._tool_manager.get_tool("gt_build").fn
        params=dict(plan=p,comparison=BuildReview(copy_trial=trial))
        with patch("gt_background.session_readiness",return_value=True),patch("gt_build_jobs.run") as run:
            self.assertFalse((await fn(**params))["ok"])
            answer=await fn(**params,object_export=spec(final))
            self.assertEqual(answer["comparison_summary"]["copy_trial"],"matched")
            self.assertFalse(answer["executable"] or answer["delivery_ready"])
            self.assertNotIn("next_args",answer)
            self.assertFalse((await fn(**params,object_export=spec(final),dry_run=False))["ok"])
            run.assert_not_called()
