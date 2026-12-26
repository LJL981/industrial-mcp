import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
import worker
from timeouts import time_limit


class Tests(unittest.TestCase):
    def test_deadline_cancels_after_success(self):
        fired = []
        with time_limit(60, lambda: fired.append(True)) as expired:
            self.assertFalse(expired.is_set())
        self.assertFalse(expired.is_set())
        self.assertFalse(fired)

    def test_deadline_expires_and_closes_own_child(self):
        with subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as proc:
            with time_limit(0.05, proc.kill) as expired:
                proc.communicate()
            self.assertTrue(expired.is_set())
            self.assertNotEqual(proc.returncode, 0)

    @patch(
        "server.vt_status",
        return_value={"major_supported": True, "file_version": "8.56"},
    )
    @patch("server.subprocess.Popen")
    def test_modified_snapshot_rejected_before_binding(self, popen, _status):
        proc = popen.return_value.__enter__.return_value
        proc.returncode = 0

        def modified(raw):
            job = json.loads(raw)
            self.assertEqual(job["view"], "refs")
            Path(job["copy"]).write_bytes(b"edited")
            return "{}", ""

        proc.communicate.side_effect = modified
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "t.vfx"
            source.write_bytes(b"00-lh5-" + bytes(30))
            before = server.sha(source)
            with self.assertRaisesRegex(RuntimeError, "副本发生变化"):
                server.vt_bindings(str(source))
            self.assertEqual(before, server.sha(source))
        proc.kill.assert_not_called()

    @patch(
        "server.vt_status",
        return_value={"major_supported": True, "file_version": "8.56"},
    )
    @patch("server.subprocess.Popen")
    def test_empty_fast_path_stays_native_only(self, popen, _status):
        proc = popen.return_value.__enter__.return_value
        proc.returncode = 0
        proc.communicate.return_value = ("{}", "")
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("server.bindings.build", return_value={}) as build,
        ):
            source = Path(tmp) / "t.vfx"
            source.write_bytes(b"00-lh5-" + bytes(30))
            server.vt_bindings(str(source), verify_positions=False)
            self.assertEqual(
                json.loads(proc.communicate.call_args.args[0])["view"], "refs_only"
            )
            data = build.call_args.args[1]
            self.assertFalse(data["verify_positions"])
            self.assertTrue(data["source_hash_verified"])
            self.assertEqual(data["version"], server.VERSION)

    def test_titles(self):
        self.assertTrue(worker.active("页号10 基本画面", "10"))
        self.assertFalse(worker.active("页号100 基本画面", "10"))
        self.assertTrue(worker.active("全局窗口 No.G0000", "G0000"))
        self.assertFalse(worker.active("全局窗口 No.G0000", "0"))

    def test_bad_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "损坏.vfx"
            p.write_bytes(b"bad")
            for path in [str(p), "relative.vfx", str(p.with_suffix(".exe"))]:
                with self.assertRaises(ValueError):
                    server.vt_project(path)

    def test_limits(self):
        for pages in [[], ["1", "1"], list(map(str, range(21)))]:
            with self.assertRaises(ValueError):
                server.vt_capture("ignored", pages)

    @patch("server.run_native")
    def test_routes(self, native):
        server.vt_pages("file")
        native.assert_called_once_with("file")
        server.vt_capture("file", ["G0000"], "editor")
        native.assert_called_with("file", ["G0000"], "editor")

    @patch("server.vt_status", return_value=dict(major_supported=True))
    def test_copy_change_detected(self, status):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "a.vfx"
            source.write_bytes(b"00-lh5-" + bytes(30))
            with patch(
                "server.shutil.copyfile",
                side_effect=lambda p, d: d.write_bytes(b"changed"),
            ):
                with self.assertRaisesRegex(RuntimeError, "复制期间"):
                    server.vt_pages(str(source))


if __name__ == "__main__":
    unittest.main()
