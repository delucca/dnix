#!/usr/bin/env python3
"""Client tests against a fake bridge, and bridge and kit tests under plain Ruby with stubs; never touches SketchUp."""

from contextlib import contextmanager
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
import unittest


COMMON = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]).resolve()
SKILL = COMMON / "skills/use-sketchup"
SCRIPT = SKILL / "scripts/sketchup.py"
KIT = SKILL / "scripts/ruby/kit.rb"
RUBY = shutil.which("ruby")
ROUTINES = {"find", "model_info", "model_survey", "rays", "save", "scenes", "screenshot", "tags"}
READS = {"find", "model_info", "model_survey", "rays"}
CHANGES = {"scenes", "tags"}
SIBLINGS = {"use-sketchup", "use-layout", "use-enscape"}
KIT_LOAD_LINE = "load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')"


@contextmanager
def fake_bridge(reply=None):
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    # Long enough for one five-second poll of wait.
    listener.settimeout(15)
    port = listener.getsockname()[1]
    seen = []
    errors = []

    def run():
        try:
            with listener:
                conn, _ = listener.accept()
                with conn:
                    received = bytearray()
                    while b"\n" not in received:
                        chunk = conn.recv(65536)
                        if not chunk:
                            break
                        received.extend(chunk)
                    seen.append(bytes(received))
                    if reply is not None:
                        conn.sendall(reply)
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    with tempfile.TemporaryDirectory() as folder:
        state = Path(folder) / "state.json"
        state.write_text(json.dumps({"port": port, "token": "secret"}), encoding="utf-8")
        try:
            yield state, seen
        finally:
            thread.join(16)
            if errors:
                raise errors[0]


def message(value=None, *, ok=True, error=None, trace=None):
    body = {"id": 1, "ok": ok}
    if ok:
        body["result"] = value
    else:
        body["error"] = error
        if trace:
            body["trace"] = trace
    return json.dumps(body, ensure_ascii=False).encode() + b"\n"


def cli(state, *args, input=None, env=None, script=SCRIPT):
    return subprocess.run([sys.executable, "-B", str(script), "--state", str(state), "--timeout", "8", *args],
                          input=input, text=True, encoding="utf-8", capture_output=True, timeout=40,
                          env={**os.environ, **(env or {})})


