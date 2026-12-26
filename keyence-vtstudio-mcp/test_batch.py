"""Synthetic batch records, native check dialog readings and atomic delivery tests."""

import copy
import json
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import batch_service as batch
import edit_guard as guard
import native_check as check
import server
from test_edit import csv_pair, static, values


def pair(first="one", second="two"):
    left, right = static(first, x=4), static(second, x=240)
    prefix = bytes(6) + bytes((0, 4, 0, 3)) + bytes(16)
    gap = b"gap"
    raw = prefix + left.buf + gap + right.buf + b"end"
    row1 = left.tables["texts"][0]
    row2 = right.tables["texts"][0]
    row1["offset"] += len(prefix)
    row2["offset"] += len(prefix) + len(left.buf) + len(gap)
    left.tables["texts"].append(row2)
    left.screens[1] = (0, raw)
    left.ug_offset = len(raw)
    left.buf = raw + b"UG\0\4" + bytes(4)
    return left


def manifest(s):
    return [
        dict(page="17", offset=row["offset"], changes={"text": name})
        for row, name in zip(s.tables["texts"], ("longer name", "x"), strict=True)
    ]


def check_fields():
    return {
        8152: "结果",
        8052: "正常",
        8154: "页数",
        8053: "1",
        8155: "全局窗口数量",
        8055: "0",
        8157: "画面数量",
        8057: "2",
        8178: "图像数量",
        8060: "0",
        8165: "已使用容量",
        8050: "50",
        8051: "/1024",
    }


class LocalCheckTests(unittest.TestCase):
    def test_native_message_without_counters(self):
        result = check.interpret(
            "数据校验", {2: "确定"}, ["G0001"], ["没有指定的初始页"]
        )
        self.assertTrue(result["confirmed"])
        self.assertFalse(result["passed"])
        self.assertEqual(result["result"], "没有指定的初始页")
        self.assertFalse(
            check.interpret("数据校验", {2: "确定"}, ["1"], ["正常"])["passed"]
        )

    @patch("native_check.win32api")
    def test_same_caption_wrong_command_rejected(self, api):
        api.LoadString.return_value = "校验PC和VT的所有数据。\n校验所有数据"
        with self.assertRaises(ValueError):
            check.verify_command("test.exe")
        self.assertEqual(api.LoadString.call_args.args[1], 1150)
        api.FreeLibrary.assert_called_once()
        api.LoadString.return_value = check.DESCRIPTION
        check.verify_command("test.exe")

    def test_verified_metrics(self):
        result = check.interpret("数据校验", check_fields(), ["17"])
        self.assertTrue(result["passed"])
        self.assertEqual(result["metrics"]["capacity_kbyte"], 1024)
        self.assertEqual(result["metrics"]["used_kbyte"], 50)
        self.assertFalse(
            check.interpret("VT STUDIO", check_fields(), ["17"])["confirmed"]
        )

    def test_reject_uncertain_or_failed(self):
        for change in [
            {8052: "错误"},
            {8052: "正常 "},
            {8152: "unknown"},
            {8053: "2"},
            {8055: "1"},
            {8057: ""},
            {8050: "1025"},
            {8051: "/abc"},
        ]:
            with self.subTest(change=change):
                result = check.interpret("数据校验", check_fields() | change, ["17"])
                self.assertFalse(result["passed"])

    def test_global_and_dirty_titles(self):
        self.assertTrue(
            check.clean_title("VT STUDIO - snapshot.vfx  - 全局窗口 No.G0001")
        )
        self.assertFalse(
            check.clean_title("VT STUDIO - snapshot.vfx * - 页号0 基本画面")
        )
        self.assertFalse(check.clean_title("VT STUDIO - original.vfx - 页号0 基本画面"))


