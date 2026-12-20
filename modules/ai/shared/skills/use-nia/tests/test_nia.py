#!/usr/bin/env python3
"""Test nia.py against a stand-in MCP client."""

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
spec = importlib.util.spec_from_file_location("nia", SHARED / "skills/use-nia/scripts/nia.py")
nia = importlib.util.module_from_spec(spec)
sys.modules["nia"] = nia
spec.loader.exec_module(nia)


class Recorder:
    real_find_uvx = staticmethod(nia.find_uvx)
    calls = []
    opened = 0
    key_reads = 0

    class Client:
        def __init__(self, cmd, **kwargs):
            Recorder.opened += 1

        def initialize(self, timeout):
            pass

        def call_tool(self, name, arguments=None):
            Recorder.calls.append((name, arguments))
            return {"content": [{"type": "text", "text": "ok"}]}

        def close(self):
            pass

    @staticmethod
    def key():
        Recorder.key_reads += 1
        return "key"


def run(*argv):
    Recorder.calls = []
    Recorder.opened = 0
    Recorder.key_reads = 0
    nia.MCPClient = Recorder.Client
    nia.find_uvx = lambda: "uvx"
    nia.fetch_api_key = Recorder.key
    sys.argv = ["nia", *argv]
    err = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        try:
            nia.main()
        except SystemExit as e:
            code = e.code
    return code, err.getvalue()


class ResourceTypeTests(unittest.TestCase):
    def test_index_short_type_is_sent_as_the_servers_name(self):
        run("index", "https://example.com/a", "--type", "repo")
        self.assertEqual(Recorder.calls[0][1]["resource_type"], "repository")

    def test_index_servers_own_name_passes_as_given(self):
        run("index", "https://example.com/a", "--type", "repository")
        self.assertEqual(Recorder.calls[0][1]["resource_type"], "repository")

    def test_index_paper_becomes_research_paper(self):
        run("index", "https://example.com/a", "--type", "paper")
        self.assertEqual(Recorder.calls[0][1]["resource_type"], "research_paper")

    def test_read_docs_is_sent_as_documentation(self):
        run("read", "x", "--type", "docs")
        self.assertEqual(Recorder.calls[0][1]["source_type"], "documentation")

    def test_read_documentation_passes_as_given(self):
        run("read", "x", "--type", "documentation")
        self.assertEqual(Recorder.calls[0][1]["source_type"], "documentation")

    def test_grep_short_type_is_mapped(self):
        run("grep", "p", "--type", "repo")
        self.assertEqual(Recorder.calls[0][1]["source_type"], "repository")

    def test_explore_short_type_is_mapped(self):
        run("explore", "--type", "repo")
        self.assertEqual(Recorder.calls[0][1]["source_type"], "repository")


class ManageTests(unittest.TestCase):
    def test_rename_sends_identifier_type_and_new_name(self):
        run("manage", "rename", "--id", "a", "--type", "repo", "--name", "b")
        self.assertEqual(Recorder.calls, [("manage_resource", {
            "action": "rename", "identifier": "a",
            "resource_type": "repository", "new_name": "b"})])

    def test_rename_without_a_name_exits_before_key_and_client(self):
        code, err = run("manage", "rename", "--id", "a", "--type", "repo")
        self.assertEqual(code, 2)
        self.assertIn("--name", err)
        self.assertEqual((Recorder.key_reads, Recorder.opened), (0, 0))

    def test_status_without_type_exits_before_key_and_client(self):
        code, err = run("manage", "status", "--id", "a")
        self.assertEqual(code, 2)
        self.assertIn("--type", err)
        self.assertEqual((Recorder.key_reads, Recorder.opened), (0, 0))

    def test_delete_without_id_exits_before_key_and_client(self):
        code, err = run("manage", "delete", "--type", "repo")
        self.assertEqual(code, 2)
        self.assertIn("--id", err)
        self.assertEqual((Recorder.key_reads, Recorder.opened), (0, 0))

    def test_list_needs_no_flags(self):
        code, _ = run("manage", "list")
        self.assertEqual(code, 0)
        self.assertEqual(Recorder.calls, [("manage_resource", {"action": "list"})])


class CommandTests(unittest.TestCase):
    def test_server_runs_isolated_and_resolves_no_later_than_the_cutoff(self):
        cmd = nia.build_cmd("uvx")
        self.assertIn("--isolated", cmd)
        self.assertRegex(cmd[cmd.index("--exclude-newer") + 1], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_options_come_before_the_package(self):
        cmd = nia.build_cmd("uvx")
        package = next(i for i, a in enumerate(cmd) if a.startswith("nia-mcp-server@"))
        self.assertLess(cmd.index("--exclude-newer"), package)
        self.assertLess(cmd.index("--isolated"), package)

    def test_missing_uvx_message_does_not_advise_piping_a_script_to_sh(self):
        err = io.StringIO()
        with mock.patch.object(nia.shutil, "which", return_value=None), \
                contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            Recorder.real_find_uvx()
        self.assertNotIn("| sh", err.getvalue())


class ResultTextTests(unittest.TestCase):
    def test_a_result_prints_its_text_items_on_separate_lines(self):
        result = {"content": [{"type": "text", "text": "one"}, {"type": "image", "data": "x"},
                              {"type": "text", "text": "two"}]}
        with mock.patch.object(Recorder.Client, "call_tool", return_value=result), \
                mock.patch.object(nia, "emit_text") as emit:
            run("index", "https://example.com/a", "--type", "repo")
        emit.assert_called_once_with("index", "one\ntwo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
