"""Installer regression tests. No live client configuration or editor access."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import bootstrap
from build_kit import modules
from configure_gt import configure, inspect_config, upgrade_modes


class Installer(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.old = self.base / "GT-Designer3-MCP_0.9.12_Windows-x64"
        self.new = self.base / "新 安装"
        self.new.mkdir()
        (self.old / "profiles").mkdir(parents=True)
        (self.old / "server.py").write_text("raise AssertionError('must not run')")

    def test_upgrade_modes_only(self):
        self.assertEqual(upgrade_modes(self.old, self.new), {"default": "full"})
        previous = self.old / "profiles"
        (previous / "client-workbuddy.json").write_text('{"profile":"Full"}')
        (previous / "client-workbuddy.mcp.json").write_text('{"command":"untrusted"}')
        (previous / "client-codex.json").write_text('{"profile":"auto"}')
        modes = upgrade_modes(self.old, self.new)
        self.assertEqual(modes, {"workbuddy": "full", "codex": "auto"})
        generated = configure("workbuddy", modes["workbuddy"], self.new)
        self.assertIn(str(self.new / "server.py"), generated["args"])
        self.assertNotIn("untrusted", str(generated))
        with self.assertRaises(ValueError):
            upgrade_modes(self.old, self.new)
        self.assertEqual((previous / "client-workbuddy.json").read_text(), '{"profile":"Full"}')

    def test_invalid_modes_and_nested_upgrade_rejected(self):
        with self.assertRaises(ValueError):
            upgrade_modes(self.old, self.old / "new")
        (self.old / "profiles/client-demo.json").write_text('{"profile":"invalid"}')
        with self.assertRaises(ValueError):
            upgrade_modes(self.old, self.new)
        self.assertFalse((self.new / "profiles").exists())

    def test_duplicate_detection_does_not_disclose_config(self):
        path = self.base / "mcp.json"
        data = json.dumps({"mcpServers": {
            "gt_designer3": {"args":[str(self.new / "server.py")], "env":{"token":"SECRET"}},
            "gt_designer3_test": {"args":["SECRET",str(self.old / "server.py")]},
            "other": {"command":"SECRET", "args":["other/server.py"]}
        }})
        path.write_text(data, "utf-8-sig")
        report = inspect_config(path, self.new)
        self.assertTrue(report["duplicate_candidates"])
        self.assertEqual([row["script"] for row in report["entries"]], ["current", "different"])
        self.assertEqual(report["entries"][1]["folder_version_hint"], "0.9.12")
        self.assertNotIn("SECRET", str(report))
        self.assertEqual(path.read_text("utf-8-sig"), data)

    def test_toml_entry_and_malformed_config(self):
        configure("codex", "lite", self.new)
        path = self.new / "profiles/client-codex.toml"
        report = inspect_config(path, self.new)
        self.assertFalse(report["duplicate_candidates"])
        self.assertEqual(report["entries"][0]["script"], "current")
        path.write_text("SECRET")
        with self.assertRaises(ValueError) as error:
            inspect_config(path, self.new)
        self.assertNotIn("SECRET", str(error.exception))

    def test_ps_policy_probe_is_advisory(self):
        with patch("bootstrap.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"Restricted\r\n")
            self.assertEqual(bootstrap.execution_policy(), "Restricted")
            self.assertEqual(run.call_args.args[0][-1], "Get-ExecutionPolicy")
            self.assertNotIn("psmodulepath", {key.casefold() for key in run.call_args.kwargs["env"]})
            run.side_effect = subprocess.TimeoutExpired("powershell", 5)
            self.assertEqual(bootstrap.execution_policy(), "Unknown")

    def test_install_args_resolve_relative_paths(self):
        with patch.object(bootstrap, "ROOT", self.new), patch.object(sys, "argv",
                ["bootstrap.py", "--client", "workbuddy", "--from", str(self.old),
                 "--inspect-config", "mcp.json"]):
            args = bootstrap.install_args()
        self.assertIn("--from="+str(self.old), args)
        self.assertIn("--inspect-config="+str(Path("mcp.json").resolve()), args)
        self.assertIn("--verify", args)

    def test_module_scope(self):
        for name in ("gt_response.py", "test_v0920.py", "GTX.GTX", "tmp.py", "client.json","gt_private.py"):
            (self.base / name).touch()
        (self.new / "gt_private.py").touch()
        self.assertEqual(set(modules(self.base)), {"gt_response.py", "test_v0920.py"})
