#!/usr/bin/env python3
"""Test how google_workspace.py launches its server."""

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
os.environ["HOME"] = tempfile.mkdtemp()

sys.path.insert(0, str(SHARED / "lib"))
spec = importlib.util.spec_from_file_location(
    "google_workspace", SHARED / "skills/use-google-workspace/scripts/google_workspace.py")
gw = importlib.util.module_from_spec(spec)
sys.modules["google_workspace"] = gw
spec.loader.exec_module(gw)


class CommandTests(unittest.TestCase):
    def test_server_runs_isolated(self):
        self.assertIn("--isolated", gw.build_cmd("uvx"))

    def test_server_resolves_no_later_than_the_cutoff(self):
        cmd = gw.build_cmd("uvx")
        self.assertRegex(cmd[cmd.index("--exclude-newer") + 1], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_options_come_before_the_package(self):
        cmd = gw.build_cmd("uvx")
        package = next(i for i, a in enumerate(cmd) if a.startswith("workspace-mcp@"))
        self.assertLess(cmd.index("--exclude-newer"), package)
        self.assertLess(cmd.index("--isolated"), package)


class MissingUvxTests(unittest.TestCase):
    def test_message_does_not_advise_piping_a_script_to_sh(self):
        err = io.StringIO()
        with mock.patch.object(gw.shutil, "which", return_value=None), \
                contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            gw.find_uvx()
        self.assertNotIn("| sh", err.getvalue())
        self.assertIn("uv", err.getvalue())


class ResultTextTests(unittest.TestCase):
    def test_a_result_prints_its_text_items_on_separate_lines(self):
        result = {"content": [{"type": "text", "text": "one"}, {"type": "image", "data": "x"},
                              {"type": "text", "text": "two"}]}
        with mock.patch.object(gw, "emit_text") as emit:
            gw.emit_result("docs", result)
        emit.assert_called_once_with("docs", "one\ntwo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
