import struct
import tempfile
import unittest
from pathlib import Path

import offline
import server
import worker


class OfflineTests(unittest.TestCase):
    def test_label_and_text(self):
        def field(kind, value):
            body = (value + "\0").encode("utf-16le")
            return struct.pack("<4H", 48, len(body), 1, kind) + body

        data = (
            struct.pack("<5H", 137, 11, 22, 0, 0) + field(9, "test") + field(8, "文字")
        )
        rows = {"controls": [], "texts": []}
        offline.screen(data, 100, "G0001", 7, rows)
        self.assertEqual(rows["controls"][0]["anchor_y"], 22)
        self.assertEqual(rows["texts"][0]["text"], "文字")

    def test_alarms_keep_gaps(self):
        table = (
            struct.pack("<IIIHHHH", 0x7800, 6, 0x40002, 0, 8, 0, 10) + b"\0\0a\0\0\0"
        )
        data = (
            b"AM\0\4"
            + bytes(32)
            + struct.pack("<II", len(table), 0)
            + table
            + bytes(507 * 8)
            + b"UG\0\4"
        )
        rows = list(offline.alarms(data, 0, {1: ("test", ["0012", "0013"])}))
        self.assertEqual([r["text"] for r in rows], ["", "a"])
        self.assertEqual(rows[1]["id_candidate"], 1)
        self.assertEqual(rows[1]["device_code_hex"], "0013")
        with self.assertRaises(ValueError):
            list(offline.alarms(data[:-4], 0, {}))

    def test_invalid_layout(self):
        with self.assertRaises(ValueError):
            offline.parse(b"invalid")

    def test_default_device(self):
        cells = [
            {"class": "Edit", "value": "[00]R000000", "enabled": False},
            {"class": "Static", "value": "[00]DM0", "enabled": True},
            {"class": "Edit", "value": "[00]DM1", "enabled": True},
        ]
        self.assertEqual(worker.address_candidates(cells), cells[2:])

    def test_point_limits(self):
        for x, label in [(-1, "x"), (1, " "), (32768, "x")]:
            with self.assertRaises(ValueError):
                server.vt_properties("unused", "0", x, 0, label)

    def test_csv(self):
        self.assertEqual(offline.safe_cell(" =1"), "' =1")
        with tempfile.TemporaryDirectory() as tmp:
            props = dict(
                label="a", kind="test", address_candidates=[dict(id=1, value="[00]DM1")]
            )
            result = offline.export_properties(
                dict(page="0", properties=props), Path(tmp)
            )
            self.assertIn(
                "[00]DM1",
                (Path(result["directory"]) / "addresses.csv").read_text("utf-8-sig"),
            )
