"""Regression tests for cross-reference disambiguation. No VT installation needed."""

import unittest
from unittest.mock import patch

import bindings
import position_check
import server


def part(x):
    return dict(
        page="1",
        window="B",
        offset=x * 100,
        label="same",
        anchor_x=x,
        anchor_y=22,
        status="duplicate_label",
        references=[],
    )


def proof(row, *addresses):
    x = row["anchor_x"] - 2
    return dict(
        row,
        box=[x, 20, x + 45, 40],
        kind="开关",
        reason="inspected",
        actions=[dict(function="位置位", addresses=[v]) for v in addresses],
    )


def ref(dev):
    return (dev, "B", "1", "B", "same")


class PositionChecks(unittest.TestCase):
    @patch("position_check.children", return_value=[2])
    @patch("position_check.cls", side_effect=lambda w: "#32770" if w == 1 else "Static")
    @patch("position_check.text")
    def test_delayed_close_prompt(self, text, _cls, _children):
        class Desktop:
            def windows(self):
                return [1]

            def wait(self, seconds, read):
                self.first = read()
                return read()

        desktop = Desktop()
        text.side_effect = ["VT STUDIO", "", "VT STUDIO", "无法关闭当前显示的窗口。"]
        self.assertEqual(position_check.close_prompt(desktop, True), 1)
        self.assertIsNone(desktop.first)
        text.side_effect = ["VT STUDIO", "其他警告"]
        self.assertIsNone(position_check.close_prompt(desktop, False))

    def test_multi_function_per_instance(self):
        a, b = part(12), part(200)
        rows = [ref("[00]M1"), ref("[00]M2")]
        bindings.reconcile(
            [a, b], [proof(b, "[00]M1"), proof(a, "[00]M1", "[00]M2")], rows, rows
        )
        self.assertEqual([v["address"] for v in a["references"]], ["[00]M1", "[00]M2"])
        self.assertEqual([v["address"] for v in b["references"]], ["[00]M1"])
        self.assertEqual(a["status"], "position_verified")

    def test_same_anchor_and_wrong_selection(self):
        a, b = part(12), part(12)
        b["offset"] += 2
        rows = [ref("[00]M1")]
        evidence = proof(a, "[00]M1")
        bindings.reconcile([a, b], [evidence], rows, rows)
        self.assertEqual(a["verification"], "ambiguous_position")
        self.assertFalse(a["references"])
        evidence["box"][0] += 1
        bindings.reconcile([a], [evidence], rows, rows)
        self.assertFalse(a["references"])

    def test_wrong_group_partial_and_missing_evidence(self):
        rows = [ref("[00]M1")]
        for first, full in [
            (rows, []),
            ([], rows),
            (rows, [("[00]M1", "B", "1", "G", "same")]),
        ]:
            a = part(22)
            bindings.reconcile([a], [proof(a, "[00]M1")], first, full)
            self.assertFalse(a["references"])
            self.assertEqual(a["verification"], "address_conflict")
        a = part(22)
        bindings.reconcile([a], [proof(a, "[00]M1", "[00]M2")], rows, rows)
        self.assertEqual(a["verification"], "partly_confirmed")
        self.assertEqual(len(a["references"]), 1)

    def test_ambiguous_encoding_rejected(self):
        a, b = part(12), part(44)
        a["label"] = "ﾗ"
        b["label"] = "ﾘ"
        rows = [("[00]D1", "W", "1", "B", "?")]
        bindings.reconcile([a, b], [proof(a, "[00]D1")], rows, rows)
        self.assertEqual(a["verification"], "ambiguous_export_label")
        self.assertFalse(a["references"])

    def test_navigation_stays_addressless(self):
        a = part(99)
        a["status"] = "no_unique_reference"
        item = proof(a)
        item["actions"] = [dict(function="页切换", addresses=[])]
        bindings.reconcile([a], [item], [], [])
        self.assertEqual(a["status"], "page_switch_observed")
        self.assertFalse(a["references"])

    def test_mismatched_identity(self):
        a = part(99)
        item = proof(a, "[00]M1")
        item["page"] = "11"
        bindings.reconcile([a], [item], [ref("[00]M1")], [ref("[00]M1")])
        self.assertEqual(a["verification"], "not_inspected")

    def test_zoom_scroll_transform(self):
        bounds = [(0, 1433, 1289, 145), (0, 1433, 963, 426)]
        a = dict(anchor_x=219, anchor_y=366, base_size=(1024, 768))
        self.assertEqual(position_check.project(a, 0.70, bounds), [374, 283])
        a["anchor_x"] = 5000
        self.assertIsNone(position_check.project(a, 0.70, bounds))

    @patch("server.run_native")
    def test_fast_mode(self, native):
        server.vt_bindings("test", verify_positions=False)
        native.assert_called_once_with("test", view="refs_only")

    def test_global_window_offset_and_encoding(self):
        a = part(716)
        a.update(
            page="G0000",
            window="G",
            label="ﾗ",
            anchor_y=298,
            base_size=(1024, 768),
            screen_origin=(120, 136),
        )
        bounds = [(0, 1433, 1289, 145), (0, 1433, 963, 471)]
        self.assertEqual(position_check.project(a, 0.7, bounds), [806, 286])
        check = proof(a, "[00]M1")
        check["box"] = [714, 296, 816, 336]
        rows = [("[00]M1", "B", "G0000", "G", "?")]
        bindings.reconcile([a], [check], rows, rows)
        self.assertEqual(a["status"], "position_verified")

    def test_window_function_classification(self):
        a = part(88)
        item = proof(a)
        item["actions"] = [dict(function="局部窗口显示", addresses=[])]
        bindings.reconcile([a], [item], [], [])
        self.assertEqual(a["status"], "window_action_observed")
        self.assertFalse(a["references"])
