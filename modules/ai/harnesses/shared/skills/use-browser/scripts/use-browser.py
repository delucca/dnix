#!/usr/bin/env python3
"""Runs agent-browser on Lightpanda, on headless Chrome or on the signed-in debug Chrome, or drives the user's own Safari.

usage: use-browser.py [--chrome | --signed-in] [--agent NAME] [--yes] COMMAND [ARG...]
       use-browser.py --safari COMMAND [ARG...]

Commands of its own:
  switch                        move the Lightpanda page and its cookies to headless Chrome
  show [URL] [--in safari|chrome]   open a page in the user's own browser
Everything else goes to agent-browser (see `agent-browser --help`), or with --safari to safari.py (see `--safari --help`).
"""
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEBUG_PORT = "9222"
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SOCKETS = Path(os.environ.get("AGENT_BROWSER_SOCKET_DIR") or Path.home() / ".agent-browser")
LINUX_CHROMES = ("google-chrome-stable", "google-chrome", "chromium")

# A client started by another one inherits its variable, so the innermost client's comes first.
SESSION_VARS = ("CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "CLAUDE_CODE_SESSION_ID")

OWN_FLAGS = {"--chrome": "chrome", "--signed-in": "signed", "--safari": "safari", "--yes": None, "--agent": None}
SAFARI_NAMES = {"open": "navigate", "eval": "evaluate", "read": "text"}
# Each one leaves the browser this script picked; --profile and --auto-connect reach the user's own Chrome.
REFUSED_FLAGS = {
    "--session", "--engine", "--executable-path", "--cdp", "--auto-connect", "--profile", "--provider",
    "--action-policy", "--init-script", "--no-pin-tab",
}
PICTURES = {"screenshot", "pdf", "record"}
POINTER = {"click", "dblclick", "hover", "check", "uncheck"}
OPEN = {"open", "goto", "navigate"}
CAN_ASK = POINTER | OPEN | {"press", "select", "fill", "type", "find", "eval", "batch", "reload", "keyboard", "mouse"}

REF = re.compile(r"@?e\d+")
MARK = "data-use-browser"
MARK_JS = f"document.querySelectorAll('*').forEach((e, i) => e.setAttribute('{MARK}', i)); 0"
UNMARK_JS = f"document.querySelectorAll('[{MARK}]').forEach((e) => e.removeAttribute('{MARK}')); 0"
TAKE_BLOCKED_JS = """(() => {
  const blocked = window.top.__useBrowserBlocked || "";
  window.top.__useBrowserBlocked = "";
  window.top.__useBrowserYes = false;
  return blocked;
})()"""


def fail(message, code=2):
    sys.stdout.flush()
    print(f"use-browser: {message}", file=sys.stderr)
    sys.exit(code)


def find_chrome():
    if os.access(MAC_CHROME, os.X_OK):
        return MAC_CHROME
    found = next(filter(None, map(shutil.which, LINUX_CHROMES)), None)
    return found or fail("Chrome is not installed here; only Lightpanda is available.")


def debug_chrome(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{DEBUG_PORT}/json/{path}", timeout=5) as reply:
        return reply.read()


def debug_chrome_up():
    try:
        return bool(debug_chrome("version"))
    except OSError:
        return False


def chrome_call(method, **params):
    """One command to the debug Chrome. Only its WebSocket can open a tab behind the others or say which tab opened another."""
    path = json.loads(debug_chrome("version"))["webSocketDebuggerUrl"].split("/", 3)[3]
    message = json.dumps({"id": 1, "method": method, "params": params}).encode()
    with socket.create_connection(("127.0.0.1", int(DEBUG_PORT)), 5) as sock, sock.makefile("rb") as reply:
        sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: 127.0.0.1:{DEBUG_PORT}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n\r\n").encode())
        while reply.readline().strip():
            pass
        # One text frame with a zero mask. A short frame holds under 126 bytes, which every message here is.
        sock.sendall(bytes([0x81, 0x80 | len(message)]) + bytes(4) + message)
        size = reply.read(2)[1]
        if size > 125:
            size = int.from_bytes(reply.read(2 if size == 126 else 8), "big")
        return json.loads(reply.read(size))["result"]


class Browser:
    def __init__(self, lane, agent):
        self.lane = lane
        owner = next((os.environ[v] for v in SESSION_VARS if os.environ.get(v)), os.getcwd())
        self.session = f"ub-{hashlib.sha256(f'{owner}/{agent}'.encode()).hexdigest()[:10]}-{lane}"
        self.flags = {"light": self.light, "chrome": self.chrome, "signed": self.signed}[lane]()

    def light(self):
        engine = shutil.which("use-browser-lightpanda") or fail("use-browser-lightpanda is not on PATH.")
        return ["--engine", "lightpanda", "--executable-path", engine,
                "--action-policy", str(HERE / "lightpanda-policy.json"), "--init-script", str(HERE / "lightpanda-init.js")]

    def chrome(self):
        return ["--executable-path", find_chrome()]

    def signed(self):
        if not debug_chrome_up():
            fail(f"the signed-in Chrome is not answering on port {DEBUG_PORT}. Run `chrome_up`, then try again.", 1)
        return ["--cdp", DEBUG_PORT, "--pin-tab"]

    def run(self, *args, capture=False, stdin=None):
        return subprocess.run(
            ["agent-browser", "--session", self.session, *self.flags, *args],
            env={**os.environ, "AGENT_BROWSER_NO_VERSION_CHECK": "1", "AGENT_BROWSER_SOCKET_DIR": str(SOCKETS)}, text=True, capture_output=capture, stdin=stdin,
        )

    def ask(self, *args):
        try:
            reply = json.loads(self.run(*args, "--json", capture=True, stdin=subprocess.DEVNULL).stdout)
        except ValueError:
            return {}
        return reply.get("data") or {}

    def must(self, *args):
        done = self.run(*args, capture=True, stdin=subprocess.DEVNULL)
        if done.returncode:
            fail(f"`{args[0]}` failed: {(done.stderr or done.stdout).strip()}", 1)


def pointer_on_lightpanda(browser, action, target, rest):
    """agent-browser checks a ref's click with DOM.getNodeForLocation, which Lightpanda lacks; a selector's click it checks in the page."""
    selector = target
    by_ref = REF.fullmatch(target)
    if by_ref:
        browser.ask("eval", MARK_JS)
    try:
        if by_ref:
            mark = browser.ask("get", "attr", target, MARK).get("value")
            if mark is None:
                fail(f"cannot reach {target}. Take a new snapshot. If it is still listed, it sits in an iframe or a web component, "
                     "where Lightpanda cannot click: run `switch` and use --chrome.", 1)
            selector = f"[{MARK}='{mark}']"
        if action in ("check", "uncheck"):
            if browser.ask("is", "checked", selector).get("checked") == (action == "check"):
                return subprocess.CompletedProcess([], 0, f"already {action}ed\n", "")
            action = "click"
        done = browser.run(action, selector, *rest, capture=True)
        done.stdout, done.stderr = done.stdout.replace(selector, target), done.stderr.replace(selector, target)
        return done
    finally:
        if by_ref:
            browser.ask("eval", UNMARK_JS)


def run_light(browser, command, yes):
    verb = command[0]
    if verb in PICTURES:
        fail("Lightpanda draws only text, so its pictures mislead. Run `switch`, then repeat this with --chrome.")
    if yes:
        browser.ask("eval", "window.top.__useBrowserYes = true")
    if verb in POINTER and len(command) > 1:
        done = pointer_on_lightpanda(browser, verb, command[1], command[2:])
    else:
        done = browser.run(*command, capture=True)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    if "getNodeForLocation" in done.stderr + done.stdout:
        fail("Lightpanda cannot do that click. Use a ref from `snapshot -i`; inside an iframe, run `switch` and use --chrome.", 1)
    blocked = browser.ask("eval", TAKE_BLOCKED_JS).get("result") if verb in CAN_ASK else ""
    if blocked:
        how = "To say yes, repeat that command with --yes. If it is blocked again" if blocked.startswith("confirm") else "To answer it"
        fail(f"the page asked [{blocked}] and nothing was confirmed. {how}, run `switch` and use --chrome.", 3)
    return done.returncode


class SignedTab:
    """The session's tab in the debug Chrome.

    agent-browser 0.45.0 opens its own in front of the user, so this makes one behind and writes it where a session
    remembers its tab. `--background` replaces this class once vercel-labs/agent-browser#2821 is released.
    """

    def __init__(self, browser):
        self.browser = browser
        self.binding = SOCKETS / f"{browser.session}.target"
        self.first = SOCKETS / f"{browser.session}.first"

    def bound(self):
        try:
            return json.loads(self.binding.read_text())["targetId"]
        except (OSError, ValueError, KeyError):
            return None

    def ready(self, command):
        bound = self.bound()
        if bound in {tab["targetId"] for tab in self.tabs()}:
            return
        if bound and command[0] not in OPEN:
            fail("your tab was closed. Open the page again with `open`.", 1)
        self.browser.run("close", capture=True)
        tab = chrome_call("Target.createTarget", url="about:blank", background=True)["targetId"]
        SOCKETS.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.first.write_text(tab)
        self.binding.write_text(json.dumps({"targetId": tab, "url": "about:blank", "pinned": True}))
        # Chrome slows a tab that is not in front to seconds per command.
        self.browser.must("tab", "keep", "live")

    def tabs(self):
        return [target for target in chrome_call("Target.getTargets")["targetInfos"] if target["type"] == "page"]

    def close(self):
        ours = {self.first.read_text()} if self.first.exists() else set()
        tabs = self.tabs()
        for _ in tabs:
            ours |= {tab["targetId"] for tab in tabs if tab.get("openerId") in ours}
        code = self.browser.run("close").returncode
        for tab in ours & {tab["targetId"] for tab in self.tabs()}:
            debug_chrome(f"close/{tab}")
        self.binding.unlink(missing_ok=True)
        self.first.unlink(missing_ok=True)
        return code


def run_chrome(browser, command, yes):
    if browser.lane == "signed":
        if command[:2] == ["tab", "new"]:
            fail("a new tab would take the user's screen. Use `open` in this one, or `--agent NAME` for a second.")
        SignedTab(browser).ready(command)
    code = browser.run(*command).returncode
    if yes:
        box = browser.ask("dialog", "status")
        if box.get("hasDialog"):
            browser.must("dialog", "accept")
            print(f"said yes to: {box.get('message')}")
    return code


def switch(agent):
    light = Browser("light", agent)
    url = light.ask("get", "url").get("url", "")
    if not url.startswith(("http://", "https://")):
        light.run("close", capture=True)
        fail("there is no Lightpanda page to move. Open it with --chrome instead.", 1)
    chrome = Browser("chrome", agent)
    with tempfile.TemporaryDirectory(prefix="use-browser-") as private:
        state = str(Path(private) / "state.json")
        light.must("state", "save", state)
        chrome.must("open")
        chrome.must("state", "load", state)
        chrome.must("open", url)
    light.run("close", capture=True)
    print(f"{url} is now in headless Chrome. Put --chrome on every command from here; text typed but not sent is gone.")
    return 0


def show(browser_of, args):
    where = None
    if "--in" in args:
        at = args.index("--in")
        where = args[at + 1] if at + 1 < len(args) else ""
        if where not in ("safari", "chrome"):
            fail("--in takes safari or chrome.")
        args = args[:at] + args[at + 2:]
    url = args[0] if args else browser_of().ask("get", "url").get("url", "")
    if not url.startswith(("http://", "https://", "file://")):
        fail("show needs an http, https or file URL.")
    if sys.platform != "darwin":
        fail(f"there is no desktop here. Give the user the address: {url}", 1)
    if where == "chrome":
        # `open -a` can land in the debug Chrome, which is the same app. The binary picks the user's own profile.
        subprocess.Popen([find_chrome(), url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return 0
    return subprocess.run(["open", *(["-a", "Safari"] if where else []), url]).returncode


def main():
    args, lane, agent, yes = sys.argv[1:], "light", "", False
    while args and args[0] in OWN_FLAGS:
        flag = args.pop(0)
        if flag == "--agent":
            agent = args.pop(0) if args else fail("--agent needs a name.")
        elif flag == "--yes":
            yes = True
        else:
            lane = OWN_FLAGS[flag]
    if lane == "safari" and args:
        if yes:
            fail("a question box in Safari is the user's to answer.")
        command = [SAFARI_NAMES.get(args[0], args[0]), *args[1:]]
        sys.exit(subprocess.run([sys.executable, str(HERE / "safari.py"), *command]).returncode)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0 if args else 2)
    flags = {a.split("=", 1)[0] for a in args}
    if late := sorted(flags & OWN_FLAGS.keys()):
        fail(f"put {late[0]} before the command.")
    if refused := sorted(flags & REFUSED_FLAGS):
        fail(f"{refused[0]} is not for you to set: this script picks the browser. Use --chrome, --signed-in or --safari.")
    if args[0] == "connect" or (args[0] == "close" and "--all" in args):
        fail(f"`{' '.join(args)}` would touch another agent's browser.")
    if not shutil.which("agent-browser"):
        fail("agent-browser is not on PATH.")

    if args[0] == "switch":
        sys.exit(switch(agent))
    if args[0] == "show":
        sys.exit(show(lambda: Browser(lane, agent), args[1:]))
    browser = Browser(lane, agent)
    if args[0] == "close":
        sys.exit(SignedTab(browser).close() if lane == "signed" else browser.run("close").returncode)
    sys.exit((run_light if lane == "light" else run_chrome)(browser, args, yes))


if __name__ == "__main__":
    main()