class ImageTests(unittest.TestCase):
    @staticmethod
    def resource(active, rows):
        b = (
            bytes(78)
            + struct.pack("<H", active)
            + b"UG\0\4"
            + struct.pack("<I", len(rows))
        )
        for k, raw in rows:
            b += struct.pack("<III", k, len(raw), 0) + raw
        return SimpleNamespace(buf=b, ug_offset=80)

    def setUp(self):
        self.old = self.resource(3, [(3, b"old")])
        self.switch = dict(kind="开关", start=0)
        self.ops = [dict(target=self.switch, changes={"bold": True})]

    def test_allow_new_switch_resource_with_existing_preserved(self):
        new = self.resource(6, [(3, b"old"), (6, b"new")])
        result = guard.image_check(self.old, new, self.ops, [self.switch])
        self.assertEqual(result["added"][0]["id"], 6)
        self.assertEqual(result["verified_unchanged"], 1)
        self.assertEqual(result["switch_references"], [dict(item=1, before=3, after=6)])

    def test_unexpected_changes_rejected(self):
        for rows in [
            [],
            [(3, b"modified")],
            [(3, b"old"), (4, b"new")],
            [(3, b"old"), (3, b"old")],
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                guard.image_check(
                    self.old, self.resource(3, rows), self.ops, [self.switch]
                )


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.s = pair()
        self.items = manifest(self.s)

    def test_reject_unsupported_input(self):
        for delta in [
            {"allow_reflow": 1},
            {"style": "abc"},
            {"offset": True},
            {"page": 17},
            {"page": "G0017"},
            {"changes": {"text": None}},
            {"changes": {"height": 26}},
        ]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                batch.prepare(self.s, [self.items[0] | delta])

    def test_count_limits(self):
        for items in ([], self.items * 11):
            with self.assertRaises(ValueError):
                batch.prepare(self.s, items)

    def test_duplicate_even_disjoint_fields(self):
        with self.assertRaisesRegex(ValueError, "重复"):
            batch.prepare(
                self.s, [self.items[0], self.items[0] | {"changes": {"x": 12}}]
            )

    def test_cross_record_conflict(self):
        self.items[0]["changes"] = {"x": 150}
        with self.assertRaisesRegex(ValueError, "重叠"):
            batch.prepare(self.s, self.items)
        self.items[0]["changes"] = {"x": 120}
        batch.prepare(self.s, self.items)
        self.items[0]["changes"] = {"x": 1020}
        with self.assertRaisesRegex(ValueError, "边界"):
            batch.prepare(self.s, self.items)

    def test_shift_in_either_order(self):
        new = pair("longer name", "x")
        for items in [self.items, self.items[::-1]]:
            planned = batch.prepare(self.s, items)
            updates = guard.disk_check_many(
                self.s, new, [(op["target"], op["changes"]) for op in planned]
            )
            self.assertEqual(
                [t["text"] for t in updates], [i["changes"]["text"] for i in items]
            )
            self.assertNotEqual(
                new.tables["texts"][1]["offset"], self.items[1]["offset"]
            )

    def test_corruption_between_records_detected(self):
        new = pair("longer name", "x")
        new.screens[1] = (0, new.buf.replace(b"gap", b"bad"))
        ops = batch.prepare(self.s, self.items)
        with self.assertRaisesRegex(ValueError, "未核准"):
            guard.disk_check_many(
                self.s, new, [(op["target"], op["changes"]) for op in ops]
            )

    def test_two_address_changes_on_shared_address(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            csv_pair(a, extra="[00]CB0010,B,17,B,L2\n")
            csv_pair(b, addr="[00]CB0008", extra="[00]CB0008,B,17,B,L2\n")
            changes = [
                (
                    dict(page="17", window="B", label=label, kind="指示灯"),
                    dict(address="[00]CB0010"),
                    dict(address="[00]CB0008"),
                )
                for label in ("L1", "L2")
            ]
            totals = guard.reference_check_many(a, b, changes)
            self.assertEqual(len(totals["all"]["added"]), 2)
            with self.assertRaises(ValueError):
                guard.reference_check_many(a, b, changes[:1])


class BatchServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.source = self.home / "source.vfx"
        self.source.write_bytes(b"00-lh5-" + bytes(30))
        self.meta = server.vt_project(str(self.source))
        self.status = dict(exe="test.exe", file_version="8.56")
        self.old = pair()
        self.new = pair("longer name", "x")
        self.items = manifest(self.old)
        self.calls = []
        self.check = check.interpret("数据校验", check_fields(), ["17"])
        home = patch("batch_service.Path.home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)

    def run_worker(self, job, timeout):
        self.calls.append(job)
        out = Path(job["out"])
        self.assertNotEqual(Path(job["copy"]), self.source)
        (out / "check.png").write_bytes(b"check")
        if job["view"] == "project_check":
            return dict(check=copy.deepcopy(self.check), pid=1, page_ids=["17"])
        apply = job["view"] == "batch_apply"
        if apply:
            Path(job["copy"]).write_bytes(b"new")
        csv_pair(out)
        (out / "17.png").write_bytes(b"screen")
        result = [
            values(t["text"], x)
            for t, x in zip(
                (self.old if apply else self.new).tables["texts"], [4, 240], strict=True
            )
        ]
        return dict(
            values=result,
            check=copy.deepcopy(self.check),
            pages=[dict(id="17")],
            zoom={"17": "100%"},
            pid=len(self.calls),
            saved=apply,
        )

    def execute(self, worker=None, validate_only=False):
        with patch("batch_service.Snapshot", side_effect=[self.old, self.new]):
            return batch.batch(
                self.meta,
                self.status,
                "test",
                server.sha,
                worker or self.run_worker,
                self.meta["sha256"],
                self.items,
                validate_only,
            )

    def test_preflight_is_offline(self):
        result = self.execute(validate_only=True)
        self.assertFalse(self.calls)
        self.assertFalse(result["native_saved"])
        self.assertNotIn("directory", result)

    def test_invalid_second_record_blocks_first(self):
        self.items[1]["offset"] += 1
        with self.assertRaisesRegex(ValueError, "第 2 项"):
            self.execute()
        self.assertFalse(self.calls)

    def test_stale_hash_stops_early(self):
        fail = Mock()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            batch.batch(
                self.meta, self.status, "test", server.sha, fail, "stale", self.items
            )
        fail.assert_not_called()

    def test_one_save_uses_fresh_offsets(self):
        result = self.execute()
        a, b = self.calls
        self.assertEqual([a["view"], b["view"]], ["batch_apply", "batch_verify"])
        self.assertNotEqual(a["copy"], b["copy"])
        self.assertNotEqual(
            a["ops"][1]["target"]["offset"], b["ops"][1]["target"]["offset"]
        )
        self.assertTrue(all(not op["changes"] for op in b["ops"]))
        self.assertEqual(Path(result["copy"]).read_bytes(), b"new")
        self.assertEqual(json.loads(Path(result["diff"]).read_text("utf8")), result)
        self.assertEqual(len(result["items"]), 2)
        self.assertEqual(len(list(Path(result["directory"]).iterdir())), 10)
        self.assertEqual(self.meta["sha256"], server.sha(self.source))

    def test_failure_never_publishes_a_subset(self):
        for cause in (
            "baseline",
            "check",
            "missing",
            "partial",
            "second",
            "drift",
            "timeout",
        ):

            def fail(job, timeout, cause=cause):
                r = self.run_worker(job, timeout)
                if job["view"] == "batch_apply" and cause == "baseline":
                    r["check"]["passed"] = False
                if job["view"] == "batch_verify":
                    if cause == "check":
                        r["check"]["confirmed"] = False
                    if cause == "missing":
                        (Path(job["out"]) / "check.png").unlink()
                    if cause == "partial":
                        r["values"].pop()
                    if cause == "second":
                        r["values"][1]["text"] = "unexpected"
                    if cause == "drift":
                        Path(job["copy"]).write_bytes(b"drift")
                    if cause == "timeout":
                        raise TimeoutError("late")
                return r

            with (
                self.subTest(cause=cause),
                self.assertRaises((ValueError, TimeoutError)),
            ):
                self.execute(fail)
            self.assertFalse(list(self.home.rglob("edited.vfx")))
            self.assertFalse(list(self.home.rglob("diff.json")))
            self.assertEqual(server.sha(self.source), self.meta["sha256"])

    def test_standalone_failed_check_preserves_evidence_only(self):
        self.check.update(passed=False, result="错误")
        result = batch.project_check(
            self.meta, self.status, "test", server.sha, self.run_worker
        )
        self.assertFalse(result["check"]["passed"])
        self.assertTrue(Path(result["screenshot"]).is_file())
        self.assertEqual(json.loads(Path(result["report"]).read_text("utf8")), result)
        self.assertNotIn("copy", result)
        self.assertFalse(list(Path(result["directory"]).glob("*.vfx")))
