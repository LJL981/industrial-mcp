"""Synthetic records and simulated workers. No customer projects or native software required."""

import copy
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import bindings
import edit_guard as guard
import edit_service
import native_edit
import server


def static(text="title", x=3):
    data = bytearray(36)
    struct.pack_into("<5H", data, 0, 0x86, x, 4, 120, 38)
    struct.pack_into("<H", data, 14, 64)
    data[24:27] = bytes.fromhex("01ac23")
    raw = (text + "\0").encode("utf-16le")
    record = bytes(data) + struct.pack("<4H", 48, len(raw), 1, 8) + raw
    snap = guard.Snapshot.__new__(guard.Snapshot)
    snap.ids = ["17"]
    snap.pages = [("17", {"B": 1})]
    snap.screens = {1: (0, record + b"suffix"), 2: (200, b"other")}
    snap.directory_bytes = b"directory"
    snap.message_alarm = b"messages"
    snap.variables = b"variables"
    snap.buf = record
    snap.tables = dict(
        controls=[],
        texts=[
            dict(kind="text", page="17", window="B", screen=1, text=text, offset=36)
        ],
        messages=[],
        alarms=[],
    )
    return snap


def values(text="title", x=3):
    return dict(
        x=x,
        y=4,
        width=120,
        height=38,
        text=text,
        font_size=16,
        bold=False,
        text_color="#01AC23",
    )


def csv_pair(folder, addr="[00]CB0010", extra=""):
    for mode, scope in [("first", "仅首软元件"), ("all", "所有软元件")]:
        data = bindings.FILTERS + [
            ["显示软元件", scope],
            [],
            bindings.HEADER,
            [addr, "B", "17", "B", "L1"],
            ["DM2", "W", "18", "B", "A B"],
        ]
        (folder / (mode + ".csv")).write_text(
            "".join(",".join(r) + "\n" for r in data) + extra, encoding="gbk"
        )


