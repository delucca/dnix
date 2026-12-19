#!/usr/bin/env python3
"""Test use-slack's transport against stand-ins for requests, websocket and the app."""

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import shutil
import tempfile
import types
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
os.environ["HOME"] = tempfile.mkdtemp()
SCRIPTS = SHARED / "skills/use-slack/scripts"

class RequestException(Exception):
    pass


class Reply:
    def __init__(self, status=200, headers=None, text="", set_cookies=None):
        self.set_cookies = set_cookies or {}
        self.status_code = status
        self.headers = headers or {}
        self.text = text

    def json(self):
        return json.loads(self.text)


class Net:
    """Answers from a table of address to reply and records every call."""

    def __init__(self):
        self.table = {}
        self.calls = []
        self.raises = None
        self.sessions = []
        self.keylog_at_creation = []
        self.keylog_at_request = []

    def reset(self, table):
        self.table = table
        self.calls.clear()
        self.sessions.clear()
        self.keylog_at_creation.clear()
        self.keylog_at_request.clear()

    def request(self, url, via, trust_env, **kw):
        if self.raises:
            raise self.raises
        self.calls.append({"url": url, "via": via, "trust_env": trust_env, **kw})
        reply = self.table.get(url, Reply(404, text="[]"))
        if kw.get("allow_redirects") and reply.status_code in (301, 302, 303, 307, 308):
            return self.request(reply.headers["Location"], via, trust_env, **kw)
        return reply


NET = Net()


class Jar:
    def __init__(self):
        self.values = {}

    def set(self, name, value, **kw):
        self.values[name] = value


class FakeSession:
    def __init__(self):
        self.headers = {}
        self.trust_env = True
        self.cookies = Jar()
        self.closed = False
        NET.sessions.append(self)
        NET.keylog_at_creation.append(os.environ.get("SSLKEYLOGFILE"))

    def get(self, url, **kw):
        NET.keylog_at_request.append(os.environ.get("SSLKEYLOGFILE"))
        reply = NET.request(url, "session", self.trust_env, cookies=dict(self.cookies.values), **kw)
        self.cookies.values.update(getattr(reply, "set_cookies", {}))
        return reply

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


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


