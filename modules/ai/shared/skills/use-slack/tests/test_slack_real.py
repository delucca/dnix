#!/usr/bin/env python3
"""Test use-slack's transport against the real requests and websocket-client, on loopback only."""

import base64
import hashlib
import http.server
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
os.environ["HOME"] = tempfile.mkdtemp()
SCRIPTS = SHARED / "skills/use-slack/scripts"
sys.path.insert(0, str(SCRIPTS))

import requests  # noqa: E402

spec = importlib.util.spec_from_file_location("slack_under_test", SCRIPTS / "slack.py")
slack = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = slack
spec.loader.exec_module(slack)

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
PROXY_NAMES = ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy")
PAGE = "https://app.slack.com/client/T1/C1"


def dead_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.seen.append(self.path)
        if self.path == "/json":
            body = json.dumps([{
                "type": "page", "url": PAGE,
                "webSocketDebuggerUrl": f"ws://127.0.0.1:{self.server.server_port}/devtools/page/A",
            }]).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/devtools/page/A" and self.server.upgrade:
            accept = base64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"] + WS_GUID).encode()).digest())
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept.decode())
            self.end_headers()
            self.close_connection = True
        elif self.path == "/devtools/page/A":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()


class Loopback(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, upgrade):
        super().__init__(("127.0.0.1", 0), Handler)
        self.upgrade = upgrade
        self.seen = []

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.shutdown()
        self.server_close()


class ProxiedEnvironment(unittest.TestCase):
    def setUp(self):
        saved = {n: os.environ.get(n) for n in PROXY_NAMES + ("NO_PROXY", "no_proxy")}
        self.addCleanup(lambda: [os.environ.pop(n, None) if v is None else os.environ.__setitem__(n, v)
                                 for n, v in saved.items()])
        os.environ.pop("NO_PROXY", None)
        os.environ.pop("no_proxy", None)
        self.proxy = f"http://127.0.0.1:{dead_port()}"
        self.addCleanup(setattr, slack, "_ensure_slack_cdp_ready", slack._ensure_slack_cdp_ready)
        self.addCleanup(setattr, slack, "CDP_PORT", slack.CDP_PORT)
        slack._ensure_slack_cdp_ready = lambda: None

    def proxied(self, names):
        for n in PROXY_NAMES:
            os.environ.pop(n, None)
        for n in names:
            os.environ[n] = self.proxy

    def connect(self, server):
        slack.CDP_PORT = server.server_port
        client = slack.CdpClient()
        self.addCleanup(client.close)
        client.connect()
        return client


class WebSocketTests(ProxiedEnvironment):
    def test_an_upgrade_connects_through_the_script_s_own_socket_under_any_proxy_setting(self):
        for names in (("HTTP_PROXY", "http_proxy"), ("ALL_PROXY", "all_proxy"), ("HTTPS_PROXY", "https_proxy"), PROXY_NAMES):
            with self.subTest(names=names), Loopback(upgrade=True) as server:
                self.proxied(names)
                client = self.connect(server)
                self.assertEqual(client._ws.getstatus(), 101)
                self.assertEqual(server.seen, ["/json", "/devtools/page/A"])

    def test_a_redirect_is_refused_and_never_followed(self):
        for names in (("HTTP_PROXY", "http_proxy"), ("ALL_PROXY", "all_proxy"), PROXY_NAMES):
            with self.subTest(names=names), Loopback(upgrade=False) as server:
                self.proxied(names)
                with self.assertRaises(slack.SlackChannelError) as caught:
                    self.connect(server)
                self.assertEqual(caught.exception.reason, "cdp_ws_not_upgraded")
                self.assertNotIn("/elsewhere", server.seen)


class SessionTests(ProxiedEnvironment):
    def test_the_environment_would_have_moved_a_session_that_trusts_it(self):
        with Loopback(upgrade=True) as server:
            self.proxied(PROXY_NAMES)
            with requests.Session() as session:
                with self.assertRaises(requests.RequestException):
                    session.get(f"http://127.0.0.1:{server.server_port}/json", timeout=5)
            self.assertEqual(server.seen, [])

    def test_discovery_reaches_loopback_directly_under_a_proxy_environment(self):
        with Loopback(upgrade=True) as server:
            self.proxied(PROXY_NAMES)
            slack.CDP_PORT = server.server_port
            targets = slack._cdp_targets()
            self.assertEqual([t["url"] for t in targets], [PAGE])
            self.assertEqual(server.seen, ["/json"])

    def test_the_bootstrap_session_sends_the_cookie_to_https_slack_hosts_only(self):
        self.proxied(PROXY_NAMES)
        with slack._bootstrap_session("abc%2B") as session:
            self.assertFalse(session.trust_env)

            def cookie(url):
                return session.prepare_request(requests.Request("GET", url)).headers.get("Cookie")

            self.assertEqual(cookie("https://acme.slack.com/ssb/redirect"), "d=abc%2B")
            self.assertEqual(cookie("https://app.slack.com/x"), "d=abc%2B")
            for url in ("https://evil.example/", "https://slack.com.evil.example/", "http://acme.slack.com/",
                        "https://acme.slack-gov.com/"):
                self.assertIsNone(cookie(url), url)


if __name__ == "__main__":
    unittest.main(verbosity=2)
