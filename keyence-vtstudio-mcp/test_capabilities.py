"""V1.4 synthetic edit eligibility and geometry guards."""

import struct
import unittest
from types import SimpleNamespace

import capabilities
import edit_guard as guard
import native_edit
from test_batch import pair


class EligibilityTests(unittest.TestCase):
    def test_scanner_uses_disk_offsets(self):
        s = pair()
        rows = list(capabilities.scan(s, ["17"]))
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["status"], "candidate")
            self.assertEqual(
                s.target(row["page"], row["offset"])["supported"], row["supported"]
            )
        with self.assertRaises(ValueError):
            list(capabilities.scan(s, ["99"]))

    def test_shared_screen_blocked(self):
        s = pair()
        s.pages.append(("18", {"B": 1}))
        self.assertTrue(all(row["status"] == "blocked" for row in capabilities.scan(s)))

    def test_only_single_header(self):
        body = struct.pack("<5H", 0x5B, 15, 25, 80, 20) + bytes(40)
        self.assertEqual(guard.geometry_record(body, 0, len(body), 15, 25), (0, 0x5B))
        with self.assertRaises(ValueError):
            guard.geometry_record(body * 2, 0, len(body) * 2, 15, 25)

    def test_distinct_titles(self):
        self.assertTrue(
            native_edit.title_ok(
                "VT STUDIO - snapshot.vfx  - 全局窗口 No.G0001", "G0001", False
            )
        )
        self.assertFalse(
            native_edit.title_ok(
                "VT STUDIO - snapshot.vfx * - 页号10 窗口1", "10", True
            )
        )
        self.assertFalse(
            native_edit.title_ok(
                "VT STUDIO - snapshot.vfx - 页号10 基本画面", "10", True
            )
        )

    def test_repeated_numeric_has_two_index_slots(self):
        s = SimpleNamespace(screens={1: (0, bytes(260))})
        t = dict(
            screen=1,
            offset=218,
            start=0,
            kind="数值显示",
            layout=218,
            anchor_x=4,
            anchor_y=6,
            extent=[40, 30],
        )

        def compare(slot):
            b = bytearray(260)
            b[slot] = 13
            snapshot = SimpleNamespace(screens={1: (0, bytes(b))})
            edits = [(t, {"address": "test"})]
            return guard.normalized(s, 1, edits) == guard.normalized(snapshot, 1, edits)

        self.assertTrue(compare(172))
        self.assertTrue(compare(198))
        self.assertFalse(compare(170))
        self.assertFalse(compare(196))
