#!/usr/bin/env python3
"""Test proxmox.py against stand-in libraries, with settings in a throwaway ~/.config/ai."""

import atexit
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
HOME = tempfile.mkdtemp()
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
os.environ["HOME"] = HOME

settings_dir = Path(HOME) / ".config" / "ai" / "settings"
settings_dir.mkdir(parents=True)
(settings_dir / "use-proxmox.json").write_text(json.dumps({
    "nodes": {"Alpha": {"aliases": ["a"]}, "beta": {}},
}))


class RequestException(Exception):
    pass


class ConnectionError_(RequestException):
    pass


class Timeout(RequestException):
    pass


class SSLError(RequestException):
    pass


class AuthenticationError(Exception):
    pass


class ResourceException(Exception):
    pass


requests = types.ModuleType("requests")
requests.exceptions = types.SimpleNamespace(
    RequestException=RequestException, ConnectionError=ConnectionError_, Timeout=Timeout, SSLError=SSLError)
proxmoxer = types.ModuleType("proxmoxer")
proxmoxer.AuthenticationError = AuthenticationError
proxmoxer.core = types.SimpleNamespace(ResourceException=ResourceException)
tools = types.ModuleType("proxmoxer.tools")


class Tasks:
    @staticmethod
    def blocking_status(*args, **kwargs):
        raise AssertionError("replaced per test")


tools.Tasks = Tasks
proxmoxer.tools = tools
sys.modules.update({"requests": requests, "proxmoxer": proxmoxer, "proxmoxer.tools": tools})

sys.path.insert(0, str(SHARED / "lib"))
spec = importlib.util.spec_from_file_location("proxmox", SHARED / "skills/use-proxmox/scripts/proxmox.py")
proxmox = importlib.util.module_from_spec(spec)
sys.modules["proxmox"] = proxmox
spec.loader.exec_module(proxmox)


class Base(unittest.TestCase):
    def setUp(self):
        proxmox._TARGET = "Alpha"
        proxmox._API_CACHE = None
        proxmox._API_RESOLVED = False
        proxmox._API_DOWN = False
        proxmox._SSH_PW_CACHE = None
        proxmox.FORCE_SSH = False
        proxmox.ASSUME_YES = False
        patch = mock.patch.object(proxmox, "_get_ssh_password", return_value="pw")
        patch.start()
        self.addCleanup(patch.stop)

    def on_api(self):
        patch = mock.patch.object(proxmox, "_get_api", return_value=object())
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(proxmox._backend(), "api")


