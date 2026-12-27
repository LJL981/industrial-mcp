"""Linked GTY direct labels. Offline tests do not assert renderer behavior."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase

from gt_gty import LABEL_FIELDS, available, plan, verify
from native_gt import digest
from test_patch import change
from test_v0919 import switch


class VisibleLabels(TestCase):
    def setUp(self):
        self.row = switch()
        self.off = self.row["fields"]
        self.on = self.off["子记录"][0]
        self.edits = [
            change(field="字号", before="16", after="20"),
            change(field="文本颜色", before="#FFFFFF", after="ffd055"),
        ]

    def apply_fixture(self):
        after = deepcopy(self.row)
        fields = after["fields"]
        for state in (fields, fields["子记录"][0]):
            state.update(字体大小="20", 文本颜色="#FFD055")
        return after

    def test_legacy_and_labelled_samples_are_distinct(self):
        folder = Path(__file__).resolve().parent / "samples"
        self.assertEqual(digest((folder / "Sample3000.GTY").read_bytes()),
                         "0f81e15a43b7a9ab02ed0fd12449725cd1be3f9b8e7d65f921374f4b84d1b812")
        self.assertEqual(digest((folder / "Sample3000Visible.GTY").read_bytes()),
                         "afbaa58bbc1efa570c36f3ee13eef6382bdaa37bae3a0425f88641e836732450")

    def test_empty_labels_and_whitespace_do_not_imply_visible_text(self):
        for value in ("", "  "):
            self.off["文本(中)"] = self.on["文本(中)"] = value
            targets = plan([self.row], self.edits)
            proof = verify([self.row], [self.apply_fixture()], targets)
            for state in ("OFF", "ON"):
                self.assertEqual(proof["linked_readback"][0][state]["label_fields"], [])
            self.assertFalse(proof["visual_verified"])

    def test_readback_keeps_native_state_and_does_not_claim_pixels(self):
        self.off["文本(中)"] = self.on["文本(中)"] = "TEST"
        targets = plan([self.row], self.edits)
        original = self.apply_fixture()
        proof = verify([self.row], [original], targets)
        self.assertEqual(proof["changed_fields"], 2)
        self.assertFalse(proof["visual_verified"])
        for state in ("OFF", "ON"):
            self.assertEqual(proof["linked_readback"][0][state], {
                "font": "UDP黑体", "size": "20", "color": "#FFD055", "label_fields": ["文本(中)"]
            })
        self.assertEqual(original, self.apply_fixture())
        original["fields"]["子记录"][0]["文本(中)"] = "changed"
        with self.assertRaises(ValueError):
            verify([self.row], [original], targets)

    def test_all_exported_label_positions_must_match(self):
        self.assertEqual(len(LABEL_FIELDS), 5)
        for field in LABEL_FIELDS:
            with self.subTest(field=field):
                self.on[field] = "TEST"
                self.assertFalse(available([self.row], self.row))
                with self.assertRaises(ValueError):
                    plan([self.row], self.edits)
                self.off[field] = "TEST"
                self.assertTrue(available([self.row], self.row))
