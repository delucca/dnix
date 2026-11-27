#!/usr/bin/env python3
"""Client tests against a fake bridge, and bridge tests under plain Ruby with stubs; never touches SketchUp."""

from contextlib import contextmanager
import json
import os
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
SKILL = COMMON / "skills/projeto-executivo"
SCRIPT = SKILL / "scripts/sketchup.py"
RUBY = shutil.which("ruby")
ROUTINES = {"layout_build", "layout_export", "layout_inspect", "model_info", "model_survey", "scenes", "screenshot", "tags"}


@contextmanager
def fake_bridge(reply=None):
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(3)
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
            thread.join(4)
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


def cli(state, *args, input=None, env=None):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), "--state", str(state), "--timeout", "8", *args],
                          input=input, text=True, encoding="utf-8", capture_output=True, timeout=20,
                          env={**os.environ, **(env or {})})


class ClientTests(unittest.TestCase):
    def test_status_sends_the_token_and_prints_the_result(self):
        with fake_bridge(message({"sketchup": "26.1.252", "model": {"title": "Sala — vão"}})) as (state, seen):
            result = cli(state, "status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"sketchup": "26.1.252", "model": {"title": "Sala — vão"}})
        self.assertIn("Sala — vão", result.stdout)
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
            result = cli(state, "run", "scenes", "--args", "-", input='{"scenes": [{"name": "PL 03"}]}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(seen[0])["params"]["args"], {"scenes": [{"name": "PL 03"}]})

    def test_accents_from_stdin_survive_a_legacy_code_page(self):
        legacy = {"PYTHONIOENCODING": "cp1252"}
        with fake_bridge(message({"titulo": "CALIBRAÇÃO"})) as (state, seen):
            result = cli(state, "run", "layout_build", "--args", "-", env=legacy,
                         input='{"auto_text": {"Projeto": "Calibração"}, "nota": "CENTÍMETROS"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(seen[0])["params"]["args"],
                         {"auto_text": {"Projeto": "Calibração"}, "nota": "CENTÍMETROS"})
        self.assertEqual(json.loads(result.stdout), {"titulo": "CALIBRAÇÃO"})
        with fake_bridge(message("ok")) as (state, seen):
            result = cli(state, "eval", "-", env=legacy, input='"vão"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(seen[0])["params"], {"code": '"vão"'})

    def test_files_carry_accents_and_a_byte_order_mark(self):
        with tempfile.TemporaryDirectory() as folder:
            arguments, code = Path(folder) / "cenas.json", Path(folder) / "ler.rb"
            # Windows PowerShell 5.1 writes UTF-8 with a byte order mark.
            arguments.write_text('{"scenes": [{"name": "Luminotécnico"}]}', encoding="utf-8-sig")
            code.write_text('"vão"\n', encoding="utf-8")
            with fake_bridge(message(None)) as (state, seen):
                ran = cli(state, "run", "scenes", "--args-file", str(arguments))
            with fake_bridge(message("vão")) as (state, evaluated):
                read = cli(state, "eval", "--file", str(code))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(json.loads(seen[0])["params"]["args"], {"scenes": [{"name": "Luminotécnico"}]})
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(json.loads(evaluated[0])["params"], {"code": '"vão"\n'})

    def test_out_writes_the_result_as_utf8(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "levantamento.json"
            with fake_bridge(message({"tags": ["Cozinha - Bancada", "Iluminação"]})) as (state, seen):
                result = cli(state, "--out", str(target), "run", "model_info")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"tags": ["Cozinha - Bancada", "Iluminação"]})
            self.assertEqual(json.loads(result.stdout), {"written": str(target)})

    def test_a_missing_file_sends_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / "state.json"
            state.write_text(json.dumps({"port": 1, "token": "secret"}), encoding="utf-8")
            missing_args = cli(state, "run", "scenes", "--args-file", str(Path(folder) / "cenas.json"))
            missing_code = cli(state, "eval", "--file", str(Path(folder) / "ler.rb"))
            both = cli(state, "run", "scenes", "--args", "{}", "--args-file", str(Path(folder) / "cenas.json"))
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
        reply = message(ok=False, error="ArgumentError: no scene named \"PL 09\"", trace=["scenes.rb:40:in `block'"])
        with fake_bridge(reply) as (state, _):
            result = cli(state, "run", "scenes", "--args", '{"scenes": []}')
        self.assertEqual(result.returncode, 1)
        self.assertIn('ArgumentError: no scene named "PL 09"', result.stderr)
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
        self.assertEqual({item["name"] for item in listed}, ROUTINES)
        for item in listed:
            self.assertGreater(len(item["summary"]), 20, item)

    def test_install_from_a_read_only_copy_can_run_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            scripts = Path(folder) / "skill/scripts"
            shutil.copytree(SKILL / "scripts", scripts)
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


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.home.name)
        cls.stop = cls.folder / "stop"
        cls.state = cls.folder / ".sketchup-bridge.json"
        cls.process = subprocess.Popen(
            [RUBY, "-I", str(SKILL / "tests/stubs"), str(SKILL / "tests/bridge_harness.rb"),
             str(SKILL / "scripts/bridge/su_bridge/main.rb"), str(cls.stop)],
            env={**os.environ, "HOME": str(cls.folder)}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        deadline = time.monotonic() + 10
        while not cls.state.exists():
            if cls.process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(f"the bridge did not start: {cls.process.communicate()[0]}")
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.stop.write_text("stop", encoding="utf-8")
        cls.process.wait(10)
        cls.process.stdout.close()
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
        self.assertEqual(status["bridge"], "0.1.1")
        self.assertEqual(status["model"], {"title": "Projeto", "path": "/tmp/projeto.skp", "modified": False, "scenes": 3})

    def test_what_a_request_leaves_behind_is_released_before_the_next(self):
        marker = self.folder / "liberados"
        code = ('50.times { ObjectSpace.define_finalizer(Object.new, proc { File.write("%s", "x", mode: "a") }) }; 50'
                % marker.as_posix())
        made = cli(self.state, "eval", code)
        self.assertEqual((made.returncode, json.loads(made.stdout)), (0, 50), made.stderr)
        self.assertEqual(cli(self.state, "status").returncode, 0)
        self.assertTrue(marker.exists() and marker.read_text(encoding="utf-8"),
                        "nothing the request left behind was collected after its reply")

    def test_eval_returns_json_values(self):
        result = cli(self.state, "eval", '{ "soma" => 1 + 2, "nome" => "vão", "lista" => [1.5, nil, true] }')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"soma": 3, "nome": "vão", "lista": [1.5, None, True]})

    def test_run_gives_the_routine_its_arguments_and_file_name(self):
        routine = self.folder / "eco.rb"
        routine.write_text('@args.merge("arquivo" => File.basename(__FILE__), "soma" => @args["a"] + @args["b"])\n',
                           encoding="utf-8")
        result = cli(self.state, "run", str(routine), "--args", '{"a": 2, "b": 3, "nome": "ção"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"a": 2, "b": 3, "nome": "ção", "arquivo": "eco.rb", "soma": 5})

    def test_a_raised_error_comes_back_with_class_and_trace(self):
        result = cli(self.state, "eval", 'raise ArgumentError, "no scene named PL 09"')
        self.assertEqual(result.returncode, 1)
        self.assertIn("ArgumentError: no scene named PL 09", result.stderr)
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
        files = sorted((SKILL / "scripts").rglob("*.rb"))
        self.assertGreater(len(files), 7)
        for path in files:
            with self.subTest(path=path.name):
                result = subprocess.run([RUBY, "-c", str(path)], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
