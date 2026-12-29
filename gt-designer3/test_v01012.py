"""GOT3000 direct property writes, declaration and two-stage proof."""
from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import Mock,patch
import gt_reference_controls as controls
from gt_contracts import native_constraints
from gt_recheck import review
from test_v0103 import fixture,seal


class ReferenceControls(TestCase):
    def setUp(self):
        self.grid=Mock()
        self.cells={}
        self.grid.value.side_effect=self.cells.__getitem__
        def change(n,label,initial,value,**kwargs):
            self.assertEqual(self.cells[n],(label,initial))
            self.cells[n]=(label,value)
        self.grid.choose.side_effect=self.grid.edit.side_effect=change

    def test_word_address_and_value(self):
        i=fixture(self)[0].pages[0].items[0]
        self.cells.update({2:("软元件...",""),3:("数据格式","有符号BIN16"),6:("设置值: 常数","有"),7:("常数","0")})
        self.assertEqual(controls.write_fields(self.grid,i),18)
        self.assertEqual((self.cells[2][1],self.cells[7][1]),("D72","8"))
        with self.assertRaises(ValueError):controls.write_fields(self.grid,i)

    def test_bit_request_separate_from_feedback(self):
        i=fixture(self)[0].pages[1].items[0]
        self.cells.update({2:("软元件...",""),3:("动作设置","点动"),4:("指示灯功能","按键触摸状态"),
                           6:("指示灯功能:软元件...","")})
        self.assertEqual(controls.write_fields(self.grid,i),9)
        self.assertEqual((self.cells[2][1],self.cells[6][1]),("M71","M72"))
        with self.assertRaises(ValueError):controls.write_fields(self.grid,i)

    def test_lamp_cannot_replace_existing_binding(self):
        i=fixture(self)[0].pages[1].items[1]
        self.cells.update({2:("指示灯种类","位"),3:("软元件...","M30")})
        with self.assertRaises(ValueError):controls.write_fields(self.grid,i)
        self.grid.edit.assert_not_called()
        self.cells[3]=("软元件...","")
        self.assertEqual(controls.write_fields(self.grid,i),7)
        self.assertEqual(self.cells[3][1],"M75")

    def test_independent_dispatch(self):
        p=fixture(self)[0]
        with patch.object(controls,"VERIFIED_KINDS",("位指示灯",)):
            self.assertEqual([v["kind"] for v in native_constraints(p)],["字开关","位开关"])
            self.assertEqual(controls.capability()["pending_kinds"],["字开关","位开关"])
            self.assertEqual([v["writer_available"] for v in controls.declaration(p)],[False,False,True])
            p.pages[1].items[1].device="X1"
            self.assertEqual(native_constraints(p)[2]["reason"],"unsupported_empty_page_control")

    def test_remapped_receipt_still_rechecks_state_fields(self):
        p,file,r,_=fixture(self)
        for change in r["font_changes"]:
            change.update(writer="reference_grid",initial_box=[change["x"],change["y"],80,80])
        self.assertEqual(review(p,seal(file,r))["writers"],{"reference_grid":3})
        with patch.dict(r["font_changes"][0],initial_box=[0,0,80,80]):
            with self.assertRaises(ValueError):review(p,seal(file,r))
        r["font_changes"][1]["before_save_states"][1]["actual"]="UD黑体"
        with self.assertRaises(ValueError):review(p,seal(file,r))

    def test_ambiguous_conditions_rejected(self):
        rows=[("动作条件",""),("触发类型","通常"),("触发类型","ON中")]
        with self.assertRaises(ValueError):controls._unique(rows,("触发类型",),0)

    def test_visibility_and_permission_are_not_interchanged(self):
        i=fixture(self)[0].pages[1].items[0]
        rows=[("公共信息",""),("动作条件",""),("控制显示/隐藏","无"),("触发类型","通常")]
        self.grid.rows.side_effect=lambda:list(rows)
        self.grid.value.side_effect=rows.__getitem__
        def choose(n,key,old,new):
            self.assertEqual(rows[n],(key,old))
            rows[n]=(key,new)
            if key=="控制显示/隐藏":
                rows[n+1:n+1]=[("控制显示/隐藏:控制触发","ON中显示"),("控制显示/隐藏:软元件...","")]
            if key=="触发类型":
                rows.insert(n+1,("触发类型:软元件...",""))
        self.grid.choose.side_effect=self.grid.edit.side_effect=choose
        controls.conditions(self.grid,i)
        self.assertEqual(rows[3:], [("控制显示/隐藏:控制触发","OFF中显示"),("控制显示/隐藏:软元件...","M74"),
                                   ("触发类型","ON中"),("触发类型:软元件...","M73")])

    def test_vendor_padded_io_retains_raw_values_and_radix(self):
        from gt_contracts import compare_rows
        from test_v0995 import plan
        def result(want,actual,plc="iQ-F"):
            p=plan(dict(kind="位指示灯",device=want,x=10,y=40))
            p.plc=plc
            row=dict(row=6,id="10000",kind="位指示灯",screen="B-1",
                     fields={"X坐标":"10","Y坐标":"40","监视软元件":actual,"字体":"UDP明朝"})
            return next(z for z in compare_rows(p,[row])["checks"] if z["field"]=="device")
        x=result("X10","X0010")
        self.assertEqual((x["expected"],x["actual"],x["status"],x["radix"]),("X10","X0010","matched",8))
        self.assertEqual(result("Y1A","Y001A","iQ-R")["radix"],16)
        for a,b in [("X10","X0011"),("X10","Y0010"),("X10","X0008"),("X8","X0008"),("M10","M0010")]:
            self.assertEqual(result(a,b)["status"],"mismatch")


class Routing(IsolatedAsyncioTestCase):
    async def test_current_build_consistent_across_capabilities_tools_and_validation(self):
        import server,gt_background,gt_builder
        from test_v0100 import paired
        from test_v0108 import independent
        cap=gt_builder.capabilities({"3000":"1.411.0.0"})["3000"]["engineering"]
        pages=cap["page_creation"]
        self.assertIn("wizard_native",cap["evidence_origins"])
        build=server.app._tool_manager.get_tool("gt_build").fn
        with patch.object(gt_background,"session_readiness",return_value=True), \
             patch.object(gt_background,"offline_only",return_value=False),patch.object(gt_background,"execute") as run:
            for p in (paired(self),independent(self),fixture(self)[0]):
                limits=native_constraints(p)
                result=await build(plan=p,dry_run=True)
                self.assertTrue(result["ready"])
                self.assertEqual(result["executable"],not limits)
                self.assertEqual("next_args" in result,not limits)
                self.assertEqual(result["native_limits"],limits)
                self.assertEqual(sum(e["reason"]=="native_window_pending" for e in limits),
                    sum(q.screen.startswith("W-") and [q.width,q.height] not in pages["native"]["verified_sizes"]
                        for q in p.pages) if p.page_creation.method=="native" else 0)
                self.assertEqual(sum(e["reason"]=="reference_switch_pending_native" for e in limits),
                    sum(i.kind=="画面切换开关" and i.target[0] not in pages["reference_switch"]["verified_targets"]
                        for q in p.pages for i in q.items))
                self.assertEqual(sum(e["reason"]==controls.PENDING for e in limits),
                    sum(i.kind in pages["reference_controls"]["pending_kinds"] for q in p.pages for i in q.items))
            run.assert_not_called()
