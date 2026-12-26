"""Synthetic structure and negative tests. No local sample or native editor needed."""

import hashlib
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import offline
import server
import structure as st
import structure_service as svc
import vt_images
from edit_guard import Snapshot
from test_edit import csv_pair, static


def head():
    data = bytearray(90)
    struct.pack_into("<5H", data, 0, 1, 0, 0, 800, 480)
    name = "@0017_B\0".encode("utf-16le")
    return (
        bytes(data)
        + struct.pack("<IIII", 49, len(name) + 14, 0x5800, len(name))
        + b"\1\0\0\0\4\0"
        + name
    )


def scene(raw=None):
    s = Snapshot.__new__(Snapshot)
    if raw is None:
        raw = head() + static("left", 3).buf + static("right", 202).buf + b"\2\0"
    empty = struct.pack("<66s8H", b"", 0, *([65535] * 6), 0)
    entry = struct.pack("<66s8H", b"", 1, 1, 65535, 65535, 65535, 17, 65535, 0)
    s.directory_bytes = bytes(24) + entry + empty * 4095
    s.screens = {1: (0, raw)}
    s.pages = [("17", {"B": 1})]
    s.ids = ["17"]
    s.tables = {"controls": [], "texts": []}
    offline.screen(raw, 0, "17", 1, s.tables)
    s.buf = raw + b"UG\0\4" + bytes(4)
    s.ug_offset = len(raw)
    s.variables = s.message_alarm = b""
    return s


def operation(action, **kw):
    return st.Operation(page="17", action=action, **kw)


def obj(s):
    return [t["offset"] for t in st.simple(s, "17")]


def apply(s, op):
    pg, sc, ins, _ = st.plan(s, op)
    new = scene(sc[1])
    st.verify(s, new, op, pg, sc, ins)
    return new


def tiny_png():
    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data))
        )

    return (
        vt_images.SIGNATURE
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(5)))
        + chunk(b"IEND", b"")
    )


