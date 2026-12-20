#!/usr/bin/env python3
"""Test the use-browser script with agent-browser, Lightpanda and Chrome stubbed out."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import contextlib
import io
import json
from pathlib import Path
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch


COMMON = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
SCRIPT = COMMON / "skills/use-browser/scripts/use-browser.py"
sys.argv = sys.argv[:1]
spec = importlib.util.spec_from_file_location("use_browser", SCRIPT)
ub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ub)

CLIENT = {"CLAUDE_CODE_SESSION_ID": "claude-1"}
REAL_FLOCK = ub.fcntl.flock


REFUSED_FLAGS = (
    "--action-policy", "--allow-file-access", "--allowed-domains", "--args", "--auto-connect", "--ca-cert", "--capture", "--cdp",
    "--cdp-headers", "--color-scheme", "--config", "--confirm-actions", "--confirm-interactive", "--debug", "--device", "--download-path",
    "--enable", "--engine", "--executable-path", "--extension", "--fix", "--headed", "--headers", "--hide-scrollbars", "--idle-timeout",
    "--ignore-https-errors", "--init-script", "--input-mode", "--model", "--namespace", "--no-auto-connect", "--no-auto-dialog",
    "--no-ca-cert", "--no-pin-tab", "--no-webmcp", "--offline", "--pin-tab", "--profile", "--provider", "--proxy", "--proxy-bypass",
    "--quick", "--quiet", "--relaunch", "--restore", "--restore-check-fn", "--restore-check-text", "--restore-check-url", "--restore-save",
    "--session", "--session-name", "--state", "--use-system-ca", "--user-agent", "--verbose", "--version", "--webgpu", "-V", "-p", "-q", "-v",
)


class Fake:
    """Stands in for agent-browser. `replies` maps the start of a command to its JSON data, or to (exit code, stderr)."""

    def __init__(self, **replies):
        self.replies = {"session list": {"sessions": []}, "dialog status": {"hasDialog": False}, **{k.replace("_", " "): v for k, v in replies.items()}}
        self.calls, self.commands = [], []

    def __call__(self, command, **_):
        if command[0] != "agent-browser":
            self.calls.append((command[0], command[1:]))
            return subprocess.CompletedProcess(command, 0, "", "")
        session, rest = command[2], command[3:]
        while rest and rest[0].startswith("--"):
            rest = rest[1:] if rest[0] == "--pin-tab" else rest[2:]
        self.calls.append((session.rsplit("-", 1)[1], rest))
        self.commands.append(command)
        line = " ".join(rest)
        if rest[:2] == ["state", "save"]:
            self.state = Path(rest[2])
            self.state.write_text("secret")
        reply = next((v for k, v in self.replies.items() if line.startswith(k)), {})
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        if isinstance(reply, tuple) and len(reply) == 3:
            return subprocess.CompletedProcess(command, reply[0], json.dumps(reply[1]), "")
        if isinstance(reply, tuple):
            return subprocess.CompletedProcess(command, reply[0], "", reply[1])
        return subprocess.CompletedProcess(command, 0, json.dumps({"success": True, "data": reply}) if "--json" in rest else "ok\n", "")

    def sent(self, lane):
        return [" ".join(rest) for where, rest in self.calls if where == lane]


def run(fake, *argv, env=CLIENT, debug_up=True, platform="darwin"):
    out, err = io.StringIO(), io.StringIO()
    with patch.object(ub.subprocess, "run", fake), patch.object(ub.shutil, "which", lambda n: f"/bin/{n}"), \
         patch.object(ub, "find_chrome", lambda: "/chrome"), patch.object(ub, "debug_chrome_up", debug_up if callable(debug_up) else lambda port=None: debug_up), patch.object(ub.sys, "platform", platform), \
         patch.object(ub, "saved_key", lambda: {"AGENT_BROWSER_ENCRYPTION_KEY": "k"}), \
         patch.dict(ub.os.environ, env, clear=True), patch.object(sys, "argv", ["use-browser.py", *argv]), \
         redirect_stdout(out), redirect_stderr(err):
        try:
            ub.main()
        except SystemExit as stop:
            return stop.code, out.getvalue(), err.getvalue()


class Rebinding(Fake):
    """Binds the session to the user's tab after the calls `when` names, and keeps the target the binding named at every call."""

    def __init__(self, when=(), hang=(), **replies):
        super().__init__(**replies)
        self.when, self.hang, self.seen = list(when), list(hang), []
        self.armed = True

    def binding(self, session):
        try:
            return json.loads((ub.SOCKETS / f"{session}.target").read_text())["targetId"]
        except (OSError, ValueError):
            return None

    def bind(self, session, target):
        (ub.SOCKETS / f"{session}.target").write_text(json.dumps({"targetId": target, "url": "about:blank", "pinned": True}))

    def __call__(self, command, **kw):
        if command[0] != "agent-browser":
            return super().__call__(command, **kw)
        before = self.binding(command[2])
        done = super().__call__(command, **kw)
        line = " ".join(self.calls[-1][1])
        self.seen.append((line, before))
        if self.armed and any(line.startswith(w) for w in self.when):
            self.bind(command[2], "users")
        if any(line.startswith(h) for h in self.hang):
            done.returncode, done.stderr = 1, "tab is not responding and did not recover after activation"
        return done

    def acted_on(self, target):
        return [line for line, bound in self.seen if bound == target and line.split()[0] != "tab"]


class Batching(Fake):
    """Keeps the `input` each call carried."""

    def __init__(self, **replies):
        super().__init__(**replies)
        self.inputs = []

    def __call__(self, command, input=None, **kw):
        if input is not None:
            self.inputs.append(input)
        return super().__call__(command, **kw)


