#!/usr/bin/env python3
"""Runs agent-browser on Lightpanda or Chrome, with or without the user's sign-ins, or drives the user's own Safari.

usage: use-browser.py [--signed-in] [--chrome] [--agent NAME] COMMAND [ARG...]
       use-browser.py --safari COMMAND [ARG...]

Commands of its own:
  switch                        move the Lightpanda page and its cookies to headless Chrome
  show [URL] [--in safari|chrome]   open a page in the user's own browser
Everything else goes to agent-browser (see `agent-browser --help`), or with --safari to safari.py (see `--safari --help`).
"""
import base64
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shlex
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from collections import namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEBUG_PORT = "9222"
MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
SOCKETS = Path.home() / ".agent-browser"
CONFIG = HERE / "agent-browser-config.json"
LINUX_CHROMES = ("google-chrome-stable", "google-chrome", "chromium")

# A client started by another one inherits its variable, so the innermost client's comes first.
SESSION_VARS = ("CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "CLAUDE_CODE_SESSION_ID")

LANES = {
    frozenset(): "light", frozenset({"--chrome"}): "chrome", frozenset({"--signed-in"}): "signed",
    frozenset({"--signed-in", "--chrome"}): "debug", frozenset({"--safari"}): "safari",
}
OWN_FLAGS = {"--chrome", "--signed-in", "--safari", "--agent"}
SAFARI_NAMES = {"open": "navigate", "eval": "evaluate", "read": "text"}
# agent-browser 0.45.0's global flags (flags.rs), which it strips from a command line wherever they stand. Each one but the
# seven let through leaves the browser this script picked: --profile and --auto-connect reach the user's own Chrome.
BOOL_FLAGS = {
    "--json", "--headed", "--webgpu", "--no-webmcp", "--debug", "--ignore-https-errors", "--allow-file-access", "--hide-scrollbars",
    "--auto-connect", "--no-auto-connect", "--pin-tab", "--no-pin-tab", "--no-ca-cert", "--use-system-ca", "--annotate",
    "--content-boundaries", "--confirm-interactive", "--no-auto-dialog", "--relaunch", "-v", "--verbose", "-q", "--quiet", "--offline",
    "--quick", "--fix",
}
VALUE_FLAGS = {
    "--session", "--restore-save", "--restore-check-url", "--restore-check-text", "--restore-check-fn", "--namespace", "--headers",
    "--executable-path", "--cdp", "--cdp-headers", "--extension", "--init-script", "--enable", "--profile", "--state", "--proxy",
    "--proxy-bypass", "--args", "--user-agent", "-p", "--provider", "--device", "--session-name", "--color-scheme", "--download-path",
    "--max-output", "--allowed-domains", "--capture", "--action-policy", "--confirm-actions", "--config", "--engine", "--input-mode",
    "--screenshot-dir", "--screenshot-quality", "--screenshot-format", "--idle-timeout", "--ca-cert", "--model",
}
GLOBAL_FLAGS = BOOL_FLAGS | VALUE_FLAGS | {"--restore", "--help", "-h", "--version", "-V"}
SHAPING_BOOL = {"--json", "--annotate", "--content-boundaries"}
SHAPING_VALUE = {"--max-output", "--screenshot-dir", "--screenshot-quality", "--screenshot-format"}
WAIT_STATES = {"visible", "hidden", "attached", "detached"}
# agent-browser's other names for a command (commands.rs).
OTHER_NAMES = {"goto": "open", "navigate": "open", "quit": "close", "exit": "close", "key": "press", "scrollinto": "scrollintoview",
               "web-vitals": "vitals"}
PAGE_COMMANDS = {
    "open", "back", "forward", "reload", "read", "click", "dblclick", "fill", "type", "hover", "focus", "check", "uncheck", "select",
    "drag", "upload", "download", "press", "keydown", "keyup", "keyboard", "scroll", "scrollintoview", "wait", "snapshot", "eval", "get",
    "is", "find", "mouse", "frame", "console", "errors", "highlight", "tap", "swipe", "pushstate", "a11y", "vitals",
}
GET_KINDS = {"text", "html", "value", "attr", "title", "url", "count", "box", "styles"}
OWN_COMMANDS = {"close", "batch", "switch", "show"}
# With the saved sign-ins, each one can print them, copy them out or wipe them.
SIGN_IN_VERBS = {"cookies", "storage", "auth", "batch", "network"}
PICTURES = {"screenshot", "pdf", "record"}
POINTER = {"click", "dblclick", "hover", "check", "uncheck"}
# agent-browser's files that describe only a running daemon; its .target, .settings and .lock outlive it.
DAEMON_FILES = ("sock", "port", "pid", "version", "config", "stream", "engine", "provider", "extensions")
# Seconds a new daemon may take between making its socket and listening on it.
DAEMON_START = 60
# Seconds a command waits for another one on the same session, unless the session holds the user's sign-ins.
TURN_WAIT = 60
BUSY = "another command is using this browser. Try again when it ends."
BUSY_SIGNED = "another command is using the user's sign-ins right now. Try again when it ends."
HUNG = "tab is not responding"
NO_YES = "--yes does not exist. A confirmation box is the user's to answer."
NOT_OURS = "the tab this session was bound to is not one it opened, so nothing was done in it. Open the page again with `open`."
# Read as the caller wrote the word, so `key` and `goto` keep the take-back they had.
CAN_ASK = POINTER | {"open", "goto", "navigate", "press", "select", "fill", "type", "find", "eval", "batch", "reload", "keyboard", "mouse"}

REF = re.compile(r"@?e\d+")
# What agent-browser turns into an http(s) address by itself, such as `localhost:3000`, or leaves as written.
WEB_PAGE = re.compile(r"(?i)https?://.+|about:blank|[a-z0-9.-]+(:\d+)?([/?#].*)?")
SCHEME = re.compile(r"(?i)([a-z][a-z0-9+.-]*):")
HOST_PORT = re.compile(r"(?i)[a-z0-9.-]+:\d+([/?#]|$)")
# Schemes agent-browser keeps as written, and which reach the user's files, browser pages or code.
NON_WEB = {"file", "chrome", "chrome-extension", "chrome-untrusted", "chrome-error", "devtools", "javascript", "data", "blob", "view-source",
           "about", "filesystem", "ftp", "ws", "wss", "mailto", "tel"}
MARK = "data-use-browser"
MARK_JS = f"document.querySelectorAll('*').forEach((e, i) => e.setAttribute('{MARK}', i)); 0"
UNMARK_JS = f"document.querySelectorAll('[{MARK}]').forEach((e) => e.removeAttribute('{MARK}')); 0"
TAKE_BLOCKED_JS = """(() => {
  const blocked = window.top.__useBrowserBlocked || "";
  window.top.__useBrowserBlocked = "";
  return blocked;
})()"""


def fail(message, code=2):
    sys.stdout.flush()
    print(f"use-browser: {message}", file=sys.stderr)
    sys.exit(code)


Command = namedtuple("Command", "tokens name operands places flags help input", defaults=(False, None))
BATCH_OPTIONS = ("--bail", "--json", "--omit-command")


def read_command(tokens, item=False):
    """The command as agent-browser will read it: its name, and its operands with their places in `tokens`.

    agent-browser strips its global flags up to the first `--` that has something after it, then reads `--` itself.
    """
    if not tokens or not tokens[0]:
        fail("give a command.")
    if tokens[0].startswith("-"):
        fail(f"put {tokens[0]} after the command.")
    name = OTHER_NAMES.get(tokens[0], tokens[0])
    cut = next((i for i, t in enumerate(tokens[:-1]) if i and t == "--"), len(tokens))
    operands, places, flags, state, help, i = [], [], [], False, False, 1
    while i < len(tokens):
        token, flag = tokens[i], tokens[i].split("=", 1)[0]
        if item and i > cut and flag in GLOBAL_FLAGS:
            fail(f"{flag} is not for you to set: this script picks the browser. Use --chrome, --signed-in or --safari.")
        if i == cut:
            pass
        elif i > cut:
            operands.append(token)
            places.append(i)
        elif flag == "--yes":
            fail(NO_YES)
        elif flag in OWN_FLAGS:
            fail(f"put {flag} before the command.")
        elif name == "wait" and token == "--state":
            if state or i + 1 >= len(tokens) or tokens[i + 1] not in WAIT_STATES:
                fail("--state takes visible, hidden, attached or detached, once, after `wait`.")
            state = True
            operands += tokens[i:i + 2]
            places += [i, i + 1]
            i += 1
        elif flag in SHAPING_BOOL and token == flag and not item:
            flags = [f for f in flags if f != token]
            if tokens[i + 1:i + 2] != ["false"]:
                flags.append(token)
            i += tokens[i + 1:i + 2] in (["true"], ["false"])
        elif flag in SHAPING_VALUE and token == flag and not item:
            if i + 1 >= len(tokens) or tokens[i + 1].startswith("-"):
                fail(f"{token} needs a value.")
            flags.append(token)
            i += 1
        elif token in ("--help", "-h") and not item:
            help = True
        elif flag in GLOBAL_FLAGS:
            fail(f"{flag} is not for you to set: this script picks the browser. Use --chrome, --signed-in or --safari.")
        else:
            operands.append(token)
            places.append(i)
        i += 1
    return Command(tokens, name, operands, places, flags, help)


def find_chrome():
    if os.access(MAC_CHROME, os.X_OK):
        return MAC_CHROME
    found = next(filter(None, map(shutil.which, LINUX_CHROMES)), None)
    return found or fail("Chrome is not installed here; only Lightpanda is available.")


def debug_chrome(path, port=DEBUG_PORT):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/{path}", timeout=5) as reply:
        return reply.read()


def debug_chrome_up(port=DEBUG_PORT):
    try:
        return bool(debug_chrome("version", port))
    except OSError:
        return False


def cdp_socket():
    return Path(os.environ.get("USE_BROWSER_CDP_SOCKET") or Path.home() / ".agent-browser/chrome/cdp.sock")


def daemons_socket():
    return Path(os.environ.get("USE_BROWSER_DAEMONS_SOCKET") or Path.home() / ".agent-browser/chrome/daemons.sock")


def listening(sock):
    """Whether a daemon answers on `sock`. Only a missing file or a refused connection mean it does not; any other answer stops the command."""
    with socket.socket(socket.AF_UNIX) as probe:
        # A listener whose queue is full makes a blocking connect wait for as long as its daemon lives. It is busy, not absent.
        probe.setblocking(False)
        try:
            probe.connect(str(sock))
            return True
        except BlockingIOError:
            fail(BUSY, 1)
        except (FileNotFoundError, ConnectionRefusedError):
            return False
        except OSError as error:
            fail(f"could not tell whether the browser's daemon is running ({error}). Try again.", 1)


def start_outside(sock, session):
    """The machine's daemons service starts the session's daemon outside the sandbox, where the end of this command does not end it."""
    try:
        with socket.socket(socket.AF_UNIX) as service:
            service.settimeout(90)
            service.connect(str(sock))
            service.sendall(f"{session}\n".encode())
            reply = service.makefile().readline().strip()
    except OSError as error:
        reply = str(error)
    if reply != "ok":
        fail(f"the daemons service at {sock} did not start the browser's daemon: {reply}. The person must check that service.", 1)


def relay_port(owner):
    """Below the kernel's ephemeral range, and never 9222."""
    return str(20000 + int(owner, 16) % 12000)


def start_relay(port, sock):
    """A sandboxed command may get a fresh network namespace, so the relay is started only when nothing answers."""
    if debug_chrome_up(port):
        return
    if not shutil.which("socat"):
        fail("socat is not on PATH, and it carries the browser's socket into this sandbox.", 1)
    subprocess.Popen(["socat",f"TCP-LISTEN:{port},bind=127.0.0.1,fork,reuseaddr", f"UNIX-CONNECT:{sock}"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(30):
        if debug_chrome_up(port):
            return
        time.sleep(0.1)
    fail(f"the relay to {sock} did not answer on port {port}. The service that keeps the signed-in Chrome may be stuck: the person must restart it.", 1)


def chrome_call(method, port=DEBUG_PORT, **params):
    """One command to the debug Chrome. Only its WebSocket can open a tab behind the others or say which tab opened another."""
    path = json.loads(debug_chrome("version", port))["webSocketDebuggerUrl"].split("/", 3)[3]
    message = json.dumps({"id": 1, "method": method, "params": params}).encode()
    with socket.create_connection(("127.0.0.1", int(port)), 5) as sock, sock.makefile("rb") as reply:
        sock.sendall((f"GET /{path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n\r\n").encode())
        while reply.readline().strip():
            pass
        # One text frame with a zero mask. A short frame holds under 126 bytes, which every message here is.
        sock.sendall(bytes([0x81, 0x80 | len(message)]) + bytes(4) + message)
        size = reply.read(2)[1]
        if size > 125:
            size = int.from_bytes(reply.read(2 if size == 126 else 8), "big")
        return json.loads(reply.read(size))["result"]


def saved_key():
    """The key of the saved sign-ins, made on first use. Without a Keychain agent-browser saves them as a private plain file."""
    if sys.platform != "darwin":
        return {}
    item = ["-s", "use-browser", "-a", "signed-in"]
    found = subprocess.run(["security", "find-generic-password", *item, "-w"], capture_output=True, text=True)
    if found.returncode == 44:  # no such item
        key = secrets.token_hex(32)
        # Through stdin, since other programs can read a command line.
        subprocess.run(["security", "-i"], input=f"add-generic-password {' '.join(item)} -w {key}\n", capture_output=True, text=True)
        found = subprocess.run(["security", "find-generic-password", *item, "-w"], capture_output=True, text=True)
    if found.returncode:
        fail(f"the Keychain did not give the key of the saved sign-ins: {found.stderr.strip()}", 1)
    return {"AGENT_BROWSER_ENCRYPTION_KEY": found.stdout.strip()}


class Browser:
    def __init__(self, lane, agent):
        self.lane, self.env = lane, {}
        owner = next((os.environ[v] for v in SESSION_VARS if os.environ.get(v)), os.getcwd())
        self.owner = hashlib.sha256(f"{owner}/{agent}".encode()).hexdigest()[:10]
        # The saved sign-ins have one browser for everybody: two would each save their own copy, and the last would undo the other.
        self.session = "ub-signed" if lane == "signed" else f"ub-{self.owner}-{lane}"
        self.port = DEBUG_PORT
        self.daemons = None
        self.flags = {"light": self.light, "chrome": self.chrome, "signed": self.signed, "debug": self.debug}[lane]()

    def light(self):
        engine = shutil.which("use-browser-lightpanda") or fail("use-browser-lightpanda is not on PATH.")
        return ["--engine", "lightpanda", "--executable-path", engine,
                "--action-policy", str(HERE / "lightpanda-policy.json"), "--init-script", str(HERE / "lightpanda-init.js")]

    def chrome(self):
        return ["--executable-path", find_chrome()]

    def signed(self):
        self.env = saved_key()
        return [*self.light(), "--restore", "signed-in", "--idle-timeout", "10m"]

    def debug(self):
        if sys.platform != "darwin":
            sock = cdp_socket()
            if not sock.is_socket():
                fail(f"the signed-in Chrome service is not running: {sock} is missing. "
                     f"The person must deploy or restart the service that makes that socket.", 1)
            self.port = relay_port(self.owner)
            start_relay(self.port, sock)
            if daemons_socket().is_socket():
                # The daemon lives outside, where the browser answers on its own port; the relay serves this script.
                self.daemons = daemons_socket()
                return ["--cdp", DEBUG_PORT, "--pin-tab"]
        elif not debug_chrome_up():
            fail(f"the debug Chrome is not answering on port {DEBUG_PORT}. `chrome_up` starts it, and takes the user's screen.", 1)
        return ["--cdp", self.port, "--pin-tab"]

    def run(self, *args, capture=False, stdin=None, input=None):
        if self.daemons and not listening(SOCKETS / f"{self.session}.sock"):
            if args[0] == "close":
                return subprocess.CompletedProcess(args, 0, "", "")
            start_outside(self.daemons, self.session)
        # Any agent-browser deletes the sign-ins nobody used for 30 days, unless told otherwise.
        # What agent-browser reads from the environment and from its config files is the script's to decide, not the caller's.
        inherited = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_BROWSER_")}
        return subprocess.run(
            ["agent-browser", "--session", self.session, *self.flags, "--config", str(CONFIG), *args],
            env={**inherited, "AGENT_BROWSER_NO_VERSION_CHECK": "1", "AGENT_BROWSER_SOCKET_DIR": str(SOCKETS), "AGENT_BROWSER_STATE_EXPIRE_DAYS": "365", **self.env},
            text=True, capture_output=capture, **({"input": input} if input is not None else {"stdin": stdin}),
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


def take(session):
    """One try at the session's lock: the open file when this call holds it, nothing when another command does or the file was removed."""
    SOCKETS.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = SOCKETS / f"{session}.turn"
    file = open(os.open(path, os.O_RDWR | os.O_CREAT, 0o600), "r+")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held, named = os.fstat(file.fileno()), os.stat(path)
    except (BlockingIOError, FileNotFoundError):
        file.close()
        return None
    if (held.st_dev, held.st_ino) != (named.st_dev, named.st_ino):
        file.close()
        return None
    return file


@contextlib.contextmanager
def turn(session, wait, busy):
    """Holds the session's lock, so that one command at a time works on it. Whoever holds it may remove the path it yields, last."""
    deadline = time.monotonic() + wait
    while (file := take(session)) is None:
        if time.monotonic() >= deadline:
            fail(busy, 1)
        time.sleep(0.05)
    try:
        yield SOCKETS / f"{session}.turn"
    finally:
        file.close()


def abandoned(sock):
    """A daemon is dead when its socket is old enough to be past its start, and refuses a connection."""
    try:
        if time.time() - sock.lstat().st_mtime < DAEMON_START:
            return False
        with socket.socket(socket.AF_UNIX) as probe:
            probe.setblocking(False)
            probe.connect(str(sock))
    except ConnectionRefusedError:
        return True
    except OSError:
        pass
    return False


def clear_dead_daemons():
    """A sandboxed command ends its daemons without letting them remove their files.

    agent-browser's own cleanup judges by pid, which a daemon in another sandbox hides. A session a command is using is left alone.
    """
    for sock in SOCKETS.glob("ub-*.sock"):
        if not abandoned(sock) or (file := take(sock.stem)) is None:
            continue
        try:
            if abandoned(sock):
                for kind in DAEMON_FILES:
                    sock.with_suffix(f".{kind}").unlink(missing_ok=True)
        finally:
            (SOCKETS / f"{sock.stem}.turn").unlink(missing_ok=True)
            file.close()


def live_sessions(browser):
    """The names of agent-browser's running sessions, or None when it did not say."""
    done = browser.run("session", "list", "--json", capture=True, stdin=subprocess.DEVNULL)
    sessions = None
    with contextlib.suppress(ValueError, KeyError, TypeError):
        reply = json.loads(done.stdout)
        if done.returncode == 0 and reply["success"] is True:
            sessions = reply["data"]["sessions"]
    if isinstance(sessions, list) and all(isinstance(name, str) for name in sessions):
        return sessions
    return None


def holding(browser, command):
    """Let one agent at a time use the browser with the saved sign-ins, from its `open` to its `close`. Runs under the command's lock."""
    sessions = live_sessions(browser)
    if sessions is None:
        fail("agent-browser did not say whether the signed-in browser is in use. Try again.", 1)
    holder = SOCKETS / f"{browser.session}.holder"
    if browser.session in sessions:
        if not holder.exists() or holder.read_text() != browser.owner:
            fail("another agent is using the user's sign-ins. They are free when it runs `close`, or after 10 minutes without a command.", 1)
    elif command.name not in ("open", "close"):
        fail("no signed-in page is open. Start with `open`.", 1)
    holder.write_text(browser.owner)


def way_out(lane, what):
    return f"{what} with --signed-in --chrome" if lane == "signed" else f"run `switch`, then {what} with --chrome"


def pointer_on_lightpanda(browser, command):
    """agent-browser checks a ref's click with DOM.getNodeForLocation, which Lightpanda lacks; a selector's click it checks in the page."""
    action, tokens = command.name, list(command.tokens)
    at = command.places[0]
    target = selector = tokens[at]
    by_ref = REF.fullmatch(target)
    if by_ref:
        browser.ask("eval", MARK_JS)
    try:
        if by_ref:
            mark = browser.ask("get", "attr", target, MARK).get("value")
            if mark is None:
                fail(f"cannot reach {target}. Take a new snapshot. If it is still listed, it sits in an iframe or a web component, "
                     f"where Lightpanda cannot click: {way_out(browser.lane, 'do it')}.", 1)
            selector = f"[{MARK}='{mark}']"
        tokens[at] = selector
        if action in ("check", "uncheck"):
            if browser.ask("is", "checked", selector).get("checked") == (action == "check"):
                return subprocess.CompletedProcess([], 0, f"already {action}ed\n", "")
            tokens[0] = "click"
        done = browser.run(*tokens, capture=True)
        done.stdout, done.stderr = done.stdout.replace(selector, target), done.stderr.replace(selector, target)
        return done
    finally:
        if by_ref:
            browser.ask("eval", UNMARK_JS)


def run_light(browser, command):
    if command.name in POINTER and command.operands:
        done = pointer_on_lightpanda(browser, command)
    else:
        done = browser.run(*command.tokens, capture=True, input=command.input)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    if "restore: load_failed" in done.stderr:
        browser.run("close", capture=True)
        fail("the saved sign-ins did not open, most likely because their key in the Keychain changed. Tell the user: "
             "they are in ~/.agent-browser/sessions, and removing that file starts again with every site signed out.", 1)
    if "getNodeForLocation" in done.stderr + done.stdout:
        fail(f"Lightpanda cannot do that click. Use a ref from `snapshot -i`; inside an iframe, {way_out(browser.lane, 'do it')}.", 1)
    blocked = browser.ask("eval", TAKE_BLOCKED_JS).get("result") if command.tokens[0] in CAN_ASK else ""
    if blocked:
        fail(f"the page asked [{blocked}] and nothing was confirmed. Ask the user to do that action by hand.", 3)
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
        if bound in self.ours():
            return
        if bound in {tab["targetId"] for tab in self.tabs()}:
            self.binding.unlink()
            if command.name != "open":
                fail(NOT_OURS, 1)
        elif bound and command.name != "open":
            fail("your tab was closed. Open the page again with `open`.", 1)
        if not self.disconnected():
            fail("agent-browser is still attached to the tab it had, so no new one was made. Try again, or run `close`.", 1)
        # The tab may be gone while the first one and its popups are not, and nothing else would close them.
        self.close_ours()
        # A tab behind another is hidden, and a hidden page runs no animation frame, so menus such as Linear's never open.
        # On Linux the browser is the agent's own, so each tab gets a window of its own and stays visible.
        where = {"background": True} if sys.platform == "darwin" else {"newWindow": True}
        tab = chrome_call("Target.createTarget", self.browser.port, url="about:blank", **where)["targetId"]
        SOCKETS.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.first.write_text(tab)
        self.binding.write_text(json.dumps({"targetId": tab, "url": "about:blank", "pinned": True}))
        # Chrome slows a tab that is not in front to seconds per command.
        self.browser.must("tab", "keep", "live")

    def disconnected(self):
        """Whether no daemon of the session is attached to a tab: `close` said so, or nothing answers on the session's socket."""
        if self.browser.run("close", capture=True).returncode == 0:
            return True
        return not listening(SOCKETS / f"{self.browser.session}.sock")

    def reopen(self):
        """Closes a tab that stopped answering and opens its page in a new one. Returns the page's address."""
        bound = self.guard()
        url = next((tab["url"] for tab in self.tabs() if tab["targetId"] == bound), "about:blank")
        if not web_page(url):
            url = "about:blank"
        with contextlib.suppress(OSError):
            debug_chrome(f"close/{bound}", self.browser.port)
        self.binding.unlink(missing_ok=True)
        self.ready(Command(["open"], "open", [], [], []))
        self.guard()
        self.browser.must("open", url)
        return url

    def guard(self):
        """Called right before each command to the page: the binding is a file agent-browser writes too, and it may have changed since.

        Returns the tab it names, which was read once, found among ours, and read again unchanged.
        """
        bound = self.bound()
        if bound not in self.ours() or self.bound() != bound:
            self.binding.unlink(missing_ok=True)
            fail(NOT_OURS, 1)
        return bound

    def act(self, *tokens, capture=False, input=None):
        self.guard()
        return self.browser.run(*tokens, capture=capture, input=input)

    def tabs(self):
        return [target for target in chrome_call("Target.getTargets", self.browser.port)["targetInfos"] if target["type"] == "page"]

    def ours(self):
        """The first tab and every tab it opened, and they opened, that is still open."""
        ours = {self.first.read_text()} if self.first.exists() else set()
        tabs = self.tabs()
        for _ in tabs:
            ours |= {tab["targetId"] for tab in tabs if tab.get("openerId") in ours}
        return ours & {tab["targetId"] for tab in tabs}

    def listing(self, as_json):
        ours = self.ours()
        tabs = [{"targetId": tab["targetId"], "url": tab["url"]} for tab in self.tabs() if tab["targetId"] in ours]
        if as_json:
            print(json.dumps({"tabs": tabs}))
        else:
            for tab in tabs:
                print(tab["targetId"], tab["url"])

    def close_ours(self):
        for tab in self.ours():
            with contextlib.suppress(OSError):
                debug_chrome(f"close/{tab}", self.browser.port)

    def close(self):
        ours = self.ours()
        code = self.browser.run("close").returncode
        for tab in ours & {tab["targetId"] for tab in self.tabs()}:
            debug_chrome(f"close/{tab}", self.browser.port)
        self.binding.unlink(missing_ok=True)
        self.first.unlink(missing_ok=True)
        return code


def box_open(browser, tab=None, after=False):
    """The message of the box the page has open, or None. A reply that is not plainly "open" or "none" ends the command."""
    if tab:
        tab.guard()
    done = browser.run("dialog", "status", "--json", capture=True, stdin=subprocess.DEVNULL)
    try:
        reply = json.loads(done.stdout)
        data = reply["data"]
        known = done.returncode == 0 and reply["success"] is True and isinstance(data["hasDialog"], bool)
    except (ValueError, KeyError, TypeError):
        known = False
    if not known:
        fail("could not tell whether the page has a confirmation box open. The command may have completed, and a box it raised may still be open."
             if after else "could not tell whether the page has a confirmation box open, so nothing was done.", 1)
    return (data.get("message") or "") if data["hasDialog"] else None


def refuse_open_box(browser, tab=None):
    """Called before a command: a box already open is the user's, so it is left as it is."""
    message = box_open(browser, tab)
    if message is not None:
        fail(f"the page already has a box open [{message}]. It was left as it is. Ask the user to answer it.", 3)


def dismiss_new_box(browser, tab=None):
    """Called after a command: a box open now was raised by it, and is answered no."""
    message = box_open(browser, tab, after=True)
    if message is not None:
        if tab:
            tab.guard()
        browser.must("dialog", "dismiss")
        fail(f"the page asked [{message}] and it was dismissed, nothing was confirmed. Ask the user to click it in their own browser.", 3)


def run_chrome(browser, command):
    checked = command.name != "dialog"
    if browser.lane == "debug":
        tab = SignedTab(browser)
        tab.ready(command)
        if checked:
            refuse_open_box(browser, tab)
        done = tab.act(*command.tokens, capture=True, input=command.input)
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        if HUNG in done.stdout + done.stderr:
            url = tab.reopen()
            if command.name != "open":
                fail(f"the tab stopped answering, so it was closed and {url} opened in a new one. "
                     "Take a new snapshot and repeat the command.", 1)
            done = tab.act(*command.tokens, input=command.input)
        code = done.returncode
    else:
        tab = None
        if checked:
            refuse_open_box(browser)
        code = browser.run(*command.tokens, input=command.input).returncode
    if checked:
        dismiss_new_box(browser, tab)
    return code


def switch(agent):
    light = Browser("light", agent)
    with turn(light.session, TURN_WAIT, BUSY):
        url = light.ask("get", "url").get("url", "")
        if not url.startswith(("http://", "https://")):
            light.run("close", capture=True)
            fail("there is no Lightpanda page to move. Open it with --chrome instead.", 1)
        chrome = Browser("chrome", agent)
        with turn(chrome.session, TURN_WAIT, BUSY), tempfile.TemporaryDirectory(prefix="use-browser-") as private:
            state = str(Path(private) / "state.json")
            light.must("state", "save", state)
            refuse_open_box(chrome)
            chrome.must("open")
            chrome.must("state", "load", state)
            chrome.must("open", url)
            dismiss_new_box(chrome)
        light.run("close", capture=True)
    print(f"{url} is now in headless Chrome. Put --chrome on every command from here; text typed but not sent is gone.")
    return 0


def page_url(lane, agent):
    """The address of the session's page. A reply that failed may still carry the address of an earlier page."""
    if lane == "signed":
        fail("with --signed-in, give `show` the address.")
    browser = Browser(lane, agent)
    with turn(browser.session, TURN_WAIT, BUSY):
        if lane == "debug":
            tab = SignedTab(browser)
            if tab.bound() is None:
                fail("no page of yours is open here. Give `show` the address.", 1)
            tab.guard()
        done = browser.run("get", "url", "--json", capture=True, stdin=subprocess.DEVNULL)
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        reply = None
    if done.returncode or not isinstance(reply, dict) or reply.get("success") is not True:
        fail("agent-browser did not give the page's address. Give `show` the address.", 1)
    data = reply.get("data")
    url = data.get("url") if isinstance(data, dict) else None
    return url if isinstance(url, str) else ""


def non_web(text):
    """Whether `text` starts with a scheme that is not http(s) or about:blank. A scheme is read first, so `file:1/..` is not the host `file` at port 1."""
    # Read as the WHATWG URL parser does: it drops leading and trailing C0 controls and spaces, and every tab and line break.
    text = text.translate({9: None, 10: None, 13: None}).strip("".join(map(chr, range(33))))
    scheme = SCHEME.match(text)
    if not scheme or text.lower().startswith(("http://", "https://")) or text.lower() == "about:blank":
        return False
    return scheme[1].lower() in NON_WEB or not HOST_PORT.match(text)


def web_page(url):
    return not non_web(url) and bool(WEB_PAGE.fullmatch(url))


def web_address(url):
    """Whether a browser can load `url`: an http(s) host with a valid port, or a file path."""
    if not url.isprintable() or any(c.isspace() for c in url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port
    except ValueError:
        return False
    if parts.scheme in ("http", "https"):
        return bool(parts.hostname)
    return parts.scheme == "file" and parts.netloc in ("", "localhost") and parts.path.startswith("/")


def show(address, args):
    where = None
    if "--in" in args:
        at = args.index("--in")
        where = args[at + 1] if at + 1 < len(args) else ""
        if where not in ("safari", "chrome"):
            fail("--in takes safari or chrome.")
        args = args[:at] + args[at + 2:]
    url = args[0] if args else address()
    if not web_address(url):
        fail("show needs an http, https or file URL.")
    if urllib.parse.urlsplit(url).scheme == "file" and not where:
        fail("`show` opens a file only with --in safari or --in chrome: without one the desktop opens it in whatever app owns it.")
    if sys.platform != "darwin":
        fail(f"there is no desktop here. Give the user the address: {url}", 1)
    if where == "chrome":
        # `open -a` can land in the debug Chrome, which is the same app. The binary picks the user's own profile.
        subprocess.Popen([find_chrome(), url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return 0
    return subprocess.run(["open", *(["-a", "Safari"] if where else []), url]).returncode


def checked_batch(lane, command):
    """The script is the only tokeniser: agent-browser gets the options and the items it checked, as JSON on stdin."""
    options, items = [], []
    for token in command.tokens[1:]:
        if token in BATCH_OPTIONS:
            options.append(token)
        elif token.startswith("-"):
            fail(f"`batch` takes {', '.join(BATCH_OPTIONS)} and the commands to run, not {token}.")
        else:
            try:
                items.append(shlex.split(token))
            except ValueError as error:
                fail(f"`batch` item {token!r}: {error}.")
    if not items:
        if sys.stdin.isatty():
            fail("`batch` takes its commands as arguments, or as a JSON list of lists on stdin.")
        try:
            items = json.loads(sys.stdin.read())
        except ValueError:
            fail("`batch` reads a JSON list of lists of strings on stdin.")
        if not isinstance(items, list) or not items or not all(isinstance(i, list) and all(isinstance(t, str) for t in i) for i in items):
            fail("`batch` reads a JSON list of lists of strings on stdin.")
    for tokens in items:
        item = read_command(tokens, item=True)
        if item.name in OWN_COMMANDS:
            fail(f"`{tokens[0]}` cannot be an item of a batch.")
        only_listed(lane, item)
    return command._replace(tokens=["batch", *options], input=json.dumps(items))


def only_listed(lane, command):
    name, operands, tokens = command.name, command.operands, command.tokens
    if name not in PAGE_COMMANDS | PICTURES | OWN_COMMANDS | {"tab", "dialog"}:
        fail(f"`{tokens[0]}` is not a command this script runs.")
    if name == "get" and (not operands or operands[0] not in GET_KINDS or "cdp-url" in tokens):
        fail(f"`get` reads {', '.join(sorted(GET_KINDS))}, and nothing else.")
    if lane in ("light", "signed"):
        if name in PICTURES:
            fail(f"Lightpanda draws only text, so its pictures mislead. Instead, {way_out(lane, 'take it')}.")
        if name in ("check", "uncheck") and operands and operands[0].split("=", 1)[0] in GLOBAL_FLAGS:
            fail(f"`{operands[0]}` is a flag of agent-browser, not something to {name}.")
    if name == "close" and operands:
        fail(f"`{' '.join(tokens)}`: `close` takes no operand.")
    if name == "dialog" and (lane in ("light", "signed") or operands not in (["status"], ["dismiss"])):
        fail("`dialog` takes `status` or `dismiss`, in Chrome. Answering a box is the user's.")
    if lane != "debug":
        return
    if name in ("open", "a11y", "vitals", "record") and (any(map(non_web, operands)) or (name == "open" and operands and not web_page(operands[0]))):
        fail(f"in the user's Chrome, `{tokens[0]}` takes an http or https address, or about:blank.")
    if name == "tab" and operands not in ([], ["list"]):
        if operands[:1] == ["new"]:
            fail("a new tab would take the user's screen. Use `open` in this one, or `--agent NAME` for a second.")
        fail("agent-browser's tabs include the user's. `tab` lists your own, and `open` works in your tab.")
    if name in ("click", "dblclick"):
        for at, token in enumerate(tokens):
            if token in ("--new-tab", "--modifiers") or token.startswith(("--modifiers=", "--button=")) or \
                    (token == "--button" and tokens[at + 1:at + 2] not in (["left"], ["right"], ["back"], ["forward"])):
                fail("that would open a tab or a window in the user's Chrome. A plain click, or `--button left|right`, works.")
    if name == "mouse" and "middle" in operands:
        fail("a middle click would open a tab in the user's Chrome.")


def main():
    args, picked, agent = sys.argv[1:], set(), ""
    while args and args[0] in OWN_FLAGS:
        flag = args.pop(0)
        if flag == "--agent":
            agent = args.pop(0) if args else fail("--agent needs a name.")
        else:
            picked.add(flag)
    if args and args[0].split("=", 1)[0] == "--yes":
        fail(NO_YES)
    lane = LANES.get(frozenset(picked)) or fail("--safari goes alone.")
    if lane == "safari" and args:
        if any(t.split("=", 1)[0] == "--yes" for t in args[:args.index("--") if "--" in args else None]):
            fail(NO_YES)
        command = [SAFARI_NAMES.get(args[0], args[0]), *args[1:]]
        sys.exit(subprocess.run([sys.executable, str(HERE / "safari.py"), *command]).returncode)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0 if args else 2)
    command = read_command(args)
    if command.name == "state":
        fail("`state` can copy or delete the user's saved sign-ins, whatever the browser.")
    if command.name == "connect" or (command.name == "close" and "--all" in args):
        fail(f"`{' '.join(args)}` would touch another agent's browser.")
    if not shutil.which("agent-browser"):
        fail("agent-browser is not on PATH.")

    if command.name == "switch":
        if lane != "light":
            fail("`switch` moves a page without sign-ins. For a signed-in one, open its address with --signed-in --chrome.")
        sys.exit(switch(agent))
    if command.name == "show":
        sys.exit(show(lambda: page_url(lane, agent), args[1:]))
    if lane == "signed" and command.name in SIGN_IN_VERBS:
        fail(f"`{command.name}` can print, copy or wipe the user's sign-ins, so it is off with --signed-in.")
    if lane == "debug" and sys.platform != "darwin":
        if command.name == "chrome_up":
            fail("the signed-in Chrome is a service that is always on. There is nothing to start.")
        if command.name in SIGN_IN_VERBS:
            fail(f"`{command.name}` can print, copy or wipe the user's sign-ins, so it is off with --signed-in --chrome.")
    if lane == "debug" and command.name == "batch":
        fail("`batch` can print, copy or wipe the user's sign-ins, so it is off with --signed-in --chrome.")
    only_listed(lane, command)
    if command.name == "batch":
        command = checked_batch(lane, command)
    if sys.platform != "darwin":
        if lane == "signed":
            fail("on Linux the sandbox ends this browser with each command, so its page and new sign-ins are lost. "
                 "Use --signed-in --chrome, whose sign-ins persist.")
        clear_dead_daemons()
    browser = Browser(lane, agent)
    if command.help:
        sys.exit(browser.run(*command.tokens).returncode)
    with turn(browser.session, 0 if lane == "signed" else TURN_WAIT, BUSY_SIGNED if lane == "signed" else BUSY) as lock:
        if lane == "signed":
            holding(browser, command)
        if lane == "debug" and command.name == "tab":
            SignedTab(browser).listing("--json" in command.flags)
            sys.exit(0)
        if command.name == "close":
            try:
                code = SignedTab(browser).close() if lane == "debug" else browser.run("close").returncode
            finally:
                lock.unlink(missing_ok=True)
            sys.exit(code)
        sys.exit((run_light if lane in ("light", "signed") else run_chrome)(browser, command))


if __name__ == "__main__":
    main()