# The test's own node runs through the real subprocess module; only the script's is guarded.
slack.subprocess = types.SimpleNamespace(**{**vars(subprocess), "Popen": _no_app, "run": _no_app, "check_output": _no_app})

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
            self.assertEqual(call["cookies"], {"d": "cookie"})

    def test_each_workspace_gets_its_own_session_and_it_is_closed(self):
        NET.reset({
            "https://acme.slack.com/ssb/redirect": Reply(403, text=TOKEN_BODY, set_cookies={"s": "one"}),
            "https://beta.slack.com/ssb/redirect": Reply(403, text=TOKEN_BODY),
        })
        slack._fetch_xoxc_via_ssb_redirect("https://acme.slack.com", "cookie")
        slack._fetch_xoxc_via_ssb_redirect("https://beta.slack.com", "cookie")
        first, second = NET.sessions
        self.assertIsNot(first, second)
        self.assertTrue(first.closed and second.closed)
        self.assertEqual(NET.calls[1]["cookies"], {"d": "cookie"})

    def test_a_cookie_slack_sets_travels_to_the_next_slack_hop_only(self):
        table = {
            "https://acme.slack.com/ssb/redirect": Reply(302, {"Location": "/two"}, set_cookies={"s": "one"}),
            "https://acme.slack.com/two": Reply(302, {"Location": "https://evil.example/x"}, set_cookies={"t": "two"}),
            "https://evil.example/x": Reply(403, text=TOKEN_BODY),
        }
        self.assertEqual(self.reason(table), "ssb_left_slack")
        self.assertEqual([(c["url"], c["cookies"]) for c in NET.calls], [
            ("https://acme.slack.com/ssb/redirect", {"d": "cookie"}),
            ("https://acme.slack.com/two", {"d": "cookie", "s": "one"}),
        ])
        self.assertTrue(NET.sessions[0].closed)

    def test_the_key_log_file_is_out_of_the_environment_while_the_session_lives(self):
        os.environ["SSLKEYLOGFILE"] = "/tmp/keys"
        try:
            self.fetch({"https://acme.slack.com/ssb/redirect": Reply(403, text=TOKEN_BODY)})
            self.assertEqual(os.environ.get("SSLKEYLOGFILE"), "/tmp/keys")
        finally:
            del os.environ["SSLKEYLOGFILE"]
        self.assertEqual((NET.keylog_at_creation, NET.keylog_at_request), ([None], [None]))

    def test_a_failure_never_carries_the_cookie_and_closes_the_session(self):
        NET.reset({})
        NET.raises = RequestException("bad header Cookie: d=SECRET")
        try:
            with self.assertRaises(slack.SlackChannelError) as caught:
                slack._fetch_xoxc_via_ssb_redirect("https://acme.slack.com", "SECRET")
        finally:
            NET.raises = None
        self.assertEqual(caught.exception.reason, "ssb_request_failed:RequestException")
        self.assertTrue(NET.sessions[0].closed)
        NET.reset({})
        with self.assertRaises(slack.SlackChannelError) as caught:
            slack._fetch_xoxc_via_ssb_redirect("https://acme.slack.com", "a\r\nX-Evil: SECRET")
        self.assertEqual(caught.exception.reason, "d_cookie_invalid")
        self.assertEqual((NET.calls, NET.sessions), ([], []))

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
            "https://acme.slack.com/\tx", "https://acme.sl\nack.com/", "/\\evil.example", "https://acmé.slack.com/",
            "https://acme.slack.com/\x7f", "/a[b]", "https://user:pw@acme.slack.com/", "https://acme.slack.com./x",
            "https://acme.slack.com/é", "\\\\evil.example/x", "https://acme.slack.com/ x",
        ):
            with self.subTest(location=location):
                table = {"https://acme.slack.com/ssb/redirect": redirect(location)}
                self.assertEqual(self.reason(table), "ssb_left_slack")
                self.assertEqual(len(NET.calls), 1)

    def test_a_redirect_the_library_cannot_parse_leaves_slack(self):
        NET.reset({})
        NET.raises = ValueError("Invalid IPv6 URL")
        try:
            with self.assertRaises(slack.SlackChannelError) as caught:
                slack._fetch_xoxc_via_ssb_redirect("https://acme.slack.com", "cookie")
        finally:
            NET.raises = None
        self.assertEqual(caught.exception.reason, "ssb_left_slack")

    def test_a_relative_location_is_resolved_against_the_current_address(self):
        for location, expected in (
            ("next", "https://acme.slack.com/ssb/next"), ("../done", "https://acme.slack.com/done"),
            ("?next=1", "https://acme.slack.com/ssb/redirect?next=1"), ("/ssb/two#frag", "https://acme.slack.com/ssb/two"),
            ("//app.slack.com/x", "https://app.slack.com/x"), ("https://App.Slack.com/x#f", "https://app.slack.com/x"),
        ):
            for status in (301, 302, 303, 307, 308):
                with self.subTest(location=location, status=status):
                    table = {"https://acme.slack.com/ssb/redirect": redirect(location, status),
                             expected: Reply(403, text=TOKEN_BODY)}
                    self.assertEqual(self.fetch(table), TOKEN)
                    self.assertEqual(NET.calls[1]["url"], expected)

    def test_a_redirect_without_a_location_ends_the_chain(self):
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status=status):
                table = {"https://acme.slack.com/ssb/redirect": Reply(status, text=TOKEN_BODY)}
                self.assertEqual(self.fetch(table), TOKEN)
                self.assertEqual(len(NET.calls), 1)
        table = {"https://acme.slack.com/ssb/redirect": Reply(302, text="")}
        self.assertEqual(self.reason(table), "xoxc_not_in_ssb_body:status=302")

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


PAGE = "https://app.slack.com/client/T1/C1"
DISCOVERY = "http://127.0.0.1:9229/json"


