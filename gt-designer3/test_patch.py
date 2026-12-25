"""Offline V0.6.4 tests. No customer files or desktop access."""

import json
import struct
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import gt_background
import gt_project_data as d
import server
from gt_patch import baseline, load_checkpoint, report_key
from gt_patch_native import (
    MARKER,
    SHAPE,
    PropertyChange,
    apply_group,
    changed,
    check_group,
    jpeg_proof,
    parse,
    prepare,
    rgb565,
)


def change(**kw):
    return PropertyChange(
        **dict(dict(screen="B-7", id=10000, field="文本颜色", before="黑", after="173b57"), **kw)
    )


def group():
    group = bytearray(9600)
    group[13:23] = "1.410".encode("utf-16le")
    struct.pack_into("<H", group, 23, 1)
    struct.pack_into("<H", group, 29, 13)
    struct.pack_into("<i", group, 60, 7)
    group[64:68] = bytes.fromhex("fffeff00")
    group[76:90] = MARKER
    struct.pack_into("<i", group, 90, 10000)
    group[68 + 222 : 68 + 225] = bytes.fromhex("fffeff")
    return group


def row(kind, id="", box=(0, 0, 512, 288)):
    fields = dict(zip(("X坐标", "Y坐标", "宽度", "高度"), map(str, box)))
    fields.update({"种类": kind, "画面": "B-7"})
    if id:
        fields.update(
            {
                "对象ID": id,
                "动作设置": "D10",
                "安全(动作)": "2",
                "图形颜色": "95, 103, 119",
                "文本颜色": "黑",
                "子记录": [{"图形颜色": "红", "注释号": "17"}],
            }
        )
    return dict(screen="B-7", id=id, kind=kind, fields=fields, label="", devices=[])


class Boundary(unittest.IsolatedAsyncioTestCase):
    async def test_unsupported_arguments_never_dispatch(self):
        with patch.object(gt_background, "execute") as execute:
            with self.assertRaisesRegex(server.ToolError, "Skill"):
                await server.app.call_tool("gt_gtx_patch", {"theme": "steel"})
            with self.assertRaisesRegex(server.ToolError, "Skill"):
                await server.app.call_tool("gt_design_apply", {})
            execute.assert_not_called()


