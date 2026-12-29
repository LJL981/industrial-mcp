"""Page walk and additional property snapshots. All window calls are synthetic."""
from contextlib import ExitStack
from types import SimpleNamespace
from unittest import TestCase,IsolatedAsyncioTestCase
from unittest.mock import Mock,patch

from gt_background import IsolationError
from gt_builder import Item
from gt_contracts import engineering_preflight
from gt_property_pass import _walk,cold_pass,describe,verify_log
from test_v0100 import basic


def mixed():
    p=basic()
    labels=p.pages[1].items
    labels.append(Item(kind="字符串显示",device="D40",character_code="Unicode",font="UD明朝",
                       x=100,y=120,width=120,height=24,display_digits=10))
    labels.append(Item(kind="数值输入",font="UD明朝",device="D2",x=300,y=120,width=240,height=48,
                       number_spec=dict(format="REAL",decimals=2,input_configuration="permit_and_notify",
                           completion_source="got_event",enabled_bit="M1",complete_bit="M2")))
    labels.append(labels[1].model_copy(update=dict(x=600,device="D80")))
    return p


def before(page,i):
    info=dict(screen=page.screen,kind=i.kind,x=i.x,y=i.y)
    key="character_before_save" if i.character_code else "input_before_save"
    return dict(info,**{key:dict(info,device=i.device,observation=True)})


class Walk(TestCase):
    def setUp(self):
        self.p=mixed()
        self.page=self.p.pages[1]
        self.w=Mock(h=123,series=3000,screen="B-10")
        self.w.guard.return_value=4
        self.boxes=[(10,12,60,30),(100,120,120,24),(300,120,240,48),(600,120,120,24)]
        self.targets=set(self.boxes[1:])
        self.seq=[0,3,2,1]
        self.seen=[]
        self.keys=[]
        self.now=None
        self.current="B-10:操作"
        def move(w,c,k,s):
            self.assertIs(w,self.w)
            self.assertEqual(c,4)
            self.keys.append(k)
            self.now=self.seq.pop(0) if k==9 else None
        def geometry(_):
            return [""]*4 if self.now is None else list(map(str,self.boxes[self.now]))
        stack=ExitStack()
        self.addCleanup(stack.close)
        for name,value in [
            ("layout_gt.require_private",Mock()),("gt_batch._key",move),
            ("layout_gt.geometry",geometry),("active_gt.current_page",lambda h:self.current),
            ("gt_property_pass.time.sleep",lambda _:None)]:
            stack.enter_context(patch(name,value))
        self.changes=[before(self.page,i) for i in self.page.items[1:]]

    def run_walk(self):
        return _walk(self.w,self.page,set(self.boxes),self.targets)

    def test_out_of_order_single_walk(self):
        self.assertEqual(list(self.run_walk()),[(j,self.boxes[n]) for j,n in [(2,3),(3,2),(4,1)]])
        self.assertEqual(self.keys,[27,9,9,9,9,27])
        self.w.pick.assert_not_called()

    def test_missing_unexpected_repeated_and_changed(self):
        old=self.boxes[3]
        it=self.run_walk()
        self.assertEqual(next(it)[1],old)
        self.now=1
        with self.assertRaisesRegex(ValueError,"选择发生变化"):next(it)
        self.assertEqual(self.keys,[27,9,9])
        self.seq=[1,0,1]
        with self.assertRaisesRegex(ValueError,"遍历重复"):list(self.run_walk())
        self.seq=[3]
        self.boxes.append((15,12,60,30))
        self.seq=[4]
        with self.assertRaisesRegex(ValueError,"未登记"):
            list(_walk(self.w,self.page,set(self.boxes[:4]),self.targets))

    def test_stuck_and_cross_page_stop(self):
        self.seq=[None]
        with patch("gt_property_pass.time.monotonic",side_effect=[0,0,1,5,7,9]),self.assertRaisesRegex(ValueError,"未推进"):
            list(self.run_walk())
        self.assertEqual(self.keys,[27,9])
        self.current="B-1:操作"
        with self.assertRaisesRegex(ValueError,"标题变化"):list(self.run_walk())
        self.assertEqual(self.keys,[27,9])

    def test_isolation_exception_propagates(self):
        self.w.guard.side_effect=IsolationError("stop")
        with self.assertRaises(IsolationError):list(self.run_walk())
        self.assertFalse(self.keys)

    def do_pass(self,wrong=False):
        def observed(w,i,*args,**kwargs):
            self.assertTrue(kwargs["selected"])
            self.assertFalse(kwargs.get("write",False))
            self.assertEqual(i.device,self.page.items[self.now].device)
            self.seen.append(i.device)
            proof=before(self.page,i)
            r=proof.get("input_before_save") or proof["character_before_save"]
            if wrong:r["observation"]=1
            return r
        with patch("gt_property_pass._index",return_value={"B-10":set(self.boxes)}), \
                patch("gt_page_editor.open_page") as op,patch("gt_formats.character",side_effect=observed), \
                patch("gt_numeric_input.configure",side_effect=observed):
            result=cold_pass(self.w,self.p,self.changes,[])
            self.assertEqual([c.args[1] for c in op.call_args_list],["B-10","B-1"])
            return result

    def test_restore_plan_order_and_log(self):
        chars,inputs,log=self.do_pass()
        self.assertEqual(self.seen,["D80","D2","D40"])
        self.assertEqual([r["device"] for r in chars],["D40","D80"])
        self.assertEqual([r["device"] for r in inputs],["D2"])
        self.assertEqual(log,[dict(screen="B-10",items=[4,3,2],tabs=4)])
        for override in [dict(tabs=2),dict(tabs=5),dict(tabs=True),dict(items=[2,3,3]),
                         dict(screen="W-2"),dict(items=[3,4]),dict(extra=True)]:
            with self.assertRaises(ValueError):verify_log(self.p,[{**log[0],**override}])

    def test_incomplete_and_mismatched_proof(self):
        with self.assertRaisesRegex(ValueError,"第 4 项.*不一致"):self.do_pass(wrong=True)
        self.assertEqual(self.seen,["D80"])
        self.changes[1]=self.changes[0]
        self.keys.clear()
        with self.assertRaisesRegex(ValueError,"重复"):self.do_pass()
        self.assertFalse(self.keys)

    def test_unsupported_contract_never_mistaken_for_supported_input(self):
        p=mixed()
        n=p.pages[1].items[2].number_spec
        n.input_configuration=None
        n.ack_bit="M3"
        report=engineering_preflight(p)[2]["cold_readback"]
        self.assertEqual([t["item"] for t in report["pages"][0]["targets"]],[2,4])
        self.assertFalse(report["native_verified"] or report["dispatch"])
        p.pages[1].items.pop()
        self.assertFalse(describe(p)["grouped"])
        p.page_creation=None
        self.assertFalse(describe(p)["pages"])


