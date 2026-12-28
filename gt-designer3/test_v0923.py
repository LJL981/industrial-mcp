"""Strict, offline plan verification for exported GT rows and both MCP entry points."""
from copy import deepcopy
import csv
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from gt_batch import Placement
from gt_context import Store
from gt_patch_native import SHAPE
from gt_project_data import verify_export, verify_plan
from test_patch import row, change
from test_v0919 import switch


def gtx():
    title = row("注释显示(简单)", "10000", (10, 2, 120, 32))
    title["fields"].pop("子记录")
    title["fields"].update({"文本颜色":"白", "字体":"轮廓", "文本/数值尺寸(高)":"16"})
    button = row("画面切换开关", "10008", (40, 60, 90, 34))
    button["fields"].update(种类="画面切换开关 [条件 OFF]", 图形=SHAPE, 切换目标指定="固定值",
                            画面编号="7", 图形颜色="蓝", 子记录=[dict(种类="条件 ON", 图形=SHAPE, 图形颜色="绿")])
    call = row("画面调用", box=(0, 300, 640, 52))
    call["fields"].update(画面种类="窗口画面", 画面编号="1")
    original = [title, button, call]
    edited = deepcopy(original)
    edited[0]["fields"].update({"文本颜色":"255, 235, 167", "文本/数值尺寸(高)":"20"})
    edited[1]["fields"]["图形颜色"] = "0, 155, 255"
    edited[1]["fields"]["子记录"][0]["图形颜色"] = "0, 243, 135"
    edits = [
        change(field="字号",before="16",after="20"),
        change(field="文本颜色",before="白",after="#FFE8A0"),
        change(id=10008,field="OFF图形颜色",before="蓝",after=[0,153,255]),
        change(id=10008,field="ON图形颜色",before="绿",after="RGB(0,240,128)"),
    ]
    return original, edited, edits


def gty():
    before = [switch()]
    f = before[0]["fields"]
    f["文本(中)"] = f["子记录"][0]["文本(中)"] = "TEST"
    after = deepcopy(before)
    f = after[0]["fields"]
    for state in (f, f["子记录"][0]):
        state.update(字体大小="20", 文本颜色="#FFAA00")
    return before, after, [change(field="字号",before="16",after="20"),
                           change(field="文本颜色",before="#FFFFFF",after="ffaa00")]


def move():
    return Placement(screen="B-7", id=10008, before=(40,60,90,34), after=(64,60,90,34))


def save_pair(root, first, second, columns=106):
    """Use two matching, synthetic full-field headers, including the export scope row."""
    fields = ["画面", "种类", "对象ID", "监视软元件", "动作设置", "偏置软元件", "X坐标", "Y坐标", "宽度", "高度"]

    def lines(rows):
        for item in rows:
            f = item["fields"]
            for record in [f, *f.get("子记录",[])]:
                yield {k:v for k,v in record.items() if k not in ("子记录","row")}

    for line in lines(first+second):
        fields.extend(k for k in line if k not in fields)
    fields.extend(f"字段{i}" for i in range(columns-len(fields)))
    files = root / "original.csv", root / "modified.csv"
    for path, rows in zip(files,(first,second)):
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([[path.stem],["对象一览"],["搜索范围:全部画面"],[]])
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(lines(rows))
    return files


