import unittest
from unittest.mock import patch
from gt_checks import warning_gate
from test_patch import row,change


class Warnings(unittest.TestCase):
    def test_object_scope(self):
        item = row("开关","10008",box=(7,1,5,6))
        issue = ["GT_W00001","警告","B-7","部分数据设置超出画面范围。 对象类型:开关 坐标: (7,1) , (11,6)","10008"]
        table = [[],["对象画面:全部画面"],[],[],issue,["数据检查结束"]]
        def gate(c):
            warning_gate(None,dict(errors=0,warnings=1),{"B-7"},True,rows=[item],changes=[c])
        with patch("gt_checks.load_export",return_value=table):
            gate(change())
            with self.assertRaises(ValueError):
                gate(change(id=10008))
            for i,v in [(0,"GT_W00002"),(3,issue[3].replace("11","12")),(4,"")]:
                table[4]=issue.copy()
                table[4][i]=v
                with self.assertRaises(ValueError):
                    gate(change())


class Reuse(unittest.TestCase):
    def test_tampered_report(self):
        from gt_patch import reuse_audit
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            p=Path(d)
            (p/"objects.csv").write_bytes(b"bad")
            (p/"check.csv").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError,"基线校验失败"):
                reuse_audit(p,p/"out",dict(filename="check.csv",objects="",check=""))
            self.assertFalse((p/"out").exists())


class StateVerification(unittest.TestCase):
    def test_indexed_colour(self):
        from gt_patch_native import rgb
        self.assertEqual(rgb("0, 95, 191(10)"),"005fbf")
        for v in ("1,2,3(256)","1,2,3(a)","0,0,0()"):
            with self.assertRaises(ValueError):
                rgb(v)

    def test_state_and_actions(self):
        from gt_project_data import verify
        from copy import deepcopy
        a=row("画面切换开关","10000")
        a["fields"]["子记录"][0].update(种类="条件 ON",图形颜色="黑")
        c=change(field="ON图形颜色",after="ffffff")
        b=deepcopy(a)
        b["fields"]["子记录"][0]["图形颜色"]="白"
        def check():
            return verify([a],[b],["B-7"],{("B-7","10000"):c})
        self.assertEqual(check()["changed_fields"],1)
        b["fields"]["图形颜色"]="白"
        with self.assertRaises(ValueError):
            check()
        b["fields"]["图形颜色"]=a["fields"]["图形颜色"]
        b["fields"]["动作设置"]="D77"
        with self.assertRaises(ValueError):
            check()


class TextEdits(unittest.TestCase):
    def test_font_boundary(self):
        for key,src,dst in [("字号","16","17"),("字体","12点阵标准","16点阵标准"),
                            ("水平对齐","中","上")]:
            with self.assertRaises(ValueError):
                change(field=key,before=src,after=dst)

    def test_alignment_needs_native_match(self):
        from test_patch import group
        from gt_inplace import proof
        data=group()
        r=row("注释显示(简单)","10000")
        r["fields"].update(组号="1",注释号="2")
        edit=change(field="水平对齐",before="左",after="右")
        original=proof("B-7",data,[r],[edit])
        with self.assertRaises(ValueError):
            proof("B-7",data,[r],[edit],saved=True)
        data[68+198]=2
        self.assertEqual(proof("B-7",data,[r],[edit],saved=True),original)


    def test_restore_hq_flags_only(self):
        from gt_inplace import font_restore_plan
        from copy import deepcopy
        r=row("注释显示(简单)","10000")
        r["fields"].update(组号="1",注释号="7")
        c=change(field="字体",before="16点阵标准",after="16点阵高质量黑体")
        a=[[] for _ in range(5)]+[["T1","[16dot HQ Gothic]"],["label","0"]]
        b=deepcopy(a)
        b[6][1]="1"
        def plan():
            def parse(key,raw):
                return deepcopy(a if raw==b"a" else b),{},{7:6}
            def snap(raw):
                return dict(tables={"C1":raw},commentCode=0,labelCode=0)
            with patch("native_gt.parse",side_effect=parse):
                return font_restore_plan(snap(b"a"),snap(b"b"),{"B-7":[r]},[c])
        self.assertEqual(plan(),{"C1":b"a"})
        b[6][0]="different"
        with self.assertRaises(ValueError):
            plan()


class Environment(unittest.TestCase):
    def test_zoom(self):
        from gt_environment import zoom_value
        self.assertEqual(zoom_value(["75%(&7)"],""),75)
        self.assertEqual(zoom_value(["自定义(&C):"],"120"),120)
        for options,value in [([],"100"),(["自定义"],"999"),(["100%","200%"],"")]:
            with self.assertRaises(ValueError):
                zoom_value(options,value)


class Routing(unittest.TestCase):
    def test_auto(self):
        from gt_compact import choose_route
        self.assertTrue(choose_route([change()]))
        self.assertFalse(choose_route([change(field="图形颜色")]))
        with self.assertRaises(ValueError):
            choose_route([change(),change(field="图形颜色")])

    def test_candidate_limits(self):
        from gt_analysis import editable
        r=row("注释显示(简单)","10000")
        r.update(row=6)
        r["fields"].update(组号="1",注释号="7")
        self.assertEqual(editable([r],2000,"",0,10)["fields"],{"文本颜色":1})
        self.assertEqual(editable([r],3000,"",0,10)["total"],0)
        self.assertEqual(editable([r],2000,"B-8",0,10)["total"],0)


class Got3000(unittest.IsolatedAsyncioTestCase):
    async def test_extension_and_replay(self):
        from gt_context import Store,digest
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            store=Store(Path(d))
            info=store.info(Path(__file__).parent/"samples/Sample3000.GTY")
            async def edit(tool,args,**kwargs):
                target=Path(args["output"])
                self.assertEqual(target.suffix,".GTY")
                target.write_bytes(b"unit test")
                return dict(cold_reopen=True,source_sha256=info["sha256"],sha256=digest(target))
            with patch("gt_background.execute",side_effect=edit) as execute:
                result=await store.run(info["project_id"],"gt_gtx_batch_layout",{})
                self.assertEqual(result["state"],"done")
                replay=await store.run(info["project_id"],"gt_gtx_batch_layout",{})
                self.assertTrue(replay["replayed"])
                execute.assert_awaited_once()

    def test_legacy_tool_names(self):
        import server
        props=server.app._tool_manager.get_tool("gt_modify").parameters["properties"]
        for k in ("in_place","auto_route","allow_unrelated"):
            self.assertFalse(props[k]["default"])
        self.assertIn("editable",server.app._tool_manager.get_tool("gt_check").parameters["properties"]["mode"]["enum"])
