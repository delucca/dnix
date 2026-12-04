#!/usr/bin/env python3
"""Test the use-browser script with agent-browser, Lightpanda and Chrome stubbed out."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


COMMON = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
SCRIPT = COMMON / "skills/use-browser/scripts/use-browser.py"
sys.argv = sys.argv[:1]
spec = importlib.util.spec_from_file_location("use_browser", SCRIPT)
ub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ub)

CLIENT = {"CLAUDE_CODE_SESSION_ID": "claude-1"}


class Fake:
    """Stands in for agent-browser. `replies` maps the start of a command to its JSON data, or to (exit code, stderr)."""

    def __init__(self, **replies):
        self.replies = {k.replace("_", " "): v for k, v in replies.items()}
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
        if isinstance(reply, tuple):
            return subprocess.CompletedProcess(command, reply[0], "", reply[1])
        return subprocess.CompletedProcess(command, 0, json.dumps({"success": True, "data": reply}) if "--json" in rest else "ok\n", "")

    def sent(self, lane):
        return [" ".join(rest) for where, rest in self.calls if where == lane]


def run(fake, *argv, env=CLIENT, debug_up=True):
    out, err = io.StringIO(), io.StringIO()
    with patch.object(ub.subprocess, "run", fake), patch.object(ub.shutil, "which", lambda n: f"/bin/{n}"), \
         patch.object(ub, "find_chrome", lambda: "/chrome"), patch.object(ub, "debug_chrome_up", lambda: debug_up), \
         patch.dict(ub.os.environ, env, clear=True), patch.object(sys, "argv", ["use-browser.py", *argv]), \
         redirect_stdout(out), redirect_stderr(err):
        try:
            ub.main()
        except SystemExit as stop:
            return stop.code, out.getvalue(), err.getvalue()


class UseBrowserTest(unittest.TestCase):
    def test_each_mode_starts_its_own_browser(self):
        for flags, lane, expected in (
            ([], "light", ["--engine", "lightpanda"]),
            (["--chrome"], "chrome", ["--executable-path", "/chrome"]),
            (["--signed-in"], "signed", ["--cdp", "9222", "--pin-tab"]),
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

    def test_refuses_flags_that_would_reach_another_browser(self):
        for argv in (["--profile", "Default", "open", "http://a/"], ["open", "http://a/", "--auto-connect"],
                     ["open", "http://a/", "--engine=chrome"], ["connect", "9222"], ["close", "--all"], ["click", "#a", "--yes"]):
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
        self.assertNotIn("eval window.top.__useBrowserYes = true --json", fake.sent("light"))

    def test_yes_is_set_before_the_command_and_taken_back_after(self):
        fake = Fake()
        self.assertEqual(run(fake, "--yes", "click", "#delete")[0], 0)
        sent = fake.sent("light")
        self.assertEqual(sent[:2], ["eval window.top.__useBrowserYes = true --json", "click #delete"])
        self.assertIn("__useBrowserYes = false", sent[2])

    def test_yes_accepts_only_an_open_box_in_chrome(self):
        for box, accepts in (({"hasDialog": True, "message": "Delete?"}, 1), ({"hasDialog": False}, 0)):
            fake = Fake(dialog_status=box)
            run(fake, "--chrome", "--yes", "click", "#delete")
            self.assertEqual(fake.sent("chrome").count("dialog accept"), accepts)

    def test_switch_moves_the_page_and_leaves_no_state_file(self):
        fake = Fake(get_url={"url": "http://a/b"})
        self.assertEqual(run(fake, "switch")[0], 0)
        self.assertEqual([s.split()[0] for s in fake.sent("chrome")], ["open", "state", "open"])
        self.assertEqual(fake.sent("chrome")[-1], "open http://a/b")
        self.assertEqual(fake.sent("light")[-1], "close")
        self.assertFalse(fake.state.exists())

    def test_a_failed_switch_keeps_the_lightpanda_page(self):
        fake = Fake(get_url={"url": "http://a/b"}, open=(1, "no chrome"))
        self.assertEqual(run(fake, "switch")[0], 1)
        self.assertNotIn("close", fake.sent("light"))
        self.assertFalse(fake.state.exists())

    def test_signed_in_close_takes_its_own_tab_along(self):
        fake = Fake()
        self.assertEqual(run(fake, "--signed-in", "close")[0], 0)
        self.assertEqual(fake.sent("signed"), ["tab close", "close"])

    def test_signed_in_opens_a_new_tab_when_its_own_is_gone(self):
        fake = Fake(get_url={"code": "tab_gone"})
        run(fake, "--signed-in", "open", "http://a/")
        self.assertEqual(fake.sent("signed")[-1], "tab new http://a/")

    def test_headless_chrome_starts_once(self):
        fake = Fake()
        run(fake, "--chrome", "open", "--headed", "http://a/")
        self.assertEqual(fake.sent("chrome"), ["open --headed http://a/"])

    def test_signed_in_needs_the_debug_chrome(self):
        fake = Fake()
        code, _, err = run(fake, "--signed-in", "open", "http://a/", debug_up=False)
        self.assertEqual((code, fake.calls), (1, []))
        self.assertIn("chrome_up", err)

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


if __name__ == "__main__":
    unittest.main(verbosity=1)
