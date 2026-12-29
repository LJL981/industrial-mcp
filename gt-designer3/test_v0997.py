"""Offline contracts for explicit GTY empty-page sources. No editor or vendor data."""
import hashlib
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch, Mock

import gt_background as bg
import gt_blank
import gt_builder as b
import gt_build_jobs as jobs
import gt_fresh as fresh
import gt_response
import server
from gt_contracts import engineering_preflight, native_constraints, compare_rows, ObjectExport
from test_v0995 import plan, value, txt
from test_v0996 import blank, switch


def fixture(test):
    tmp = TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    file = Path(tmp.name).resolve() / "template.GTY"
    file.write_bytes(b"fixture")
    p = plan(switch(target="W-101"),pages=[dict(screen="W-101", title="参数",
             width=600,height=400,items=[txt(),value("字符串显示",font="UD明朝")])])
    p.empty_template = gt_blank.EmptyTemplate(path=str(file),
                          sha256=hashlib.sha256(file.read_bytes()).hexdigest())
    return file,p


def place(raw, offset, screen, title, tag="272"):
    index = offset + 8
    text = title.encode("utf-16le")
    struct.pack_into("<I",raw,offset,int(screen[2:]))
    raw[index-1] = len(text)//2
    struct.pack_into("<I",raw,index,int(screen.startswith("W-")))
    raw[index+16:index+22] = tag.encode("utf-16le")
    raw[index:index] = text
    return bytes(raw)


