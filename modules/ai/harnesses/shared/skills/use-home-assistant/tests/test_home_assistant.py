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


class Context:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Response(Context):
    def __init__(self, lines, status_error=None):
        self.lines = lines
        self.status_error = status_error

    def raise_for_status(self):
        if self.status_error is not None:
            raise self.status_error

    def iter_lines(self):
        return iter(self.lines)


def stand_in(lines=(), error=None, status_error=None):
    requests = []

    class Client(Context):
        def __init__(self, **kwargs):
            pass

        def stream(self, method, url, headers=None):
            requests.append((method, url))
            if error is not None:
                raise error
            return Response(lines, status_error)

    httpx.Client = Client
    return requests


def client():
    return ha.HomeAssistantClient("http://ha.test/", "token")


class Connect(unittest.TestCase):
    def test_the_endpoint_event_sets_the_message_url(self):
        requests = stand_in(["event: endpoint", "data: /mcp_server/messages/abc", ""])
        c = client()
        c.connect()
        self.assertEqual(requests, [("GET", "http://ha.test/mcp_server/sse")])
        self.assertTrue(c._message_url.endswith("/mcp_server/messages/abc"))

    def test_a_failed_stream_reports_the_reason(self):
        stand_in(error=RuntimeError("401 Unauthorized"))
        with self.assertRaisesRegex(RuntimeError, "SSE connection failed: 401 Unauthorized"):
            client().connect()

    def test_a_rejected_status_reports_the_reason(self):
        stand_in(status_error=RuntimeError("401 Unauthorized"))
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
