"""Offline release verdicts and GT window evidence. No native editor is started."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gt_identity import verify_layout
from gt_verification import capture_windows, control_export, evidence, reconcile, status


def receipt():
    return dict(ok=True, state="done", source_sha256="a"*64, sha256="b"*64,
                cold_reopen=True, before=dict(errors=0, warnings=25),
                after=dict(errors=0, warnings=25),
                verified=dict(review_sizes=[], unexpected_fields=0, changed_fields=2,
                              checks=dict(before=25, after=25, added=[], removed=[])))


def window(screen="B-1", number=1, width=800, height=52):
    fields = dict(画面=screen, 种类="画面调用", 画面种类="窗口画面", 画面编号=str(number),
                  X坐标="0", Y坐标="0", 宽度=str(width), 高度=str(height))
    return dict(screen=screen, id="", kind="画面调用", fields=fields)


class ReleaseVerdict(unittest.TestCase):
    def test_verified_receipt_with_existing_warnings(self):
        data = receipt()
        check = status(data)
        self.assertEqual(check["verification"], "verified")
        self.assertTrue(check["delivery_ready"])
        self.assertEqual(check["actual_changes"], 2)
        self.assertFalse(check["review_required"])
        # A GTY layout receipt keeps checks and the edit count at top level.
        data["checks"] = data["verified"].pop("checks")
        data["verified"].pop("changed_fields")
        data["edited"] = 1
        self.assertEqual(status(data)["actual_changes"], 1)
        self.assertTrue(status(data)["delivery_ready"])

    def test_failed_blocked_review_precedence(self):
        data = receipt()
        data["verified"]["review_sizes"] = [
            dict(screen=f"B-{i}", window="W-1", before=[800,52], after=[1,1]) for i in range(1,16)]
        check = status(data)
        self.assertEqual(check["verification"], "review_required")
        self.assertEqual(check["review_count"], 15)
        self.assertTrue(check["review_required"])
        self.assertFalse(check["delivery_ready"])
        for path, bad in ((("verified","unexpected_fields"), 1),
                          (("verified","checks","added"), [["GT_W00001","警告"]]),
                          (("after","errors"), 1)):
            with self.subTest(path=path):
                case = deepcopy(data)
                node = case
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = bad
                self.assertEqual(status(case)["verification"], "blocked")
                self.assertFalse(status(case)["delivery_ready"])
                self.assertEqual(status(dict(case, ok=False))["verification"], "failed")
        for state in ("failed", "cancelled", "interrupted"):
            self.assertEqual(status(dict(data, state=state))["verification"], "failed")

    def test_missing_verification_inputs_do_not_release(self):
        for path in (("cold_reopen",), ("source_sha256",), ("sha256",), ("verified",),
                     ("verified","unexpected_fields"), ("verified","review_sizes"),
                     ("verified","checks","added"), ("after","errors")):
            with self.subTest(path=path):
                data = receipt()
                node = data
                for key in path[:-1]:
                    node = node[key]
                del node[path[-1]]
                self.assertEqual(status(data)["verification"], "incomplete")
                self.assertFalse(status(data)["delivery_ready"])

    def test_stale_or_malformed_evidence_does_not_release(self):
        for key, value in (("state", "running"), ("source_unchanged", False), ("sha256", "not-a-hash"),
                           ("source_sha256", "z"*64), ("cold_reopen", False)):
            with self.subTest(key=key):
                self.assertFalse(status(dict(receipt(), **{key:value}))["delivery_ready"])
        data = receipt()
        data["verified"]["review_sizes"] = None
        self.assertFalse(status(data)["delivery_ready"])

    def test_difference_file_preserves_unnumbered_and_nested_changes(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        data = dict(receipt(), project="project.GTX", sha256=hashlib.sha256(b"result").hexdigest())
        (root/data["project"]).write_bytes(b"result")
        base = ("画面,种类,对象ID,动作设置,监视软元件,偏置软元件,X坐标,Y坐标,宽度,高度,文本颜色\n"
                "B-1,开关,10000,点动,M1,,10,10,20,20,红\n"
                ",条件 ON,,,,,,,,,黄\n"
                "B-1,文本,,,,,20,20,10,10,绿\n")
        (root/"station_source.csv").write_text(base, "utf-8")
        (root/"after").mkdir()
        (root/"after/objects.csv").write_text(base.replace("黄","黑").replace("绿","蓝"), "utf-8")
        evidence(root, data, [{"id":"10000"}, {"ordinal":2}])
        out = json.loads((root/"differences.json").read_text("utf-8"))
        self.assertEqual(out["baseline"], "station_source.csv")
        first, second = out["changes"]
        self.assertEqual(first["after"][0]["文本颜色"], "黑")
        self.assertEqual((second["ordinal"],second["id"],second["after"]), (2,"","蓝"))
        self.assertEqual((data["planned_changes"],data["export_differences"]), (2,2))

    def test_tampered_output_cannot_generate_evidence(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        (root/"project.GTY").write_bytes(b"different")
        with self.assertRaises(ValueError):
            evidence(root, dict(receipt(), project="project.GTY"), [])
        self.assertFalse((root/"differences.json").exists())


class WindowEvidence(unittest.TestCase):
    def setUp(self):
        self.editor = SimpleNamespace(screen="B-8", series=2000)
        self.switch = dict(screen="B-3", id="10003", kind="开关", fields=dict(监视软元件="M100"))
        self.source = [self.switch, window(), window("B-3"), window("B-3",2,800,55)]
        self.station = deepcopy(self.source)
        for item in self.station[1:]:
            item["fields"].update(宽度="1", 高度="1")
        self.delta = verify_layout(self.source, self.station, {})["review_sizes"]
        self.panel = dict(logical_resolution=[800,480])
        self.sizes = {"B-1":[960,576], "W-1":[960,62], "W-2":[960,66]}

    def test_cross_environment_control_is_pre_edit_and_reproduces_only_size(self):
        with patch("layout_gt._export_open", return_value=(None,self.station)) as export:
            base, delta = control_export(self.editor, self.source, Path("before"))
            export.assert_called_once()
            self.assertEqual(base, self.station)
            self.assertEqual(delta, self.delta)
            self.assertEqual(len(delta), 3)
            proof = verify_layout(base, deepcopy(base), {})
            reconcile(proof, delta, self.sizes, deepcopy(self.sizes), "B-1", self.panel)
            self.assertEqual(proof["review_sizes"], [])
            self.assertEqual(proof["window_evidence"]["reproduced_on_source"], self.delta)
            # A change in a bound device must never be accepted as an export difference.
            self.station[0]["fields"]["监视软元件"] = "M101"
            with self.assertRaises(ValueError):
                control_export(self.editor, self.source, Path("before"))

    def test_same_environment_difference_survives_source_control(self):
        edited = deepcopy(self.station)
        edited[2] = window("B-3")
        proof = verify_layout(self.station, edited, {})
        reconcile(proof, self.delta, self.sizes, self.sizes, "B-1", self.panel)
        self.assertEqual(len(proof["review_sizes"]), 1)
        self.assertEqual(proof["review_sizes"][0]["screen"], "B-3")
        data = receipt()
        data["verified"].update(proof)
        self.assertEqual(status(data)["verification"], "review_required")

    def test_wrong_scale_or_missing_reference_keeps_every_review(self):
        for sizes, panel in ((dict(self.sizes, **{"B-1":[960,577]}), self.panel),
                             ({}, self.panel), (self.sizes, {})):
            with self.subTest(sizes=sizes, panel=panel):
                data = receipt()
                reconcile(data["verified"], self.delta, sizes, sizes, "B-1", panel)
                self.assertEqual(data["verified"]["review_sizes"], self.delta)
                self.assertFalse(status(data)["delivery_ready"])

    def test_unproven_window_is_not_hidden_by_other_windows(self):
        for missing in (True, False):
            with self.subTest(missing=missing):
                sizes = deepcopy(self.sizes)
                if missing:
                    del sizes["W-2"]
                else:
                    sizes["W-2"][1] += 1
                proof = dict(review_sizes=[])
                reconcile(proof, self.delta, sizes, sizes, "B-1", self.panel)
                self.assertEqual(proof["review_sizes"], [self.delta[2]])

    def test_actual_dimension_changes_are_blocked(self):
        changed = deepcopy(self.sizes)
        changed["W-2"][1] += 1
        with self.assertRaises(ValueError):
            reconcile(dict(review_sizes=[]), self.delta, self.sizes, changed, "B-1", self.panel)
        edited = deepcopy(self.source)
        edited[-1]["fields"]["高度"] = "54"
        with self.assertRaises(ValueError):
            verify_layout(self.source, edited, {})
        invalid = dict(self.delta[0], before=(800,50), after=(800,52))
        with self.assertRaises(ValueError):
            reconcile(dict(review_sizes=[]), [invalid], self.sizes, self.sizes, "B-1", self.panel)

    def test_no_window_references_do_not_open_any_editor_pages(self):
        with patch("layout_gt._export_open") as export, patch("gt_patch.capture") as capture:
            self.assertEqual(control_export(self.editor, [self.switch], Path("before")), ([self.switch], []))
            self.assertEqual(capture_windows(self.editor, [], "B-1", Path("before")), {})
            many = [dict(window=f"W-{i}") for i in range(1,65)]
            self.assertEqual(capture_windows(self.editor, many, "B-1", Path("before")), {})
            export.assert_not_called()
            capture.assert_not_called()

    def test_capture_deduplicates_windows_and_restores_page(self):
        from contextlib import nullcontext
        def preview(path):
            return nullcontext(SimpleNamespace(size=tuple(self.sizes[path.stem])))
        with patch("gt_patch.capture") as capture, patch("gt_page_editor.open_page") as restore, \
                patch("PIL.Image.open", side_effect=preview):
            sizes = capture_windows(self.editor, self.delta, "B-1", Path("before"))
            self.assertEqual(sizes, self.sizes)
            capture.assert_called_once_with(self.editor, ["B-1","W-1","W-2"], Path("before"))
            self.assertEqual(restore.call_args.args[:2], (self.editor,"B-8"))
