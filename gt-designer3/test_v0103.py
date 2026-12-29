"""Synthetic CSV and receipt tests. No vendor execution or project parsing."""
import copy
from pathlib import Path
from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import patch

import gt_background as bg
import gt_builder as b
import gt_reference_controls as controls
import gt_recheck as rc
import server
from gt_contracts import engineering_preflight, native_constraints,compare_rows,ObjectExport
from gt_migration import evidence
from gt_acceptance import evaluate
from gt_context import digest
from test_v0100 import example
from test_v0999 import seal,write_table


def spec(file):
    return ObjectExport(path=str(file),sha256=digest(file))


def fixture(test):
    p,file,r=example(test,False)
    first,second=p.pages
    first.items=[b.Item(kind="字开关",device="D72",x=20,y=20,width=90,height=55,value=8,text="写入")]
    second.items=[b.Item(kind="位开关",device="M71",lamp_device="M72",enabled_when_on="M73",
                         visible_when_off="M74",x=20,y=20,width=180,height=80,text="请求",action="点动"),
                  b.Item(kind="位指示灯",device="M75",font="UD明朝",x=300,y=25,width=32,height=32)]
    p=b.compile_plan(p)
    root=file.parent
    tab=rc.load_export(root/"objects.csv")[:5]
    tab[1]=["搜索对象:全部"]
    tab[4].extend(sorted(controls.WORD_COLUMNS-set(tab[4])))
    for page in (first,second):
        for n,item in enumerate(page.items):
            shared={"字体":item.font or p.font,"文本(中)":item.text}
            fields={"种类":item.kind+" [条件 OFF]","画面":page.screen,"对象ID":str(10000+n),
                    "X坐标":item.x,"Y坐标":item.y,"宽度":item.width,"高度":item.height,
                    "监视软元件":item.device,"数据格式":"位","安全(显示)":"0","偏置功能":"无",
                    "显示/隐藏":"无","显示/动作触发类型":"通常","OFF=ON":"有",**shared}
            if item.kind=="字开关":
                fields.update(动作设置="字设置 D72     + 8",常数="8",数据格式="有符号BIN16",
                              指示灯功能="按键触摸状态",**{"安全(动作)":"0"})
            if item.kind=="位开关":
                fields.update(动作设置="点动 M71",指示灯功能="位的ON/OFF",指示灯功能软元件="M72",
                              **{"安全(动作)":"0","显示/动作触发类型":"ON中","显示/动作触发软元件":"M73",
                                 "显示/隐藏":"有","显示/隐藏控制触发":"OFF中显示","显示/隐藏软元件":"M74"})
            for state in (fields,dict(种类="条件 ON",**shared)):
                tab.append([state.get(k,"") for k in tab[4]])
    for name in ("before_save.csv","objects.csv"):
        write_table(root/name,tab)
    rows=rc._objects(root/"objects.csv",p)
    proof=b.verify(p,rows)
    states=evidence(rows)
    states.update(groups=[])
    r.update(evaluate(p,rows,dict(errors=0,warnings=0),r["communication"],states))
    r.update(proof,plan=p.model_dump(),objects=3,evidence=states,fonts_by_family=states["fonts_by_family"],
             evidence_sha256=rc.manifest(root,creation=True))
    for entry in proof["font_states"][::2]:
        key={k:entry[k] for k in ("screen","x","y","kind")}
        r["font_changes"].append(dict(**key,method="new_native_object",writer="reference_properties",
             requested=entry["actual"],selected=entry["actual"],before_save_states=[
             f for f in proof["font_states"] if f["kind"]==key["kind"]]))
    r["isolation"]["monitor"]=dict(window_guard_verified=True,job_drained=True,launcher_started=True,
        first_anomaly=None,coverage="no_input_observed",input_samples=7)
    return p,file,r,rows