class StructureTests(unittest.TestCase):
    def test_native_translation(self):
        s = scene()
        offsets = obj(s)
        items = st.native_motion(s, operation("move", offsets=offsets, dx=4, dy=0))
        self.assertEqual(
            items,
            [
                {"page": "17", "offset": off, "changes": {"x": x}}
                for off, x in zip(offsets, [7, 206], strict=True)
            ],
        )
        items = st.native_motion(
            s, operation("align", offsets=offsets, edge="bottom", coordinate=100)
        )
        self.assertEqual([i["changes"] for i in items], [{"y": 63}, {"y": 63}])

    def test_native_conflict_and_noop(self):
        s = scene()
        with self.assertRaisesRegex(ValueError, "重叠"):
            st.native_motion(
                s, operation("align", offsets=obj(s), edge="left", coordinate=3)
            )
        with self.assertRaisesRegex(ValueError, "变化"):
            st.native_motion(s, operation("move", offsets=obj(s), dx=0, dy=0))

    def test_incoming_jump(self):
        s = scene()
        pg, sc, _, _ = st.plan(s, operation("page_add", new_page="23", comment=""))
        s.directory_bytes = pg
        s.screens[0] = (len(s.buf), sc[0])
        s.pages.append(("23", {"B": 0}))
        s.ids.append("23")
        s.screens[1] = (0, head() + struct.pack("<HHH", 0x8000, 23, 65535) + b"\2\0")
        with self.assertRaisesRegex(ValueError, "直接跳转"):
            st.plan(s, st.Operation(action="page_delete", page="23"))

    def test_schema(self):
        self.assertEqual(
            set(st.FIELDS),
            set(st.Operation.model_json_schema()["properties"]["action"]["enum"]),
        )
        self.assertEqual(server.vt_status()["structure_edit"]["actions"], st.FIELDS)
        for action, kw in [
            ("group", {"offsets": [3, 3]}),
            ("align", {"offsets": [1], "coordinate": 10, "edge": "top"}),
            ("page_add", {"new_page": "0091", "comment": "X"}),
            ("page_delete", {"x": 1}),
            ("move", {"offsets": [1], "dx": "2", "dy": 0}),
            ("text_add", {"text": "a\nb", "x": 3, "y": 2}),
            (
                "image_add",
                {"x": 0, "y": 0, "image_path": "x.png", "image_sha256": None},
            ),
            ("text_delete", {"offset": True}),
            ("jump", {"offset": 1, "destination": "G0000"}),
            ("page_copy", {"new_page": "19", "comment": "X", "force": True}),
        ]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                operation(action, **kw)

    def test_copy_delete(self):
        s = scene()
        b = apply(s, operation("text_copy", offset=obj(s)[0], x=450, y=50))
        self.assertEqual([r["x"] for r in st.simple(b, "17")], [3, 202, 450])
        c = apply(b, operation("text_delete", offset=obj(b)[-1]))
        self.assertEqual(s.buf, c.buf)

    def test_group_roundtrip(self):
        s = scene()
        b = apply(s, operation("group", offsets=obj(s)))
        self.assertEqual(st.simple(b, "17")[0]["group"], len(head()))
        with self.assertRaisesRegex(ValueError, "解组"):
            st.plan(b, operation("text_delete", offset=obj(b)[0]))
        c = apply(b, operation("ungroup", offsets=obj(b)))
        self.assertEqual(c.buf, s.buf)

    def test_group_nonadjacent_partial(self):
        s = scene()
        b = apply(s, operation("text_copy", offset=obj(s)[0], x=440, y=80))
        with self.assertRaisesRegex(ValueError, "相邻"):
            st.plan(b, operation("group", offsets=obj(b)[::2]))
        g = apply(b, operation("group", offsets=obj(b)))
        with self.assertRaisesRegex(ValueError, "同组"):
            st.plan(g, operation("ungroup", offsets=obj(g)[:2]))

    def test_layer(self):
        s = scene()
        b = apply(s, operation("layer", offset=obj(s)[0], direction="front"))
        self.assertEqual(st.simple(b, "17")[-1]["text"], "left")
        c = apply(b, operation("layer", offset=obj(b)[1], direction="back"))
        self.assertEqual(c.buf, s.buf)

    def test_alignment_inclusive(self):
        s = scene()
        b = apply(s, operation("align", offsets=obj(s), edge="bottom", coordinate=120))
        self.assertEqual([r["y"] for r in st.simple(b, "17")], [83, 83])
        c = apply(b, operation("move", offsets=obj(b), dx=4, dy=-63))
        self.assertEqual(
            [(r["x"], r["y"]) for r in st.simple(c, "17")], [(7, 20), (206, 20)]
        )

    def test_invalid_motion(self):
        s = scene()
        for op in [
            operation("move", offsets=obj(s), dx=0, dy=0),
            operation("move", offsets=obj(s), dx=0, dy=-50),
            operation("align", offsets=obj(s), edge="right", coordinate=202),
            operation("text_copy", offset=obj(s)[0], x=700, y=50),
        ]:
            with self.assertRaises(ValueError):
                st.plan(s, op)

    def test_unknown_stop(self):
        s = scene(head() + b"\x55\0\2\0")
        with self.assertRaisesRegex(ValueError, "一级"):
            st.simple(s, "17")
        with self.assertRaises(ValueError):
            st.header(head()[:-2] + b"\2\0")

    def test_new_page(self):
        s = scene()
        pg, sc, _, _ = st.plan(s, operation("page_add", new_page="82", comment="示例"))
        self.assertEqual(sc[0][st.header(sc[0]) :], b"\2\0")
        self.assertEqual(struct.unpack_from("<H", pg, 24 + 82 + 76)[0], 82)
        _, sc, _, _ = st.plan(s, operation("page_copy", new_page="82", comment="示例"))
        self.assertEqual(sc[0][st.header(sc[0]) :], s.screens[1][1][len(head()) :])
        self.assertIn("@0082_B".encode("utf-16le"), sc[0])

    def test_page_guards(self):
        s = scene()
        with self.assertRaises(ValueError):
            st.plan(s, operation("page_delete"))
        with self.assertRaises(ValueError):
            st.plan(s, operation("page_copy", new_page="17", comment=""))
        s.pages[0][1]["1"] = 10
        with self.assertRaisesRegex(ValueError, "附属"):
            st.plan(s, operation("page_add", new_page="18", comment=""))

    def test_controls_and_metadata(self):
        s = scene()
        op = operation("group", offsets=obj(s))
        pg, sc, ins, _ = st.plan(s, op)
        for attribute in ["message_alarm", "variables", "directory_bytes"]:
            new = scene(sc[1])
            setattr(new, attribute, b"changed")
            with self.assertRaises(ValueError):
                st.verify(s, new, op, pg, sc, ins)
        with self.assertRaisesRegex(ValueError, "指定结构"):
            st.verify(s, s, op, pg, sc, ins)

    def test_reference_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            csv_pair(a)
            csv_pair(b, extra="[00]CB0010,B,23,B,L1\n")
            op = operation("page_copy", new_page="23", comment="")
            self.assertEqual(svc.references(a, b, op)["first"]["added"], 1)
            csv_pair(b, extra="[00]CB0011,B,23,B,L1\n")
            with self.assertRaisesRegex(ValueError, "引用"):
                svc.references(a, b, op)

    def test_no_stale_hash(self):
        with (
            patch.object(server, "_call_worker") as worker,
            self.assertRaisesRegex(ValueError, "SHA"),
        ):
            svc.run(
                {"path": "dummy", "sha256": "changed"},
                {},
                None,
                None,
                worker,
                "old",
                operation("page_delete"),
                False,
            )
        worker.assert_not_called()

    def test_image_guard(self):
        png = tiny_png()
        self.assertEqual(vt_images.info(png)["width"], 1)
        for data in [png[:-1], png + b"extra", png[:-4] + bytes(4), b""]:
            with self.assertRaises(ValueError):
                vt_images.info(data)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "img.png"
            p.write_bytes(png)
            with self.assertRaisesRegex(ValueError, "SHA"):
                vt_images.input_png(str(p), "0" * 64)
            self.assertEqual(
                vt_images.input_png(str(p), hashlib.sha256(png).hexdigest())[0], png
            )

    def test_png_multiplicity(self):
        s = scene()
        data = tiny_png() * 2
        s.buf = s.buf[:-4] + struct.pack("<4I", 1, 43, len(data), 0) + data
        self.assertEqual(
            [(k, i) for k, i, _ in vt_images.embedded(s)], [(43, 0), (43, 1)]
        )
        self.assertEqual(list(vt_images.embedded(s, [42])), [])
        with self.assertRaises(ValueError):
            st.verify_picture(s, {"ug_id": 43}, None)

    def test_crc_and_wrapper_rejection(self):
        self.assertEqual(st.crc(b"123456789"), 0xBB3D)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "file.vfx"
            path.write_bytes(bytes(100))
            with self.assertRaises(ValueError):
                st.envelope(path, b"test")
