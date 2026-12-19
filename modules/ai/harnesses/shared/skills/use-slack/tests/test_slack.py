#!/usr/bin/env python3
"""Test use-slack's transport against stand-ins for requests, websocket and the app."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
os.environ["HOME"] = tempfile.mkdtemp()
SCRIPTS = SHARED / "skills/use-slack/scripts"

REAL_SUBPROCESS = subprocess


class RequestException(Exception):
    pass


class Reply:
    def __init__(self, status=200, headers=None, text=""):
        self.status_code = status
        self.headers = headers or {}
        self.text = text


class Net:
    """Answers from a table of address to reply and records every call."""

    def __init__(self):
        self.table = {}
        self.calls = []

    def reset(self, table):
        self.table = table
        self.calls.clear()

    def request(self, url, via, trust_env, **kw):
        self.calls.append({"url": url, "via": via, "trust_env": trust_env, **kw})
        reply = self.table.get(url, Reply(404))
        if kw.get("allow_redirects") and reply.status_code in (301, 302, 303, 307, 308):
            return self.request(reply.headers["Location"], via, trust_env, **kw)
        return reply


NET = Net()


class FakeSession:
    def __init__(self):
        self.headers = {}
        self.trust_env = True

    def get(self, url, **kw):
        return NET.request(url, "session", self.trust_env, **kw)

    def close(self):
        pass


requests = types.ModuleType("requests")
requests.RequestException = RequestException
requests.Session = FakeSession
requests.get = lambda url, **kw: NET.request(url, "get", None, **kw)
sys.modules["requests"] = requests

websocket = types.ModuleType("websocket")
websocket.WebSocket = object
websocket.create_connection = lambda *a, **kw: (_ for _ in ()).throw(AssertionError("websocket not stubbed"))
sys.modules["websocket"] = websocket

sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("slack_under_test", SCRIPTS / "slack.py")
slack = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = slack
spec.loader.exec_module(slack)


def _no_app(*args, **kw):
    raise AssertionError("the test started or asked something of the app")


# The test's own node runs through the real subprocess; only the script's is guarded.
slack.subprocess = types.SimpleNamespace(**{**vars(REAL_SUBPROCESS), "Popen": _no_app, "run": _no_app, "check_output": _no_app})

TOKEN_BODY = '{"api_token":"xoxc-1234567890-abcdefghijklmnop"}'
TOKEN = "xoxc-1234567890-abcdefghijklmnop"


def redirect(location, status=302):
    return Reply(status, {"Location": location})


class BootstrapTests(unittest.TestCase):
    def fetch(self, table, url="https://acme.slack.com"):
        NET.reset(table)
        return slack._fetch_xoxc_via_ssb_redirect(url, "cookie")

    def reason(self, table, url="https://acme.slack.com"):
        with self.assertRaises(slack.SlackChannelError) as caught:
            self.fetch(table, url)
        return caught.exception.reason

    def test_an_off_domain_hop_is_never_requested(self):
        table = {
            "https://acme.slack.com/ssb/redirect": redirect("https://evil.example/x"),
            "https://evil.example/x": redirect("https://acme.slack.com/done"),
            "https://acme.slack.com/done": Reply(403, text=TOKEN_BODY),
        }
        self.assertEqual(self.reason(table), "ssb_left_slack")
        self.assertEqual([c["url"] for c in NET.calls], ["https://acme.slack.com/ssb/redirect"])
        self.assertTrue(all(c["allow_redirects"] is False for c in NET.calls))

    def test_every_hop_uses_a_session_that_ignores_the_environment(self):
        table = {
            "https://acme.slack.com/ssb/redirect": redirect("https://app.slack.com/next"),
            "https://app.slack.com/next": Reply(403, text=TOKEN_BODY),
        }
        self.fetch(table)
        self.assertEqual(len(NET.calls), 2)
        for call in NET.calls:
            self.assertEqual((call["via"], call["trust_env"]), ("session", False))

    def test_a_slack_hop_is_followed_with_the_cookie(self):
        table = {
            "https://acme.slack.com/ssb/redirect": redirect("https://app.slack.com/next?x=1"),
            "https://app.slack.com/next?x=1": Reply(403, text=TOKEN_BODY),
        }
        self.assertEqual(self.fetch(table), TOKEN)
        self.assertEqual([c["url"] for c in NET.calls],
                         ["https://acme.slack.com/ssb/redirect", "https://app.slack.com/next?x=1"])
        for call in NET.calls:
            self.assertEqual(call["headers"]["Cookie"], "d=cookie")

    def test_a_relative_location_stays_on_the_host(self):
        table = {
            "https://acme.slack.com/ssb/redirect": redirect("/ssb/two"),
            "https://acme.slack.com/ssb/two": Reply(403, text=TOKEN_BODY),
        }
        self.assertEqual(self.fetch(table), TOKEN)
        self.assertEqual(NET.calls[1]["url"], "https://acme.slack.com/ssb/two")

    def test_a_location_with_anything_but_a_host_is_refused(self):
        for location in (
            "https://acme.slack.com@evil.example/", "https://acme.slack.com:8443/",
            "http://acme.slack.com/", "//evil.example/x", "https://acme.slack-gov.com/x",
            "https://[::1/x", "https://acme.slack.com:99999999999/", "https://acme.slack.com\\@evil.example/",
            "https://acme.slack.com/\tx", "https://acme.sl\nack.com/", "/\\evil.example", "evil",
        ):
            with self.subTest(location=location):
                table = {"https://acme.slack.com/ssb/redirect": redirect(location)}
                self.assertEqual(self.reason(table), "ssb_left_slack")
                self.assertEqual(len(NET.calls), 1)

    def test_more_than_three_redirects_stop(self):
        table = {f"https://acme.slack.com/{p}": redirect(f"/{n}")
                 for p, n in (("ssb/redirect", "a"), ("a", "b"), ("b", "c"), ("c", "d"))}
        self.assertEqual(self.reason(table), "ssb_too_many_redirects")
        self.assertEqual(len(NET.calls), 4)

    def test_only_a_plain_https_slack_host_starts_the_request(self):
        bad = [
            "http://acme.slack.com", "https://evil.example", "https://acme.slack.com.evil.example",
            "https://acme.slack.com@evil.example", "https://evil.example\\@acme.slack.com",
            "https://acme.slack.com:443", "https://acme.slack.com.", "https://acme.slack.com/ path",
            "https://acme.slack-gov.com", " https://acme.slack.com", "https://acme.slack.com\n",
            "https://acmé.slack.com", "https://[::1", "https://acme.slack.com:99999999999",
        ]
        for url in bad:
            with self.subTest(url=url):
                self.assertEqual(self.reason({}, url), "workspace_url_not_slack")
                self.assertEqual(NET.calls, [])
        self.assertEqual(self.reason({}, ""), "workspace_url_missing")
        for url, host in (("https://acme.slack.com", "acme.slack.com"), ("https://ACME.slack.com/", "acme.slack.com"),
                          ("https://acme.enterprise.slack.com", "acme.enterprise.slack.com")):
            with self.subTest(url=url):
                self.assertEqual(self.fetch({f"https://{host}/ssb/redirect": Reply(403, text=TOKEN_BODY)}, url), TOKEN)
                self.assertEqual([c["url"] for c in NET.calls], [f"https://{host}/ssb/redirect"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