class Patch(unittest.TestCase):
    def test_tools(self):
        tools = server.app._tool_manager
        retired = {"gt_footer_review", "gt_gtx_footer"} | {
            "gt_design_" + i for i in ("theme", "render", "apply", "update")
        }
        names = {t.name for t in tools.list_tools()}
        self.assertFalse(retired & (names | gt_background.STATION_TASKS | server._handlers.keys()))
        self.assertEqual(
            {n for n in names if n.startswith("gt_design_")},
            {"gt_design_analyze", "gt_design_verify", "gt_design_preview"},
        )
        self.assertIn("gt_design_preview", gt_background.STATION_TASKS)
        self.assertEqual(
            set(tools.get_tool("gt_gtx_patch").parameters["required"]),
            {"changes", "expected_sha256", "output", "path"},
        )
        self.assertIn("先提醒", server.app.instructions)

    def test_strict_parameters(self):
        for invalid in (
            dict(screen="B-0"),
            dict(id=True),
            dict(field="安全(动作)"),
            dict(theme="steel"),
            dict(after="#ffee11"),
            dict(after="ff"),
            dict(after="11223z"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                change(**invalid)

    def test_picker(self):
        for values in [[], ["B-1", "B-1"], ["B-2"], ["../bad"]]:
            with self.assertRaises(ValueError):
                d.pick({"B-1": []}, values)

    def test_analysis_has_no_default_panel(self):
        a = [row("矩形")]
        self.assertIsNone(d.analyze(a)["screens"][0]["full_background"])
        self.assertTrue(d.analyze(a, 512, 288)["screens"][0]["full_background"])
        with self.assertRaises(ValueError):
            d.analyze(a, 512)

    def test_preconditions(self):
        a = [row("注释显示(简单)", "10000")]
        for invalid in (
            [],
            [change(), change()],
            [change(id=10001)],
            [change(before="白")],
            [change(field="图形颜色")],
        ):
            with self.assertRaises(ValueError):
                prepare(a, invalid)
        self.assertEqual(list(prepare(a, [change()])), [("B-7", "10000")])

    def test_native_text_patch(self):
        data = group()
        updated = apply_group("B-7", data, 1, [change()])
        data[68 + 238 : 68 + 242] = bytes.fromhex("173b5700")
        self.assertEqual(updated, data)
        check_group("B-7", updated, 1, [change()])
        with self.assertRaises(ValueError):
            apply_group("B-7", updated, 1, [change()])
        with self.assertRaises(ValueError):
            check_group("B-7", updated, 1, [change(after="ffffff")])

    def test_skip_equivalent_565(self):
        self.assertEqual(rgb565("006975"), rgb565("006b77"))
        same = change(after="070307")
        self.assertFalse(changed(same))
        self.assertEqual(apply_group("B-7", group(), 1, [same]), group())

    def test_switch_off_only(self):
        data = group()
        marker = SHAPE.encode("utf-16le") * 2
        data[500 : 500 + len(marker)] = marker
        c = change(field="图形颜色", before="95, 103, 119")
        a = row("开关", "10000")
        f = a["fields"]
        f.update(种类="开关 [条件 OFF]", 图形=SHAPE)
        f["子记录"][0].update(种类="条件 ON", 图形=SHAPE)
        prepare([a], [c])
        for offset in (5008, 8305, 8313):
            data[68 + offset : 68 + offset + 4] = bytes.fromhex("5f677700")
        edited = apply_group("B-7", data, 1, [c])
        check_group("B-7", edited, 1, [c])
        self.assertEqual(sum(a != b for a, b in zip(data, edited, strict=True)), 9)
        data[68 + 8305] = 0
        with self.assertRaises(ValueError):
            apply_group("B-7", data, 1, [c])
        f["子记录"][0]["种类"] = "其他"
        with self.assertRaises(ValueError):
            prepare([a], [c])

    def test_jpeg_integrity(self):
        b = bytearray(90)
        struct.pack_into("<4i", b, 54, 0, 49, 2, 50)
        struct.pack_into("<i", b, 86, 15)
        b += bytes(4 + 8) + struct.pack("<iii", 15, 15, 6) + b"\xff\xd8ok\xff\xd9"
        photos = [row("JPEG", box=(0, 49, 2, 1))]
        proof = jpeg_proof(b, [0], photos)
        b[-3] = 120
        self.assertNotEqual(proof, jpeg_proof(b, [0], photos))
        with self.assertRaises(ValueError):
            jpeg_proof(b[:-1], [0], photos)

    def test_id_guard(self):
        data = group()
        self.assertEqual(parse("B-7", data, 1)[1], [68])
        for p, n in [("B-8", 1), ("B-7", 2)]:
            with self.assertRaises(ValueError):
                parse(p, data, n)
        for offset in (13, 90):
            data = group()
            data[offset] = 0
            with self.assertRaises(ValueError):
                parse("B-7", data, 1)

    def test_verify_all_other_fields(self):
        a = [row("矩形"), row("注释显示(简单)", "10000"), row("开关", "10001")]
        b = deepcopy(a)
        b[1]["fields"]["文本颜色"] = "23, 59, 87"
        targets = prepare(a, [change()])
        self.assertEqual(d.verify(a, b, ["B-7"], targets)["changed_fields"], 1)
        for key in ("动作设置", "安全(动作)", "X坐标", "宽度", "对象ID", "文本颜色", "图形颜色"):
            corrupt = deepcopy(b)
            corrupt[1]["fields"][key] = "17"
            with self.subTest(key=key), self.assertRaises(ValueError):
                d.verify(a, corrupt, ["B-7"], targets)
        for pos in (0, 2):
            corrupt = deepcopy(b)
            corrupt[pos]["fields"]["图形颜色"] = "蓝"
            with self.assertRaises(ValueError):
                d.verify(a, corrupt, ["B-7"], targets)
        b[1]["fields"]["子记录"][0]["图形颜色"] = "绿"
        with self.assertRaises(ValueError):
            d.verify(a, b, ["B-7"])

    def test_checkpoint(self):
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / "project.GTX"
            receipt = project.parent / "receipt.json"
            for data in (
                "{",
                "[]",
                json.dumps(dict(schema="gtx-patch-v1", sha256="old", cold_reopen=True, after={})),
            ):
                receipt.write_text(data)
                self.assertEqual(load_checkpoint(project, "different"), {})
            self.assertTrue(load_checkpoint(project, "old"))

    def test_report_cache_falls_back_on_stale_input(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            after = root / "after"
            after.mkdir()
            (after / "objects.csv").write_bytes(b"table")
            (after / "check.csv").write_bytes(b"report")
            key = report_key(b"table", b"report")
            for stale in (dict(editor=[0]), dict(layout="old"), dict(objects="bad"), dict(check="bad")):
                checkpoint = dict(cold_reopen=True, report_key={**key, **stale})
                with patch("gt_patch.reports", return_value=([], {}, None, None)) as fresh:
                    result = baseline(None, root / "a.GTX", root / "before", None, checkpoint)
                    self.assertFalse(result[-1])
                    fresh.assert_called_once()

    def test_verify_rejects_changes_on_other_screens(self):
        a = [row("开关", "10001"), row("开关", "10002")]
        a[1]["screen"] = a[1]["fields"]["画面"] = "B-8"
        b = deepcopy(a)
        b[1]["fields"]["图形颜色"] = "白"
        with self.assertRaises(ValueError):
            d.verify(a, b, ["B-7"])
