"""Slack's web API from inside a signed-in tab of the web client, over Chrome's DevTools protocol. Read only.

Enterprise Grids answer `enterprise_is_restricted` to the public API and many workspaces allow no app, so every call is a
fetch() inside an app.slack.com tab, with the session token the web client keeps in that tab's localStorage. The token
never leaves the page. Only the methods in READS can be called, here and again in the page.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import sys
import time
import urllib.parse
from pathlib import Path

APP = "https://app.slack.com/client"
CDP_ENV = "READ_SLACK_CDP"
CHROME_SOCKET = Path.home() / ".agent-browser" / "chrome" / "cdp.sock"
DEBUG_CHROME = "http://127.0.0.1:9222"
READS = frozenset({"auth.test", "client.counts", "client.userBoot", "conversations.history", "conversations.info",
                   "conversations.replies", "search.messages", "team.info", "users.info"})
SIGNED_OUT = {"not_authed", "invalid_auth", "token_revoked", "account_inactive", "no_session"}
# The page threw, as it does when the network fails.
PAGE_ERROR = "page_error"
SERVER_ERROR = re.compile(r"http_5\d\d")
RETRY_PAUSES = (2, 8)
EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_SIGNED_OUT, EXIT_UNAVAILABLE = 0, 1, 2, 3, 4
# The page may wait 30 seconds for each of the 4 times Slack asks it to.
CALL_TIMEOUT = 150

API_JS = r"""(async (method, params, workspace, reads) => {
  if (!reads.includes(method)) return {ok: false, error: "refused_not_a_read"};
  if (location.host !== "app.slack.com") return {ok: false, error: "no_session"};
  let cfg = {};
  try { cfg = JSON.parse(localStorage.getItem("localConfig_v2") || "{}"); } catch (e) {}
  const team = Object.values(cfg.teams || {}).find(t => (t.url || "") === workspace);
  if (!team || !team.token) return {ok: false, error: "no_session"};
  const fd = new FormData();
  fd.append("token", team.token);
  for (const [k, v] of Object.entries(params)) fd.append(k, String(v));
  for (let attempt = 0; attempt < 4; attempt++) {
    const r = await fetch("/api/" + method, {method: "POST", body: fd, credentials: "include"});
    if (r.status === 429) {
      const wait = parseInt(r.headers.get("Retry-After") || "2", 10);
      // Asking again sooner than Slack allows is worse than giving up.
      if (wait > 30) break;
      await new Promise(res => setTimeout(res, wait * 1000));
      continue;
    }
    try { return await r.json(); } catch (e) { return {ok: false, error: "http_" + r.status}; }
  }
  return {ok: false, error: "ratelimited"};
})"""


class Failure(Exception):
    code = EXIT_FAIL

    def __init__(self, message: str, reason: str = ""):
        super().__init__(message)
        # Slack's own error code. A message can hold the workspace's address.
        self.reason = reason


class Usage(Failure):
    code = EXIT_USAGE


class SignedOut(Failure):
    code = EXIT_SIGNED_OUT


class Unavailable(Failure):
    code = EXIT_UNAVAILABLE


class Endpoint:
    def __init__(self, cdp: str | None = None):
        base = os.environ.get(CDP_ENV) or cdp
        sock = None if base or sys.platform == "darwin" or not CHROME_SOCKET.is_socket() else str(CHROME_SOCKET)
        self.sock = sock
        self.base = (base or ("http://localhost" if sock else DEBUG_CHROME)).rstrip("/")
        self.name = f"the signed-in Chrome's socket {sock}" if sock else self.base

    def json(self, path: str):
        u = urllib.parse.urlparse(self.base)
        try:
            if self.sock:
                c = http.client.HTTPConnection("localhost", timeout=3)
                c.sock = socket.socket(socket.AF_UNIX)
                c.sock.settimeout(3)
                c.sock.connect(self.sock)
            else:
                c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=3)
            c.request("GET", path)
            return json.loads(c.getresponse().read())
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise Unavailable(f"Chrome is not reachable at {self.name} ({e}): on Linux the service that keeps the signed-in Chrome must run; "
                              "on the Mac start the debug Chrome on port 9222")

    def ws(self, path: str) -> str:
        return "ws://" + urllib.parse.urlparse(self.base).netloc + path


class Conn:
    def __init__(self, ep: Endpoint, path: str):
        from websockets.sync.client import connect, unix_connect
        url = ep.ws(path)
        try:
            self.ws = unix_connect(ep.sock, url, max_size=None, open_timeout=10) if ep.sock else connect(url, max_size=None, open_timeout=10)
        except Exception as e:
            raise Unavailable(f"cannot open Chrome's debugger socket at {ep.name}: {e}")
        self.n = 0

    def call(self, method: str, params: dict | None = None, timeout: float = 60) -> dict:
        self.n += 1
        mid, end = self.n, time.time() + timeout
        try:
            self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                left = end - time.time()
                if left <= 0:
                    raise Failure(f"Chrome did not answer {method} in {timeout:.0f} s")
                try:
                    msg = json.loads(self.ws.recv(timeout=left))
                except TimeoutError:
                    continue
                if msg.get("id") == mid:
                    break
        except OSError as e:
            raise Failure(f"Chrome's socket closed during {method}: {e}")
        if "error" in msg:
            raise Failure(f"Chrome refused {method}: {msg['error'].get('message')}")
        return msg.get("result") or {}

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


class WebTab:
    """A tab of the caller's own on app.slack.com, closed by close()."""

    def __init__(self, cdp: str | None, page: str = APP, new_window: bool | None = None):
        self.ep = Endpoint(cdp)
        self.address = page
        ws = (self.ep.json("/json/version") or {}).get("webSocketDebuggerUrl")
        if not ws:
            raise Unavailable(f"Chrome at {self.ep.name} gives no debugger socket")
        self.browser = Conn(self.ep, urllib.parse.urlparse(ws).path)
        # Through the socket the Chrome may hold no window to open a tab in.
        if new_window is None:
            new_window = bool(self.ep.sock)
        params = {"url": page, **({"newWindow": True} if new_window else {"background": True})}
        self.tid = self.browser.call("Target.createTarget", params)["targetId"]
        try:
            self.page = Conn(self.ep, f"/devtools/page/{self.tid}")
        except BaseException:
            self.browser.call("Target.closeTarget", {"targetId": self.tid})
            raise

    def reload(self) -> None:
        self.page.call("Page.navigate", {"url": self.address})

    def api(self, method: str, params: dict, url: str) -> dict:
        expr = f"{API_JS}({json.dumps(method)}, {json.dumps(params)}, {json.dumps(url)}, {json.dumps(sorted(READS))})"
        r = self.page.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True},
                           timeout=CALL_TIMEOUT)
        if "exceptionDetails" in r:
            return {"ok": False, "error": PAGE_ERROR}
        return (r.get("result") or {}).get("value") or {"ok": False, "error": "no_answer"}

    def close(self) -> None:
        self.page.close()
        try:
            self.browser.call("Target.closeTarget", {"targetId": self.tid})
        finally:
            self.browser.close()


class Client:
    """The reads of one workspace through a tab."""

    def __init__(self, tab, url: str, sleep=time.sleep):
        self.tab, self.url, self.sleep = tab, url, sleep

    def ask(self, method: str, params: dict) -> dict:
        """Slack's answer to one read, whatever it says. A network or server error is tried twice more."""
        if method not in READS:
            raise Failure(f"{method} is not a read: this script only reads Slack")
        params = {k: v for k, v in params.items() if v is not None}
        pauses = iter(RETRY_PAUSES)
        while True:
            r = self.tab.api(method, params, self.url)
            error = r.get("error") or ""
            if r.get("ok") or not (error == PAGE_ERROR or SERVER_ERROR.fullmatch(error)):
                return r
            pause = next(pauses, None)
            if pause is None:
                return r
            self.sleep(pause)

    def call(self, method: str, **params) -> dict:
        r = self.ask(method, params)
        if r.get("ok"):
            return r
        err = r.get("error") or "no reason given"
        if err in SIGNED_OUT:
            raise SignedOut(f"Slack signed out during {method}", err)
        raise Failure(f"Slack's {method} failed: {err}", err)
