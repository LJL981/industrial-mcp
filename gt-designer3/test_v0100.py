"""No editor actions. Synthetic wizard evidence, selection and dispatch tests."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
import copy

import gt_background as bg
import gt_builder as b
import gt_page_creation as create
import gt_recheck as review
import server
from gt_context import digest
from gt_contracts import native_constraints,engineering_preflight
from test_v0995 import txt,plan
from test_v0996 import switch
from test_v0999 import make,seal,write_table


def basic():
    p=plan(switch(target="B-10"),pages=[dict(screen="B-10",title="操作",items=[txt()])])
    p.page_creation=create.PageCreation(method="reference")
    return p


def paired(test):
    p=basic()
    d=TemporaryDirectory()
    test.addCleanup(d.cleanup)
    path=Path(d.name).resolve()/"blank.GTY"
    path.write_bytes(b"mock window file")
    p.page_creation.window_source=create.EmptyTemplate(path=str(path),sha256=digest(path))
    p.pages[1].items=[b.Item(**switch(target="W-101"))]
    p.pages.append(b.Page(screen="W-101",title="窗口",width=1280,height=800,items=[txt()]))
    return p


class Scope(TestCase):
    @patch.object(create,"SWITCH_TARGETS",())
    def test_opt_in_only(self):
        p=basic()
        self.assertEqual(b.validate(p)["screens"],2)
        self.assertEqual([a["reason"] for a in native_constraints(p)],[create.SWITCH_PENDING])
        self.assertTrue(b.requires_fresh_build(p) and b.needs_private_clipboard(p))
        p.page_creation=None
        self.assertEqual({x["reason"] for x in native_constraints(p)},{"basic_page_confirmation","switch_text_tab"})

    @patch.object(create,"SWITCH_TARGETS",())
    def test_window_source_required_and_pinned(self):
        p=paired(self)
        b.compile_plan(p)
        self.assertEqual([a["reason"] for a in native_constraints(p)],[create.SWITCH_PENDING]*2)
        source=p.page_creation.window_source
        p.page_creation.window_source=None
        with self.assertRaisesRegex(ValueError,"window_source"):
            b.compile_plan(p)
        p.page_creation.window_source=source
        Path(source.path).write_bytes(b"different")
        self.assertTrue(engineering_preflight(p)[-1])
        with self.assertRaisesRegex(ValueError,"SHA256"):
            b.compile_plan(p)

    def test_invalid_combinations(self):
        p=paired(self)
        for extra in (dict(checkpoint_pages=1),dict(native_copy=True),dict(plc="MX"),
                      dict(model="GT37**-X",width=1024,height=768),
                      dict(empty_template=p.page_creation.window_source),dict(pages=p.pages[:2]),
                      dict(edits=[dict(op="rename",screen="B-1",title="标题")])):
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                b.compile_plan(b.Plan(**dict(p.model_dump(),**extra)))
        for extra in (dict(width=1024),dict(height=768),dict(title=" 前空格"),dict(title="𠀀")):
            q=p.model_copy(deep=True)
            q.pages[-1]=q.pages[-1].model_copy(update=extra)
            with self.assertRaises(ValueError):
                b.compile_plan(q)

    @patch.object(create,"SWITCH_TARGETS",())
    def test_no_unverified_control_or_fallback(self):
        p=basic()
        for item in [dict(kind="位开关",device="M1"),dict(kind="数值输入",font="UDP明朝",device="D3"),
                     dict(kind="画面切换开关",target="W-2"),dict(kind="文本",text="测试",font="UD黑体")]:
            p.pages[1].items=[b.Item(x=8,y=8,**item)]
            self.assertTrue(engineering_preflight(p)[-1])
        p.pages[1].items=[b.Item(x=x,y=10,kind="位指示灯",device="M1") for x in (8,120)]
        limits=native_constraints(p)
        self.assertEqual(limits[-1]["reason"],create.SWITCH_PENDING)
        limits=limits[:-1]
        self.assertEqual([i["x"] for i in limits],[8,120])
        self.assertTrue(all(i["reason"]=="unsupported_empty_page_control" for i in limits))

    def test_selection_is_unique_and_exclusive(self):
        t={1:(0,"Empty",0x3000),2:(1,"基本画面",0x2000),3:(2,"B-1",0x2000),4:(1,"其他",0x1000)}
        self.assertEqual(create._selection(t,"Empty","B-1",True),3)
        blank={k:(v[0],v[1],0x1000) for k,v in t.items()}
        self.assertEqual(create._selection(blank,"Empty","B-1",False),3)
        for key,change in [(4,(1,"其他",0x2000)),(3,(2,"B-1",0x3000)),(3,(2,"B-10",0x2000)),
                           (5,(2,"B-1",0x1000)),(2,(1,"窗口画面",0x2000)),(6,(3,"关联",0x1000))]:
            with self.assertRaises(ValueError):
                create._selection({**t,key:change},"Empty","B-1",True)
        with self.assertRaises(ValueError):
            create._selection(t,"Empty","B-1",False)

    def test_no_overwrite(self):
        for n in ("1","0","02","9 ","-2","11111","２"):
            with self.assertRaises(ValueError):
                create._vacant("B",n,{"B-1"})
        self.assertEqual(create._vacant("W","1",{"B-1"}),"W-1")

    def test_old_receipt_without_optional_field(self):
        p,file,r=make(self)
        del r["plan"]["page_creation"]
        self.assertTrue(review.review(p,seal(file,r))["consistent"])


    def test_action_and_destination_must_agree(self):
        from gt_contracts import compare_rows
        p=paired(self)
        rows=[]
        label={"字体":"UDP明朝","文本(中)":"首页"}
        for page,kind,num,action in (("B-1","基本","10","画面切换10  基本"),("B-10","重叠窗口1","101","画面切换101 重叠1")):
            fields=dict(label,种类="画面切换开关 [条件 OFF]",切换目标指定="固定值",切换画面种类=kind,
                        画面编号=num,动作设置=action,X坐标="80",Y坐标="46",宽度="80",高度="80",
                        子记录=[dict(label,种类="条件 ON")])
            fields["OFF=ON"]="有"
            rows.append(dict(screen=page,row=6,id="1",kind="画面切换开关",fields=fields,action=action))
        rows.append(dict(screen="W-101",row=10,id="1",kind="文本",fields={
            "字体":"UDP明朝","文本(中)":"文字","X坐标":"10","Y坐标":"12","宽度":"60","高度":"30"}))
        self.assertEqual(b.verify(p,rows)["font_records"],5)
        self.assertEqual(set(compare_rows(p,rows)["counts"]),{"matched"})
        for bad in ("画面切换1 重叠1","画面切换101 基本","画面切换101 重叠1 其他",""):
            with patch.dict(rows[1]["fields"],动作设置=bad),self.assertRaisesRegex(ValueError,"切换动作"):
                self.assertEqual(compare_rows(p,rows)["counts"].get("mismatch" if bad else "unknown"),1)
                b.verify(p,rows)

    def test_fixed_window_number_is_committed_via_grid(self):
        from unittest.mock import Mock
        from gt_formats import window_target
        w=Mock(series=3000)
        i=b.Item(**switch(target="W-101"))
        box=(80,46,240,80)
        with patch("layout_gt.require_private"), patch("gt_formats.Grid") as cls, \
             patch("gt_formats.time.sleep"),patch("layout_gt.geometry",return_value=box),patch("gt_patch.esc"):
            grid=cls.return_value
            grid.value.side_effect={2:("切换画面种类","重叠窗口1"),3:("切换目标指定","固定值")}.__getitem__
            window_target(w,i,box)
            grid.edit.assert_called_once_with(4,"画面编号","1","101",digits=True)
            grid.edit.reset_mock()
            grid.value.side_effect=lambda _: ("切换画面种类","基本")
            with self.assertRaises(ValueError):
                window_target(w,i,box)
            grid.edit.assert_not_called()

    def test_previous_text_selection_cannot_trigger_cut(self):
        from unittest.mock import Mock
        w=Mock(screen="B-1")
        p=plan(txt())
        stale=["1144","131","60","30"]
        expected=["10","12","124","30"]
        final=["10","12","60","30"]
        with patch("layout_gt.require_private"),patch("layout_gt.geometry",
                side_effect=[stale,expected,stale,expected,expected,final,final]) as read, \
                patch("gt_patch.grab") as grab,patch("gt_patch.paste") as paste, \
                patch.object(b,"gty_text_payload",return_value=(b"fixture",(10,12,60,30))):
            def cut(*args,**kwargs):
                self.assertEqual(read.call_count,5)
                return b"fixture"
            grab.side_effect=cut
            b.write_native_text(w,p.pages[0].items[0],p)
            grab.assert_called_once()
            paste.assert_called_once()
        with patch("layout_gt.require_private"),patch("layout_gt.geometry",return_value=stale), \
                patch("gt_batch.time.monotonic",side_effect=[0,3]),patch("gt_patch.grab") as grab:
            with self.assertRaisesRegex(ValueError,"新文本.*1144"):
                b.write_native_text(w,p.pages[0].items[0],p)
            grab.assert_not_called()


def example(test,window=True):
    from gt_migration import evidence
    from gt_acceptance import evaluate
    p,file,r=make(test)
    external=p.empty_template if window else None
    p.empty_template=None
    p.page_creation=create.PageCreation(method="reference",window_source=external)
    dest="W-101" if window else "B-10"
    p.pages.append(b.Page(screen=dest,title="测试",width=1280 if window else None,
                          height=800 if window else None,items=[txt()]))
    p=b.compile_plan(p)
    root=file.parent
    table=review.load_export(root/"objects.csv")
    table.append([table[-1][0],dest,*table[-1][2:]])
    for name in ("objects.csv","before_save.csv"):
        write_table(root/name,table)
    tab=[["搜索一览表"],["搜索对象:"],["搜索范围:全部画面"],[],
         "种类 画面 画面组 标题 详细说明 安全 画面设计的个别设置 指定背景色 背景色".split(),
         ["基本画面","B-1","未分类","","","0","无","",""],
         ["窗口画面" if window else "基本画面",dest,"未分类","测试","","0","无","",""]]
    for name in ("screens.csv","created_screens.csv"):
        write_table(root/name,tab)
    rows=review._objects(root/"objects.csv")
    proof=b.verify(p,rows)
    states=evidence(rows)
    states.update(groups=[])
    r["communication"]["wizard_verified"]=True
    r.update(evaluate(p,rows,dict(errors=0,warnings=0),r["communication"],states))
    r.update(proof,plan=p.model_dump(),build_origin="wizard_reference",created_pages=True,screens=2,objects=2,
             window_sizes={dest:[1280,800]} if window else {},evidence=states,fonts_by_family=states["fonts_by_family"],
             external_window_source=window,evidence_sha256=review.manifest(root,creation=True))
    for key in ("template_checked","template_check","source_unchanged"):
        del r[key]
    r["cold_inventory"].update(pages={"B-1":"",dest:"测试"},window_sizes=r["window_sizes"])
    source=dict(**{**r["cold_inventory"],"pages":{"B-1":"","W-1":""},"window_sizes":{"W-1":[1280,800]}},
                sha256=external.sha256,initial_objects=0,plc=b.PLC[p.plc],interface="以太网") if window else None
    added=dict(source=dest[0]+"-1",source_sha256=external.sha256 if window else "b"*64,
               imported="W-1" if window else "B-2",screen=dest,title="测试")
    r["creation_check"]=dict(**copy.deepcopy(r["cold_inventory"]),wizard_pages={"B-1":""},
        wizard_objects=0,initial_objects=0,wizard_sha256="b"*64,window_source=source,
        added=[added],related_data=False)
    return p,file,r


class Evidence(TestCase):
    def test_screen_defaults_and_export_scope(self):
        _,file,_=example(self)
        raw=review.load_export(file.parent/"screens.csv")
        self.assertEqual(create._plain_screens(raw),{"B-1":"","W-101":"测试"})
        for index,bad in [(2,"分组"),(4,"说明"),(5,"1"),(6,"有"),(7,"是"),(8,"#00FF00")]:
            table=copy.deepcopy(raw)
            table[-1][index]=bad
            with self.assertRaises(ValueError):
                create._plain_screens(table)
        with self.assertRaises(ValueError):
            create._plain_screens([*raw[:1],["搜索对象:筛选"],*raw[2:]])

    def test_created_and_relocated(self):
        for window in (False,True):
            p,file,r=example(self,window)
            if window:
                src=p.page_creation.window_source
                other=file.parent/"moved.GTY"
                other.write_bytes(Path(src.path).read_bytes())
                src.path=str(other)
            result=review.review(p,seal(file,r))
            self.assertTrue(result["consistent"] and result["created_pages"])
            self.assertFalse(result["delivery_ready"] or result["editor_started"])
            self.assertEqual(result["external_window_source"],window)

    def test_reject_changed_provenance(self):
        p,file,r=example(self)
        for key,value in [("related_data",True),("added",[]),("initial_objects",1),("wizard_objects",False),
                          ("tree_verified",False),("active_pages_verified",False),("wizard_pages",{}),
                          ("window_source",None),("window_sizes",{}),("wizard_sha256","x")]:
            with self.subTest(key=key),patch.dict(r["creation_check"],{key:value}),self.assertRaises(ValueError):
                review.review(p,seal(file,r))
        for key,value in [("imported","B-1"),("imported","W-0"),("source","B-1"),("screen","W-2"),
                          ("title","错误标题"),("source_sha256","f"*64)]:
            with self.subTest(key=key),patch.dict(r["creation_check"]["added"][0],{key:value}),self.assertRaises(ValueError):
                review.review(p,seal(file,r))
        for key,value in [("sha256","a"*64),("initial_objects",3),("interface","串口"),("pages",{}),("window_sizes",{})]:
            with self.subTest(key=key),patch.dict(r["creation_check"]["window_source"],{key:value}),self.assertRaises(ValueError):
                review.review(p,seal(file,r))

    def test_changed_created_screens_with_fresh_hash(self):
        p,file,r=example(self)
        created=file.parent/"created_screens.csv"
        rows=review.load_export(created)
        rows[-1][1]="W-102"
        write_table(created,rows)
        r["evidence_sha256"]=review.manifest(file.parent,creation=True)
        with self.assertRaises(ValueError):
            review.review(p,seal(file,r))

    def test_collision_even_with_changed_receipt_hash(self):
        p,file,r=example(self,False)
        r["creation_check"]["added"][0]["imported"]="B-1"
        with self.assertRaisesRegex(ValueError,"禁止覆盖"):
            review.review(p,seal(file,r))


class Route(IsolatedAsyncioTestCase):
    @patch.object(create,"SWITCH_TARGETS",())
    async def test_public_and_worker_boundaries(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        p=paired(self)
        with patch.object(bg,"session_readiness",return_value=True),patch.object(bg,"offline_only",return_value=False), \
                patch("gt_build_jobs.run") as run,patch.object(bg,"_workspace") as workspace:
            for dry in (True,False):
                gate=await build(plan=p,dry_run=dry)
                self.assertFalse(gate["executable"])
                self.assertNotIn("next_args",gate)
                self.assertEqual(gate["native_limit_counts"],{create.SWITCH_PENDING:2})
            with self.assertRaisesRegex(ValueError,create.SWITCH_PENDING):
                await bg._execute("gt_build",dict(plan=p),None,None,None,None)
            for page in p.pages:
                page.items=[b.Item(**txt())]
            pre=await build(plan=p)
            self.assertTrue(pre["executable"] and pre["external_window_source"])
            self.assertFalse(pre["created_pages"])
            self.assertEqual(pre["planned_additions"],["B-10","W-101"])
            self.assertEqual(pre["next_args"]["plan"]["page_creation"],p.page_creation.model_dump())
            for kw in (dict(resume=True),dict(seed="other")):
                with self.assertRaises(ValueError):
                    await bg._execute("gt_build",dict(plan=p,**kw),None,None,None,None)
            blocked=await build(plan=p,dry_run=False,output="new",resume=True)
            self.assertFalse(blocked["ok"])
            Path(p.page_creation.window_source.path).write_bytes(b"changed")
            refused=await build(plan=p,dry_run=False,output="new")
            self.assertFalse(refused["ok"] or refused["dispatched"])
            run.assert_not_called()
            workspace.assert_not_called()

    async def test_evidence_never_dispatches(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        p,file,r=example(self)
        with patch("gt_build_jobs.run") as run:
            answer=await build(plan=p,evidence_receipt=seal(file,r))
            self.assertTrue(answer["created_pages"] and answer["consistent"] and answer["checks_clean"])
            self.assertFalse(answer["delivery_ready"] or answer["dispatched"])
            self.assertNotIn("next_args",answer)
            run.assert_not_called()