class Controls(TestCase):
    @patch.object(controls,"VERIFIED_KINDS",())
    def test_pending_controls_are_not_native_success(self):
        p,file,r,rows=fixture(self)
        _,_,review,errors=engineering_preflight(p)
        self.assertFalse(errors)
        self.assertEqual(len(review["reference_controls"]),3)
        self.assertEqual([e["reason"] for e in native_constraints(p)],[controls.PENDING]*3)
        self.assertTrue(b.needs_private_clipboard(p))
        proof=rc.review(p,seal(file,r))
        self.assertTrue(proof["consistent"] and proof["checks_clean"])
        self.assertFalse(proof["delivery_ready"] or proof["editor_started"])
        self.assertEqual(proof["font_records"],6)
        self.assertEqual(proof["bindings"],3)
        self.assertEqual(proof["font_families"],{"UD明朝":2,"UDP明朝":4})

    @patch.object(controls,"VERIFIED_KINDS",())
    def test_declared_fields_required(self):
        p,_,_,_=fixture(self)
        for n,kw in [(0,dict(action=None)),(0,dict(action="置位")),(0,dict(lamp_device="X0")),
                     (0,dict(action_level=1)),(1,dict(font="UD黑体")),(1,dict(width=None,height=None)),
                     (1,dict(device="M8200")),(0,dict(device="D32"))]:
            q=p.model_copy(deep=True)
            page=q.pages[-1]
            page.items[n]=page.items[n].model_copy(update=kw)
            with self.subTest(kw=kw):
                self.assertTrue(engineering_preflight(q)[-1])
                self.assertEqual(native_constraints(q)[n+1]["reason"],"unsupported_empty_page_control")
        q=p.model_copy(deep=True)
        q.empty_template=b.EmptyTemplate(path="none",sha256="2"*64)
        q.page_creation=None
        self.assertTrue(all(i["reason"]=="unsupported_empty_page_control" for i in native_constraints(q)))

    def test_readback_and_compare_reject_drift(self):
        p,_,_,base=fixture(self)
        self.assertEqual(set(compare_rows(p,base)["counts"]),{"matched"})
        for n,key,val in [(0,"常数","9"),(0,"动作设置","字设置 D72 + 9"),(0,"数据格式","位"),
                          (1,"显示/隐藏控制触发","ON中显示"),(1,"显示/动作触发类型","OFF中"),
                          (1,"指示灯功能软元件","M73"),(1,"显示/动作触发软元件","M72"),
                          (1,"动作设置","置位 M71"),(2,"指示灯功能软元件","M75"),
                          (2,"显示/隐藏","有"),(2,"监视软元件","M72"),(2,"宽度","33"),
                          (0,"OFF=ON","无"),(1,"子记录",[]),(2,"偏置功能","有")]:
            with self.subTest(n=n,key=key):
                rows=copy.deepcopy(base)
                rows[n]["fields"][key]=val
                self.assertIn("mismatch",compare_rows(p,rows)["counts"])
                with self.assertRaises(ValueError):b.verify(p,rows)
        for n in range(3):
            for k,v in (("字体","UD黑体"),("种类","条件 OFF"),("文本(中)","外来"),("动作设置","置位 M8")):
                rows=copy.deepcopy(base)
                rows[n]["fields"]["子记录"][0][k]=v
                self.assertIn("mismatch",compare_rows(p,rows)["counts"])
                with self.assertRaises(ValueError):b.verify(p,rows)

    def test_resealed_monitor_or_missing_font_change(self):
        p,file,r,_=fixture(self)
        with patch.dict(r["isolation"]["monitor"],first_anomaly={"reason":"unattributed_change"}):
            with self.assertRaises(ValueError):rc.review(p,seal(file,r))
        r["font_changes"].pop()
        with self.assertRaises(ValueError):rc.review(p,seal(file,r))

    def test_compare_both_stages_and_missing_columns(self):
        p,file,_,_=fixture(self)
        before=file.parent/"before_save.csv"
        after=file.parent/"objects.csv"
        with self.assertRaises(ValueError):rc.compare_stages(p,spec(before),spec(before))
        tab=rc.load_export(before)
        stale=spec(before)
        tab[7][tab[4].index("显示/动作触发类型")]="OFF中"
        write_table(before,tab)
        with self.assertRaises(ValueError):rc.compare_stages(p,stale,spec(after))
        proof=rc.compare_stages(p,spec(before),spec(after))
        self.assertFalse(proof["consistent"] or proof["before_save"]["fields_match"])
        self.assertTrue(proof["after_reopen"]["fields_match"])
        self.assertEqual(proof["before_save"]["differences"][0]["field"],"显示/动作触发类型")
        tab[4][tab[4].index("常数")]="未知字段"
        write_table(before,tab)
        with self.assertRaises(ValueError):rc.compare_stages(p,spec(before),spec(after))


class Route(IsolatedAsyncioTestCase):
    @patch.object(controls,"VERIFIED_KINDS",())
    async def test_worker_and_mcp_do_not_dispatch_or_offer_execution(self):
        p,file,_,_=fixture(self)
        fn=server.app._tool_manager.get_tool("gt_build").fn
        before=spec(file.parent/"before_save.csv")
        after=spec(file.parent/"objects.csv")
        with patch.object(bg,"session_readiness",return_value=True),patch.object(bg,"offline_only",return_value=False), \
                patch("gt_build_jobs.run") as run,patch.object(bg,"_workspace") as workspace:
            answer=await fn(plan=p)
            self.assertTrue(answer["ready"])
            self.assertFalse(answer["executable"] or answer["execution_conditions"]["path_available"])
            self.assertNotIn("next_args",answer)
            self.assertEqual(answer["native_limit_counts"],{controls.PENDING:3})
            submit=await fn(plan=p,dry_run=False,output="unused")
            self.assertFalse(submit["dispatched"] or submit["ok"])
            with self.assertRaises(ValueError):await bg._execute("gt_build",dict(plan=p),None,None,None,None)
            for bad in [dict(before_save_export=before),dict(before_save_export=before,object_export=before),
                        dict(before_save_export=before,object_export=after,dry_run=False),
                        dict(before_save_export=before,object_export=after,evidence_receipt=before)]:
                self.assertFalse((await fn(plan=p,**bad))["ok"])
            both=await fn(plan=p,before_save_export=before,object_export=after)
            self.assertTrue(both["stage_exports_consistent"] and both["execution_conditions"]["review_only"])
            self.assertFalse(both["executable"] or both["delivery_ready"])
            run.assert_not_called()
            workspace.assert_not_called()
