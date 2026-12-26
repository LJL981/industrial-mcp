import csv
import io
import unittest
from unittest.mock import patch

import bindings
import server


def control(label="X", page="0", window="B"):
    return dict(label=label, page=page, window=window)


class BindingTests(unittest.TestCase):
    def test_native_encoding_and_filters(self):
        stream = io.StringIO()
        writer = csv.writer(stream)
        for row in bindings.FILTERS + [
            ["显示软元件", "所有软元件"],
            [],
            bindings.HEADER,
            ["[00]D1", "W", "0", "B", "X"],
        ]:
            writer.writerow(row + [""] if row else [])
        raw = stream.getvalue().encode("gbk")
        self.assertEqual(
            bindings.read_csv(raw, "all"), [("[00]D1", "W", "0", "B", "X")]
        )
        for value, mode in [
            (raw, "first"),
            (raw[:-2], "all"),
            (raw.replace("所有页".encode("gbk"), b"1"), "all"),
        ]:
            with self.assertRaises(ValueError):
                bindings.read_csv(value, mode)

    def test_identity_and_many_to_many(self):
        controls = [
            control(),
            control(page="1"),
            control(window="1"),
            control(label="Y"),
            control(page="G0000", window="G"),
        ]
        rows = [
            ("D1", "W", "0", "B", "X Y"),
            ("D2", "W", "1", "B", "X"),
            ("D3", "W", "0", "1", "X"),
            ("D4", "W", "G0000", "G", "X"),
        ]
        result, review = bindings.associate(
            controls, rows, rows + [("D5", "W", "0", "B", "X")]
        )
        self.assertFalse(review)
        self.assertEqual(
            [[i["address"] for i in r["references"]] for r in result],
            [["D1", "D5"], ["D2"], ["D3"], ["D1"], ["D4"]],
        )
        self.assertEqual(result[0]["references"][1]["scope"], "expanded")

    def test_no_guessing(self):
        controls = [
            control(),
            control(),
            control("bad"),
            control("one two"),
            control("one"),
        ]
        rows = [
            ("D1", "W", "0", "B", "X"),
            ("D2", "W", "0", "B", "bad?"),
            ("D3", "W", "0", "B", "one two"),
            ("D4", "W", "报警设定", "", ""),
            ("D5", "W", "1", "B", "X"),
        ]
        records, review = bindings.associate(controls, rows, rows)
        self.assertTrue(all(not r["references"] for r in records))
        self.assertEqual(
            {r["reason"] for r in review},
            {
                "duplicate_label",
                "encoding_loss",
                "ambiguous_separator",
                "no_label",
                "native_only",
            },
        )

    def test_missing_from_all(self):
        records, review = bindings.associate(
            [control()], [("D1", "W", "0", "B", "X")], []
        )
        self.assertFalse(records[0]["references"])
        self.assertEqual(review[0]["reason"], "not_in_full_export")

    @patch("server.run_native")
    def test_tool_route(self, native):
        server.vt_bindings("test")
        native.assert_called_once_with("test", view="refs")
