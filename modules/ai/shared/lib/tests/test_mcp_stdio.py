#!/usr/bin/env python3
"""Test MCPClient.call_tool against a fake stdio server."""

from pathlib import Path
import sys
import unittest

LIB = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.argv = sys.argv[:1]
sys.path.insert(0, str(LIB))
from mcp_stdio import MCPClient, result_text  # noqa: E402

SERVER = """
import json, sys
RESULTS = {
    "good": {"content": [{"type": "text", "text": "fine"}]},
    "bad": {"content": [{"type": "text", "text": "fetch failed"}], "isError": True},
    "mute": {"content": [], "isError": True},
}
for line in sys.stdin:
    msg = json.loads(line)
    if "id" in msg:
        result = RESULTS[msg["params"]["name"]] if msg["method"] == "tools/call" else {}
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
"""


class CallToolTest(unittest.TestCase):
    def setUp(self):
        self.client = MCPClient([sys.executable, "-c", SERVER], call_timeout=30)
        self.addCleanup(self.client.close)
        self.client.initialize(30)

    def test_returns_a_good_result(self):
        self.assertEqual(self.client.call_tool("good")["content"][0]["text"], "fine")

    def test_raises_the_text_of_a_failed_tool(self):
        with self.assertRaisesRegex(RuntimeError, "^fetch failed$"):
            self.client.call_tool("bad")

    def test_raises_when_the_failure_has_no_text(self):
        with self.assertRaisesRegex(RuntimeError, "isError"):
            self.client.call_tool("mute")

    def test_returns_the_failure_when_asked(self):
        self.assertTrue(self.client.call_tool("bad", raise_on_error=False)["isError"])


class ResultTextTest(unittest.TestCase):
    def test_joins_the_text_items_in_order(self):
        result = {"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}
        self.assertEqual(result_text(result), "a\nb")

    def test_skips_items_of_another_type(self):
        result = {"content": [{"type": "text", "text": "a"}, {"type": "image", "data": "x"}, {"type": "text", "text": "b"}]}
        self.assertEqual(result_text(result), "a\nb")

    def test_a_result_without_text_gives_an_empty_string(self):
        self.assertEqual(result_text({"content": [{"type": "image"}]}), "")
        self.assertEqual(result_text({}), "")


if __name__ == "__main__":
    unittest.main()
