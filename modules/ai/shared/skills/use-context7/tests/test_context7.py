#!/usr/bin/env python3
"""Test the Context7 client against a stand-in httpx."""

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
os.environ["HOME"] = tempfile.mkdtemp()

TOOL_RESULT = {}


class Response:
    headers = {"content-type": "application/json"}

    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class Client:
    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, json=None, headers=None):
        if json.get("method") == "tools/call":
            return Response({"jsonrpc": "2.0", "id": json["id"], "result": TOOL_RESULT})
        return Response({"jsonrpc": "2.0", "id": json.get("id"), "result": {}})


httpx = types.ModuleType("httpx")
httpx.Client = Client
sys.modules["httpx"] = httpx

spec = importlib.util.spec_from_file_location("context7", SHARED / "skills/use-context7/scripts/context7.py")
context7 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context7)
context7._get_api_key = lambda: "key"


def query(result):
    TOOL_RESULT.clear()
    TOOL_RESULT.update(result)
    out = io.StringIO()
    argv = sys.argv
    sys.argv = ["context7", "query", "/a/b", "how"]
    try:
        with contextlib.redirect_stdout(out):
            try:
                context7.main()
                code = 0
            except SystemExit as e:
                code = e.code
    finally:
        sys.argv = argv
    return code, out.getvalue()


class Context7Tests(unittest.TestCase):
    def test_a_failed_tool_call_exits_1_and_prints_nothing_as_documentation(self):
        code, out = query({"content": [{"type": "text", "text": "Library not found"}], "isError": True})
        self.assertIn("Library not found", str(code))
        self.assertEqual(out, "")

    def test_a_good_call_prints_its_text(self):
        code, out = query({"content": [{"type": "text", "text": "Use the router."}]})
        self.assertEqual(code, 0)
        self.assertIn("Use the router.", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
