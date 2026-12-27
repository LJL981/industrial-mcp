import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import gt_background as bg
import gt_diagnostics as diag
import layout_gt
from gt_context import error
from gt_palette import Phases, ready_display


class Regression(IsolatedAsyncioTestCase):
    def test_long_utf16_path(self):
        path = "工程" * 70 + "📂.csv"
        with patch.object(layout_gt.gui,"IsWindowEnabled",return_value=True), \
             patch.object(layout_gt.gui,"SendMessage"), \
             patch.object(layout_gt,"readtext",return_value=path) as read:
            layout_gt.set_edit(1,path)
            self.assertGreaterEqual(read.call_args.args[1],len(path.encode("utf-16-le"))//2+2)
            read.return_value = path+"x"
            with self.assertRaises(RuntimeError):
                layout_gt.set_edit(1,path)

    def test_display_wait(self):
        with patch("gt_display.read_display",side_effect=[{},{"model":"A"}]) as read, patch("gt_palette.time.sleep"):
            self.assertEqual(ready_display(None),{"model":"A"})
            self.assertEqual(read.call_count,2)

    def test_display_timeout(self):
        with patch("gt_display.read_display",return_value={}) as read, patch("gt_palette.time.sleep"):
            with self.assertRaises(TimeoutError):
                ready_display(None)
            self.assertEqual(read.call_count,5)

    async def test_failed_patch(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ,LOCALAPPDATA=folder,
                GT_MCP_DIAGNOSTICS="1",GT_MCP_JOURNAL=str(Path(folder)/"mru.jsonl")):
            async def fail(*args):
                with bg._observe(Path(folder),args[-1]):
                    phases = Phases()
                    phases.mark("open")
                    phases.mark("baseline")
                    raise TimeoutError("SECRET")
            with patch.object(bg,"_execute",fail), self.assertRaises(TimeoutError) as raised:
                await bg.execute("gt_gtx_patch",{})
            data = error(raised.exception)
            self.assertEqual(data["stage"],"baseline")
            self.assertIn("open",data["phase_ms"])
            self.assertEqual(data["error_code"],"TIMEOUT")
            self.assertFalse(data["retryable"])
            diag.record("full","gt_gtx_patch","TIMEOUT",time.perf_counter(),data)
            log = next(Path(folder).rglob("*.jsonl")).read_text()
            self.assertIn(data["call_id"],log)
            self.assertNotIn("SECRET",log)