def skills_tree(folder, files):
    """A copy of this skill's scripts beside sibling skill folders holding the given files; returns its client."""
    root = Path(folder) / "skills"
    shutil.copytree(SKILL / "scripts", root / "use-sketchup/scripts",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root / "use-sketchup/scripts/sketchup.py"


def version_of(path, pattern):
    return re.search(pattern, path.read_text(encoding="utf-8")).group(1)


class ClientTests(unittest.TestCase):
    def test_status_sends_the_token_and_prints_the_result(self):
        with fake_bridge(message({"sketchup": "26.1.252", "model": {"title": "Café — façade"}})) as (state, seen):
            result = cli(state, "status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"sketchup": "26.1.252", "model": {"title": "Café — façade"}})
        self.assertIn("Café — façade", result.stdout)
        self.assertEqual(json.loads(seen[0]), {"id": 1, "token": "secret", "method": "status", "params": {}})
        self.assertEqual(seen[0].count(b"\n"), 1)

    def test_run_resolves_a_shipped_routine_and_passes_its_arguments(self):
        with fake_bridge(message({"tags": []})) as (state, seen):
            result = cli(state, "run", "model_info", "--args", '{"limit": 5}')
        self.assertEqual(result.returncode, 0, result.stderr)
        sent = json.loads(seen[0])
        self.assertEqual(sent["method"], "run")
        self.assertEqual(sent["params"]["args"], {"limit": 5})
        self.assertEqual(Path(sent["params"]["path"]), SKILL / "scripts/ruby/model_info.rb")
        self.assertNotIn("\\", sent["params"]["path"])

    def test_run_reads_arguments_from_stdin(self):
        with fake_bridge(message(None)) as (state, seen):
            result = cli(state, "run", "scenes", "--args", "-", input='{"scenes": [{"name": "Plan 03"}]}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(seen[0])["params"]["args"], {"scenes": [{"name": "Plan 03"}]})

    def test_accents_from_stdin_survive_a_legacy_code_page(self):
        legacy = {"PYTHONIOENCODING": "cp1252"}
        with fake_bridge(message({"title": "FAÇADE"})) as (state, seen):
            result = cli(state, "run", "scenes", "--args", "-", env=legacy,
                         input='{"scenes": [{"name": "Façade", "description": "CRÈME BRÛLÉE"}]}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(seen[0])["params"]["args"],
                         {"scenes": [{"name": "Façade", "description": "CRÈME BRÛLÉE"}]})
        self.assertEqual(json.loads(result.stdout), {"title": "FAÇADE"})
        with fake_bridge(message("ok")) as (state, seen):
            result = cli(state, "eval", "-", env=legacy, input='"café"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(seen[0])["params"], {"code": '"café"'})

    def test_files_carry_accents_and_a_byte_order_mark(self):
        with tempfile.TemporaryDirectory() as folder:
            arguments, code = Path(folder) / "scenes.json", Path(folder) / "read.rb"
            # Windows PowerShell 5.1 writes UTF-8 with a byte order mark.
            arguments.write_text('{"scenes": [{"name": "Lighting — façade"}]}', encoding="utf-8-sig")
            code.write_text('"café"\n', encoding="utf-8")
            with fake_bridge(message(None)) as (state, seen):
                ran = cli(state, "run", "scenes", "--args-file", str(arguments))
            with fake_bridge(message("café")) as (state, evaluated):
                read = cli(state, "eval", "--file", str(code))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(json.loads(seen[0])["params"]["args"], {"scenes": [{"name": "Lighting — façade"}]})
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(json.loads(evaluated[0])["params"], {"code": '"café"\n'})

    def test_out_writes_the_result_as_utf8(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "survey.json"
            with fake_bridge(message({"tags": ["Kitchen - Counter", "Façade"]})) as (state, seen):
                result = cli(state, "--out", str(target), "run", "model_info")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"tags": ["Kitchen - Counter", "Façade"]})
            self.assertEqual(json.loads(result.stdout), {"written": str(target)})

    def test_a_missing_file_sends_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            state.write_text(json.dumps({"port": 1, "token": "secret"}), encoding="utf-8")
            missing_args = cli(state, "run", "scenes", "--args-file", str(Path(folder) / "scenes.json"))
            missing_code = cli(state, "eval", "--file", str(Path(folder) / "read.rb"))
            both = cli(state, "run", "scenes", "--args", "{}", "--args-file", str(Path(folder) / "scenes.json"))
            neither = cli(state, "eval")
        for result in (missing_args, missing_code):
            self.assertEqual(result.returncode, 1)
            self.assertIn("cannot read", result.stderr)
            self.assertIn("nothing was sent", result.stderr)
        for result in (both, neither):
            self.assertEqual(result.returncode, 2)

    def test_eval_reads_code_from_stdin(self):
        with fake_bridge(message(3)) as (state, seen):
            result = cli(state, "eval", "-", input="1 + 2\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), 3)
        self.assertEqual(json.loads(seen[0])["params"], {"code": "1 + 2\n"})

    def test_local_mistakes_send_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            missing = cli(state, "status")
            state.write_text(json.dumps({"port": 1, "token": "secret"}), encoding="utf-8")
            unknown = cli(state, "run", "no_such_routine")
            not_object = cli(state, "run", "model_info", "--args", "[1]")
        for result in (missing, unknown):
            self.assertEqual(result.returncode, 1)
            self.assertIn("nothing was sent", result.stderr)
        self.assertIn("Extensions > Automation Bridge > Start writes the state again", missing.stderr)
        self.assertEqual(not_object.returncode, 1)
        self.assertIn("--args must be a JSON object", not_object.stderr)

    def test_closed_port_reports_that_nothing_was_sent(self):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            state.write_text(json.dumps({"port": port, "token": "secret"}), encoding="utf-8")
            result = cli(state, "status")
        self.assertEqual(result.returncode, 1)
        self.assertIn("nothing was sent", result.stderr)
        self.assertIn("Automation Bridge", result.stderr)

    def test_bridge_error_keeps_its_message_and_trace(self):
        reply = message(ok=False, error="ArgumentError: no scene named \"Plan 09\"", trace=["scenes.rb:40:in `block'"])
        with fake_bridge(reply) as (state, _):
            result = cli(state, "run", "scenes", "--args", '{"scenes": []}')
        self.assertEqual(result.returncode, 1)
        self.assertIn('ArgumentError: no scene named "Plan 09"', result.stderr)
        self.assertIn("scenes.rb:40", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_broken_replies_warn_that_the_action_may_have_run(self):
        for body in (b"{bad}\n", b"[]\n", b'{"id":1}\n', b""):
            with self.subTest(body=body), fake_bridge(body) as (state, _):
                result = cli(state, "eval", "model.save")
                self.assertEqual(result.returncode, 1)
                self.assertIn("may have run", result.stderr)

    def test_routines_lists_what_ships_with_a_summary_each(self):
        with tempfile.TemporaryDirectory() as folder:
            result = cli(Path(folder) / "state.json", "routines")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = json.loads(result.stdout)
        self.assertEqual({item["name"] for item in listed if item["skill"] == "use-sketchup"}, ROUTINES)
        for item in listed:
            self.assertIn(item["skill"], SIBLINGS, item)
            self.assertGreater(len(item["summary"]), 20, item)

    def test_install_from_a_read_only_copy_can_run_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            scripts = Path(folder) / "skill/scripts"
            shutil.copytree(SKILL / "scripts", scripts, ignore=shutil.ignore_patterns("__pycache__"))
            locked = [scripts, *scripts.rglob("*")]
            for path in locked:
                path.chmod(0o555 if path.is_dir() else 0o444)
            try:
                plugins = Path(folder) / "SketchUp/Plugins"
                for _ in range(2):
                    result = subprocess.run([sys.executable, "-B", str(scripts / "sketchup.py"), "install",
                                             "--plugins", str(plugins)], text=True, capture_output=True, timeout=20)
                    self.assertEqual(result.returncode, 0, result.stderr)
            finally:
                for path in locked:
                    path.chmod(0o755 if path.is_dir() else 0o644)
            self.assertEqual(json.loads(result.stdout)["installed"], str(plugins))
            self.assertEqual({path.relative_to(plugins).as_posix() for path in plugins.rglob("*") if path.is_file()},
                             {"su_bridge.rb", "su_bridge/main.rb"})
            for name in ("su_bridge.rb", "su_bridge/main.rb"):
                self.assertEqual((plugins / name).read_bytes(), (SKILL / "scripts/bridge" / name).read_bytes())

    def test_the_extension_and_the_bridge_carry_one_version(self):
        registered = version_of(SKILL / "scripts/bridge/su_bridge.rb", r"extension\.version = '([^']+)'")
        running = version_of(SKILL / "scripts/bridge/su_bridge/main.rb", r"VERSION = '([^']+)'")
        self.assertEqual(registered, running)

    def test_routines_and_run_reach_the_sibling_skills(self):
        with tempfile.TemporaryDirectory() as folder:
            script = skills_tree(folder, {
                "use-layout/scripts/ruby/sheet_probe.rb": "# Reads a sheet for this test and changes nothing.\n{}\n",
                "use-layout/scripts/ruby/layout_kit.rb": "# Helpers, not a routine.\n",
                "use-enscape/scripts/ruby/light_probe.rb": "# Reads lights for this test and changes nothing.\n{}\n",
                "use-other/scripts/ruby/stray.rb": "# A routine of a skill outside the fixed list.\n{}\n",
            })
            listed = cli(Path(folder) / "state.json", "routines", script=script)
            with fake_bridge(message({})) as (state, seen):
                ran = cli(state, "run", "light_probe", script=script)
            sent = Path(json.loads(seen[0])["params"]["path"])
            expected = (script.parents[2] / "use-enscape/scripts/ruby/light_probe.rb").resolve()
        self.assertEqual(listed.returncode, 0, listed.stderr)
        skills = {item["name"]: item["skill"] for item in json.loads(listed.stdout)}
        self.assertEqual(skills, {**{name: "use-sketchup" for name in ROUTINES},
                                  "sheet_probe": "use-layout", "light_probe": "use-enscape"})
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(sent, expected)

    def test_a_name_two_skills_ship_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            script = skills_tree(folder, {"use-layout/scripts/ruby/scenes.rb": "# Another routine named scenes.\n{}\n"})
            listed = cli(Path(folder) / "state.json", "routines", script=script)
            state = Path(folder) / "state.json"
            state.write_text(json.dumps({"port": 1, "token": "secret"}), encoding="utf-8")
            ran = cli(state, "run", "scenes", script=script)
        for result in (listed, ran):
            self.assertEqual(result.returncode, 1)
            self.assertIn("two skills ship a routine named scenes", result.stderr)
            self.assertIn("use-layout", result.stderr)
        self.assertIn("nothing was sent", ran.stderr)

    def test_an_unknown_name_says_where_it_looked(self):
        with tempfile.TemporaryDirectory() as folder:
            script = skills_tree(folder, {"use-layout/scripts/ruby/sheet_probe.rb": "# Reads a sheet for this test.\n"})
            state = Path(folder) / "state.json"
            state.write_text(json.dumps({"port": 1, "token": "secret"}), encoding="utf-8")
            result = cli(state, "run", "enscape_info", script=script)
        self.assertEqual(result.returncode, 1)
        self.assertIn("nothing was sent", result.stderr)
        self.assertRegex(result.stderr, r"use-layout.scripts.ruby,")
        self.assertRegex(result.stderr, r"use-enscape.scripts.ruby \(missing\)")

    def test_wait_returns_the_status_once_the_bridge_answers(self):
        status = {"bridge": "0.1.2", "model": {"title": "House", "path": "C:\\Projects\\House\\Main.skp"}}
        with fake_bridge(message(status)) as (state, seen):
            result = cli(state, "wait", "--seconds", "5", "--model", "house/main.skp")
        self.assertEqual(result.returncode, 0, result.stderr)
        printed = json.loads(result.stdout)
        self.assertEqual(printed["model"], status["model"])
        self.assertLess(printed["waited_s"], 5)
        self.assertEqual(json.loads(seen[0])["method"], "status")

    def test_wait_gives_up_with_the_last_reason(self):
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        closed = probe.getsockname()[1]
        probe.close()
        with tempfile.TemporaryDirectory() as folder:
            missing = cli(Path(folder) / "state.json", "wait", "--seconds", "1")
            stale = Path(folder) / "stale.json"
            stale.write_text(json.dumps({"port": closed, "token": "secret", "pid": 4242}), encoding="utf-8")
            dead = cli(stale, "wait", "--seconds", "1")
        status = {"model": {"title": "Other", "path": "C:/Projects/Other.skp"}}
        with fake_bridge(message(status)) as (state, _):
            other = cli(state, "wait", "--seconds", "1", "--model", "house.skp")
        for result, reason in ((missing, "no bridge state"), (dead, "process 4242, which does not answer"),
                               (other, "the open model is C:/Projects/Other.skp, not one whose path holds house.skp")):
            with self.subTest(reason=reason):
                self.assertEqual(result.returncode, 1)
                self.assertIn("gave up waiting after 1 s", result.stderr)
                self.assertIn(reason, result.stderr)

    def test_wait_polls_until_the_bridge_comes_up(self):
        with fake_bridge(message({"bridge": "0.1.2", "model": None})) as (state, seen):
            hidden = state.with_name("later.json")
            state.rename(hidden)
            started = time.monotonic()
            waiting = subprocess.Popen([sys.executable, "-B", str(SCRIPT), "--state", str(state), "wait",
                                        "--seconds", "20"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(1)
            hidden.rename(state)
            out, err = waiting.communicate(timeout=30)
            elapsed = time.monotonic() - started
        self.assertEqual(waiting.returncode, 0, err)
        self.assertEqual(json.loads(out)["bridge"], "0.1.2")
        self.assertGreater(elapsed, 4)
        self.assertLess(elapsed, 15)
        self.assertEqual(len(seen), 1)


def routine_source(name):
    """The routine's header comment and its code with comments taken out."""
    lines = (SKILL / "scripts/ruby" / f"{name}.rb").read_text(encoding="utf-8").splitlines()
    header = []
    for line in lines[1:]:
        if line.startswith("#") or not line.strip():
            header.append(line)
        else:
            break
    code = "\n".join(re.sub(r"(^|\s)#(?![{]).*$", "", line) for line in lines if not line.lstrip().startswith("#"))
    return "\n".join(header), code


class RoutineTests(unittest.TestCase):
    def test_the_routines_take_world_box_from_the_kit(self):
        for name in ("find", "model_survey"):
            with self.subTest(name=name):
                _, code = routine_source(name)
                self.assertNotIn("world_box =", code)
                self.assertIn("kit.world_box(", code)

    def test_each_summary_is_one_whole_sentence(self):
        for name in sorted(ROUTINES):
            with self.subTest(name=name):
                header, _ = routine_source(name)
                summary = next(line[1:].strip() for line in header.splitlines() if line.startswith("#"))
                self.assertTrue(summary.endswith("."), summary)
                self.assertLessEqual(len(summary), 120, summary)

    def test_the_header_names_every_argument_the_code_reads(self):
        for name in sorted(ROUTINES):
            with self.subTest(name=name):
                header, code = routine_source(name)
                read = set(re.findall(r"@args\['([a-z_]+)'\]", code)) | set(re.findall(r"fetch\(@args, '([a-z_]+)'\)", code))
                if "kit.expect_model(@args)" in code:
                    read.add("expect_model")
                self.assertTrue(read, f"{name} reads no argument")
                for key in sorted(read):
                    self.assertIn(f'"{key}"', header, f"{name} reads {key!r} but its header does not show it")

    def test_reads_call_nothing_that_changes_the_model(self):
        changing = (r"start_operation", r"kit\.operation", r"\.save\b", r"\.hidden\s*=", r"\.visible\s*=", r"\.layer\s*=",
                    r"\berase", r"set_visibility", r"selected_page\s*=", r"select_page", r"\.camera\s*=",
                    r"\.material\s*=", r"\.definition\s*=", r"\.add_", r"\.delete\b")
        for name in sorted(READS):
            with self.subTest(name=name):
                _, code = routine_source(name)
                for pattern in changing:
                    self.assertIsNone(re.search(pattern, code), f"{name} calls {pattern}")
                self.assertIn("{ before: modified, after: model.modified? }", code)

    def test_changes_check_the_model_and_run_in_one_operation(self):
        for name in sorted(CHANGES):
            with self.subTest(name=name):
                header, code = routine_source(name)
                self.assertIn("kit.expect_model(@args)", code)
                self.assertEqual(len(re.findall(r"kit\.operation\(", code)), 1)
                self.assertNotRegex(code, r"start_operation|\.save\b")
                self.assertIn("one undo", header)
        _, code = routine_source("save")
        self.assertIn("kit.fetch(@args, 'expect_model')", code)
        self.assertIn("kit.expect_model(@args)", code)

    def test_files_are_written_only_as_new_files(self):
        for name in sorted(ROUTINES):
            with self.subTest(name=name):
                _, code = routine_source(name)
                self.assertNotRegex(code, r"File\.write|IO\.write|File\.open\([^)]*['\"][wa]")
                for line in code.splitlines():
                    if "File::CREAT" in line:
                        self.assertIn("File::EXCL", line)

    def test_every_routine_loads_a_kit_that_exists(self):
        load = re.compile(r"^load File\.join\(File\.dirname\(__FILE__\), ((?:'[^']+'(?:, )?)+)\)$", re.M)
        for name in sorted(ROUTINES):
            with self.subTest(name=name):
                path = SKILL / "scripts/ruby" / f"{name}.rb"
                found = load.search(path.read_text(encoding="utf-8"))
                self.assertIsNotNone(found, f"{name} has no kit load line")
                target = path.parent.joinpath(*re.findall(r"'([^']+)'", found.group(1))).resolve()
                self.assertEqual(target, KIT.resolve())


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.home.name)
        cls.stop = cls.folder / "stop"
        cls.state = cls.folder / ".sketchup-bridge.json"
        # A file, not a pipe: nobody reads the harness output while tests run, and a full pipe blocks it.
        cls.log = open(cls.folder / "harness.log", "w", encoding="utf-8")
        cls.process = subprocess.Popen(
            [RUBY, "-I", str(SKILL / "tests/stubs"), str(SKILL / "tests/bridge_harness.rb"),
             str(SKILL / "scripts/bridge/su_bridge/main.rb"), str(cls.stop)],
            env={**os.environ, "HOME": str(cls.folder)}, stdout=cls.log, stderr=subprocess.STDOUT, text=True)
        deadline = time.monotonic() + 10
        while not cls.state.exists():
            if cls.process.poll() is not None or time.monotonic() > deadline:
                cls.log.flush()
                raise RuntimeError(f"the bridge did not start: {(cls.folder / 'harness.log').read_text(encoding='utf-8')}")
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.stop.write_text("stop", encoding="utf-8")
        cls.process.wait(10)
        cls.log.close()
        gone = not cls.state.exists()
        cls.home.cleanup()
        if not gone:
            raise AssertionError("the bridge left its state file behind after stopping")

    def raw(self, payload):
        state = json.loads(self.state.read_text(encoding="utf-8"))
        with socket.create_connection(("127.0.0.1", state["port"]), 5) as conn:
            conn.settimeout(5)
            conn.sendall(payload)
            received = bytearray()
            while b"\n" not in received:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                received.extend(chunk)
        return bytes(received)

    def ruby(self, code):
        """Evaluates Ruby inside the bridge with the kit loaded; returns (exit code, value or error text)."""
        result = cli(self.state, "eval", f"load {json.dumps(KIT.as_posix())}\nkit = SUBridge::Kit\n{code}")
        return result.returncode, json.loads(result.stdout) if result.returncode == 0 else result.stderr

    def test_state_file_is_private_and_names_a_token(self):
        state = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(len(state["token"]), 48)
        self.assertEqual(state["sketchup"], "26.1.252")
        if os.name == "posix":
            self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

    def test_status_describes_the_open_model(self):
        result = cli(self.state, "status")
        self.assertEqual(result.returncode, 0, result.stderr)
        status = json.loads(result.stdout)
        self.assertEqual(status["bridge"], "0.1.2")
        self.assertEqual(status["model"], {"title": "Sample", "path": "/tmp/sample.skp", "modified": False, "scenes": 3})

    def test_what_a_request_leaves_behind_is_released_before_the_next(self):
        marker = self.folder / "released"
        code = ('50.times { ObjectSpace.define_finalizer(Object.new, proc { File.write("%s", "x", mode: "a") }) }; 50'
                % marker.as_posix())
        made = cli(self.state, "eval", code)
        self.assertEqual((made.returncode, json.loads(made.stdout)), (0, 50), made.stderr)
        self.assertEqual(cli(self.state, "status").returncode, 0)
        self.assertTrue(marker.exists() and marker.read_text(encoding="utf-8"),
                        "nothing the request left behind was collected after its reply")

    def test_eval_returns_json_values(self):
        result = cli(self.state, "eval", '{ "sum" => 1 + 2, "name" => "café", "list" => [1.5, nil, true] }')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"sum": 3, "name": "café", "list": [1.5, None, True]})

    def test_run_gives_the_routine_its_arguments_and_file_name(self):
        routine = self.folder / "echo.rb"
        routine.write_text('@args.merge("file" => File.basename(__FILE__), "sum" => @args["a"] + @args["b"])\n',
                           encoding="utf-8")
        result = cli(self.state, "run", str(routine), "--args", '{"a": 2, "b": 3, "name": "ção"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"a": 2, "b": 3, "name": "ção", "file": "echo.rb", "sum": 5})

    def test_a_raised_error_comes_back_with_class_and_trace(self):
        result = cli(self.state, "eval", 'raise ArgumentError, "no scene named Plan 09"')
        self.assertEqual(result.returncode, 1)
        self.assertIn("ArgumentError: no scene named Plan 09", result.stderr)
        self.assertIn("(bridge eval)", result.stderr)

    def test_exit_and_syntax_errors_do_not_take_the_bridge_down(self):
        for code, expected in (("exit", "SystemExit"), ("def (", "SyntaxError"), ("Float::INFINITY", "not JSON")):
            with self.subTest(code=code):
                result = cli(self.state, "eval", code)
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stderr)
        self.assertEqual(cli(self.state, "status").returncode, 0)

    def test_a_wrong_token_is_refused_before_anything_runs(self):
        marker = self.folder / "ran-with-wrong-token"
        state = json.loads(self.state.read_text(encoding="utf-8"))
        other = self.folder / "other.json"
        other.write_text(json.dumps({"port": state["port"], "token": "0" * 48}), encoding="utf-8")
        result = cli(other, "eval", f'File.write("{marker.as_posix()}", "x")')
        self.assertEqual(result.returncode, 1)
        self.assertIn("wrong or missing token", result.stderr)
        self.assertFalse(marker.exists())

    def test_an_http_request_runs_nothing_from_its_body(self):
        marker = self.folder / "ran-from-http"
        state = json.loads(self.state.read_text(encoding="utf-8"))
        body = json.dumps({"id": 1, "token": state["token"], "method": "eval",
                           "params": {"code": f'File.write("{marker.as_posix()}", "x")'}})
        reply = json.loads(self.raw(f"POST / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n{body}\n".encode()))
        self.assertFalse(reply["ok"])
        time.sleep(0.3)
        self.assertFalse(marker.exists())
        self.assertEqual(cli(self.state, "status").returncode, 0)

    def test_unknown_methods_and_bad_params_are_refused(self):
        state = json.loads(self.state.read_text(encoding="utf-8"))
        for request, expected in (
            ({"method": "shutdown"}, "unknown method"),
            ({"method": "eval", "params": {"code": ""}}, "params.code"),
            ({"method": "run", "params": {"path": str(self.folder / "missing.rb")}}, "no routine file"),
            ({"method": "eval", "params": [1]}, "params is not a JSON object"),
        ):
            with self.subTest(request=request):
                line = json.dumps({"id": 7, "token": state["token"], **request}).encode() + b"\n"
                reply = json.loads(self.raw(line))
                self.assertEqual((reply["id"], reply["ok"]), (7, False))
                self.assertIn(expected, reply["error"])

    def test_every_ruby_file_parses(self):
        files = sorted([*(SKILL / "scripts").rglob("*.rb"), *(SKILL / "tests").rglob("*.rb")])
        self.assertGreaterEqual(len(files), 10)
        for path in files:
            with self.subTest(path=path.name):
                result = subprocess.run([RUBY, "-c", str(path)], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_state_file_comes_back_after_deletion(self):
        before = json.loads(self.state.read_text(encoding="utf-8"))
        self.state.unlink()
        deadline = time.monotonic() + 8
        while not self.state.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertTrue(self.state.exists(), "the running bridge did not write its missing state again")
        after = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual((after["port"], after["token"], after["pid"]), (before["port"], before["token"], before["pid"]))
        self.assertEqual(cli(self.state, "status").returncode, 0)

    def test_menu_start_takes_back_a_state_another_process_wrote(self):
        mine = self.folder / "mine.json"
        mine.write_text(self.state.read_text(encoding="utf-8"), encoding="utf-8")
        own = json.loads(mine.read_text(encoding="utf-8"))
        foreign = {"port": 1, "token": "f" * 48, "pid": own["pid"] + 1}
        self.state.write_text(json.dumps(foreign), encoding="utf-8")
        time.sleep(5.5)
        self.assertEqual(json.loads(self.state.read_text(encoding="utf-8")), foreign,
                         "the timer replaced a state file that another SketchUp wrote")
        clicked = cli(mine, "eval", 'UI.click("Start")\nUI.messages.last')
        self.assertEqual(clicked.returncode, 0, clicked.stderr)
        self.assertTrue(json.loads(clicked.stdout).startswith("Automation Bridge is running. Nothing else to do."))
        after = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual((after["port"], after["token"], after["pid"]), (own["port"], own["token"], own["pid"]))

    def test_kit_new_file_makes_its_folder_and_never_replaces(self):
        target = self.folder / "exports/round 2/view.png"
        code, value = self.ruby(f"kit.new_file({json.dumps(target.as_posix())})")
        self.assertEqual((code, value), (0, target.as_posix()))
        self.assertTrue(target.parent.is_dir())
        target.write_bytes(b"png")
        code, error = self.ruby(f"kit.new_file({json.dumps(target.as_posix())})")
        self.assertEqual(code, 1)
        self.assertIn("already exists", error)
        self.assertEqual(target.read_bytes(), b"png")

    def test_kit_new_folder_and_write_json(self):
        folder = self.folder / "pages/first"
        self.assertEqual(self.ruby(f"kit.new_folder({json.dumps(folder.as_posix())})"), (0, folder.as_posix()))
        self.assertEqual(self.ruby(f"kit.new_folder({json.dumps(folder.as_posix())})"), (0, folder.as_posix()))
        report = folder / "report.json"
        code, value = self.ruby(f'kit.write_json({json.dumps(report.as_posix())}, {{ "name" => "café" }})')
        self.assertEqual(code, 0, value)
        self.assertEqual(json.loads(report.read_text(encoding="utf-8")), {"name": "café"})
        self.assertEqual(value, {"written": report.as_posix(), "bytes": report.stat().st_size})
        for call in (f"kit.write_json({json.dumps(report.as_posix())}, 1)",
                     f"kit.new_folder({json.dumps(folder.as_posix())})"):
            with self.subTest(call=call):
                code, error = self.ruby(call)
                self.assertEqual(code, 1)
                self.assertRegex(error, "already exists|already holds files")
        self.assertEqual(json.loads(report.read_text(encoding="utf-8")), {"name": "café"})

    def test_kit_expect_model_compares_the_end_of_the_path(self):
        check = ('model = Sketchup.active_model\nsaved = model.path\nmodel.path = "C:\\\\Projects\\\\House\\\\Main.skp"\n'
                 'begin\n  kit.expect_model(JSON.parse(%s))\nensure\n  model.path = saved\nend')
        for given, expected in (({"expect_model": "house/main.skp"}, 0), ({"expect_model": "C:/Projects/House/Main.skp"}, 0),
                                ({}, 0), ({"expect_model": "ain.skp"}, 1), ({"expect_model": ""}, 1),
                                ({"expect_model": "Other.skp"}, 1)):
            with self.subTest(given=given):
                code, value = self.ruby(check % json.dumps(json.dumps(given)))
                self.assertEqual(code, expected, value)
                if expected:
                    self.assertIn("nothing was done", value)
        self.assertEqual(json.loads(cli(self.state, "status").stdout)["model"]["path"], "/tmp/sample.skp")

    def test_kit_decodes_encoded_names(self):
        for raw, decoded in (("=_UTF-8_Q_Caf=C3=A9_table=2Eskp_=", "Café table.skp"),
                             ("=?UTF-8?Q?Televis=C3=A3o_01?=", "Televisão 01"),
                             ("Sliding+door+2+leaves - OAK", "Sliding door 2 leaves - OAK"),
                             ("Plain name", "Plain name")):
            with self.subTest(raw=raw):
                self.assertEqual(self.ruby(f"kit.decode_name({json.dumps(raw)})"), (0, decoded))

    def test_a_routine_in_a_sibling_skill_loads_the_kit_by_its_load_line(self):
        with tempfile.TemporaryDirectory() as folder:
            script = skills_tree(folder, {"use-enscape/scripts/ruby/kit_probe.rb": (
                "# Loads the kit the way a routine of another skill does.\n"
                f"{KIT_LOAD_LINE}\n"
                "[SUBridge::Kit.method(:new_folder).source_location[0], SUBridge::Kit.millimetres(1)]\n")})
            result = cli(self.state, "run", "kit_probe", script=script)
            kit = (script.parent / "ruby/kit.rb").resolve()
            self.assertEqual(result.returncode, 0, result.stderr)
            loaded, millimetres = json.loads(result.stdout)
            self.assertEqual(Path(loaded).resolve(), kit)
            self.assertEqual(millimetres, 25.4)


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class RoutineRunTests(unittest.TestCase):
    """screenshot, scenes and tags run through the stub bridge over a fake model whose scenes apply their state."""

    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.home.name)
        cls.stop = cls.folder / "stop"
        cls.state_file = cls.folder / ".sketchup-bridge.json"
        cls.log = open(cls.folder / "harness.log", "w", encoding="utf-8")
        cls.process = subprocess.Popen(
            [RUBY, "-I", str(SKILL / "tests/stubs"), str(SKILL / "tests/bridge_harness.rb"),
             str(SKILL / "scripts/bridge/su_bridge/main.rb"), str(cls.stop), str(SKILL / "tests/stubs/model_fakes.rb")],
            env={**os.environ, "HOME": str(cls.folder)}, stdout=cls.log, stderr=subprocess.STDOUT, text=True)
        deadline = time.monotonic() + 10
        while not cls.state_file.exists():
            if cls.process.poll() is not None or time.monotonic() > deadline:
                cls.log.flush()
                raise RuntimeError(f"the bridge did not start: {(cls.folder / 'harness.log').read_text(encoding='utf-8')}")
            time.sleep(0.05)
        cls.count = 0

    @classmethod
    def tearDownClass(cls):
        cls.stop.write_text("stop", encoding="utf-8")
        cls.process.wait(10)
        cls.log.close()
        cls.home.cleanup()

    def fresh(self, name):
        type(self).count += 1
        return (self.folder / f"{type(self).count:02d} {name}").as_posix()

    def view(self):
        result = cli(self.state_file, "eval", "Sketchup.active_model.view_state")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def reset(self, active="Layer0", by_hand=True):
        code = f"Sketchup.active_model.reset_scenes!({json.dumps(active)}, {'true' if by_hand else 'false'})"
        result = cli(self.state_file, "eval", code)
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.view()

    def run_routine(self, name, args):
        result = cli(self.state_file, "run", name, "--args", json.dumps(args))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    @staticmethod
    def without_operations(state):
        return {key: value for key, value in state.items() if key != "operations"}

    def world_box_of(self, corners, offset):
        code = (f"load {KIT.as_posix()!r}\n"
                f"definition = Struct.new(:bounds).new(Geom::FakeBounds.new({corners!r}))\n"
                f"box = SUBridge::Kit.world_box(definition, Geom::Vector3d.new(*{offset!r}))\n"
                "{ empty: box.empty?, points: box.points.map(&:to_a) }")
        result = cli(self.state_file, "eval", "-", input=code)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_kit_world_box_moves_the_eight_corners(self):
        corners = [[i & 1, (i >> 1) & 1, (i >> 2) & 1] for i in range(8)]
        box = self.world_box_of(corners, [10, 20, 30])
        self.assertFalse(box["empty"])
        self.assertEqual(box["points"], [[10 + x, 20 + y, 30 + z] for x, y, z in corners])

    def test_kit_world_box_of_an_empty_definition_is_empty(self):
        self.assertTrue(self.world_box_of([], [10, 20, 30])["empty"])

    def test_screenshot_alone_leaves_the_view_as_found(self):
        before = self.reset()
        self.assertEqual((before["selected"], before["visible"]["Walls"], before["plane"]), ("Plan", False, None))
        reply = self.run_routine("screenshot", {"path": self.fresh("alone.png")})
        self.assertEqual(self.view(), before)
        self.assertEqual(reply["scene"], "Plan")
        self.assertIsNone(reply["images"][0]["scene"])

    def test_screenshot_of_other_scenes_puts_back_what_the_user_had(self):
        camera = {"eye_mm": [0, -5000, 1500], "target_mm": [0, 0, 1500], "perspective": True, "fov": 50}
        for args in ({"path": self.fresh("iso.png"), "scene": "Iso"},
                     {"path": self.fresh("iso-camera.png"), "scene": "Iso", "camera": camera},
                     {"folder": self.fresh("set"), "scenes": ["Iso", "Plan"]}):
            with self.subTest(args=sorted(args)):
                before = self.reset()
                reply = self.run_routine("screenshot", args)
                after = self.view()
                self.assertEqual(self.without_operations(after), self.without_operations(before))
                selects = [entry for entry in after["operations"] if entry[0] == "select"]
                self.assertEqual(selects, [["select", "Iso"], ["select", "Plan"]] if "scene" in args
                                 else [["select", "Iso"], ["select", "Plan"], ["select", "Plan"]])
                self.assertEqual(reply["scene"], "Plan")

    def test_screenshot_swaps_the_active_tag_only_when_visibility_must_come_back(self):
        for by_hand, swaps in ((True, [["active_tag", "Layer0"], ["active_tag", "Doors"]]), (False, [])):
            with self.subTest(by_hand=by_hand):
                before = self.reset("Doors", by_hand)
                self.run_routine("screenshot", {"path": self.fresh("active.png"), "scene": "Iso"})
                after = self.view()
                self.assertEqual([entry for entry in after["operations"] if entry[0] == "active_tag"], swaps)
                self.assertEqual(self.without_operations(after), self.without_operations(before))
                self.assertEqual(after["active_tag"], "Doors")

    def test_screenshot_with_stay_ends_on_the_last_scene(self):
        self.reset()
        reply = self.run_routine("screenshot", {"folder": self.fresh("stay"), "scenes": ["Plan", "Iso"], "stay": True})
        after = self.view()
        self.assertEqual((reply["scene"], after["selected"], after["eye"]), ("Iso", "Iso", [5, -5, 5]))
        self.assertEqual([image["scene"] for image in reply["images"]], ["Plan", "Iso"])

    def test_scenes_ends_on_the_scene_found_in_its_own_operation(self):
        self.reset()
        reply = self.run_routine("scenes", {"scenes": [{"name": "New", "base": "Iso", "view": "keep"}]})
        self.assertEqual(reply, {"scenes": [{"name": "New", "result": "created"}], "scene": "Plan"})
        self.assertEqual(self.view()["operations"],
                         [["start", "Create scenes"], ["select", "Iso"], ["select", "Plan"], ["commit"]])
        self.reset()
        stayed = self.run_routine("scenes", {"scenes": [{"name": "New", "base": "Iso", "view": "keep"}], "stay": True})
        self.assertEqual(stayed["scene"], "Iso")
        self.assertEqual(self.view()["operations"], [["start", "Create scenes"], ["select", "Iso"], ["commit"]])

    def test_tags_skips_an_object_with_copies_anywhere_above_it(self):
        self.reset()
        reply = self.run_routine("tags", {"assign": [{"tag": "Kept", "ids": [201, 301]}]})
        result = reply["assignments"][0]
        self.assertEqual(result["moved"], 1)
        self.assertEqual([skip["id"] for skip in result["skipped"]], [201])
        self.assertIn("inside Cabinet, which has 3 copies", result["skipped"][0]["why"])
        self.assertEqual(self.view()["tags_of"], {"201": "Layer0", "301": "Kept"})
        self.reset()
        shared = self.run_routine("tags", {"assign": [{"tag": "Kept", "ids": [201, 301]}], "shared": True})
        self.assertEqual(shared["assignments"][0]["moved"], 2)
        self.assertEqual(self.view()["tags_of"], {"201": "Kept", "301": "Kept"})


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