class Competitor:
    """A process of its own that takes the session's lock itself, with the raw flock, and keeps it until it is told to leave."""

    CODE = (
        "import fcntl, os, sys\n"
        "path = sys.argv[1]\n"
        "file = open(os.open(path, os.O_RDWR | os.O_CREAT, 0o600), 'r+')\n"
        "fcntl.flock(file, fcntl.LOCK_EX)\n"
        "print('held', flush=True)\n"
        "if sys.stdin.readline().strip() == 'remove':\n"
        "    os.unlink(path)\n"
    )

    def __init__(self, path):
        self.proc = subprocess.Popen([sys.executable, "-B", "-c", self.CODE, str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert self.proc.stdout.readline().strip() == "held"
        self.released = None

    def release(self, what="leave"):
        self.released = time.monotonic()
        self.proc.stdin.write(what + "\n")
        self.proc.stdin.flush()
        self.proc.wait(10)

    def stop(self):
        if self.proc.poll() is None:
            self.release()
        self.proc.stdin.close()
        self.proc.stdout.close()


def refused(path):
    """Whether a second descriptor of the lock file is refused the lock."""
    try:
        with open(path, "r+") as other:
            REAL_FLOCK(other, ub.fcntl.LOCK_EX | ub.fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except FileNotFoundError:
        return False
    return False


class Held(Fake):
    """Keeps, for each call, whether the session's lock (and the Lightpanda one) was refused to a second descriptor."""

    def __init__(self, **replies):
        super().__init__(**replies)
        self.held = []

    def __call__(self, command, **kw):
        if command[0] == "agent-browser":
            own = ub.SOCKETS / f"{command[2]}.turn"
            light = ub.SOCKETS / f"{command[2].removesuffix('-chrome')}-light.turn"
            self.held.append((command[2], refused(own), refused(light) if command[2].endswith("-chrome") else None))
        return super().__call__(command, **kw)


class DebugChrome:
    """Stands in for the debug Chrome's tabs: id to the id of the tab that opened it."""

    def __init__(self, **tabs):
        self.tabs, self.made, self.where, self.after_targets, self.urls = tabs, 0, [], [], {}

    def call(self, method, port=None, **params):
        if method == "Target.getTargets":
            listed = {"targetInfos": [{"type": "page", "targetId": t, "url": self.urls.get(t, f"http://{t}/"), **({"openerId": o} if o else {})} for t, o in self.tabs.items()]}
            hook = self.after_targets.pop(0) if self.after_targets else None
            if hook:
                hook()
            return listed
        assert method == "Target.createTarget"
        self.where.append({k: v for k, v in params.items() if k != "url"})
        self.made += 1
        self.tabs[f"made{self.made}"] = None
        return {"targetId": f"made{self.made}"}

    def http(self, path, port=None):
        self.tabs.pop(path.removeprefix("close/"))


class Saturated:
    """What a Linux listener with a full queue does: a blocking connect waits for the daemon, a non-blocking one says so."""

    def __init__(self, *args):
        self.blocking = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def setblocking(self, flag):
        self.blocking = flag

    def connect(self, path):
        if self.blocking:
            raise AssertionError("a blocking connect would wait for the daemon")
        raise BlockingIOError(11, "Resource temporarily unavailable")


class UseBrowserTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.chrome = DebugChrome(users=None)
        for name, stand_in in (("SOCKETS", Path(folder.name)), ("chrome_call", self.chrome.call), ("debug_chrome", self.chrome.http)):
            patcher = patch.object(ub, name, stand_in)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_each_mode_starts_its_own_browser(self):
        for flags, lane, expected in (
            ([], "light", ["--engine", "lightpanda"]),
            (["--chrome"], "chrome", ["--executable-path", "/chrome"]),
            (["--signed-in"], "signed", ["--engine", "lightpanda"]),
            (["--signed-in", "--chrome"], "debug", ["--cdp", "9222", "--pin-tab"]),
            (["--chrome", "--signed-in"], "debug", ["--cdp", "9222", "--pin-tab"]),
        ):
            fake = Fake()
            self.assertEqual(run(fake, *flags, "open", "http://a/")[0], 0)
            self.assertIn("open http://a/", fake.sent(lane))
            self.assertTrue(all(c[3:3 + len(expected)] == expected for c in fake.commands))

    def test_agents_and_sessions_never_share_a_browser(self):
        def session(*argv, env=CLIENT):
            fake = Fake()
            run(fake, *argv, "get", "url", env=env)
            return fake.commands[0][2]
        self.assertEqual(session(), session())
        nested = {**CLIENT, "CODEX_THREAD_ID": "codex-1"}
        names = [session(), session("--agent", "a"), session("--agent", "b"), session("--chrome"),
                 session(env={"CLAUDE_CODE_SESSION_ID": "claude-2"}), session(env=nested)]
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(session("--signed-in"), session("--signed-in", "--agent", "a", env={"CLAUDE_CODE_SESSION_ID": "claude-2"}))

    def test_refuses_flags_that_would_reach_another_browser(self):
        for argv in (["--profile", "Default", "open", "http://a/"], ["open", "http://a/", "--auto-connect"],
                     ["open", "http://a/", "--engine=chrome"], ["connect", "9222"], ["close", "--all"], ["click", "#a", "--yes"], ["click", "#a", "--yes=1"],
                     ["--safari", "--chrome", "open", "http://a/"], ["open", "http://a/", "--restore", "signed-in"]):
            fake = Fake()
            self.assertEqual(run(fake, *argv)[0], 2, argv)
            self.assertEqual(fake.calls, [], argv)

    def test_lightpanda_takes_no_pictures(self):
        fake = Fake()
        code, _, err = run(fake, "screenshot", "/tmp/a.png")
        self.assertEqual((code, fake.calls), (2, []))
        self.assertIn("switch", err)
        self.assertEqual(set(json.loads((SCRIPT.parent / "lightpanda-policy.json").read_text())["deny"]), {"screenshot", "pdf"})

    def test_clicks_a_ref_through_the_element_it_names(self):
        fake = Fake(get_attr={"value": "7"})
        self.assertEqual(run(fake, "click", "@e2")[0], 0)
        sent = fake.sent("light")
        self.assertIn("click [data-use-browser='7']", sent)
        self.assertNotIn("click @e2", sent)
        self.assertTrue(any("removeAttribute" in s for s in sent))

    def test_a_ref_out_of_reach_clicks_nothing(self):
        fake = Fake(get_attr={"value": None})
        code, _, err = run(fake, "click", "@e2")
        self.assertEqual(code, 1)
        self.assertIn("switch", err)
        self.assertFalse([s for s in fake.sent("light") if s.startswith("click")])
        self.assertTrue(any("removeAttribute" in s for s in fake.sent("light")))

    def test_check_clicks_only_when_the_box_is_not_already_so(self):
        for verb, checked, clicks in (("check", False, 1), ("check", True, 0), ("uncheck", True, 1), ("uncheck", False, 0)):
            fake = Fake(is_checked={"checked": checked})
            self.assertEqual(run(fake, verb, "#box")[0], 0)
            self.assertEqual(fake.sent("light").count("click #box"), clicks, (verb, checked))

    def test_a_blocked_confirm_is_an_error(self):
        fake = Fake(eval={"result": "confirm: Delete?"})
        code, _, err = run(fake, "click", "#delete")
        self.assertEqual(code, 3)
        self.assertIn("Delete?", err)

    def test_yes_is_an_error_on_every_lane(self):
        for flags in ([], ["--signed-in"], ["--chrome"], ["--signed-in", "--chrome"], ["--safari"]):
            for argv in (["--yes", "click", "#a"], ["--yes=1", "click", "#a"], ["click", "#a", "--yes"], ["batch", "click #a --yes"]):
                if flags == ["--safari"] and argv[0] == "batch":
                    continue
                fake = Fake()
                self.assertEqual((run(fake, *flags, *argv)[0], fake.calls), (2, []), (flags, argv))

    def test_nothing_arms_approval(self):
        for flags in ([], ["--chrome"], ["--signed-in", "--chrome"]):
            fake = Fake()
            run(fake, *flags, "click", "#delete")
            self.assertFalse([c for c in fake.commands if any("__useBrowserYes" in a for a in c)])
        self.assertNotIn("__useBrowserYes", (SCRIPT.parent / "lightpanda-init.js").read_text())

    def test_a_chrome_box_raised_by_a_command_is_dismissed_never_accepted(self):
        for flags, lane in (("--chrome",), "chrome"), (("--signed-in", "--chrome"), "debug"):
            boxes = [{"hasDialog": False}, {"hasDialog": True, "message": "Delete?"}]
            fake = Fake(dialog_status=boxes)
            code, _, err = run(fake, *flags, "click", "#delete")
            self.assertEqual(code, 3, flags)
            self.assertIn("Delete?", err)
            self.assertIn("Ask the user", err)
            self.assertEqual(fake.sent(lane).count("dialog dismiss"), 1)
            self.assertFalse([s for s in fake.sent(lane) if "accept" in s])

    def test_a_box_that_was_already_open_is_left_alone(self):
        for flags in (["--chrome"], ["--signed-in", "--chrome"]):
            fake = Fake(dialog_status={"hasDialog": True, "message": "Mine"})
            code, _, err = run(fake, *flags, "click", "#a")
            self.assertEqual(code, 3, flags)
            self.assertIn("Mine", err)
            self.assertFalse([c for c in fake.commands if "click" in c or "dismiss" in c])

    def test_explicit_dialog_commands_run_as_asked(self):
        for flags, lane in (("--chrome",), "chrome"), (("--signed-in", "--chrome"), "debug"):
            for verb in ("status", "dismiss"):
                fake = Fake(dialog_status={"hasDialog": True, "message": "Mine"})
                self.assertEqual(run(fake, *flags, "dialog", verb)[0], 0, (flags, verb))
                self.assertEqual([s for s in fake.sent(lane) if s.startswith("dialog")], [f"dialog {verb}"], (flags, verb))

    def test_an_unreadable_box_status_stops_without_dismissing(self):
        stale = {"hasDialog": True, "message": "Stale"}
        replies = ((1, "boom"), {}, {"hasDialog": "true"}, {"hasDialog": None},
                   (1, {"success": True, "data": stale}, "exit"), (0, {"success": False, "data": stale}, "failed"))
        for reply in replies:
            for sequence in ([reply], [{"hasDialog": False}, reply]):
                before_dispatch = len(sequence) == 1
                fake = Fake(dialog_status=sequence)
                code, _, err = run(fake, "--chrome", "click", "#a")
                sent = fake.sent("chrome")
                self.assertEqual(code, 1, (reply, sequence))
                self.assertFalse([x for x in sent if "dismiss" in x or "accept" in x])
                if before_dispatch:
                    self.assertNotIn("click #a", sent, reply)
                    self.assertIn("nothing was done", err)
                else:
                    self.assertIn("click #a", sent)
                    self.assertIn("may have completed", err)
                    self.assertNotIn("nothing was done", err)

    def test_a_tab_rebound_around_the_box_check_is_not_dismissed(self):
        class Later(Rebinding):
            trigger, nth, seen_count = "", 0, 0

            def __call__(self, command, **kw):
                done = super().__call__(command, **kw)
                if command[0] == "agent-browser" and self.trigger and " ".join(self.calls[-1][1]).startswith(self.trigger):
                    self.seen_count += 1
                    if self.seen_count == self.nth:
                        self.bind(command[2], "users")
                return done

        for trigger, nth in (("click", 1), ("dialog status", 2)):
            self.chrome.tabs = {"users": None}
            fake = Later()
            self.assertEqual(run(fake, "--signed-in", "--chrome", "open", "http://a/")[0], 0)
            fake.replies["dialog status"] = [{"hasDialog": False}, {"hasDialog": True, "message": "Mine"}]
            fake.trigger, fake.nth, fake.seen_count = trigger, nth, 0
            code, _, _ = run(fake, "--signed-in", "--chrome", "click", "#a")
            self.assertEqual(code, 1, trigger)
            self.assertIn("click #a", fake.sent("debug"), trigger)
            self.assertFalse([x for x in fake.sent("debug") if "dismiss" in x], trigger)
            self.assertEqual(fake.acted_on("users"), [], trigger)

    def test_switch_refuses_a_box_already_open_and_dismisses_one_it_raised(self):
        fake = Fake(get_url={"url": "http://a/b"}, dialog_status={"hasDialog": True, "message": "Mine"})
        self.assertEqual(run(fake, "switch")[0], 3)
        self.assertFalse([x for x in fake.sent("chrome") if x.startswith(("open", "dialog dismiss"))])
        fake = Fake(get_url={"url": "http://a/b"}, dialog_status=[{"hasDialog": False}, {"hasDialog": True, "message": "Hi"}])
        self.assertEqual(run(fake, "switch")[0], 3)
        self.assertEqual(fake.sent("chrome").count("dialog dismiss"), 1)
        self.assertNotIn("close", fake.sent("light"))

    def test_lightpanda_handlers_block_every_time(self):
        script = "const w = {top: null}; w.top = w; globalThis.window = w; globalThis.document = {};\n" + \
            (SCRIPT.parent / "lightpanda-init.js").read_text() + \
            "\nconst out = []; for (const k of ['confirm', 'prompt']) { try { w[k]('Q'); out.push('returned'); } catch (e) { out.push(e.message); } }\n" \
            "out.push(w.__useBrowserBlocked); console.log(JSON.stringify(out));"
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(done.stdout), ["use-browser blocked a confirm box: Q", "use-browser blocked a prompt box: Q", "prompt: Q"])

    def test_switch_moves_the_page_and_leaves_no_state_file(self):
        fake = Fake(get_url={"url": "http://a/b"})
        self.assertEqual(run(fake, "switch")[0], 0)
        self.assertEqual([s.split()[0] for s in fake.sent("chrome")], ["dialog", "open", "state", "open", "dialog"])
        self.assertEqual(fake.sent("chrome")[-2:], ["open http://a/b", "dialog status --json"])
        self.assertEqual(fake.sent("light")[-1], "close")
        self.assertFalse(fake.state.exists())

    def test_a_failed_switch_keeps_the_lightpanda_page(self):
        fake = Fake(get_url={"url": "http://a/b"}, open=(1, "no chrome"))
        self.assertEqual(run(fake, "switch")[0], 1)
        self.assertNotIn("close", fake.sent("light"))
        self.assertFalse(fake.state.exists())

    def test_debug_chrome_works_in_one_background_tab_until_close(self):
        fake = Fake()
        for command in (["open", "http://a/"], ["open", "http://b/"], ["click", "@e1"]):
            self.assertEqual(run(fake, "--signed-in", "--chrome", *command)[0], 0)
        self.assertEqual(fake.sent("debug"), ["close", "tab keep live", "dialog status --json", "open http://a/", "dialog status --json", "dialog status --json", "open http://b/", "dialog status --json", "dialog status --json", "click @e1", "dialog status --json"])
        self.assertEqual(self.chrome.tabs, {"users": None, "made1": None})
        self.assertEqual(self.chrome.where, [{"background": True}])
        binding = json.loads(next(ub.SOCKETS.glob("*.target")).read_text())
        self.assertEqual(binding, {"targetId": "made1", "url": "about:blank", "pinned": True})

        self.chrome.tabs.update(popup="made1", nested="popup", other="users")
        self.assertEqual(run(fake, "--signed-in", "--chrome", "close")[0], 0)
        self.assertEqual(self.chrome.tabs, {"users": None, "other": "users"})
        self.assertEqual(list(ub.SOCKETS.iterdir()), [])

    def test_debug_chrome_close_without_a_tab_closes_none(self):
        self.assertEqual(run(Fake(), "--signed-in", "--chrome", "close")[0], 0)
        self.assertEqual(self.chrome.tabs, {"users": None})

    def test_debug_chrome_replaces_a_closed_tab_only_to_open_a_page(self):
        fake = Fake()
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        del self.chrome.tabs["made1"]
        sent = len(fake.calls)
        code, _, err = run(fake, "--signed-in", "--chrome", "click", "@e1")
        self.assertEqual((code, len(fake.calls), self.chrome.made), (1, sent, 1))
        self.assertIn("open", err)
        self.assertEqual(run(fake, "--signed-in", "--chrome", "open", "http://b/")[0], 0)
        self.assertIn("made2", self.chrome.tabs)

    def test_debug_chrome_closes_what_its_lost_tab_opened_before_making_another(self):
        fake = Fake()
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        self.chrome.tabs.update(popup="made1", other="users")
        del self.chrome.tabs["made1"]
        self.assertEqual(run(fake, "--signed-in", "--chrome", "open", "http://b/")[0], 0)
        self.assertEqual(self.chrome.tabs, {"users": None, "other": "users", "made2": None})

    def test_debug_chrome_refuses_a_tab_in_front_of_the_user(self):
        fake = Fake()
        self.assertEqual((run(fake, "--signed-in", "--chrome", "tab", "new", "http://a/")[0], fake.calls), (2, []))

    def linux(self, *argv, env=None, up=(), fake=None):
        """Runs on Linux with a real unix socket standing in for the service, and the relay's answers taken from `up`."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "cdp.sock"
        listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(listener.close)
        listener.bind(str(path))
        answers, started = list(up), []
        fake = fake or Fake()
        with patch.object(ub.subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw))), patch.object(ub.time, "sleep", lambda s: None):
            result = run(fake, *argv, debug_up=lambda port=None: answers.pop(0) if answers else True, env={**CLIENT, "USE_BROWSER_CDP_SOCKET": str(path), **(env or {})}, platform="linux")
        return result, fake, started, path

    def test_linux_starts_one_relay_and_reuses_it(self):
        (code, _, _), fake, started, path = self.linux("--signed-in", "--chrome", "open", "http://a/", up=[False, False, True])
        self.assertEqual(code, 0)
        (cmd, kw), = started
        port = cmd[1].split(",")[0].removeprefix("TCP-LISTEN:")
        self.assertEqual(cmd, ["socat", f"TCP-LISTEN:{port},bind=127.0.0.1,fork,reuseaddr", f"UNIX-CONNECT:{path}"])
        self.assertTrue(kw["start_new_session"])
        self.assertTrue(20000 <= int(port) < 32000)
        self.assertTrue(all(c[3:6] == ["--cdp", port, "--pin-tab"] for c in fake.commands))
        (_, _, _), fake, started, _ = self.linux("--signed-in", "--chrome", "open", "http://a/")
        self.assertEqual(started, [])

    def test_linux_relay_port_is_stable_per_agent(self):
        ports = [self.linux("--signed-in", "--chrome", *a, "get", "url")[1].commands[0][4] for a in ([], [], ["--agent", "b"])]
        self.assertEqual(ports[0], ports[1])
        self.assertNotEqual(ports[0], ports[2])

    def test_linux_without_the_service_says_who_must_fix_it(self):
        fake = Fake()
        code, _, err = run(fake, "--signed-in", "--chrome", "open", "http://a/", platform="linux",
                           env={**CLIENT, "USE_BROWSER_CDP_SOCKET": "/nonexistent/cdp.sock"})
        self.assertEqual((code, fake.calls), (1, []))
        self.assertIn("/nonexistent/cdp.sock", err)
        self.assertIn("makes that socket", err)
        self.assertIn("deploy or restart", err)

    def test_linux_keeps_the_sign_ins_in_and_no_tab_in_front(self):
        for argv in (["cookies", "get"], ["storage", "local"], ["batch", "cookies get"], ["network", "har", "stop", "/tmp/a"],
                     ["state", "save", "/tmp/a"], ["chrome_up"], ["tab", "new", "http://a/"]):
            (code, _, _), fake, started, _ = self.linux("--signed-in", "--chrome", *argv)
            self.assertEqual((code, fake.calls, started), (2, [], []), argv)

    def test_linux_gives_each_tab_a_window_so_it_stays_visible(self):
        (code, _, _), _, _, _ = self.linux("--signed-in", "--chrome", "open", "http://a/")
        self.assertEqual((code, self.chrome.where), (0, [{"newWindow": True}]))

    def test_a_hung_tab_is_replaced_by_one_on_the_same_page(self):
        class Hung(Fake):
            def __call__(self, command, **kw):
                done = super().__call__(command, **kw)
                if command[-1] == "hang":
                    done.returncode, done.stderr = 1, "tab is not responding and did not recover after activation"
                return done
        fake = Hung()
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        code, _, err = run(fake, "--signed-in", "--chrome", "click", "hang")
        self.assertEqual(code, 1)
        self.assertIn("http://made1/ opened in a new one", err)
        self.assertEqual(set(self.chrome.tabs), {"users", "made2"})
        self.assertEqual(fake.sent("debug")[-4:], ["click hang", "close", "tab keep live", "open http://made1/"])
        self.assertEqual(run(fake, "--signed-in", "--chrome", "open", "hang")[0], 1)
        self.assertEqual(fake.sent("debug")[-3:], ["open http://made2/", "open hang", "dialog status --json"])

    def test_linux_keeps_the_daemon_outside_the_sandbox_when_the_service_runs(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        service = socket.socket(socket.AF_UNIX)
        self.addCleanup(service.close)
        service.bind(str(Path(folder.name) / "daemons.sock"))
        asked = []
        env = {"USE_BROWSER_DAEMONS_SOCKET": service.getsockname()}
        with patch.object(ub, "start_outside", lambda sock, session: asked.append(session)):
            (code, _, _), fake, _, _ = self.linux("--signed-in", "--chrome", "open", "http://a/", env=env)
            self.assertEqual(code, 0)
            self.assertTrue(all(c[3:6] == ["--cdp", "9222", "--pin-tab"] for c in fake.commands))
            self.assertEqual(fake.sent("debug"), ["tab keep live", "dialog status --json", "open http://a/", "dialog status --json"])
            self.assertTrue(asked and all(s.endswith("-debug") for s in asked))
            asked.clear()
            (code, _, _), fake, _, _ = self.linux("--signed-in", "--chrome", "close", env=env)
            self.assertEqual((code, fake.sent("debug"), asked), (0, [], []))

    def test_a_daemons_service_that_refuses_is_named_and_chrome_is_not(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        sock = Path(folder.name) / "daemons.sock"
        service = socket.socket(socket.AF_UNIX)
        self.addCleanup(service.close)
        service.bind(str(sock))
        service.listen(1)

        def refuse():
            conn, _ = service.accept()
            with conn:
                conn.makefile().readline()
                conn.sendall(b"refused: no such session\n")

        threading.Thread(target=refuse, daemon=True).start()
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            ub.start_outside(sock, "ub-0123456789-debug")
        self.assertEqual(stop.exception.code, 1)
        self.assertIn(f"the daemons service at {sock} did not start", err.getvalue())
        self.assertIn("refused: no such session", err.getvalue())
        self.assertNotIn("Chrome", err.getvalue())

    def test_linux_has_no_lightpanda_with_sign_ins(self):
        fake = Fake()
        code, _, err = run(fake, "--signed-in", "open", "http://a/", platform="linux")
        self.assertEqual((code, fake.calls), (2, []))
        self.assertIn("--signed-in --chrome", err)

    def test_linux_clears_the_files_of_dead_daemons_only(self):
        live = socket.socket(socket.AF_UNIX)
        self.addCleanup(live.close)
        live.bind(str(ub.SOCKETS / "ub-live-debug.sock"))
        live.listen()
        dead = socket.socket(socket.AF_UNIX)
        dead.bind(str(ub.SOCKETS / "ub-dead-debug.sock"))
        dead.close()
        new = socket.socket(socket.AF_UNIX)
        new.bind(str(ub.SOCKETS / "ub-new-debug.sock"))
        new.close()
        for session in ("ub-live-debug", "ub-dead-debug", "ub-new-debug"):
            for kind in ("pid", "version", "config", "target", "lock"):
                (ub.SOCKETS / f"{session}.{kind}").write_text("x")
        old = ub.time.time() - 3600
        for path in ub.SOCKETS.glob("ub-[ld]*"):
            ub.os.utime(path, (old, old), follow_symlinks=False)
        self.linux("open", "http://a/")
        left = sorted(p.name for p in ub.SOCKETS.iterdir() if p.name.startswith("ub-") and "-light" not in p.name)
        self.assertEqual([n for n in left if n.startswith("ub-dead")], ["ub-dead-debug.lock", "ub-dead-debug.target"])
        self.assertEqual(len([n for n in left if n.startswith("ub-live")]), 6)
        self.assertEqual(len([n for n in left if n.startswith("ub-new")]), 6)

    def test_a_command_outside_the_list_is_refused(self):
        for flags in ([], ["--chrome"]):
            for argv in ("inspect", "plugin add x", "plugins", "mcp", "chat hi", "flow list", "install", "upgrade", "doctor",
                         "dashboard start", "profiles", "skills", "session list", "stream enable", "clipboard read", "trace start",
                         "profiler start", "auth list", "cookies get", "storage local", "network requests", "set viewport 1 1",
                         "diff snapshot", "device list", "react tree", "webmcp list", "removeinitscript 1", "confirm 1", "deny 1",
                         "window new", "dialog accept", "nosuchverb"):
                fake = Fake()
                self.assertEqual(run(fake, *flags, *argv.split())[0], 2, (flags, argv))
                self.assertEqual(fake.calls, [], (flags, argv))

    def test_the_listed_commands_run(self):
        page = ("open http://a/", "back", "forward", "reload", "read", "click #a", "dblclick #a", "fill #a x", "type #a x", "hover #a",
                "focus #a", "check #a", "uncheck #a", "select #a x", "drag #a #b", "upload #a /tmp/f", "download #a /tmp/f",
                "press Enter", "keydown Shift", "keyup Shift", "keyboard type x", "scroll down 5", "scrollintoview #a", "wait 5",
                "snapshot -i", "eval 1", "get url", "is visible #a", "find text x click", "mouse move 1 1", "frame #f", "console",
                "errors", "highlight #a", "tap #a", "swipe up", "pushstate /x", "a11y", "vitals", "tab", "tab new http://a/")
        for argv in page:
            fake = Fake(is_checked={"checked": False})
            self.assertEqual(run(fake, *argv.split())[0], 0, argv)
            self.assertTrue(fake.calls, argv)
        for argv in ("screenshot /tmp/a.png", "pdf /tmp/a.pdf", "record start /tmp/a.webm", "dialog status", "dialog dismiss"):
            fake = Fake()
            self.assertEqual(run(fake, "--chrome", *argv.split())[0], 0, argv)
            self.assertTrue(fake.calls, argv)
        fake = Fake()
        self.assertEqual((run(fake, "dialog", "status")[0], fake.calls), (2, []))

    def test_other_names_of_a_command_meet_the_same_guards(self):
        for argv in (["quit", "--all"], ["exit", "--all"], ["quit", "x"]):
            fake = Fake()
            self.assertEqual((run(fake, *argv)[0], fake.calls), (2, []), argv)
        fake = Fake()
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        self.assertEqual(run(fake, "--signed-in", "--chrome", "quit")[0], 0)
        self.assertEqual(self.chrome.tabs, {"users": None})
        self.assertEqual(list(ub.SOCKETS.iterdir()), [])

    def test_key_is_followed_by_no_take_back(self):
        fake = Fake()
        self.assertEqual(run(fake, "key", "Enter")[0], 0)
        self.assertEqual(fake.sent("light"), ["key Enter"])
        fake = Fake()
        run(fake, "press", "Enter")
        self.assertEqual(len(fake.sent("light")), 2)
        self.assertIn("__useBrowserBlocked", fake.sent("light")[1])

    def test_guards_read_the_operands_agent_browser_will(self):
        for argv in (["tab", "--json", "new"], ["tab", "--", "new"], ["tab", "--"], ["tab", "--json", "true", "new"],
                     ["tab", "--max-output", "5", "new"], ["tab", "2"], ["tab", "t1"], ["tab", "close"]):
            fake = Fake()
            self.assertEqual((run(fake, "--signed-in", "--chrome", *argv)[0], fake.calls), (2, []), argv)
            self.assertEqual(self.chrome.made, 0)
        for flags in ([], ["--chrome"], ["--signed-in", "--chrome"]):
            for argv in (["get", "cdp-url"], ["get", "--json", "cdp-url"], ["get", "--", "cdp-url"], ["get", "url", "--", "cdp-url"],
                         ["get"], ["close", "x"], ["close", "--", "--all"]):
                fake = Fake()
                self.assertEqual((run(fake, *flags, *argv)[0], fake.calls), (2, []), (flags, argv))
        fake = Fake()
        self.assertEqual(run(fake, "get", "url", "--json")[0], 0)
        self.assertEqual(fake.sent("light"), ["get url --json"])

    def test_a_pointer_command_keeps_its_tokens_where_they_stand(self):
        fake = Fake(is_checked={"checked": False})
        self.assertEqual(run(fake, "check", "--json", "#box")[0], 0)
        self.assertEqual(fake.sent("light")[:2], ["is checked #box --json", "click --json #box"])
        fake = Fake(get_attr={"value": 7})
        run(fake, "click", "--json", "@e2")
        self.assertIn("click --json [data-use-browser='7']", fake.sent("light"))
        self.assertNotIn("click --json @e2", fake.sent("light"))
        fake = Fake(get_attr={"value": 7})
        run(fake, "click", "--", "@e2")
        self.assertIn("click -- [data-use-browser='7']", fake.sent("light"))
        fake = Fake()
        run(fake, "click", "--json")
        self.assertEqual(fake.sent("light")[0], "click --json")

    def test_a_flag_is_never_the_target_of_check_or_uncheck(self):
        for verb in ("check", "uncheck"):
            for target in ("--auto-connect", "--profile=Default", "--json", "--cdp", "-h", "--help", "--restore", "-V"):
                fake = Fake()
                self.assertEqual((run(fake, verb, "--", target)[0], fake.calls), (2, []), (verb, target))

    def test_wait_takes_one_state_and_nothing_else_under_that_name(self):
        fake = Fake()
        self.assertEqual(run(fake, "wait", "#a", "--state", "visible")[0], 0)
        self.assertEqual(fake.sent("light")[0], "wait #a --state visible")
        for argv in (["wait", "#a", "--state", "/tmp/s.json"], ["wait", "#a", "--state"], ["wait", "#a", "--state", "visible", "--state", "hidden"],
                     ["wait", "--state", "--profile", "Default"], ["open", "http://a/", "--state", "x"]):
            fake = Fake()
            self.assertEqual((run(fake, *argv)[0], fake.calls), (2, []), argv)

    def test_only_flags_that_shape_output_pass(self):
        shaping = {"--json": False, "--annotate": False, "--content-boundaries": False, "--max-output": "5", "--screenshot-dir": "/tmp",
                   "--screenshot-quality": "80", "--screenshot-format": "png"}
        for flag, value in shaping.items():
            fake = Fake()
            tokens = [flag, *([value] if value else [])]
            self.assertEqual(run(fake, "get", "url", *tokens)[0], 0, flag)
            self.assertEqual(fake.sent("light")[0], " ".join(["get url", *tokens]), flag)
            for spelled in (f"{flag}=x", f"{flag}=true"):
                fake = Fake()
                self.assertEqual((run(fake, "get", "url", spelled)[0], fake.calls), (2, []), spelled)
        self.assertEqual(len(REFUSED_FLAGS), 61)
        self.assertEqual(set(REFUSED_FLAGS), ub.GLOBAL_FLAGS - set(shaping) - {"--help", "-h"})
        for flag in REFUSED_FLAGS:
            for tail in ([flag], [flag, "x"], [f"{flag}=x"]):
                fake = Fake()
                self.assertEqual((run(fake, "open", "http://a/", *tail)[0], fake.calls), (2, []), tail)
        for argv in (["get", "url", "--max-output"], ["get", "url", "--max-output", "--json"], ["get", "url", "--version"], ["get", "url", "-V"],
                     ["get", "url", "--restore=x"]):
            fake = Fake()
            self.assertEqual((run(fake, *argv)[0], fake.calls), (2, []), argv)
        fake = Fake()
        self.assertEqual(run(fake, "get", "url", "--help")[0], 0)

    def test_headed_is_refused_on_every_lane(self):
        for flags in ([], ["--chrome"], ["--signed-in"], ["--signed-in", "--chrome"]):
            fake = Fake()
            self.assertEqual((run(fake, *flags, "open", "--headed", "http://a/")[0], fake.calls), (2, []), flags)

    def test_the_debug_chrome_shows_only_this_session_s_tabs(self):
        fake = Fake()
        code, out, _ = run(fake, "--signed-in", "--chrome", "tab")
        self.assertEqual((code, out, fake.calls, self.chrome.made), (0, "", [], 0))
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        self.chrome.tabs.update(popup="made1", other="users")
        calls = len(fake.calls)
        for argv in (["tab"], ["tab", "list"]):
            code, out, _ = run(fake, "--signed-in", "--chrome", *argv)
            self.assertEqual(code, 0)
            self.assertEqual(sorted(line.split()[0] for line in out.splitlines()), ["made1", "popup"])
            self.assertNotIn("users", out)
        code, out, _ = run(fake, "--signed-in", "--chrome", "tab", "--json")
        self.assertEqual(sorted(t["targetId"] for t in json.loads(out)["tabs"]), ["made1", "popup"])
        self.assertEqual(len(fake.calls), calls)

    def test_nothing_on_the_debug_chrome_opens_a_tab_or_a_window(self):
        for argv in (["click", "a", "--new-tab"], ["click", "--", "a", "--new-tab"], ["click", "a", "--button", "middle"],
                     ["click", "a", "--button=middle"], ["click", "a", "--button"], ["click", "a", "--modifiers", "meta"],
                     ["click", "a", "--modifiers=shift"], ["dblclick", "a", "--modifiers", "control"], ["mouse", "down", "middle"],
                     ["mouse", "up", "middle"]):
            fake = Fake()
            self.assertEqual((run(fake, "--signed-in", "--chrome", *argv)[0], fake.calls), (2, []), argv)
            self.assertEqual(self.chrome.made, 0, argv)
        for argv in (["click", "a", "--button", "right"], ["mouse", "down", "left"]):
            self.assertEqual(run(Fake(), "--signed-in", "--chrome", *argv)[0], 0, argv)
        for argv in (["click", "a", "--modifiers", "shift"], ["click", "a", "--new-tab"]):
            self.assertEqual(run(Fake(), *argv)[0], 0, argv)

    def test_an_empty_command_is_refused(self):
        fake = Fake()
        self.assertEqual((run(fake, "")[0], fake.calls), (2, []))

    def test_the_tables_are_the_pinned_agent_browser_s(self):
        pin = (SCRIPT.parent.parent / "agent-browser.nix").read_text()
        self.assertIn('version = "0.45.0";', pin, "agent-browser moved: read its flags.rs and commands.rs again and bring the flag tables, "
                      "the other names of commands and the allowed commands of use-browser.py up to date")

    def test_the_debug_chrome_acts_only_on_a_tab_this_session_opened(self):
        for how in ("binding", "first"):
            self.chrome.tabs = {"users": None}
            fake = Rebinding()
            run(fake, "--signed-in", "--chrome", "open", "http://a/")
            if how == "binding":
                fake.bind(fake.commands[0][2], "users")
            else:
                next(ub.SOCKETS.glob("*.first")).unlink()
            sent = len(fake.calls)
            code, _, err = run(fake, "--signed-in", "--chrome", "click", "@e1")
            self.assertEqual((code, len(fake.calls)), (1, sent), how)
            self.assertIn("open", err)
            self.assertIn("users", self.chrome.tabs)
            self.assertEqual(list(ub.SOCKETS.glob("*.target")), [], how)
            fake.bind(fake.commands[0][2], "users")
            made = self.chrome.made
            self.assertEqual(run(fake, "--signed-in", "--chrome", "open", "http://b/")[0], 0, how)
            self.assertEqual(self.chrome.made, made + 1)
            self.assertIn("users", self.chrome.tabs)
            self.assertEqual(fake.acted_on("users"), [], how)
            self.assertNotIn("open http://users/", fake.sent("debug"))
            self.assertEqual(json.loads(next(ub.SOCKETS.glob("*.target")).read_text())["targetId"], f"made{made + 1}")
            for path in ub.SOCKETS.iterdir():
                path.unlink()

    def test_a_hung_tab_that_is_not_ours_is_not_closed(self):
        fake = Rebinding(when=["click"], hang=["click"])
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        code, _, _ = run(fake, "--signed-in", "--chrome", "click", "hang")
        self.assertEqual((code, self.chrome.made), (1, 1))
        self.assertIn("users", self.chrome.tabs)

    def test_a_tab_rebound_while_the_script_works_is_not_acted_on(self):
        fake = Rebinding(when=["tab keep live"])
        code, _, _ = run(fake, "--signed-in", "--chrome", "open", "http://a/")
        self.assertEqual(code, 1)
        self.assertEqual([s for s in fake.sent("debug") if s.startswith("open")], [])
        self.assertIn("users", self.chrome.tabs)
        self.assertEqual(list(ub.SOCKETS.glob("*.target")), [])
        fake = Rebinding(hang=["click"])
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        fake.when, self.chrome.tabs["users"] = ["tab keep live"], None
        code, _, _ = run(fake, "--signed-in", "--chrome", "click", "hang")
        self.assertEqual(code, 1)
        self.assertEqual([s for s in fake.sent("debug") if s.startswith("open http://made1/")], [])
        self.assertEqual(fake.acted_on("users"), [])

    def test_a_retry_is_not_sent_to_a_tab_rebound_during_the_recovery(self):
        fake = Rebinding(hang=["open hang"])
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        fake.when = ["open http://made1/"]
        code, _, _ = run(fake, "--signed-in", "--chrome", "open", "hang")
        self.assertEqual(code, 1)
        self.assertEqual(fake.sent("debug").count("open hang"), 1)
        self.assertEqual(fake.acted_on("users"), [])

    def test_show_reads_only_a_page_this_session_opened(self):
        fake = Rebinding()
        code, _, _ = run(fake, "--signed-in", "--chrome", "show")
        self.assertEqual((code, fake.calls, self.chrome.made), (1, [], 0))
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        fake.bind(fake.commands[0][2], "users")
        calls = len(fake.calls)
        self.assertEqual((run(fake, "--signed-in", "--chrome", "show")[0], len(fake.calls)), (1, calls))
        fake.bind(fake.commands[0][2], "made1")
        fake.replies["get url"] = {"url": "http://a/"}
        self.assertEqual(run(fake, "--signed-in", "--chrome", "show")[0], 0)
        self.assertEqual(fake.calls[calls:], [("debug", ["get", "url", "--json"]), ("open", ["http://a/"])])

    def test_show_needs_a_good_answer_before_it_opens_anything(self):
        class Answering(Fake):
            def __init__(self, code, reply):
                super().__init__()
                self.code, self.reply = code, reply

            def __call__(self, command, **kw):
                done = super().__call__(command, **kw)
                if command[0] == "agent-browser":
                    done.returncode, done.stdout = self.code, self.reply
                return done

        stale = {"url": "http://stale/"}
        for code, reply in ((1, {"success": False, "data": stale}), (0, {"success": False, "data": stale}), (0, {"success": "yes", "data": stale}),
                            (1, {"success": True, "data": stale}), (0, {"success": True, "data": {"url": "javascript:1"}}),
                            (0, {"success": True, "data": {}}), (0, {"success": True, "data": {"url": 5}}), (0, {"success": True})):
            fake = Answering(code, json.dumps(reply))
            self.assertNotEqual(run(fake, "show")[0], 0, (code, reply))
            self.assertEqual([c for c in fake.calls if c[0] == "open"], [], (code, reply))
        fake = Answering(0, "not json")
        self.assertNotEqual(run(fake, "show")[0], 0)
        self.assertEqual([c for c in fake.calls if c[0] == "open"], [])

    def test_agent_browser_gets_no_setting_from_the_environment_or_a_config_file(self):
        envs = []

        class Watched(Fake):
            def __call__(self, command, env=None, **kw):
                envs.append(env or {})
                return super().__call__(command, **kw)

        outside = {"AGENT_BROWSER_PROFILE": "Default", "AGENT_BROWSER_AUTO_CONNECT": "1", "AGENT_BROWSER_HEADED": "1",
                   "AGENT_BROWSER_CONFIG": "/tmp/x.json", "AGENT_BROWSER_SESSION": "other", "AGENT_BROWSER_SOCKET_DIR": "/tmp/elsewhere",
                   "HTTPS_PROXY": "http://proxy.example:3128"}
        config = SCRIPT.parent / "agent-browser-config.json"
        for flags, own in (([], set()), (["--signed-in"], {"AGENT_BROWSER_ENCRYPTION_KEY"})):
            envs.clear()
            fake = Watched()
            run(fake, *flags, "get", "url", env={**CLIENT, **outside})
            self.assertTrue(envs)
            for env, command, (_, rest) in zip(envs, fake.commands, fake.calls, strict=True):
                self.assertEqual({k for k in env if k.startswith("AGENT_BROWSER_")},
                                 {"AGENT_BROWSER_NO_VERSION_CHECK", "AGENT_BROWSER_SOCKET_DIR", "AGENT_BROWSER_STATE_EXPIRE_DAYS", *own}, flags)
                self.assertEqual(env["AGENT_BROWSER_SOCKET_DIR"], str(ub.SOCKETS))
                self.assertEqual(env["HTTPS_PROXY"], "http://proxy.example:3128")
                at = command.index("--config")
                self.assertEqual(command[at + 1], str(config))
                self.assertEqual(command[at + 2:], rest)
        self.assertEqual(json.loads(config.read_text()), {})

    def test_the_folder_is_the_user_s_whatever_the_environment_says(self):
        named, home = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(named.cleanup)
        self.addCleanup(home.cleanup)
        envs = []

        class Watched(Fake):
            def __call__(self, command, env=None, **kw):
                envs.append(env or {})
                return super().__call__(command, **kw)

        with patch.dict(ub.os.environ, {"AGENT_BROWSER_SOCKET_DIR": named.name, "HOME": home.name}):
            other = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(other)
            self.assertEqual(other.SOCKETS, Path(home.name) / ".agent-browser")
            with patch.object(other.subprocess, "run", Watched()), patch.object(other.shutil, "which", lambda n: f"/bin/{n}"), \
                 patch.object(sys, "argv", ["use-browser.py", "get", "url"]), redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit):
                    other.main()
        self.assertEqual({env["AGENT_BROWSER_SOCKET_DIR"] for env in envs}, {str(Path(home.name) / ".agent-browser")})
        self.assertEqual(list(Path(named.name).iterdir()), [])

    def test_batch_runs_only_where_there_are_no_sign_ins(self):
        class Unread(io.StringIO):
            def read(self, *args):
                raise AssertionError("stdin was read")

            def isatty(self):
                raise AssertionError("stdin was read")

        argvs = (["batch", "tab"], ["batch", "tab list"], ["batch", "tab new http://a/"], ["batch", "get url"], ["batch"])
        for flags, platform in ((["--signed-in"], "darwin"), (["--signed-in", "--chrome"], "darwin"), (["--signed-in", "--chrome"], "linux")):
            for argv in argvs:
                for text in ("[[\"tab\"]]", "[[\"tab\",\"list\"]]", "[[\"get\",\"url\"]]") if argv == ["batch"] else (None,):
                    fake = Fake()
                    with patch.object(ub.sys, "stdin", Unread(text or "")):
                        if platform == "linux":
                            (code, _, _), fake, started, _ = self.linux(*flags, *argv)
                        else:
                            code = run(fake, *flags, *argv)[0]
                            started = []
                    self.assertEqual((code, fake.calls, started, self.chrome.made), (2, [], [], 0), (flags, platform, argv, text))

    def test_batch_items_are_checked_like_single_commands(self):
        refused = ("state clear --all", "connect 9222", "close --all", "quit --all", "exit", "inspect", "get cdp-url", "get url --json",
                   "get url --help", "get url -h", "get url --version", "get url -V", "open http://a/ --profile Default",
                   "open http://a/ -p ios", "get url -- --profile Default", "get url -- --help", "get url -- -h", "get url -- --version",
                   "get url -- -V", "get url -- --json", "batch 'get url'", "close", "switch", "show", "open 'http://a/", "", "'' x")
        for flags in ([], ["--chrome"]):
            for item in refused:
                fake = Fake()
                self.assertEqual((run(fake, *flags, "batch", item)[0], fake.calls), (2, []), (flags, item))
            fake = Fake()
            self.assertEqual((run(fake, *flags, "batch", "open http://a/", "sta'te' clear --all")[0], fake.calls), (2, []), flags)
        fake = Fake()
        self.assertEqual((run(fake, "batch", "screenshot /tmp/a.png")[0], fake.calls), (2, []))
        self.assertEqual(run(Fake(), "--chrome", "batch", "screenshot /tmp/a.png")[0], 0)

    def test_batch_takes_three_options_only(self):
        fake = Batching()
        self.assertEqual(run(fake, "batch", "--bail", "--json", "--omit-command", "get url")[0], 0)
        self.assertEqual(fake.sent("light")[0], "batch --bail --json --omit-command")
        for argv in (["--foo"], ["-x"], ["--label"], ["--help"], ["-V"], ["--state", "x"]):
            fake = Fake()
            self.assertEqual((run(fake, "batch", *argv, "get url")[0], fake.calls), (2, []), argv)

    def test_batch_reaches_agent_browser_as_checked_json(self):
        fake = Batching()
        self.assertEqual(run(fake, "batch", "--bail", "open http://a/", "get text 'main h1'")[0], 0)
        self.assertEqual(fake.sent("light")[0], "batch --bail")
        self.assertEqual(fake.inputs, [json.dumps([["open", "http://a/"], ["get", "text", "main h1"]])])

    def test_batch_from_stdin_is_checked_too(self):
        for text in ('[["state","clear","--all"]]', "[[]]", '[["","x"]]', '[["open"],"x"]', '{"a":1}', "not json", "[]"):
            fake = Fake()
            with patch.object(ub.sys, "stdin", io.StringIO(text)):
                self.assertEqual((run(fake, "batch")[0], fake.calls), (2, []), text)
        fake = Batching()
        with patch.object(ub.sys, "stdin", io.StringIO('[["get","url"]]')):
            self.assertEqual(run(fake, "batch")[0], 0)
        self.assertEqual(fake.inputs, ['[["get", "url"]]'])

    def test_a_box_blocked_in_a_batch_is_still_reported(self):
        fake = Fake(eval={"result": "confirm: Delete?"})
        code, _, err = run(fake, "batch", "click #delete")
        self.assertEqual(code, 3)
        self.assertIn("Delete?", err)

    def session_of(self, *flags):
        fake = Fake()
        run(fake, *flags, "get", "url")
        for path in ub.SOCKETS.iterdir():
            path.unlink()
        return fake.commands[0][2]

    def test_a_command_waits_for_the_one_that_holds_its_session(self):
        for flags in ([], ["--chrome"]):
            path = ub.SOCKETS / f"{self.session_of(*flags)}.turn"
            child = Competitor(path)
            self.addCleanup(child.stop)
            fake = Fake()
            with patch.object(ub, "TURN_WAIT", 0, create=True):
                code, _, err = run(fake, *flags, "get", "url")
            self.assertEqual((code, fake.calls), (1, []), flags)
            self.assertIn("another command is using this browser", err)

            class Timed(Fake):
                def __call__(self, command, **kw):
                    self.at = time.monotonic()
                    return super().__call__(command, **kw)

            fake = Timed()
            timer = threading.Timer(0.3, child.release)
            timer.start()
            self.addCleanup(timer.cancel)
            with patch.object(ub, "TURN_WAIT", 5, create=True):
                self.assertEqual(run(fake, *flags, "get", "url")[0], 0, flags)
            self.assertGreaterEqual(fake.at, child.released)

    def test_a_lock_removed_under_a_waiter_is_not_taken_twice(self):
        session = self.session_of()
        path = ub.SOCKETS / f"{session}.turn"
        for again in (False, True):
            child = Competitor(path)
            self.addCleanup(child.stop)
            calls, mine, state = [], [], {"released": False}

            def flock(file, how):
                calls.append(how)
                if len(calls) == 1:
                    child.release("remove")
                    if again:
                        mine.append(open(os.open(path, os.O_RDWR | os.O_CREAT, 0o600), "r+"))
                        REAL_FLOCK(mine[0], ub.fcntl.LOCK_EX)
                if len(calls) == 3:
                    mine[0].close()
                    state["released"] = True
                return REAL_FLOCK(file, how)

            with patch.object(ub.fcntl, "flock", flock):
                with ub.turn(session, 5, "busy") as yielded:
                    self.assertEqual(yielded, path)
                    self.assertEqual(len(calls), 3 if again else 2)
                    self.assertEqual(state["released"], again)
                    self.assertTrue(path.exists())
                    self.assertTrue(refused(path))
            for stale in ub.SOCKETS.iterdir():
                stale.unlink()

    def test_a_command_holds_its_session_for_all_its_calls(self):
        for flags, argv in (([], ["get", "url"]), (["--chrome"], ["get", "url"]), (["--signed-in"], ["open", "http://a/"]),
                            (["--signed-in", "--chrome"], ["open", "http://a/"]), ([], ["close"]), ([], ["show"])):
            fake = Held(get_url={"url": "http://a/"})
            self.assertEqual(run(fake, *flags, *argv)[0], 0, (flags, argv))
            self.assertTrue(fake.held and all(own for _, own, _ in fake.held), (flags, argv, fake.held))
            for path in ub.SOCKETS.iterdir():
                path.unlink()
        fake = Held(get_url={"url": "http://a/b"})
        self.assertEqual(run(fake, "switch")[0], 0)
        self.assertTrue(fake.held and all(own for _, own, _ in fake.held), fake.held)
        self.assertTrue([light for name, _, light in fake.held if name.endswith("-chrome")])
        self.assertTrue(all(light for name, _, light in fake.held if name.endswith("-chrome")), fake.held)

    def test_close_removes_the_lock_last(self):
        fake = Held()
        run(fake, "open", "http://a/")
        self.assertEqual(len(list(ub.SOCKETS.glob("*.turn"))), 1)
        fake = Held()
        self.assertEqual(run(fake, "close")[0], 0)
        self.assertEqual(fake.held, [(fake.commands[0][2], True, None)])
        self.assertEqual(list(ub.SOCKETS.iterdir()), [])

    def test_the_holder_is_written_only_on_a_valid_answer(self):
        class Answering(Fake):
            reply = None

            def __call__(self, command, **kw):
                done = super().__call__(command, **kw)
                if command[0] == "agent-browser" and "session" in command and "list" in command:
                    done.returncode, done.stdout = self.reply
                return done

        first, other = CLIENT, {"CLAUDE_CODE_SESSION_ID": "claude-2"}
        self.assertEqual(run(Fake(), "--signed-in", "open", "http://a/")[0], 0)
        holder = (ub.SOCKETS / "ub-signed.holder").read_text()
        for reply in ((0, json.dumps({"success": False, "data": {"sessions": []}})), (1, json.dumps({"success": True, "data": {"sessions": []}})),
                      (0, json.dumps({"success": True, "data": {"sessions": "ub-signed"}})),
                      (0, json.dumps({"success": True, "data": {"sessions": [{"name": "ub-signed"}]}})),
                      (0, json.dumps({"success": True})), (0, "not json"), (0, "[]"), (0, json.dumps({"success": True, "data": None}))):
            fake = Answering()
            fake.reply = reply
            self.assertEqual(run(fake, "--signed-in", "open", "http://b/", env=other)[0], 1, reply)
            self.assertEqual(fake.sent("signed"), ["session list --json"], reply)
            self.assertEqual((ub.SOCKETS / "ub-signed.holder").read_text(), holder, reply)

    def dead_session(self, session="ub-dead-debug"):
        dead = socket.socket(socket.AF_UNIX)
        dead.bind(str(ub.SOCKETS / f"{session}.sock"))
        dead.close()
        for kind in ("pid", "version", "config", "target", "lock"):
            (ub.SOCKETS / f"{session}.{kind}").write_text("x")
        old = ub.time.time() - 3600
        ub.os.utime(ub.SOCKETS / f"{session}.sock", (old, old), follow_symlinks=False)
        return sorted(p.name for p in ub.SOCKETS.iterdir())

    def test_linux_cleanup_leaves_a_session_a_command_holds(self):
        files = self.dead_session()
        with open(ub.SOCKETS / "ub-dead-debug.turn", "w") as turn:
            ub.fcntl.flock(turn, ub.fcntl.LOCK_EX)
            files = sorted([*files, "ub-dead-debug.turn"])
            self.linux("open", "http://a/")
            self.assertEqual([n for n in sorted(p.name for p in ub.SOCKETS.iterdir()) if n.startswith("ub-dead")], files)

    def test_linux_cleanup_looks_again_under_the_lock(self):
        self.dead_session()
        daemons = []
        real = ub.take

        def take(session):
            if session == "ub-dead-debug":
                path = ub.SOCKETS / "ub-dead-debug.sock"
                path.unlink()
                daemon = socket.socket(socket.AF_UNIX)
                self.addCleanup(daemon.close)
                daemon.bind(str(path))
                daemon.listen()
                daemons.append(daemon)
                old = ub.time.time() - 3600
                ub.os.utime(path, (old, old), follow_symlinks=False)
            return real(session)

        with patch.object(ub, "take", take):
            self.linux("open", "http://a/")
        left = sorted(p.name for p in ub.SOCKETS.iterdir() if p.name.startswith("ub-dead"))
        self.assertEqual(left, ["ub-dead-debug.config", "ub-dead-debug.lock", "ub-dead-debug.pid", "ub-dead-debug.sock", "ub-dead-debug.target",
                                "ub-dead-debug.version"])

    def test_linux_cleanup_never_waits_on_a_saturated_daemon(self):
        files = self.dead_session()

        stand_in = types.SimpleNamespace(socket=Saturated, AF_UNIX=socket.AF_UNIX, create_connection=socket.create_connection)
        with patch.object(ub, "socket", stand_in):
            ub.clear_dead_daemons()
        self.assertEqual(sorted(p.name for p in ub.SOCKETS.iterdir()), files)

    def test_signed_in_chrome_needs_the_debug_chrome(self):
        fake = Fake()
        code, _, err = run(fake, "--signed-in", "--chrome", "open", "http://a/", debug_up=False)
        self.assertEqual((code, fake.calls), (1, []))
        self.assertIn("chrome_up", err)

    def test_one_agent_at_a_time_has_the_saved_sign_ins(self):
        busy, other = {"session_list": {"sessions": ["ub-signed"]}}, {"CLAUDE_CODE_SESSION_ID": "claude-2"}
        self.assertEqual(run(Fake(), "--signed-in", "open", "http://a/")[0], 0)
        for env, code in ((CLIENT, 0), (other, 1)):
            for command in (["get", "url"], ["open", "http://b/"], ["close"]):
                fake = Fake(**busy)
                self.assertEqual(run(fake, "--signed-in", *command, env=env)[0], code)
                self.assertEqual(" ".join(command) in fake.sent("signed"), code == 0)
        self.assertEqual(run(Fake(), "--signed-in", "open", "http://b/", env=other)[0], 0)
        self.assertEqual(run(Fake(**busy), "--signed-in", "get", "url")[0], 1)

    def test_the_saved_sign_ins_are_never_taken_on_a_guess(self):
        fake = Fake(session_list={})
        self.assertEqual(run(fake, "--signed-in", "open", "http://a/")[0], 1)
        self.assertEqual(fake.sent("signed"), ["session list --json"])

    def test_signed_in_starts_with_open(self):
        fake = Fake()
        code, _, err = run(fake, "--signed-in", "click", "#a")
        self.assertEqual((code, fake.sent("signed")), (1, ["session list --json"]))
        self.assertIn("open", err)

    def test_signed_in_keeps_the_sign_ins_in(self):
        for argv in (["cookies", "get"], ["--json", "cookies", "get"], ["storage", "local"], ["batch", "cookies get"],
                     ["network", "har", "stop", "/tmp/a"], ["switch"], ["show"], ["show", "--in", "safari"]):
            fake = Fake()
            self.assertEqual((run(fake, "--signed-in", *argv)[0], fake.calls), (2, []), argv)

    def test_no_browser_reaches_the_saved_file(self):
        for flags in ([], ["--chrome"], ["--signed-in"], ["--signed-in", "--chrome"]):
            for argv in (["state", "clear", "--all"], ["--json", "state", "clear", "--all"]):
                fake = Fake()
                self.assertEqual((run(fake, *flags, *argv)[0], fake.calls), (2, []), (flags, argv))

    def test_signed_in_runs_on_the_saved_encrypted_sign_ins(self):
        envs = []

        class Watched(Fake):
            def __call__(self, command, env=None, **kw):
                envs.append(env or {})
                return super().__call__(command, **kw)

        fake = Watched()
        run(fake, "--signed-in", "open", "http://a/")
        for command, env in zip(fake.commands, envs, strict=True):
            self.assertEqual(command[command.index("--restore") + 1], "signed-in")
            self.assertIn("--idle-timeout", command)
            self.assertEqual(env["AGENT_BROWSER_ENCRYPTION_KEY"], "k")
        fake = Watched()
        run(fake, "open", "http://a/")
        self.assertNotIn("--restore", str(fake.commands))
        self.assertEqual({env["AGENT_BROWSER_STATE_EXPIRE_DAYS"] for env in envs}, {"365"})

    def test_a_second_command_is_refused_while_one_runs(self):
        with open(ub.SOCKETS / "ub-signed.turn", "w") as turn:
            ub.fcntl.flock(turn, ub.fcntl.LOCK_EX)
            fake = Fake()
            self.assertEqual((run(fake, "--signed-in", "open", "http://a/")[0], fake.calls), (1, []))

    def test_sign_ins_that_do_not_open_are_an_error(self):
        class Locked(Fake):
            def __call__(self, command, **kw):
                done = super().__call__(command, **kw)
                done.stderr = "[agent-browser] launched browser; restore: load_failed\n"
                return done

        fake = Locked()
        code, _, err = run(fake, "--signed-in", "open", "http://a/")
        self.assertEqual((code, fake.sent("signed")[-1]), (1, "close"))
        self.assertIn("Keychain", err)

    def test_signed_in_pages_go_to_the_signed_in_chrome(self):
        run(Fake(), "--signed-in", "open", "http://a/")
        _, _, err = run(Fake(session_list={"sessions": ["ub-signed"]}), "--signed-in", "screenshot", "/tmp/a.png")
        self.assertIn("--signed-in --chrome", err)
        self.assertNotIn("switch", err)

    def test_the_key_is_made_once_and_never_on_a_command_line(self):
        chain, lines = [], []

        def security(command, input=None, **_):
            lines.append(command)
            if command[1] == "-i":
                chain.append(input.split(" -w ")[1].strip())
                return subprocess.CompletedProcess(command, 0, "", "")
            return subprocess.CompletedProcess(command, 0 if chain else 44, "\n".join([*chain, ""]), "")

        with patch.object(ub.subprocess, "run", security), patch.object(ub.sys, "platform", "darwin"):
            first, again = ub.saved_key(), ub.saved_key()
        self.assertEqual(first, again)
        self.assertRegex(first["AGENT_BROWSER_ENCRYPTION_KEY"], r"^[0-9a-f]{64}$")
        self.assertEqual(len(chain), 1)
        self.assertNotIn(chain[0], str(lines))

    def test_safari_mode_never_starts_another_browser(self):
        for argv, sent in ((["open", "http://a/"], ["navigate", "http://a/"]), (["click", "#a", "--tab", "1:2"], ["click", "#a", "--tab", "1:2"])):
            fake = Fake()
            self.assertEqual(run(fake, "--safari", *argv)[0], 0)
            self.assertEqual(fake.calls, [(sys.executable, [str(SCRIPT.parent / "safari.py"), *sent])])
        fake = Fake()
        self.assertEqual((run(fake, "--safari", "--yes", "click", "#a")[0], fake.calls), (2, []))

    def test_show_opens_web_pages_only(self):
        for url in ("javascript:alert(1)", "/etc/passwd", "ssh://host"):
            fake = Fake()
            self.assertEqual(run(fake, "show", url)[0], 2, url)
            self.assertEqual(fake.calls, [], url)
        fake = Fake()
        with patch.object(ub.sys, "platform", "darwin"):
            self.assertEqual(run(fake, "show", "http://a/", "--in", "safari")[0], 0)
        self.assertEqual(fake.calls, [("open", ["-a", "Safari", "http://a/"])])


    def test_a_binding_rewritten_while_the_tabs_are_listed_is_not_acted_on(self):
        for argv in (["click", "@e1"], ["show"]):
            fake = Rebinding()
            run(fake, "--signed-in", "--chrome", "open", "http://a/")
            session, sent = fake.commands[0][2], len(fake.calls)
            hooks = [lambda: fake.bind(session, "users")] if argv == ["show"] else [None, lambda: fake.bind(session, "users")]
            self.chrome.after_targets = hooks
            code, _, _ = run(fake, "--signed-in", "--chrome", *argv)
            self.assertEqual((code, fake.acted_on("users"), len(fake.calls)), (1, [], sent), argv)
            self.assertIn("users", self.chrome.tabs)
            for path in ub.SOCKETS.iterdir():
                path.unlink()
            self.chrome.tabs = {"users": None}

    def test_a_hung_tab_is_closed_by_the_id_that_was_checked(self):
        fake = Rebinding()
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        reads = iter(["users"])
        with patch.object(ub.subprocess, "run", fake), patch.object(ub, "debug_chrome_up", lambda port=None: True), \
             patch.object(ub.sys, "platform", "darwin"), patch.dict(ub.os.environ, CLIENT, clear=True):
            tab = ub.SignedTab(ub.Browser("debug", ""))
            tab.bound = lambda: next(reads, "made1")
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                tab.reopen()
        self.assertEqual(set(self.chrome.tabs), {"users", "made1"})
        self.assertEqual(fake.acted_on("users"), [])

    def test_every_refusal_comes_before_anything_is_armed_or_built(self):
        def built(*args):
            raise AssertionError("a browser was built")

        for flags in ([], ["--signed-in"]):
            for argv in (["check", "--", "--auto-connect"], ["uncheck", "--", "--auto-connect"], ["check", "--", "--profile=Default"],
                         ["screenshot", "/tmp/a.png"], ["pdf", "/tmp/a.pdf"]):
                fake = Fake()
                with patch.object(ub, "Browser", built):
                    self.assertEqual((run(fake, *flags, *argv)[0], fake.calls), (2, []), (flags, argv))

    def test_a_close_that_did_not_disconnect_replaces_nothing(self):
        session = self.session_of("--signed-in", "--chrome")
        made = self.chrome.made
        daemon = socket.socket(socket.AF_UNIX)
        self.addCleanup(daemon.close)
        daemon.bind(str(ub.SOCKETS / f"{session}.sock"))
        daemon.listen()
        # The inventory does not list the session, but its socket answers.
        for binds in (False, True):
            self.chrome.tabs = {"users": None}
            fake = Rebinding(close=(1, "denied"))
            if binds:
                fake.bind(session, "users")
            code, _, err = run(fake, "--signed-in", "--chrome", "open", "http://a/")
            self.assertEqual((code, self.chrome.made), (1, made), binds)
            self.assertIn("attached", err)
            self.assertNotIn("tab keep live", fake.sent("debug"))
            self.assertEqual(fake.acted_on("users"), [])
            self.assertEqual(list(ub.SOCKETS.glob("*.target")), [])
            for path in ub.SOCKETS.glob("*.target"):
                path.unlink()
        daemon.close()
        (ub.SOCKETS / f"{session}.sock").unlink()
        fake = Fake(close=(1, "no such session"))
        self.assertEqual(run(fake, "--signed-in", "--chrome", "open", "http://a/")[0], 0)
        self.assertIn("tab keep live", fake.sent("debug"))

    def test_a_probe_that_cannot_tell_is_not_an_absent_daemon(self):
        session = self.session_of("--signed-in", "--chrome")
        made = self.chrome.made
        dead = socket.socket(socket.AF_UNIX)
        dead.bind(str(ub.SOCKETS / f"{session}.sock"))
        dead.close()

        class Unsure(Saturated):
            def connect(self, path):
                raise error

        for error in (PermissionError(13, "denied"), TimeoutError("slow"), OSError(5, "io")):
            fake = Fake(close=(1, "denied"))
            with patch.object(ub, "socket", types.SimpleNamespace(socket=Unsure, AF_UNIX=socket.AF_UNIX, create_connection=socket.create_connection)):
                code, _, _ = run(fake, "--signed-in", "--chrome", "open", "http://a/")
            self.assertEqual((code, self.chrome.made), (1, made), error)
            self.assertNotIn("tab keep live", fake.sent("debug"))
        fake = Fake(close=(1, "denied"))
        self.assertEqual(run(fake, "--signed-in", "--chrome", "open", "http://a/")[0], 0)

    def test_help_before_the_cut_is_forwarded_and_closes_nothing(self):
        for name in ("quit", "exit", "close"):
            for tail in (["--help"], ["-h"]):
                fake = Fake()
                run(fake, "--signed-in", "--chrome", "open", "http://a/")
                code, _, _ = run(fake, "--signed-in", "--chrome", name, *tail)
                self.assertEqual((code, fake.sent("debug")[-1], set(self.chrome.tabs)), (0, f"{name} {tail[0]}", {"users", f"made{self.chrome.made}"}), (name, tail))
                self.assertTrue(list(ub.SOCKETS.glob("*.target")))
                self.chrome.tabs = {"users": None}
                for path in ub.SOCKETS.iterdir():
                    path.unlink()

    def test_a_saturated_service_is_busy_and_nothing_is_started(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        service = socket.socket(socket.AF_UNIX)
        self.addCleanup(service.close)
        service.bind(str(Path(folder.name) / "daemons.sock"))
        asked = []
        env = {"USE_BROWSER_DAEMONS_SOCKET": service.getsockname()}
        stand_in = types.SimpleNamespace(socket=Saturated, AF_UNIX=socket.AF_UNIX, create_connection=socket.create_connection)
        with patch.object(ub, "start_outside", lambda sock, session: asked.append(session)), patch.object(ub, "socket", stand_in):
            for argv in (["open", "http://a/"], ["close"]):
                (code, _, err), fake, _, _ = self.linux("--signed-in", "--chrome", *argv, env=env)
                self.assertEqual((code, fake.calls, asked), (1, [], []), argv)
                self.assertIn("another command is using this browser", err)

    @unittest.skipUnless(sys.platform == "linux", "a full unix listener queue refuses a non-blocking connect with EAGAIN on Linux only")
    def test_a_real_listener_with_a_full_queue_is_busy_and_is_not_deleted(self):
        listener = socket.socket(socket.AF_UNIX)
        self.addCleanup(listener.close)
        path = ub.SOCKETS / "ub-full-debug.sock"
        listener.bind(str(path))
        listener.listen(0)
        waiting = []
        self.addCleanup(lambda: [c.close() for c in waiting])
        for _ in range(3):
            client = socket.socket(socket.AF_UNIX)
            client.setblocking(False)
            waiting.append(client)
            with contextlib.suppress(BlockingIOError):
                client.connect(str(path))
        old = ub.time.time() - 3600
        ub.os.utime(path, (old, old), follow_symlinks=False)
        with self.assertRaises(SystemExit):
            with redirect_stderr(io.StringIO()):
                ub.listening(path)
        self.assertFalse(ub.abandoned(path))
        ub.clear_dead_daemons()
        self.assertTrue(path.exists())

    def test_a_tab_listing_follows_the_last_explicit_json(self):
        run(Fake(), "--signed-in", "--chrome", "open", "http://a/")
        for argv, as_json in ((["--json"], True), (["--json", "false"], False), (["--json", "false", "--json"], True),
                              (["--json", "--json", "false"], False), (["--json", "true"], True)):
            _, out, _ = run(Fake(), "--signed-in", "--chrome", "tab", *argv)
            self.assertEqual(out.startswith("{"), as_json, argv)

    def test_show_opens_only_an_address_a_browser_would_load(self):
        for url in ("https://", "http://host:bad/", "http:///x", "http://a b/", "http://a/\nb", "file://", "file://host/x", "http://a:99999/"):
            for how in ("given", "implicit"):
                fake = Fake(get_url={"url": url})
                code = run(fake, "show", *([url] if how == "given" else []))[0]
                self.assertEqual((code != 0, [c for c in fake.calls if c[0] == "open"]), (True, []), (url, how))
        fake = Fake(get_url={"url": "http://localhost:3000/a?b#c"})
        self.assertEqual(run(fake, "show")[0], 0)
        self.assertEqual(fake.calls[-1], ("open", ["http://localhost:3000/a?b#c"]))

    def test_show_opens_a_file_only_in_a_browser_it_names(self):
        fake = Fake()
        self.assertEqual((run(fake, "show", "file:///tmp/a.command")[0], fake.calls), (2, []))
        for where in ("safari", "chrome"):
            fake = Fake()
            with patch.object(ub.subprocess, "Popen", lambda cmd, **kw: fake.calls.append(("popen", cmd))):
                self.assertEqual(run(fake, "show", "file:///tmp/a.html", "--in", where)[0], 0)
            self.assertTrue(fake.calls, where)

    def test_the_debug_chrome_loads_only_web_pages(self):
        bad = ("file:///etc/passwd", "chrome://settings", "chrome-extension://x/y.html", "javascript:alert(1)", "data:text/html,x",
               "view-source:http://a/", "FILE:///etc/passwd", "FiLe:1/../tmp/x", "file:1/../tmp/x", "blob:http://a/b", "about:config",
               "ftp://a/", "Chrome://version", "foo:bar")
        for url in bad:
            for argv in (["open", url], ["goto", url], ["navigate", url], ["a11y", url], ["vitals", url], ["record", "start", "/tmp/a.webm", url]):
                fake = Fake()
                self.assertEqual((run(fake, "--signed-in", "--chrome", *argv)[0], fake.calls, self.chrome.made), (2, [], 0), argv)
        for argv in (["a11y", "--tags", "wcag2a", "file:///tmp/a.html"], ["record", "restart", "out.webm", "file:///tmp/a.html"],
                     ["record", "start", "out.webm", "--fps", "30", "file:///tmp/a.html"], ["record", "start", "--cursor", "FiLe:1/../tmp/x"],
                     ["open", "--wait", "chrome://version"], ["vitals", "--json", "javascript:1"]):
            fake = Fake()
            self.assertEqual((run(fake, "--signed-in", "--chrome", *argv)[0], fake.calls, self.chrome.made), (2, [], 0), argv)
        for argv in (["record", "start", "--cursor", "/tmp/a.webm"], ["a11y", "--tags", "wcag2a", "https://example.com"]):
            self.assertEqual(run(Fake(), "--signed-in", "--chrome", *argv)[0], 0, argv)
        made = self.chrome.made
        for url in (" FiLe:///tmp/a.html", "\tfile:///tmp/a.html", "fi\tle:///tmp/a.html", "fi\nle:///tmp/a.html", "\x01file:///tmp/a.html",
                    "\x00 file:///tmp/a.html ", "ja\rvascript:1", " \x1fchrome://version"):
            for name in ("open", "vitals", "a11y"):
                fake = Fake()
                self.assertEqual((run(fake, "--signed-in", "--chrome", name, url)[0], fake.calls, self.chrome.made), (2, [], made), (name, url))
            fake = Fake()
            self.assertNotEqual(run(fake, "show", url, "--in", "safari")[0], 0, url)
            self.assertEqual(fake.calls, [], url)
        for argv in (["open", "http://a/"], ["open", "HTTPS://a/"], ["open", "about:blank"], ["open", "localhost:3000"], ["open", "example.com/x?y=1"],
                     ["a11y", "http://a/"], ["vitals", "http://a/"], ["vitals"], ["a11y"], ["record", "start", "/tmp/a.webm", "http://a/"],
                     ["record", "stop"]):
            self.assertEqual(run(Fake(), "--signed-in", "--chrome", *argv)[0], 0, argv)
        self.assertEqual(run(Fake(), "--chrome", "open", "file:///tmp/a.html")[0], 0)

    def test_a_hung_tab_on_a_page_that_is_not_the_web_reopens_blank(self):
        class Hung(Fake):
            def __call__(self, command, **kw):
                done = super().__call__(command, **kw)
                if command[-1] == "hang":
                    done.returncode, done.stderr = 1, "tab is not responding and did not recover after activation"
                return done

        fake = Hung()
        run(fake, "--signed-in", "--chrome", "open", "http://a/")
        self.chrome.urls["made1"] = "file:///etc/passwd"
        self.assertEqual(run(fake, "--signed-in", "--chrome", "click", "hang")[0], 1)
        self.assertEqual(fake.sent("debug")[-1], "open about:blank")

    def test_show_decides_on_the_scheme_whatever_its_case(self):
        for url in ("file:///tmp/a.command", "FiLe:///tmp/a.command", "FILE:///tmp/a.command"):
            for how in ("given", "implicit"):
                fake = Fake(get_url={"url": url})
                self.assertEqual(run(fake, "show", *([url] if how == "given" else []))[0] != 0, True, (url, how))
                self.assertEqual([c for c in fake.calls if c[0] == "open"], [], (url, how))

    def test_show_dispatches_exactly_where_it_was_told(self):
        popen = []
        for url, where, expected in (("http://a/", None, ("open", ["http://a/"])), ("HTTPS://a/x", "safari", ("open", ["-a", "Safari", "HTTPS://a/x"])),
                                     ("FiLe:///tmp/a.html", "safari", ("open", ["-a", "Safari", "FiLe:///tmp/a.html"])),
                                     ("file://localhost/tmp/a.html", "safari", ("open", ["-a", "Safari", "file://localhost/tmp/a.html"]))):
            fake = Fake()
            self.assertEqual(run(fake, "show", url, *(["--in", where] if where else []))[0], 0, url)
            self.assertEqual(fake.calls, [expected], url)
        fake = Fake()
        with patch.object(ub.subprocess, "Popen", lambda cmd, **kw: popen.append(cmd)):
            self.assertEqual(run(fake, "show", "FILE:///tmp/a.html", "--in", "chrome")[0], 0)
        self.assertEqual((popen, fake.calls), ([["/chrome", "FILE:///tmp/a.html"]], []))
        for url in ("file:relative", "file://host/tmp/a.html", "file://", "file:///tmp/a b", "file:///tmp/\x01"):
            for where in ("safari", "chrome"):
                fake = Fake()
                with patch.object(ub.subprocess, "Popen", lambda cmd, **kw: popen.append(cmd)):
                    self.assertEqual(run(fake, "show", url, "--in", where)[0], 2, (url, where))
                self.assertEqual((fake.calls, popen), ([], [["/chrome", "FILE:///tmp/a.html"]]), (url, where))


if __name__ == "__main__":
    unittest.main(verbosity=1)