class Sources(TestCase):
    def test_template_identity(self):
        file,p = fixture(self)
        self.assertEqual(gt_blank.read(p.empty_template),b"fixture")
        self.assertTrue(b.needs_private_clipboard(b.compile_plan(p)))
        self.assertFalse(native_constraints(p))
        self.assertFalse(engineering_preflight(p)[-1])
        for path in ("missing.GTY",r"\\host\path\file.GTY",str(file)+":other.gty",
                     str(file.with_suffix(".GTX")),str(file.parent/".."/file.name)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                gt_blank.read(p.empty_template.model_copy(update={"path":path}))
        for data in (b"different",b""):
            file.write_bytes(data)
            self.assertTrue(engineering_preflight(p)[-1])
            with self.assertRaises(ValueError):
                b.compile_plan(p)

    def test_reject_unsupported_variants_without_fallback(self):
        _,p = fixture(self)
        for fields in (dict(native_copy=True),dict(checkpoint_pages=1),dict(plc="MX"),
                       dict(pages=[]),dict(got_ip="192.168.1.2"),
                       dict(edits=[dict(op="rename",screen="B-1",title="变更")])):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                b.compile_plan(b.Plan(**dict(p.model_dump(),**fields)))
        for item in (dict(kind="位指示灯",x=40,y=20,device="M1"),
                     switch(target="W-102"),value(font="UDP明朝"),value(font="UD明朝",number_spec={"format":"REAL"}),
                     value(font="UD明朝",device="GD10")):
            q = p.model_copy(deep=True)
            q.pages[0].items=[b.Item(**item)]
            self.assertTrue(engineering_preflight(q)[-1])
        p.empty_template=None
        self.assertEqual({x["reason"] for x in native_constraints(p)},{"switch_text_tab","text_payload_basic_only","window_page_confirmation"})

    def test_default_extent_and_window_dimensions(self):
        _,p = fixture(self)
        q = p.pages[1]
        q.items[-1].x = 361
        with self.assertRaisesRegex(ValueError,"默认尺寸越界"):
            b.compile_plan(p)
        q.items[-1].x = 360
        b.compile_plan(p)
        q.width = q.height = None
        with self.assertRaisesRegex(ValueError,"明确指定"):
            b.compile_plan(p)

    def test_complete_screen_table_required(self):
        _,p = fixture(self)
        head = [[],[],["搜索范围:全部画面"],[],["种类","标题","画面"]]
        base = ["基本画面","","B-1"]
        window = ["窗口画面","参数","W-101"]
        self.assertEqual(gt_blank.check_screens(p,head+[window,base]),{"W-101":"参数","B-1":""})
        for rows in ([base],[base,window,window],[base,window,["基本画面","","B-3"]],
                     [base,["基本画面","参数","W-101"]],[base,["窗口画面","","W-101"]],
                     [base,window,["移动画面","参数","M-1"]],[base,["窗口画面","参数"]]):
            with self.assertRaises(ValueError):
                gt_blank.check_screens(p,head+rows)
        with self.assertRaises(ValueError):
            gt_blank.check_screens(p,[[],[],[],[],["种类","画面","画面"],base,window])

    def test_reject_nonempty_before_drawing(self):
        import layout_gt as gt
        file,p = fixture(self)
        new = file.with_name("temporary.GTY")
        with patch.object(gt,"require_private"), patch.object(gt,"open_private"), \
             patch("gt_blank.inventory",return_value={}), \
             patch("gt_blank.zero_objects",side_effect=ValueError("模板已有对象")), \
             patch("gt_native87.communication") as comm, patch.object(b,"draw") as draw:
            with self.assertRaisesRegex(ValueError,"模板已有对象"):
                gt_blank.start(p,new)
            self.assertEqual(file.read_bytes(),new.read_bytes())
            comm.assert_not_called()
            draw.assert_not_called()

    def test_template_default_format_and_surplus_objects(self):
        _,p=fixture(self)
        p.pages=p.pages[1:]
        p.pages[0].items=p.pages[0].items[-1:]
        fields={"监视软元件":"D20","字体":"UD明朝","数据格式":"无符号BIN16",
                "X坐标":"30","Y坐标":"50","宽度":"240","高度":"80"}
        rows=[dict(screen="W-101",row=6,id="10000",kind="字符串显示",fields=fields,action="",devices=["D20"])]
        self.assertEqual(b.verify(p,rows)["font_records"],1)
        self.assertEqual(set(compare_rows(p,rows)["counts"]),{"matched"})
        for key,bad in (("数据格式","有符号BIN16"),("宽度","220")):
            with patch.dict(fields,{key:bad}):
                with self.assertRaises(ValueError):
                    b.verify(p,rows)
                self.assertEqual(compare_rows(p,rows)["counts"]["mismatch"],1)
        self.assertEqual(compare_rows(p,rows+[dict(rows[0],screen="B-9")])["counts"]["mismatch"],1)

    def test_zero_count_needs_unfiltered_refresh(self):
        import layout_gt as gt
        w = SimpleNamespace(h=1,pid=2,guard=Mock())
        cp = {k:k for k in (1003,1004,1008,1012)}
        values = {24998:"MCP_All",1003:"",1008:"0",1012:"全部画面"}
        with patch.object(gt,"browser_controls",return_value=cp), patch.object(gt,"shown",return_value=True), \
             patch.object(gt,"check_editor_window"), patch.object(gt,"profile",return_value="original") as profile, \
             patch.object(gt,"readtext",side_effect=values.get),patch.object(gt,"gui") as gui:
            gui.GetDlgItem.return_value=24998
            gui.IsWindowEnabled.return_value=True
            gui.SendMessageTimeout.return_value=(1,0)
            self.assertEqual(gt_blank.zero_objects(w),0)
            for key,val in ((1008,"3"),(1012,"当前画面"),(1003,"文本"),(24998,"other")):
                with patch.dict(values,{key:val}), self.assertRaises(ValueError):
                    gt_blank.zero_objects(w)
                profile.assert_called_with(w,cp,"original",batch=True)
            gui.SendMessageTimeout.return_value=(0,0)
            with self.assertRaises(ValueError):
                gt_blank.zero_objects(w)


class PageContext(TestCase):
    def test_title_and_series_on_data_fields(self):
        for kind in fresh._DATA:
            i=b.Item(**value(kind,"D120"))
            raw,box=blank(i)
            numeric=kind.startswith("数值")
            title="中文A"
            data=place(raw,58 if numeric else 586,"W-101",title)
            def apply(screen="W-101",text=title,model="GT37**-X"):
                return fresh.data_payload(data,screen,box,i,"UD明朝","iQ-F",title=text,model=model)
            changed=apply()
            self.assertEqual(struct.unpack_from("<I",changed,359+6 if numeric else 450)[0],1920)
            for kw in (dict(screen="B-101"),dict(screen="W-102"),dict(text="中文B"),
                       dict(model="GT37**-WX"),dict(model="GT37**-FH"),dict(text=None)):
                with self.subTest(kw=kw,kind=kind), self.assertRaises(ValueError):
                    apply(**kw)

    def test_named_basic_and_window_destinations(self):
        targets={"B-10","W-101"}
        for screen,target in [("B-10","W-101"),("W-101","B-10")]:
            i=b.Item(**switch(target=target))
            raw,box=blank(i)
            data=place(raw,57,screen,"参数")
            def apply(src,declared=targets):
                return fresh.switch_payload(src,screen,box,i,"UDP明朝",title="参数",targets=declared,model="GT37**-X")
            changed=apply(data)
            self.assertEqual(struct.unpack_from("<I",changed,379+4)[0],int(target.startswith("W-")))
            # This slot is inactive on overlap switches. Their destination
            # is set through the native property grid and checked in export.
            self.assertEqual(struct.unpack_from("<I",changed,10485+4)[0],
                             int(target[2:]) if target.startswith("B-") else 1)
            self.assertEqual(changed.count(i.text.encode("utf-16le")),2)
            for offset in (379,10473,10485,10489,10493):
                bad=bytearray(data)
                bad[offset+4]^=1
                with self.assertRaises(ValueError):
                    apply(bad)
            with self.assertRaises(ValueError):
                apply(data,{screen})

    def test_verify_both_switch_states_and_window_number(self):
        _,p=fixture(self)
        p.pages[1].items=[]
        label={"字体":"UDP明朝","文本(中)":"首页"}
        on=dict(label,种类="条件 ON")
        fields=dict(label,种类="画面切换开关 [条件 OFF]",切换目标指定="固定值",切换画面种类="重叠窗口1",
                    画面编号="101",X坐标="80",Y坐标="46",宽度="80",高度="80",子记录=[on])
        fields["OFF=ON"]="有"
        rows=[dict(screen="B-1",row=1,id="1",kind="画面切换开关",fields=fields,action="")]
        self.assertEqual(b.verify(p,rows)["font_records"],2)
        self.assertEqual(set(compare_rows(p,rows)["counts"]),{"matched"})
        for change in (dict(画面编号="1"),dict(切换画面种类="基本"),dict(子记录=[]),dict(子记录=[dict(on,字体="UD明朝")])):
            with patch.dict(fields,change):
                with self.assertRaises(ValueError):
                    b.verify(p,rows)
                self.assertIn("mismatch",compare_rows(p,rows)["counts"])


class Routing(IsolatedAsyncioTestCase):
    async def test_screen_export_reports_missing_extra_and_renamed_without_dispatch(self):
        file,p=fixture(self)
        build=server.app._tool_manager.get_tool("gt_build").fn
        screens=file.with_suffix(".csv")
        def export(scope="全部画面"):
            data=f"搜索一览表\n搜索对象:\n搜索范围:{scope}\n\n种类,画面,标题\n基本画面,B-1,首页\n窗口画面,W-2,参数\n"
            screens.write_bytes(data.encode("gb18030"))
            return ObjectExport(path=str(screens),sha256=hashlib.sha256(screens.read_bytes()).hexdigest())
        with patch.object(bg,"session_readiness",return_value=True),patch.object(bg,"offline_only",return_value=False), \
             patch.object(jobs,"run") as run:
            spec=export()
            res=await build(plan=p,screen_export=spec)
            self.assertFalse(res["executable"])
            self.assertNotIn("next_args",res)
            cmp=res["engineering"]["screen_comparison"]
            self.assertFalse(cmp["matched"] or cmp["sizes_verified"] or cmp["object_count_verified"])
            self.assertEqual(cmp["missing"],["W-101"])
            self.assertEqual(cmp["extra"],["W-2"])
            self.assertEqual(cmp["titles"],[dict(screen="B-1",expected="",actual="首页")])
            self.assertFalse((await build(plan=p,dry_run=False,screen_export=spec,output="out"))["ok"])
            self.assertFalse((await build(plan=p,screen_export=export("当前画面")))["ok"])
            self.assertFalse((await build(plan=p,screen_export=spec))["ok"])
            run.assert_not_called()

    async def test_read_only_and_formal_routes(self):
        file,p=fixture(self)
        build=server.app._tool_manager.get_tool("gt_build").fn
        with patch.object(bg,"session_readiness",return_value=True),patch.object(bg,"offline_only",return_value=False), \
             patch.object(jobs,"run") as run:
            pre=await build(plan=p)
            self.assertTrue(pre["ready"] and pre["executable"])
            self.assertEqual(pre["build_origin"],"empty_template")
            self.assertFalse(pre["created_pages"] or pre["template_checked"])
            self.assertIn("zero_objects",pre["pending_checks"])
            self.assertEqual(pre["next_args"]["plan"]["empty_template"],p.empty_template.model_dump())
            with patch("gt_compact.compare_export",return_value={"counts":{"matched":1}}):
                res=await build(plan=p,object_export=ObjectExport(path=str(file),sha256=p.empty_template.sha256))
                self.assertFalse(res["executable"])
                self.assertNotIn("next_args",res)
            rejected=await build(plan=p,dry_run=False,output="new",resume=True)
            self.assertFalse(rejected["ok"])
            self.assertIn("模板不支持恢复",rejected["message"])
            file.write_bytes(b"changed")
            blocked=await build(plan=p,dry_run=False,output="new")
            self.assertFalse(blocked["dispatched"])
            self.assertNotIn("next_args",blocked)
            run.assert_not_called()

    async def test_internal_route_blocks_resume_and_seeds(self):
        _,p=fixture(self)
        with patch("layout_gt.editor") as editor,patch("gt_background._workspace") as workspace:
            with self.assertRaises(ValueError):
                await jobs.run(p,"new","B"+"0"*24,True,None,1)
            for arg in (dict(resume=True),dict(seed="external")):
                with self.assertRaises(ValueError):
                    await bg._execute("gt_build",dict(plan=p,**arg),None,None,None,None)
            editor.assert_not_called()
            workspace.assert_not_called()

    def test_lite_keeps_timing_details(self):
        timing={k:{"calls":1,"padding":"x"*300} for k in ("gt_build","gt_check")}
        data=dict(ok=True,build_capabilities={"3000":{"engineering":"x"*5000}},
                  timing_summary={"calls":2},timings=timing)
        with patch.object(gt_response,"_persist",return_value={"result_file":"local"}):
            _,limited=gt_response.bounded_result(([],data),"lite",{})
        self.assertEqual(limited["timings"],timing)
        self.assertNotIn("timings_count",limited)