class FakeSocket:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeWebSocket:
    def __init__(self, status=101):
        self.status = status
        self.closed = False

    def getstatus(self):
        return self.status

    def close(self):
        self.closed = True


class CdpTests(unittest.TestCase):
    def setUp(self):
        self.sockets = []
        self.opened = []
        self.ws = FakeWebSocket()
        self.ws_error = None

        def tcp(address, timeout=None):
            if address != ("127.0.0.1", 9229):
                raise AssertionError(f"connected to {address}")
            self.sockets.append(FakeSocket())
            return self.sockets[-1]

        def open_ws(url, **kw):
            self.opened.append((url, kw))
            if self.ws_error:
                raise self.ws_error
            return self.ws

        slack.socket = types.SimpleNamespace(create_connection=tcp)
        websocket.create_connection = open_ws
        slack._ensure_slack_cdp_ready = lambda: None
        self.client = slack.CdpClient()

    def serve(self, ws_url, status=200):
        target = {"type": "page", "url": PAGE}
        if ws_url is not None:
            target["webSocketDebuggerUrl"] = ws_url
        NET.reset({DISCOVERY: Reply(status, text=json.dumps([target]))})

    def reason(self):
        with self.assertRaises(slack.SlackChannelError) as caught:
            self.client.connect()
        return caught.exception.reason

    def test_discovery_asks_the_loopback_port_and_follows_nothing(self):
        NET.reset({DISCOVERY: redirect("http://evil.example/json")})
        self.assertIsNone(slack._cdp_targets())
        self.assertEqual(self.reason(), "cdp_unreachable")
        self.assertEqual(len(NET.calls), 2)
        for call in NET.calls:
            self.assertEqual((call["url"], call["via"], call["trust_env"], call["allow_redirects"]),
                             (DISCOVERY, "session", False, False))

    def test_a_discovery_redirect_is_nothing_and_opens_no_socket(self):
        self.serve("ws://127.0.0.1:9229/devtools/page/A", status=302)
        self.assertIsNone(slack._cdp_targets())
        self.assertEqual(self.reason(), "cdp_unreachable")
        self.assertEqual((self.sockets, self.opened), ([], []))

    def test_a_reply_that_is_not_a_list_is_nothing(self):
        for text in ('{"a": 1}', "not json", "null"):
            NET.reset({DISCOVERY: Reply(200, text=text)})
            self.assertIsNone(slack._cdp_targets())
            self.assertEqual(self.reason(), "cdp_unreachable")

    def test_a_socket_address_off_the_loopback_port_is_refused(self):
        for ws_url in (
            "ws://evil.example:9229/devtools/page/A", "ws://127.0.0.1:9230/devtools/page/A",
            "wss://127.0.0.1:9229/devtools/page/A", "ws://127.0.0.1:9229@evil.example/devtools/page/A",
            "ws://user@127.0.0.1:9229/devtools/page/A", "ws://127.0.0.1:9229/devtools/page/A?x=1",
            "ws://127.0.0.1:9229/devtools/browser/A", "ws://127.0.0.1:9229/devtools/page/../A",
            "ws://[::1:9229/devtools/page/A", "ws://127.0.0.1:99999999999/devtools/page/A",
            "ws://127.0.0.1:9229/devtools/page/A\n", "ws://127.0.0.1:9229/devtools/page/A#f", 5, ["x"],
        ):
            with self.subTest(ws_url=ws_url):
                self.serve(ws_url)
                self.assertEqual(self.reason(), "cdp_socket_not_loopback")
                self.assertEqual((self.sockets, self.opened), ([], []))

    def test_a_later_page_is_tried_when_the_first_is_off_the_loopback(self):
        targets = [{"type": "page", "url": PAGE, "webSocketDebuggerUrl": "ws://evil.example:9229/devtools/page/A"},
                   {"type": "page", "url": PAGE},
                   {"type": "page", "url": PAGE, "webSocketDebuggerUrl": "ws://127.0.0.1:9229/devtools/page/B"}]
        NET.reset({DISCOVERY: Reply(200, text=json.dumps(targets))})
        self.client.connect()
        self.assertEqual([u for u, _ in self.opened], ["ws://127.0.0.1:9229/devtools/page/B"])
        NET.reset({DISCOVERY: Reply(200, text=json.dumps(targets[:2]))})
        self.assertEqual(self.reason(), "cdp_socket_not_loopback")

    def test_a_malformed_target_entry_is_skipped(self):
        NET.reset({DISCOVERY: Reply(200, text=json.dumps(["x", 3, None, {"type": "page", "url": PAGE}]))})
        self.assertEqual(self.reason(), "cdp_target_missing_ws_url")

    def test_the_socket_is_the_script_s_own_whatever_the_proxy_says(self):
        for names in (("HTTP_PROXY", "http_proxy"), ("ALL_PROXY", "all_proxy")):
            with self.subTest(names=names):
                saved = {n: os.environ.get(n) for n in names}
                os.environ.update({n: "http://proxy.example:3128" for n in names})
                try:
                    self.sockets.clear()
                    self.opened.clear()
                    self.serve("ws://localhost:9229/devtools/page/AB-1")
                    self.client.connect()
                finally:
                    for n, v in saved.items():
                        os.environ.pop(n, None) if v is None else os.environ.__setitem__(n, v)
                url, kw = self.opened[0]
                self.assertEqual(url, "ws://127.0.0.1:9229/devtools/page/AB-1")
                self.assertIs(kw["socket"], self.sockets[0])
                self.assertEqual((kw["redirect_limit"], kw["suppress_origin"]), (0, True))
                self.assertFalse([k for k in kw if "proxy" in k])
                self.assertEqual(len(self.sockets), 1)
                self.assertTrue(all(c["trust_env"] is False for c in NET.calls))

    def test_a_socket_that_was_not_upgraded_is_refused(self):
        self.ws = FakeWebSocket(302)
        self.serve("ws://127.0.0.1:9229/devtools/page/A")
        self.assertEqual(self.reason(), "cdp_ws_not_upgraded")
        self.assertTrue(self.ws.closed)

    def test_a_handshake_that_fails_closes_the_script_s_socket(self):
        self.ws_error = OSError("refused")
        self.serve("ws://127.0.0.1:9229/devtools/page/A")
        self.assertTrue(self.reason().startswith("cdp_ws_connect_failed"))
        self.assertTrue(self.sockets[0].closed)

    def test_a_tcp_connection_that_fails_is_a_channel_error(self):
        self.serve("ws://127.0.0.1:9229/devtools/page/A")
        slack.socket = types.SimpleNamespace(create_connection=lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
        self.assertTrue(self.reason().startswith("cdp_ws_connect_failed"))



NODE_RUNNER = """
const expression = require("fs").readFileSync(0, "utf8");
globalThis.location = { origin: process.argv[1] };
globalThis.FormData = class { constructor() { this.fields = []; } append(k, v) { this.fields.push([k, v]); } };
const calls = [];
globalThis.fetch = async (url, options) => {
  calls.push({ url, mode: options.mode, redirect: options.redirect, credentials: options.credentials,
               method: options.method, form: options.body.fields });
  return { status: 200, headers: { get: () => null }, text: async () => '{"ok":true}' };
};
eval(expression).then((result) => console.log(JSON.stringify({ result, calls })));
"""


RETRY_RUNNER = """
const expression = require("fs").readFileSync(0, "utf8");
const replies = JSON.parse(process.argv[1]);
globalThis.location = { origin: "https://app.slack.com" };
globalThis.FormData = class { append() {} };
const waits = [];
globalThis.setTimeout = (fn, ms) => { waits.push(ms); fn(); };
let n = 0;
globalThis.fetch = async () => {
  const [status, retryAfter, text] = replies[Math.min(n++, replies.length - 1)];
  return { status, headers: { get: () => retryAfter }, text: async () => text };
};
eval(expression).then((result) => console.log(JSON.stringify({ result, waits, fetches: n })));
"""


class PageFetchTests(unittest.TestCase):
    def setUp(self):
        self.client = slack.CdpClient()
        self.expressions = []
        self.client._eval = lambda expression: self.expressions.append(expression) or {"ok": True}

    def run_in_node(self, origin):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required for this test")
        done = subprocess.run([node, "-e", NODE_RUNNER, origin], input=self.expressions[-1],
                                   capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def retried(self, replies):
        self.client.slack_api("/api/conversations.info", "tok")
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is required for this test")
        done = subprocess.run([node, "-e", RETRY_RUNNER, json.dumps(replies)], input=self.expressions[-1],
                                   capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_429_waits_for_retry_after_capped_at_thirty_seconds(self):
        seen = self.retried([[429, "5", ""], [429, "999", ""], [429, None, ""], [200, None, '{"ok":true}']])
        self.assertEqual((seen["result"], seen["waits"], seen["fetches"]), ({"ok": True}, [5000, 30000, 2000], 4))

    def test_a_ratelimited_body_backs_off_and_retries(self):
        limited = [200, None, '{"ok":false,"error":"ratelimited"}']
        seen = self.retried([limited, limited, [200, None, '{"ok":true}']])
        self.assertEqual((seen["result"], seen["waits"], seen["fetches"]), ({"ok": True}, [1000, 2000], 3))

    def test_retries_stop_after_four_attempts(self):
        seen = self.retried([[429, "1", ""]])
        self.assertEqual((seen["result"], seen["fetches"]), ({"ok": False, "error": "exceeded_max_retries"}, 4))

    def test_a_reply_that_is_not_json_is_an_error_value(self):
        seen = self.retried([[502, None, "<html>"]])
        self.assertEqual(seen["result"], {"ok": False, "error": "non_json_response:502"})

    def test_only_an_https_slack_page_is_the_renderer(self):
        def page(url):
            return slack._is_workspace_page({"type": "page", "url": url})
        self.assertFalse(page("http://app.slack.com/client/T1"))
        self.assertFalse(page("https://app.slack.com.evil.example/client/T1"))
        for url in ("https://app.sla\tck.com/client/T1", "https://app.slack.com/client/T1\n",
                    "https://app.slack.com/client/\x00T1", "https://app.slack.com/client/ T1", None, 5, ["x"],
                    "https://[::1/client", "https://app.slack.com/ssb/signin"):
            self.assertFalse(page(url), url)
        self.assertFalse(slack._is_workspace_page({"type": "background_page", "url": "https://app.slack.com/client/T1"}))
        self.assertTrue(page("https://app.slack.com/client/T1"))

    def test_the_transport_refuses_a_path_outside_api(self):
        for path in ("//evil.example/x", "/api/a?b", "/api/a\n", "/api/a..b", "/api/", "https://evil.example/api/a", ""):
            with self.subTest(path=path):
                with self.assertRaises(slack.SlackChannelError) as caught:
                    self.client.slack_api(path, "tok")
                self.assertEqual(caught.exception.reason, "bad_api_path")
        self.assertEqual(self.expressions, [])

    def test_a_parameter_cannot_take_the_place_of_the_path_or_the_token(self):
        self.client.slack_api("/api/conversations.info", "tok", path="/api/chat.postMessage", token="other")
        seen = self.run_in_node("https://app.slack.com")
        call = seen["calls"][0]
        self.assertEqual(call["url"], "https://app.slack.com/api/conversations.info")
        self.assertEqual(dict(call["form"]), {"path": "/api/chat.postMessage", "token": "tok"})
        self.assertEqual(len(call["form"]), 2)

    def test_the_page_fetches_slack_only(self):
        self.client.slack_api("/api/conversations.info", "tok", channel="C1")
        seen = self.run_in_node("https://app.slack.com")
        self.assertEqual(len(seen["calls"]), 1)
        call = seen["calls"][0]
        self.assertEqual(call["url"], "https://app.slack.com/api/conversations.info")
        self.assertEqual((call["mode"], call["redirect"], call["credentials"], call["method"]),
                         ("same-origin", "error", "include", "POST"))
        self.assertEqual(dict(call["form"])["token"], "tok")
        elsewhere = self.run_in_node("https://evil.example")
        self.assertEqual(elsewhere["calls"], [])
        self.assertEqual(elsewhere["result"], {"ok": False, "error": "renderer_left_slack"})



class RawClient:
    def __init__(self):
        self.calls = []

    def slack_api(self, path, token, /, **params):
        self.calls.append((path, token, params))
        return {"ok": True}

    def close(self):
        pass


class RawTests(unittest.TestCase):
    def setUp(self):
        self.client = RawClient()
        self.connections = 0
        auth = slack.WorkspaceAuth("T1", "acme", "Acme", "", "xoxc-acme", "cookie")

        def connect():
            self.connections += 1
            return [auth], self.client

        slack._connect = connect

    def raw(self, method, args=None, yes=False):
        namespace = types.SimpleNamespace(method=method, args=args, yes=yes, workspace=None)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return slack.cmd_raw(namespace)

    def test_writes_need_yes(self):
        for method in ("chat.postMessage", "users.profile.set", "users.setPhoto", "users.setPresence", "reactions.add",
                       "conversations.invite", "files.upload"):
            with self.subTest(method=method):
                self.assertEqual(self.raw(method), 2)
        self.assertEqual(self.connections, 0)

    def test_a_read_that_is_not_named_needs_yes(self):
        for method in ("foo.list", "admin.users.list", "search.modules", "users.foo"):
            with self.subTest(method=method):
                self.assertEqual(self.raw(method), 2)
        self.assertEqual(self.connections, 0)

    def test_a_method_that_is_not_a_name_is_refused_even_with_yes(self):
        for method in ("chat.postMessage?x=.list", "//evil.example/x.list", "/api/../x", "users.list#a",
                       "users..list", "users.list.", "users.list\n", "", "/api//users.list"):
            for yes in (False, True):
                with self.subTest(method=method, yes=yes):
                    self.assertEqual(self.raw(method, yes=yes), 2)
        self.assertEqual(self.connections, 0)

    def test_args_are_read_before_connecting(self):
        for args in ("{bad", "[1]", '{"token":"x"}', "", '{"count":NaN}', '{"a":Infinity}', '{"a":-Infinity}'):
            with self.subTest(args=args):
                self.assertEqual(self.raw("users.list", args), 2)
        self.assertEqual(self.connections, 0)

    def test_named_reads_run_without_yes(self):
        for method in ("conversations.info", "reactions.get", "/api/users.list", "api/users.list"):
            with self.subTest(method=method):
                self.client.calls.clear()
                self.assertEqual(self.raw(method, '{"channel":"C1"}'), 0)
                name = method.split("api/")[-1]
                self.assertEqual(self.client.calls, [(f"/api/{name}", "xoxc-acme", {"channel": "C1"})])

    def test_no_args_means_no_params(self):
        self.assertEqual(self.raw("users.list"), 0)
        self.assertEqual(self.client.calls, [("/api/users.list", "xoxc-acme", {})])

    def test_an_abbreviated_yes_is_not_yes(self):
        parser = slack._build_parser()
        for flag in ("--y", "--ye", "--yes"):
            with self.subTest(flag=flag):
                argv = ["raw", "chat.postMessage", "--args", '{"channel":"C1","text":"x"}', flag]
                if flag == "--yes":
                    self.assertTrue(parser.parse_args(argv).yes)
                    continue
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    parser.parse_args(argv)
        for argv in (["raw", "users.list", "--arg", "{}"], ["send", "#c", "t", "--dry"], ["send", "#c", "t", "--y"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(argv)
        self.assertEqual(self.connections, 0)

    def test_a_write_with_yes_runs(self):
        self.assertEqual(self.raw("chat.postMessage", '{"channel":"C1","text":"hi"}', yes=True), 0)
        self.assertEqual(self.client.calls[0][0], "/api/chat.postMessage")


if __name__ == "__main__":
    unittest.main(verbosity=2)