class Plan(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_gtx_multi_field_state_quantization_and_no_mutation(self):
        old, new, edits = gtx()
        snapshot = deepcopy((old,new))
        proof = verify_plan(old, new, edits, series=2000)
        self.assertTrue(proof["plan_matched"])
        self.assertEqual((proof["planned_changes"],proof["actual_changes"],proof["review_count"]),(4,4,0))
        self.assertEqual({e["field"]:e["after"] for e in proof["changes"]},
                         {"字号":"20","文本颜色":"255, 235, 167","OFF图形颜色":"0, 155, 255","ON图形颜色":"0, 243, 135"})
        self.assertNotIn("delivery_ready",proof)
        self.assertEqual((old,new),snapshot)
        for wrong in ("0, 247, 135", None):
            tampered = deepcopy(new)
            state = tampered[1]["fields"]["子记录"][0]
            if wrong is None:
                del state["图形颜色"]
            else:
                state["图形颜色"] = wrong
            with self.assertRaises(ValueError):
                verify_plan(old,tampered,edits)

    def test_equal_quantized_color_is_not_counted_as_a_write(self):
        rows, _, _ = gtx()
        proof = verify_plan(rows,rows,[change(before="白",after="fffdf9")])
        self.assertTrue(proof["plan_matched"])
        self.assertEqual((proof["planned_changes"],proof["actual_changes"],proof["unchanged_count"]),(1,0,1))

    def test_unplanned_changes_including_subrecord_and_unnumbered_call(self):
        old, new, edits = gtx()
        for i, field, value in [(0,"安全(动作)","3"), (1,"动作设置","D11"), (2,"画面编号","2"),
                                (2,"宽度","641"), (1,"X坐标","41")]:
            altered = deepcopy(new)
            altered[i]["fields"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_plan(old,altered,edits)
        new[1]["fields"]["子记录"][0]["注释号"] = "80"
        with self.assertRaises(ValueError):
            verify_plan(old,new,edits)

    def test_placeholder_requires_evidence(self):
        old, new, edits = gtx()
        new[2]["fields"].update(宽度="1", 高度="1")
        result = verify_plan(old,new,edits)
        self.assertFalse(result["plan_matched"])
        self.assertEqual((result["plan_status"],result["review_required"],result["review_count"]),
                         ("review_required",True,1))
        self.assertEqual(result["review_sizes"][0]["window"],"W-1")

    def test_no_implicit_permission_and_invalid_plans(self):
        old, new, edits = gtx()
        alias = change(id=10008,field="图形颜色",before="蓝",after="0099FF")
        for invalid in ([], edits*2, [*edits,alias], [edits[0],move()],
                        [change(field="水平对齐",before="左",after="中")],
                        [change(field="垂直对齐",before="下",after="上")]):
            with self.subTest(plan=invalid), self.assertRaises(ValueError):
                verify_plan(old,new,invalid)
        with self.assertRaises(ValueError):
            verify_plan(old,new,edits,linked_states=True,series=2000)
        with self.assertRaises(ValueError):
            verify_plan(old,new,edits,screens=["B-6"])
        a,b = save_pair(self.root,old,new)
        with self.assertRaises(ValueError):
            verify_export(a,b)
        with self.assertRaises(ValueError):
            verify_export(a,b,linked_states=True)
        a,b = save_pair(self.root,old,new,columns=105)
        with self.assertRaises(ValueError):
            verify_export(a,b,changes=edits)

    def test_whole_export_with_more_than_64_pages(self):
        old, new, edits = gtx()
        for i in range(100,170):
            extra = row("矩形")
            extra["fields"]["画面"] = extra["screen"] = f"B-{i}"
            old.append(extra)
            new.append(deepcopy(extra))
        files = save_pair(self.root,old,new)
        self.assertTrue(verify_export(*files,changes=edits)["plan_matched"])
        with self.assertRaises(ValueError):
            verify_export(*files,changes=edits,screens=["B-100"])
        new[-1]["fields"]["高度"] = "20"
        with self.assertRaises(ValueError):
            verify_export(*save_pair(self.root,old,new),screens=["B-7"],changes=edits)

    def test_gty_explicit_link_both_states_and_binding(self):
        old, new, edits = gty()
        with self.assertRaises(ValueError):
            verify_plan(old,new,edits,series=3000)
        with self.assertRaises(ValueError):
            verify_plan(old,new,edits*2,linked_states=True,series=3000)
        proof = verify_export(*save_pair(self.root,old,new,109),changes=edits,linked_states=True)
        self.assertTrue(proof["plan_matched"])
        self.assertEqual(proof["actual_changes"],2)
        self.assertTrue(all(c["states"]==["OFF","ON"] for c in proof["changes"]))
        for key, value in (("字体大小","16"),("文本颜色","#FFFFFF"),("文本(中)","OTHER")):
            wrong = deepcopy(new)
            wrong[0]["fields"]["子记录"][0][key] = value
            if key=="文本(中)":
                with self.assertRaises(ValueError):
                    verify_plan(old,wrong,edits,series=3000,linked_states=True)
            else:
                result=verify_plan(old,wrong,edits,series=3000,linked_states=True)
                self.assertFalse(result["plan_matched"])
                self.assertEqual(result["mismatches"][0]["state"],"ON")
        new[0]["fields"]["监视软元件"] = "M3"
        with self.assertRaises(ValueError):
            verify_plan(old,new,edits,series=3000,linked_states=True)

    def test_rectangles_only(self):
        old, _, _ = gtx()
        new = deepcopy(old)
        new[1]["fields"]["X坐标"] = "64"
        plan = move()
        result = verify_plan(old,new,[plan])
        self.assertEqual((result["moved"],result["actual_changes"],result["plan_matched"]),(1,1,True))
        self.assertEqual(result["changes"][0]["after"],[64,60,90,34])
        for invalid in ([plan,plan], [plan.model_copy(update={"before":plan.after})],
                        [plan.model_copy(update={"before":(39,60,90,34)})],
                        [plan.model_copy(update={"after":(-1,60,90,34)})]):
            with self.subTest(changes=invalid), self.assertRaises(ValueError):
                verify_plan(old,new,invalid)
        with self.assertRaises(ValueError):
            verify_plan(old,new,[plan],linked_states=True)
        new[1]["fields"]["Y坐标"] = "61"
        with self.assertRaises(ValueError):
            verify_plan(old,new,[plan])


class PlanTools(IsolatedAsyncioTestCase):
    def setUp(self):
        import server
        from gt_compact import register
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.root)))
        self.reader = self.enterContext(patch("gt_background.execute",side_effect=AssertionError("unexpected editor")))
        self.compact = server.EngineeringMCP("verify-test")
        self.compact.profile = "lite"
        register(self.compact, "lite")
        self.full = server.app

    def seed(self, old, new, edits, series=2000):
        files = save_pair(self.root,old,new,106 if series==2000 else 109)
        store = Store()
        params = dict(changes=[c.model_dump(mode="json") for c in edits])
        for key, csv_file in zip(("original_id","modified_id"),files):
            path = csv_file.with_suffix(".GTX" if series==2000 else ".GTY")
            path.write_bytes(path.stem.encode("ascii"))
            pid = store.info(path)["project_id"]
            store.seed_cache(pid,csv_file)
            params[key] = pid
        return params,dict(original=str(files[0]),modified=str(files[1]),changes=params["changes"])

    async def test_gtx_routes_match_and_limit_only_pages_evidence(self):
        params, full_args = self.seed(*gtx())
        _, full = await self.full.call_tool("gt_design_verify",full_args)
        self.assertTrue(full["plan_matched"])
        _, first = await self.compact.call_tool("gt_compare",dict(params,limit=2))
        _, last = await self.compact.call_tool("gt_compare",dict(params,offset=2,limit=2))
        self.assertEqual((first["ok"],first["total"],first["next_offset"],last["next_offset"]),(True,4,2,None))
        self.assertEqual(first["items"]+last["items"],full["changes"])
        self.assertTrue(first["plan_matched"] and last["plan_matched"])
        for bad in (dict(languages=True),dict(changes=params["changes"]*2),
                    dict(changes=[params["changes"][0], move().model_dump(mode="json")])):
            _, result = await self.compact.call_tool("gt_compare",{**params,**bad})
            self.assertFalse(result["ok"])
        self.reader.assert_not_called()

    async def test_gty_mcp_requires_linked_and_layout_uses_rectangles(self):
        params, full_args = self.seed(*gty(),series=3000)
        _, denied = await self.compact.call_tool("gt_compare",params)
        self.assertFalse(denied["ok"])
        for app, name, args in ((self.compact,"gt_compare",params),(self.full,"gt_design_verify",full_args)):
            _, result = await app.call_tool(name,dict(args,linked_states=True))
            self.assertTrue(result["plan_matched"],result)
        old, _, _ = gtx()
        new = deepcopy(old)
        new[1]["fields"]["X坐标"] = "64"
        params, full_args = self.seed(old,new,[move()])
        for app, name, args in ((self.compact,"gt_compare",params),(self.full,"gt_design_verify",full_args)):
            _, result = await app.call_tool(name,args)
            self.assertEqual((result["plan_matched"],result["moved"]),(True,1))
        self.reader.assert_not_called()
