"""Synthetic EditorC_ed4 fragments only. No customer or vendor samples required."""

import struct
import unittest
import zlib

import bindings
import offline
import position_check
import record_evidence as evidence


def integer(n):
    return struct.pack("<I", n)


def wide(s):
    if not s:
        return integer(0)
    raw = (s + "\0").encode("utf-16le")
    return integer(len(raw) // 2) + raw


def table():
    root = wide("Group") + struct.pack("<IHI", 0x10120, 350, 12)
    root += wide("3") + wide("ignored") + wide("1") + integer(0)
    typ = wide("Type") + struct.pack("<HIH", 12, 64, 0)
    member = wide("Field") + struct.pack("<IHIH", 4, 303, 0, 12) + bytes(12)
    return integer(1) + root + integer(1) + typ + integer(1) + member + integer(0)


def compressed(data):
    z = zlib.compress(data)
    payload = integer(len(z)) + z + bytes(len(z) % 2)
    return b"VA\0\4" + integer(len(payload)) + integer(0) + payload


def operand(number, mode=0x7101, dtype=303, count=1):
    return struct.pack(
        "<13H", mode, 1, 0, 0, 1, 0, 0, dtype, number >> 16, number & 65535, 0, 0, count
    )


def label():
    return struct.pack("<9H", 137, 12, 22, 0, 0, 48, 4, 1, 9) + b"q\0\0\0"


def numeric(index):
    buf = bytearray(218)
    struct.pack_into("<5H", buf, 0, 90, 10, 20, 50, 40)
    struct.pack_into("<4H", buf, 82, 48, 42, 1, 10)
    buf[-62:-10] = operand(index) * 2
    return bytes(buf[:-10]) + label()


def synthetic(parts, va=None):
    screen = b"".join(parts)
    output = {"controls": [], "texts": []}
    prefix = b"PG\0\4" + integer(475708) + bytes(475712)
    prefix += b"SC\0\4" + struct.pack("<4I", 1, 11, len(screen), 0)
    offline.screen(screen, len(prefix), "7", 11, output)
    return prefix + screen + (compressed(table()) if va is None else va), output[
        "controls"
    ]


def refs(idx):
    return (f"[00]Group[{idx}].Field", "W", "7", "B", "q")


def assign(parts, first, full, va=None):
    data, controls = synthetic(parts, va)
    rows, _ = bindings.associate(controls, first, full)
    evidence.annotate(data, rows, first, full)
    return rows


class RecordTests(unittest.TestCase):
    def test_lookup_uses_structure_stride_and_lower_bound(self):
        db = evidence.Variables.from_stream(compressed(table()))
        self.assertEqual(db.lookup(refs(2)[0], "W"), (303, 0x10164, 1))
        for name in (
            "[01]Group[2].Field",
            "[00]Group.Field",
            "[00]Group[0].Field",
            "[00]Group[4].Field",
            "[00]Group[1].Missing",
            "[00]Group[1].Field[0]",
        ):
            self.assertIsNone(db.lookup(name, "W"))
        self.assertIsNone(db.lookup(refs(2)[0], "B"))

    def test_unknown_or_truncated_variable_tables(self):
        ok = compressed(table())
        for raw in (
            b"",
            ok + ok,
            ok[:-1],
            compressed(table() + b"\0"),
            compressed(integer(999999)),
        ):
            with self.assertRaises(ValueError):
                evidence.Variables.from_stream(raw)
        rows = assign([numeric(0x10124), numeric(0x10164)], [refs(1)], [refs(1)], b"")
        self.assertFalse(any(x["references"] for x in rows))

    def test_same_position_and_label_different_indices(self):
        primary = [refs(1), refs(2)]
        rows = assign(
            [numeric(0x10164), numeric(0x10124)], primary, list(reversed(primary))
        )
        self.assertEqual(
            [x["references"][0]["address"] for x in rows], [refs(2)[0], refs(1)[0]]
        )
        for row in rows:
            self.assertEqual(row["status"], "record_verified")
            self.assertEqual(
                row["record"]["fields"][0]["address"], row["references"][0]["address"]
            )

    def test_no_commit_when_unconfirmed_or_overallocated(self):
        for first, full in (
            ([refs(1)], []),
            ([], [refs(1)]),
            ([refs(1)], [refs(1)]),
            ([refs(1)], [refs(1), refs(1)]),
            ([refs(1)], [refs(2)]),
        ):
            rows = assign([numeric(0x10124)] * 2, first, full)
            self.assertFalse(any(x["references"] for x in rows))

    def test_shared_address_requires_native_multiplicity(self):
        native = [(*refs(1)[:4], "q q")]
        rows = assign([numeric(0x10124)] * 2, native, native)
        self.assertTrue(all(x["status"] == "record_verified" for x in rows))

    def test_layout_boundary_and_value_pair(self):
        buf = bytearray(numeric(0x10124))
        row = {"offset": 218, "anchor_x": 12, "anchor_y": 22}
        self.assertIsNone(evidence.identify(buf, row, 1))
        self.assertIsNone(evidence.identify(buf, dict(row, anchor_y=23), 0))
        buf[218 - 36 + 18] ^= 1
        self.assertIsNone(evidence.identify(buf, row, 0))

    def test_message_device_is_distinct_from_constant(self):
        buf = bytearray(218)
        struct.pack_into("<5H", buf, 0, 0x52, 10, 20, 30, 40)
        struct.pack_into("<I", buf, 18, 0x8460)
        struct.pack_into("<HH", buf, 102, 0x140, 1)
        struct.pack_into("<I", buf, 120, 0x141)
        buf[-48:-22] = operand(0x10124, 0x101)
        struct.pack_into("<HHII", buf, 196, 0x120, 1, 0, 0x10164)
        row = {"offset": 218, "anchor_x": 12, "anchor_y": 22}
        proof = evidence.identify(buf, row, 0)
        self.assertEqual(proof["kind"], "message_operand")
        self.assertEqual([f["index"] for f in proof["fields"]], [0x10124])
        buf[196] ^= 1
        self.assertIsNone(evidence.identify(buf, row, 0))

    def test_trend_requires_matching_series_length(self):
        buf = bytearray(984)
        row = {"offset": 984, "anchor_x": 12, "anchor_y": 22}
        struct.pack_into("<5H", buf, 0, 112, 10, 20, 50, 40)
        struct.pack_into("<H", buf, 34, 18)
        buf[-114:-10] = (
            operand(1, 257)
            + operand(2, 257)
            + operand(3, 257, count=18)
            + operand(4, 257, 10)
        )
        self.assertEqual(evidence.identify(buf, row, 0)["kind"], "trend")
        struct.pack_into("<H", buf, 34, 19)
        self.assertIsNone(evidence.identify(buf, row, 0))

    def test_compound_switch_requires_matching_coordinate(self):
        buf = bytearray(366)
        struct.pack_into("<10H", buf, 0, 191, 10, 20, 50, 40, 0, 2, 180, 10, 20)
        for pos in (56, 242):
            struct.pack_into("<4H", buf, pos, 49, 0, 106, 1)
        buf[-196:-170] = operand(0x10124, 257)
        struct.pack_into("<3H", buf, 208, 183, 10, 20)
        row = {"offset": 366, "anchor_x": 12, "anchor_y": 22}
        self.assertEqual(evidence.identify(buf, row, 0)["fields"][0]["index"], 0x10124)
        buf[210] += 1
        self.assertIsNone(evidence.identify(buf, row, 0))

    def test_navigation_requires_all_sibling_references(self):
        for extra in ([], [refs(3)]):
            rows = assign([numeric(0x10124), numeric(0x10164)], [refs(1)], [refs(1)])
            nav = rows[1]
            nav.update(anchor_x=44, record={"kind": "page_switch"})
            check = dict(
                nav,
                kind="开关",
                box=[42, 20, 100, 70],
                reason="inspected",
                actions=[{"function": "页切换", "addresses": []}],
            )
            bindings.reconcile(rows, [check], [refs(1)], [refs(1), *extra])
            self.assertEqual(
                nav["status"], "duplicate_label" if extra else "page_switch_observed"
            )
            self.assertFalse(nav["references"])

    def test_navigation_alone_is_not_close_proof(self):
        for native, flags, ok, prompt, expected in (
            ([], 0x2000, True, True, True),
            ([], 0, True, True, False),
            ([], 0x2000, False, True, False),
            ([], 0x2000, True, False, False),
            ([("M1", "B", "7", "1", "q")], 0x2000, True, True, False),
        ):
            row = {
                "label": "q",
                "page": "7",
                "window": "1",
                "anchor_x": 12,
                "anchor_y": 22,
                "offset": 400,
                "references": [],
                "status": "no_unique_reference",
                "record": {"kind": "window_switch", "family": 5, "flags": flags},
            }
            check = dict(
                row,
                view_verified=ok,
                reason="native_close_prompt",
                prompt="无法关闭当前显示的窗口。" if prompt else "unknown",
            )
            bindings.reconcile([row], [check], native, native)
            self.assertEqual(row["status"] == "window_action_observed", expected)

    def test_local_view_titles_are_distinct(self):
        title = "VT STUDIO - snapshot.vfx - 页号17 窗口2"
        self.assertTrue(position_check.view_matches(title, "17", "2"))
        for p, w in (("17", "B"), ("17", "1"), ("1", "2"), ("17", "aux")):
            self.assertFalse(position_check.view_matches(title, p, w))
        self.assertTrue(position_check.view_matches("全局窗口 No.G0012", "G0012", "G"))

    def test_bottom_tab_and_local_coordinates(self):
        row = {
            "window": "aux",
            "anchor_x": 12,
            "anchor_y": 22,
            "base_size": (400, 300),
            "screen_size": (400, 60),
            "screen_origin": (0, 240),
        }
        bounds = [(0, 799, 800, 0), (0, 599, 600, 0)]
        self.assertEqual(position_check.project(row, 1, bounds), [222, 479])
        row["screen_origin"] = (120, 70)
        self.assertIsNone(position_check.project(row, 1, bounds))
        row["window"] = "2"
        self.assertEqual(position_check.project(row, 1, bounds), [342, 249])


if __name__ == "__main__":
    unittest.main()
