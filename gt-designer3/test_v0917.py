"""Offline layout lifecycle with test doubles for all editor operations."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image
from gt_batch import Placement, apply_layout
from gt_fast import digest


def move(screen="B-1", number=1, x=10):
    return Placement(screen=screen, id=number, before=(x, 2, 12, 12), after=(x+4, 2, 12, 12))


class LayoutEvidence(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "sample.gty"
        self.path.write_bytes(b"original")
        self.output = self.root / "bundle"
        self.changes = [move()]
        self.enterContext(patch("gt_background.require_private"))
        self.enterContext(patch("gt_fast.preserve", return_value=nullcontext()))
        self.enterContext(patch("gt_batch._progress"))
        self.enterContext(patch("gt_batch._edit_page", return_value={}))
        self.enterContext(patch("gt_page_editor.open_page"))
        self.enterContext(patch("gt_display.read_display", return_value={"logical_resolution": [800,480]}))
        self.editor = self.enterContext(patch("layout_gt.editor", return_value=(3000,None)))
        self.sessions = self.enterContext(patch("gt_fast.session", side_effect=self.session))
        self.audits = self.enterContext(patch("gt_fast.reports", side_effect=self.audit))
        self.images = self.enterContext(patch("gt_patch.capture", side_effect=self.capture))
        self.after_warning = self.modified_on_readback = self.changed_device = False

    @contextmanager
    def session(self, path, screen):
        w = Mock(screen="B-1", path=path)
        w.save.side_effect = lambda: path.write_bytes(b"saved")
        yield w
        if self.modified_on_readback and screen:
            path.write_bytes(b"unexpected")

    def capture(self, window, pages, folder):
        folder.mkdir()
        for page in pages:
            size = (80,8) if page.startswith("W-") else (80,48)
            Image.new("RGB", size).save(folder / (page+".png"))

    def audit(self, window, folder, timer, stage):
        folder.mkdir()
        after = stage == "after"
        self.assertEqual(window.path.read_bytes(), b"saved" if after else b"original")
        table = folder / "objects.csv"
        table.write_text(stage, "utf8")
        report = folder / "result1.csv"
        warning = "GT_W00001,警告,B-2,越界,1\n" if self.after_warning and after else ""
        report.write_text("检查\n对象画面:全部画面\n\n列\n"+warning+"数据检查结束\n", "utf8")
        rows = []
        for item in self.changes:
            box = item.after if after else item.before
            fields = dict(zip(("X坐标","Y坐标","宽度","高度"),map(str,box)))
            fields["监视软元件"] = "M2" if self.changed_device and after else "M1"
            rows.append(dict(screen=item.screen, id=str(item.id), kind="开关", fields=fields))
        return rows, dict(errors=0, warnings=int(bool(warning))), table, report

    def apply(self, **options):
        return apply_layout(self.path, self.output, self.changes, 800,
                            80 if self.changes[0].screen.startswith("W-") else 480,
                            digest(b"original"), **options)

    def test_single_file_default_preserved(self):
        self.output = self.root / "result.GTY"
        receipt = self.apply()
        self.assertNotIn("screens", receipt)
        self.assertNotIn("project", receipt)
        self.assertEqual(self.output.read_bytes(), b"saved")
        self.images.assert_not_called()

    def test_gty_merges_evidence_across_pages_without_extra_session(self):
        self.changes.extend([move(number=2, x=80),move("B-2")])
        receipt = self.apply(previews=True)
        self.assertEqual(receipt["screens"], ["B-1","B-2"])
        self.assertEqual(receipt["project"], "project.GTY")
        self.assertEqual(receipt["sha256"], digest((self.output / "project.GTY").read_bytes()))
        self.assertTrue(receipt["cold_reopen"])
        self.assertEqual(receipt["verified"]["review_sizes"], [])
        self.assertEqual(receipt["verified"]["moved"], 3)
        self.assertEqual((self.sessions.call_count,self.audits.call_count,self.images.call_count), (2,2,2))
        self.assertEqual(self.path.read_bytes(), b"original")
        for stage, images in (("before","before_preview"), ("after","preview")):
            self.assertEqual((self.output / stage / "objects.csv").read_text("utf8"),stage)
            self.assertIn("数据检查结束",(self.output / stage / "check.csv").read_text("utf8"))
            self.assertEqual({p.name for p in (self.output/images).iterdir()}, {"B-1.png", "B-2.png"})

    def test_gtx_reuses_verified_window_image(self):
        self.path = self.path.rename(self.path.with_suffix(".GTX"))
        self.editor.return_value = (2000,None)
        self.changes = [move("W-1")]
        receipt = self.apply(previews=True)
        self.assertEqual(receipt["project"], "project.GTX")
        self.assertEqual(receipt["screens"], ["W-1"])
        self.assertEqual([item.args[1] for item in self.images.call_args_list], [["B-1","W-1"],["W-1"]])
        self.assertEqual([p.name for p in (self.output/"before_preview").iterdir()], ["W-1.png"])

    def test_invalid_destination_or_large_capture_rejected_early(self):
        self.output.mkdir()
        with self.assertRaisesRegex(ValueError,"无扩展名"):
            self.apply(previews=True)
        self.changes = [move(f"B-{n}") for n in range(1,66)]
        with self.assertRaisesRegex(ValueError,"64"):
            self.apply(previews=True)
        self.sessions.assert_not_called()

    def test_warning_or_unplanned_field_stops_publication(self):
        self.after_warning = True
        with self.assertRaisesRegex(ValueError, "新增检查项"):
            self.apply(previews=True)
        self.assertFalse(self.output.exists())
        self.after_warning, self.changed_device = False, True
        with self.assertRaisesRegex(ValueError, "非计划变化"):
            self.apply(previews=True)
        self.assertFalse(self.output.exists())

    def test_changed_after_cold_reopen_stops_publication(self):
        self.modified_on_readback = True
        with self.assertRaisesRegex(ValueError,"冷重开或截图期间"):
            self.apply(previews=True)
        self.assertFalse(self.output.exists())

    def test_missing_screenshot_never_emits_project(self):
        self.images.side_effect = lambda *args: None
        with self.assertRaises(FileNotFoundError):
            self.apply(previews=True)
        self.assertFalse((self.output/"project.GTY").exists())