class Sudo(Base):
    def run_setup(self, failing="pveum role add", code=1):
        sent = self.sent = []

        def fake_run(argv, **kwargs):
            command = argv[2]
            sent.append(command)
            failed = failing in command
            listing = json.dumps([{"userid": "automation@pve", "roleid": "ClaudeAutomation", "tokenid": "skill"}]) \
                if " list" in command else ""
            return types.SimpleNamespace(returncode=code if failed else 0, stdout=listing, stderr="exists")

        with mock.patch.object(proxmox.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(io.StringIO()):
            proxmox.cmd_setup_token(types.SimpleNamespace())
        return sent

    def test_setup_goes_on_after_an_existing_user_or_token(self):
        for failing in ("pveum user add", "pveum user token add"):
            sent = self.run_setup(failing)
            self.assertTrue(any("cat /etc/pve/pve-root-ca.pem" in c for c in sent), failing)

    def test_setup_stops_when_a_step_fails_for_another_reason(self):
        for code in (1, 127):
            with self.subTest(code=code):
                with self.assertRaises(SystemExit):
                    self.run_setup("pveum", code)
                self.assertFalse([c for c in self.sent if "role modify" in c or "acl modify" in c or "cat /etc/pve" in c])

    def test_setup_stops_when_only_a_longer_name_exists(self):
        for failing, key, name, other in (("user token add", "tokenid", "skill", "skill-old"),
                                          ("role add", "roleid", "ClaudeAutomation", "ClaudeAutomationOld"),
                                          ("user add", "userid", "automation@pve", "automation@pve-old")):
            with self.subTest(name=name):
                sent = self.sent = []

                def fake_run(argv, **kwargs):
                    sent.append(argv[2])
                    listing = json.dumps([{key: other}]) if " list" in argv[2] else ""
                    return types.SimpleNamespace(returncode=1 if failing in argv[2] else 0, stdout=listing, stderr="")

                with mock.patch.object(proxmox.subprocess, "run", side_effect=fake_run), \
                        contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                    proxmox.cmd_setup_token(types.SimpleNamespace())
                self.assertFalse([c for c in sent if "role modify" in c or "acl modify --tokens" in c])

    def test_setup_stops_when_the_object_does_not_exist(self):
        sent = self.sent = []

        def fake_run(argv, **kwargs):
            sent.append(argv[2])
            return types.SimpleNamespace(returncode=1 if "user add" in argv[2] else 0, stdout="[]", stderr="")

        with mock.patch.object(proxmox.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            proxmox.cmd_setup_token(types.SimpleNamespace())
        self.assertFalse([c for c in sent if "role" in c])

    def test_setup_stops_when_ssh_loses_the_connection_or_is_killed(self):
        for failing in ("pveum user add", "pveum role add", "pveum user token add"):
            for code in (255, -9):
                with self.subTest(failing=failing, code=code):
                    with self.assertRaises(SystemExit):
                        self.run_setup(failing, code)
                    self.assertFalse([c for c in self.sent if "role modify" in c or "cat /etc/pve" in c])

    def test_setup_sends_no_shell_operator_and_modifies_the_role_under_sudo(self):
        sent = self.run_setup()
        self.assertFalse([c for c in sent if "||" in c])
        failed = next(i for i, c in enumerate(sent) if "pveum role add" in c)
        self.assertTrue(sent[failed + 2].startswith("sudo -S -p '' pveum role modify "))

    def test_other_commands_reach_sudo_as_before(self):
        sent = []

        def fake_run(argv, **kwargs):
            sent.append(argv[2])
            return types.SimpleNamespace(returncode=0, stdout="{}", stderr="")

        with mock.patch.object(proxmox.subprocess, "run", side_effect=fake_run):
            proxmox._ssh_sudo("pvesh get /version")
        self.assertEqual(sent, ["sudo -S -p '' pvesh get /version"])


class Transport(Base):
    def test_a_change_that_loses_the_connection_is_not_sent_again(self):
        self.on_api()
        with mock.patch.object(proxmox, "_api_call", side_effect=Timeout("read")) as api, \
                mock.patch.object(proxmox, "_pvesh") as pvesh, \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as e:
                proxmox.call("create", "/nodes/x/qemu/1/status/start")
        self.assertIn("may have run", str(e.exception))
        self.assertEqual(api.call_count, 1)
        pvesh.assert_not_called()

    def test_a_read_falls_back_to_ssh(self):
        self.on_api()
        with mock.patch.object(proxmox, "_api_call", side_effect=Timeout("read")) as api, \
                mock.patch.object(proxmox, "_pvesh", return_value=[]) as pvesh, \
                contextlib.redirect_stderr(io.StringIO()):
            proxmox.call("get", "/cluster/resources")
        self.assertEqual(api.call_count, 1)
        self.assertEqual(pvesh.call_count, 1)

    def test_a_poll_that_times_out_is_not_success(self):
        self.on_api()
        with mock.patch.object(Tasks, "blocking_status", return_value=None):
            with self.assertRaises(SystemExit) as e:
                proxmox.wait_task("Alpha", "UPID:Alpha:1", "start")
        self.assertIn("did not finish", str(e.exception))


class Exec(Base):
    def run_exec(self, *argv):
        target, sent = [], []

        def resolve(vm):
            target.append(proxmox._TARGET)
            return {"vmid": 101, "node": "Alpha", "kind": "lxc"}

        with mock.patch.object(proxmox, "resolve", side_effect=resolve), \
                mock.patch.object(proxmox, "_ssh_sudo", side_effect=lambda c, *a, **k: sent.append(c) or ""), \
                mock.patch.object(proxmox, "emit"):
            with mock.patch.object(sys, "argv", ["proxmox", "exec", *argv]):
                proxmox.main()
        return target[0], sent[0]

    def test_exec_options_after_the_guest(self):
        target, sent = self.run_exec("101", "--host", "beta", "ls", "-la")
        self.assertEqual(target, "beta")
        self.assertEqual(sent, "pct exec 101 -- sh -c -- 'ls -la'")

    def test_exec_keeps_what_follows_the_delimiter(self):
        target, sent = self.run_exec("101", "--", "--host", "x")
        self.assertEqual(target, "Alpha")
        self.assertEqual(sent, "pct exec 101 -- sh -c -- '--host x'")
        target, sent = self.run_exec("101", "--host", "beta", "--", "ls")
        self.assertEqual((target, sent), ("beta", "pct exec 101 -- sh -c -- ls"))

    def test_exec_keeps_a_delimiter_inside_the_guest_command(self):
        _, sent = self.run_exec("101", "git", "log", "--", "file")
        self.assertEqual(sent, "pct exec 101 -- sh -c -- 'git log -- file'")

    def test_exec_host_forms(self):
        for forms in (("--host=beta",), ("-H", "beta"), ("-Hbeta",)):
            target, sent = self.run_exec("101", *forms, "ls")
            self.assertEqual((target, sent), ("beta", "pct exec 101 -- sh -c -- ls"), forms)
            target, _ = self.run_exec(*forms, "101", "ls")
            self.assertEqual(target, "beta", forms)

    def test_exec_refuses_an_empty_host(self):
        for forms in (("--host=",), ("--host", ""), ("-H", ""), ("-H",), ("--host",)):
            with self.subTest(forms=forms):
                with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
                    self.run_exec("101", *forms, "uptime")
                self.assertEqual(e.exception.code, 2)

    def test_exec_host_without_a_value_exits_2(self):
        for flag in ("--host", "-H"):
            with self.subTest(flag=flag):
                with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
                    self.run_exec("101", flag)
                self.assertEqual(e.exception.code, 2)

    def test_exec_without_a_command_exits_2(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            self.run_exec("101")
        self.assertEqual(e.exception.code, 2)


class Hosts(Base):
    def test_a_node_is_found_whatever_the_case(self):
        for spelling in ("Alpha", "alpha", "A"):
            self.assertEqual(proxmox.resolve_host(spelling), "Alpha")

    def test_a_spelling_that_fits_two_nodes_is_refused(self):
        nodes = {"Alpha": {}, "beta": {"aliases": ["ALPHA"]}}
        with mock.patch.object(proxmox, "HOSTS", nodes):
            with self.assertRaises(SystemExit) as e:
                proxmox.resolve_host("alpha")
            self.assertIn("Alpha", str(e.exception))
            self.assertIn("beta", str(e.exception))
            self.assertEqual(proxmox.resolve_host("Alpha"), "Alpha")


if __name__ == "__main__":
    unittest.main(verbosity=2)