class Batches(TestCase):
    def test_current_selection_has_no_edit_route(self):
        from gt_formats import character
        from gt_numeric_input import configure
        a,b=mixed().pages[1].items[1:3]
        w=Mock(series=3000)
        with patch("layout_gt.require_private"):
            with self.assertRaises(ValueError):character(w,a,selected=True,write=True)
            with self.assertRaises(ValueError):configure(w,b,(300,120,240,48),selected=True,write=True)
        w.pick.assert_not_called()
        w.post.assert_not_called()

    def test_read_stable_character_without_reset_and_check_one_snapshot(self):
        from gt_formats import character,Grid
        p=mixed()
        i=p.pages[1].items[1]
        grid=Mock()
        grid.expect.side_effect=lambda props,why:Grid.expect(grid,props,why,timeout=0)
        cells={2:("种类",i.kind),3:("软元件...",i.device),4:("数据格式","无符号BIN16"),5:("显示位数","10"),
               7:("字符代码","Unicode"),8:("字体","UD明朝")}
        grid.read_fields.side_effect=lambda ids:{k:cells[k] for k in ids}
        w=Mock(series=3000,screen="B-10")
        with patch("layout_gt.require_private"),patch("layout_gt.geometry",return_value=["100","120","120","24"]), \
                patch("gt_formats.Grid",return_value=grid),patch("gt_patch.esc") as esc:
            self.assertEqual(character(w,i,selected=True)["device"],"D40")
            self.assertEqual(grid.read_fields.call_count,1)
            for k in cells:
                with patch.dict(cells,{k:(cells[k][0],"?")}),self.assertRaises(ValueError):
                    character(w,i,selected=True)
            esc.assert_not_called()
        w.pick.assert_not_called()
        grid.edit.assert_not_called()
        grid.choose.assert_not_called()

    def test_numeric_alias_or_condition_change_fails(self):
        from gt_formats import Grid
        from gt_numeric_input import configure
        i=mixed().pages[1].items[2]
        cells={2:("种类",i.kind),3:("软元件...",i.device),4:("数据格式","实数(32位)"),5:("字体","UD明朝"),
               10:("显示格式","实数"),17:("小数部位数:固定值","2"),25:("控制显示/隐藏","无"),26:("触发类型","ON中"),
               27:("触发软元件...","M1"),31:("写入软元件设置","无"),33:("写入结束软元件设置","有"),
               34:("写入结束软元件...","M2"),35:("写入结束时动作","ON")}
        grid=Mock()
        grid.expect.side_effect=lambda props,why:Grid.expect(grid,props,why,timeout=0)
        grid.value.side_effect=cells.__getitem__
        grid.read_fields.side_effect=lambda ids:{k:cells[k] for k in ids}
        w=Mock(series=3000,screen="B-10")
        box=(300,120,240,48)
        with patch("layout_gt.require_private"),patch("layout_gt.geometry",return_value=list(map(str,box))), \
                patch("gt_formats.Grid",return_value=grid),patch("gt_patch.esc") as esc:
            self.assertEqual(configure(w,i,box,write=False,selected=True)["complete_bit"],"M2")
            for k in cells:
                with patch.dict(cells,{k:(cells[k][0],"?")}),self.assertRaises(ValueError):
                    configure(w,i,box,write=False,selected=True)
            esc.assert_not_called()
        w.pick.assert_not_called()
        grid.choose.assert_not_called()
        grid.edit.assert_not_called()


class Route(IsolatedAsyncioTestCase):
    async def test_preflight_schedules_only(self):
        import server
        from gt_contracts import capability_note
        self.assertIsNone(capability_note(2000)["cold_readback"])
        self.assertEqual(capability_note(3000)["cold_readback"],"per_page_properties")
        fn=server.app._tool_manager.get_tool("gt_build").fn
        p=mixed()
        with patch("gt_property_pass.cold_pass") as scan,patch("gt_build_jobs.run") as run:
            result=await fn(plan=p,dry_run=True)
        self.assertEqual(result["engineering"]["cold_readback"],describe(p))
        self.assertEqual(describe(p)["targets"],3)
        run.assert_not_called()
        scan.assert_not_called()
