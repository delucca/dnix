#!/usr/bin/env python3
"""Test the Home Assistant SSE client against a stand-in httpx."""

import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
os.environ["HOME"] = tempfile.mkdtemp()

httpx = types.ModuleType("httpx")
sys.modules["httpx"] = httpx

spec = importlib.util.spec_from_file_location("home_assistant", SHARED / "skills/use-home-assistant/scripts/home-assistant.py")
ha = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ha)
ha.CONNECT_TIMEOUT = 0.5


class Response:
    def __init__(self, lines):
        self.lines = lines

    def raise_for_status(self):
        pass

    def iter_lines(self):
        return iter(self.lines)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def stand_in(lines=(), error=None):
    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def stream(self, method, url, headers=None):
            if error is not None:
                raise error
            return Response(lines)

    httpx.Client = Client


def client():
    return ha.HomeAssistantClient("http://ha.test/mcp_server/sse", "token")


class Connect(unittest.TestCase):
    def test_the_endpoint_event_sets_the_message_url(self):
        stand_in(["event: endpoint", "data: /mcp_server/messages/abc", ""])
        c = client()
        c.connect()
        self.assertTrue(c._message_url.endswith("/mcp_server/messages/abc"))

    def test_a_failed_stream_reports_the_reason(self):
        stand_in(error=RuntimeError("401 Unauthorized"))
        with self.assertRaisesRegex(RuntimeError, "SSE connection failed: 401 Unauthorized"):
            client().connect()

    def test_an_error_without_text_still_names_its_type(self):
        stand_in(error=RuntimeError(""))
        with self.assertRaisesRegex(RuntimeError, "SSE connection failed: RuntimeError"):
            client().connect()

    def test_a_stream_that_ends_without_an_endpoint_times_out(self):
        stand_in([])
        with self.assertRaisesRegex(RuntimeError, "within 0.5s"):
            client().connect()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=1)