class GuardTests(unittest.TestCase):
    def test_schema_and_status(self):
        schema = guard.EditChanges.model_json_schema()
        self.assertEqual(schema["minProperties"], 1)
        self.assertFalse(schema["additionalProperties"])
        self.assertNotIn('"null"', json.dumps(schema))
        fields = server.vt_status()["copy_edit"]["fields_by_layout"]
        self.assertEqual(set(schema["properties"]), set().union(*fields.values()))

    def test_reject_invalid(self):
        for kw in [
            {},
            {"width": None},
            {"bold": 1},
            {"text": "a\nb"},
            {"x": False},
            {"x": -1},
            {"height": 0},
            {"text_color": "blue"},
            {"text": ""},
            {"text": "a" * 129},
            {"style": "brand"},
            {"font_size": "16"},
        ]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                guard.EditChanges(**kw)

    def test_only_explicit(self):
        result = guard.EditChanges(bold=False, x=0, text_color="#abcDEF")
        self.assertEqual(
            result.model_dump(exclude_none=True),
            {"x": 0, "bold": False, "text_color": "#ABCDEF"},
        )

    def test_target_identity(self):
        s = static()
        t = s.target("17", 36)
        self.assertEqual(t["extent"], [120, 38])
        for page, offset in [("G0017", 36), ("17", 37), ("18", 36)]:
            with self.assertRaises(ValueError):
                s.target(page, offset)
        s.pages[0][1]["1"] = 1
        with self.assertRaisesRegex(ValueError, "共享"):
            s.target("17", 36)

    def test_forbidden_change(self):
        s = static()
        t = s.target("17", 36)
        for fields in [{"text": "title"}, {"address": "[00]CB0010"}, {"width": 90}]:
            with self.assertRaises(ValueError):
                s.validate(t, fields)

    def test_cb_format(self):
        s = static()
        lamp = dict(kind="指示灯", label="L1", supported=["address"])
        s.validate(lamp, {"address": "[00]CB0042"})
        for addr in ["[01]CB0042", "[00]CB004A", "[00]CB42", "[00]DM0010"]:
            with self.assertRaises(ValueError):
                s.validate(lamp, {"address": addr})

    def test_only_authorized_reflow(self):
        a = values()
        b = values("longer") | {"height": 42}
        with self.assertRaisesRegex(ValueError, "未授权"):
            guard.differences(a, b, {"text": "longer"}, False)
        delta = guard.differences(a, b, {"text": "longer"}, True)
        self.assertEqual(set(delta), {"text", "height"})
        for after, fields in [
            (b | {"bold": True}, {"text": "longer"}),
            (a | {"x": 4, "y": 8}, {"x": 4}),
            (b, {"text": "wrong"}),
            (a, {"height": 38}),
        ]:
            with self.assertRaises(ValueError):
                guard.differences(a, after, fields, True)

    def test_disk_and_native_must_agree(self):
        s = static()
        t = s.target("17", 36)
        s.verify_values(t, values())
        for k, v in [
            ("x", 1),
            ("font_size", 10),
            ("width", 99),
            ("bold", True),
            ("text_color", "#123456"),
            ("text", "other"),
        ]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                s.verify_values(t, values() | {k: v})

    def test_single_record_diff(self):
        old = static()
        target = old.target("17", 36)
        new = static("new")
        updated = guard.disk_check(old, new, target, {"text": "new"})
        self.assertEqual(updated["text"], "new")
        for key in ("directory_bytes", "message_alarm", "variables"):
            modified = copy.deepcopy(new)
            setattr(modified, key, b"unexpected")
            with self.assertRaises(ValueError):
                guard.disk_check(old, modified, target, {"text": "new"})
        for idx in (1, 2):
            modified = copy.deepcopy(new)
            pos, raw = modified.screens[idx]
            modified.screens[idx] = (pos, raw + b"x")
            with self.assertRaises(ValueError):
                guard.disk_check(old, modified, target, {"text": "new"})

    def test_reference_count_and_owner(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = Path(temp) / "a", Path(temp) / "b"
            a.mkdir()
            b.mkdir()
            csv_pair(a)
            csv_pair(b, "[00]CB0020")
            t = dict(kind="指示灯", page="17", window="B", label="L1")

            def compare():
                return guard.reference_check(
                    a, b, t, {"address": "[00]CB0010"}, {"address": "[00]CB0020"}
                )

            self.assertEqual(len(compare()["all"]["added"]), 1)
            with self.assertRaises(ValueError):
                guard.reference_check(a, b, t, {}, {})
            csv_pair(b, "[00]CB0020", "DM2,W,18,B,A\n")
            with self.assertRaises(ValueError):
                compare()
            csv_pair(a, extra="DM0,W,17,B,L1\n")
            with self.assertRaisesRegex(ValueError, "不唯一"):
                compare()

    def test_bounds(self):
        t = {"base_size": [123, 42]}
        native_edit.bounds(values(), t)
        with self.assertRaisesRegex(ValueError, "边界"):
            native_edit.bounds(values(x=4), t)

    @patch("native_edit.post")
    @patch("native_edit.dialogs", return_value=[9])
    @patch("native_edit.children", return_value=[10])
    @patch("native_edit.cls", return_value="Static")
    @patch("native_edit.text")
    def test_unknown_save_prompt_never_approved(
        self, text, _cls, _children, _dialogs, post
    ):
        text.side_effect = lambda h, _n: {
            1: "VT STUDIO - snapshot.vfx * - 页号17 基本画面",
            9: "VT STUDIO",
            10: "更新了other.vfx。\n是否保存？",
        }[h]
        app = Mock()
        app.wait.return_value = [9]
        _dialogs.side_effect = [[], [9]]
        with self.assertRaisesRegex(ValueError, "保存提示"):
            native_edit.save_on_close(app, 1, "17")
        post.assert_called_once_with(1, 16)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "test.vfx"
        self.path.write_bytes(b"00-lh5-" + bytes(35))
        self.source = server.vt_project(str(self.path))
        self.status = dict(exe="test", file_version="8.56")
        self.calls = []
        self.dest = self.root / "Documents" / "keyence-vtstudio-mcp" / "edits"

    def worker(self, job, timeout):
        self.calls.append(job)
        out = Path(job["out"])
        f = Path(job["copy"])
        self.assertNotEqual(f, self.path)
        self.assertEqual(f.parent, out)
        self.assertGreater(timeout, 0)
        apply = job["view"] == "edit_apply"
        if apply:
            f.write_bytes(b"revised")
        csv_pair(out)
        (out / "17.png").write_bytes(b"image")
        return dict(
            values=values("new" if job["view"] == "edit_verify" else "title"),
            saved=apply,
            pages=["17"],
            pid=len(self.calls),
            zoom="100%",
        )

    def execute(self, worker=None):
        with (
            patch("edit_service.Snapshot", side_effect=[static(), static("new")]),
            patch("edit_service.Path.home", return_value=self.root),
        ):
            return edit_service.run(
                self.source,
                self.status,
                "test",
                server.sha,
                worker or self.worker,
                "17",
                36,
                self.source["sha256"],
                {"text": "new"},
            )

    def test_hash_and_version_before_worker(self):
        for ver, digest in [("8.56", "stale"), ("8.55", self.source["sha256"])]:
            with self.assertRaises(ValueError):
                edit_service.run(
                    self.source,
                    self.status | dict(file_version=ver),
                    "test",
                    server.sha,
                    self.worker,
                    "17",
                    36,
                    digest,
                    {"x": 1},
                )
        self.assertEqual(self.calls, [])

    def test_target_read_only(self):
        with patch("edit_service.Snapshot", return_value=static()):
            result = edit_service.run(
                self.source, self.status, "test", server.sha, self.worker, "17", 36
            )
        self.assertEqual(self.calls[0]["view"], "edit_target")
        self.assertEqual(result["values"], values())
        self.assertFalse(self.dest.exists())

    def test_separate_workers_and_publication(self):
        result = self.execute()
        a, b = self.calls
        self.assertEqual([a["view"], b["view"]], ["edit_apply", "edit_verify"])
        self.assertNotEqual(a["copy"], b["copy"])
        self.assertFalse(b["changes"])
        self.assertEqual(Path(result["copy"]).read_bytes(), b"revised")
        self.assertEqual(json.loads(Path(result["diff"]).read_text("utf8")), result)
        self.assertEqual(server.sha(self.path), self.source["sha256"])
        self.assertEqual(len(list(Path(result["directory"]).iterdir())), 8)

    def test_reopen_or_export_failure_never_publishes(self):
        for cause in ("timeout", "reopen", "missing", "changed", "bad_ref"):

            def bad(job, timeout, cause=cause):
                data = self.worker(job, timeout)
                if job["view"] == "edit_verify":
                    if cause == "timeout":
                        raise TimeoutError("worker timeout")
                    if cause == "missing":
                        (Path(job["out"]) / "17.png").unlink()
                    if cause == "changed":
                        Path(job["copy"]).write_bytes(b"drift")
                    if cause == "reopen":
                        data["values"]["text"] = "wrong"
                    if cause == "bad_ref":
                        csv_pair(Path(job["out"]), "[00]CB0020")
                return data

            with self.subTest(cause=cause), self.assertRaises((OSError, ValueError)):
                self.execute(bad)
            self.assertFalse(list(self.dest.glob("*")))
            self.assertEqual(server.sha(self.path), self.source["sha256"])

    def test_source_drift_blocks_next_worker(self):
        def drift(job, timeout):
            data = self.worker(job, timeout)
            self.path.write_bytes(b"external save")
            return data

        with self.assertRaisesRegex(ValueError, "源文件变化"):
            self.execute(drift)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.dest.exists())
