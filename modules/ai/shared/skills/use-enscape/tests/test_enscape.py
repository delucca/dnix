#!/usr/bin/env python3
"""The Enscape routines over use-sketchup's stub bridge, and the log reader on fake logs; never touches SketchUp."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


COMMON = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]).resolve()
SKILL = COMMON / "skills/use-enscape"
SKETCHUP = COMMON / "skills/use-sketchup"
CLIENT = SKETCHUP / "scripts/sketchup.py"
LOGS = SKILL / "scripts/enscape_logs.py"
RUBY = shutil.which("ruby")
ROUTINES = {"enscape_info", "enscape_copy_light", "enscape_material_write"}
KIT_LOAD_LINE = "load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')"
CUT = ("\ufeff<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<SketchupMaterial xmlns:xsd=\"htt"
       "C:/Projects/house/textures/stone.jpg</Filepath>\n  </DiffuseTexture>\n</SketchupMaterial>")
SOUND = "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<SketchupMaterial Version=\"4\"><Type>GENERIC</Type></SketchupMaterial>"


def cli(state, *args):
    return subprocess.run([sys.executable, "-B", str(CLIENT), "--state", str(state), "--timeout", "20", *args],
                          text=True, encoding="utf-8", capture_output=True, timeout=60)


def routine_files():
    return sorted(path for path in (SKILL / "scripts/ruby").glob("*.rb") if not path.name.endswith("kit.rb"))


def header(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines[:next(i for i, line in enumerate(lines) if line.startswith("load "))]
                     if line.startswith("#"))


class FileTests(unittest.TestCase):
    @unittest.skipUnless(RUBY, "ruby is not on PATH")
    def test_every_ruby_file_parses(self):
        files = sorted([*(SKILL / "scripts").rglob("*.rb"), *(SKILL / "tests").rglob("*.rb")])
        self.assertEqual(len(files), 5)
        for path in files:
            with self.subTest(path=path.name):
                result = subprocess.run([RUBY, "-c", str(path)], capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_each_routine_loads_the_kit_by_its_load_line(self):
        self.assertEqual({path.stem for path in routine_files()}, ROUTINES)
        for path in routine_files():
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn(KIT_LOAD_LINE, text)
                self.assertIn("load File.join(File.dirname(__FILE__), 'enscape_kit.rb')", text)
                kit = (path.parent / ".." / ".." / ".." / "use-sketchup/scripts/ruby/kit.rb").resolve()
                self.assertEqual(kit, (SKETCHUP / "scripts/ruby/kit.rb").resolve())
                self.assertTrue(kit.is_file())

    def test_each_header_names_every_argument_its_routine_reads(self):
        read = re.compile(r"@args\['(\w+)'\]|@args\.fetch\('(\w+)'|fetch\(@args, '(\w+)'\)")
        for path in routine_files():
            with self.subTest(path=path.name):
                keys = {next(group for group in match if group) for match in read.findall(path.read_text(encoding="utf-8"))}
                self.assertTrue(keys)
                for key in keys:
                    self.assertIn(f'"{key}" =>', header(path), key)

    @unittest.skipUnless(RUBY, "ruby is not on PATH")
    def test_the_enscape_kit_reloads_clean_and_takes_a_changed_constant(self):
        source = SKILL / "scripts/ruby/enscape_kit.rb"
        self.assertNotIn(chr(0xFEFF), source.read_text(encoding="utf-8"), "write the byte order mark as an escape")
        with tempfile.TemporaryDirectory() as folder:
            kit = Path(folder) / "enscape_kit.rb"
            # Contents only: the source may sit in a read-only store, and the probe rewrites the copy.
            kit.write_bytes(source.read_bytes())
            probe = Path(folder) / "probe.rb"
            path = json.dumps(kit.as_posix())
            probe.write_text(
                f"load {path}\n"
                f"File.write({path}, File.read({path}).sub(\"LIGHT_KEY = 'LightData'\", \"LIGHT_KEY = 'Changed'\"))\n"
                f"load {path}\n"
                "kit = SUBridge::EnscapeKit\n"
                "p [kit::LIGHT_KEY, kit::BOM.codepoints, kit.parse('<SketchupLight/>', kit::LIGHT_ROOT)[1]]\n",
                encoding="utf-8")
            result = subprocess.run([RUBY, str(probe)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("already initialized constant", result.stderr)
        self.assertEqual(result.stdout.strip(), '["Changed", [65279], nil]')

    def test_routines_lists_the_three_with_a_sentence_each(self):
        with tempfile.TemporaryDirectory() as folder:
            result = cli(Path(folder) / "state.json", "routines")
        self.assertEqual(result.returncode, 0, result.stderr)
        mine = [item for item in json.loads(result.stdout) if item["skill"] == "use-enscape"]
        self.assertEqual({item["name"] for item in mine}, ROUTINES)
        for item in mine:
            self.assertRegex(item["summary"], r"^[A-Z].{20,}\.$", item)


class LogTests(unittest.TestCase):
    def logs(self, *args):
        return subprocess.run([sys.executable, "-B", str(LOGS), *args], text=True, encoding="utf-8",
                              capture_output=True, timeout=30)

    def test_logs_newest_first_with_each_fatal_line_and_the_next(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            files = {
                "Enscape.RendererHost_2026-10-07_09-00-00_100.log": (
                    "09:00:01 | INFO | License session opened\n"
                    "09:00:04 | FATAL | Failed to open renderer window\n"
                    "System.Exception: '<', hexadecimal value 0x3C, is an invalid attribute character. Line 2\n"
                    "   at Parser.Parse()\n"),
                "Enscape.RendererHost_2026-11-30_20-24-20_200.log": (
                    "20:25:00 | INFO | Enscape started\n20:25:01 | INFO | FATALITY count 0\n"),
                "Enscape.RendererHost_2026-12-01_08-00-00_300.log": "08:00:00 | INFO | Ready\n08:00:09 | FATAL | Out of memory",
                "notes.txt": "FATAL | not a log\n",
            }
            for index, (name, text) in enumerate(files.items()):
                (root / name).write_text(text, encoding="utf-8")
                os.utime(root / name, (1_000_000 + index * 60, 1_000_000 + index * 60))
            every = self.logs("--folder", folder)
            newest = self.logs("--folder", folder, "--last", "1")
        self.assertEqual(every.returncode, 0, every.stderr)
        report = json.loads(every.stdout)
        self.assertEqual(report["logs_in_folder"], 3)
        self.assertEqual([log["file"][-7:] for log in report["logs"]], ["300.log", "200.log", "100.log"])
        latest, started, broken = report["logs"]
        self.assertEqual(latest["fatal"], [{"line": 2, "text": "08:00:09 | FATAL | Out of memory", "next": None}])
        self.assertFalse(latest["started"])
        self.assertEqual((started["started"], started["fatal"]), (True, []))
        self.assertEqual(broken["fatal"], [{"line": 2, "text": "09:00:04 | FATAL | Failed to open renderer window",
                                            "next": "System.Exception: '<', hexadecimal value 0x3C, is an invalid "
                                                    "attribute character. Line 2"}])
        self.assertEqual([log["file"][-7:] for log in json.loads(newest.stdout)["logs"]], ["300.log"])

    def test_a_missing_folder_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = self.logs("--folder", str(Path(folder) / "Logs"))
        self.assertEqual(missing.returncode, 1)
        self.assertIn("no folder at", missing.stderr)
        if os.name != "nt":
            unknown = self.logs()
            self.assertEqual(unknown.returncode, 1)
            self.assertIn("pass --folder", unknown.stderr)


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class RoutineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.TemporaryDirectory()
        cls.folder = Path(cls.home.name)
        cls.stop = cls.folder / "stop"
        cls.state = cls.folder / ".sketchup-bridge.json"
        # A file, not a pipe: Ruby's warnings on every reload would fill an unread pipe and block the bridge.
        cls.output = open(cls.folder / "harness.log", "w+", encoding="utf-8")
        cls.process = subprocess.Popen(
            [RUBY, "-I", str(SKETCHUP / "tests/stubs"), str(SKETCHUP / "tests/bridge_harness.rb"),
             str(SKETCHUP / "scripts/bridge/su_bridge/main.rb"), str(cls.stop), str(SKILL / "tests/stubs/enscape.rb")],
            env={**os.environ, "HOME": str(cls.folder)}, stdout=cls.output, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 10
        while not cls.state.exists():
            if cls.process.poll() is not None or time.monotonic() > deadline:
                cls.output.seek(0)
                raise RuntimeError(f"the bridge did not start: {cls.output.read()}")
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.stop.write_text("stop", encoding="utf-8")
        cls.process.wait(10)
        cls.output.close()
        cls.home.cleanup()

    def ruby(self, code):
        result = cli(self.state, "eval", code)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def run_routine(self, name, args):
        result = cli(self.state, "run", name, "--args", json.dumps(args))
        return (result.returncode, json.loads(result.stdout)) if result.returncode == 0 else (result.returncode,
                                                                                              result.stderr)

    def fixture(self):
        return self.ruby("Sketchup.active_model.load_enscape_fixture")

    def operations(self):
        return self.ruby("Sketchup.active_model.operations")

    def material(self, name):
        return self.ruby(f"Sketchup.active_model.materials[{json.dumps(name)}]"
                         ".get_attribute('Enscape.Material', 'MaterialData')")

    def test_info_reads_lights_where_they_show_and_the_scenes_showing_their_tags(self):
        ids = self.fixture()
        code, info = self.run_routine("enscape_info", {})
        self.assertEqual(code, 0, info)
        self.assertEqual(info["extensions"], [{"name": "Enscape For SketchUp", "version": "4.21.0.1088", "loaded": True}])
        definitions = {item["definition"]: item for item in info["light_definitions"]}
        self.assertEqual(definitions["Enscape.PointLight"]["type"], "SketchupPointLight")
        self.assertEqual(definitions["Enscape.PointLight"]["settings"], {"Luminosity": 163.5, "LightSourceRadius": 0.08})
        self.assertEqual(definitions["Enscape.PointLight"]["proxy_mm"], [190.0, 190.0, 190.0])
        self.assertEqual(definitions["Enscape.LinearLight"]["settings"], {"Luminosity": 80.0, "Length": 0.06})
        lights = info["lights"]
        self.assertEqual(len(lights), 4)
        sample = next(light for light in lights if light["id"] == ids["sample"])
        self.assertEqual((sample["origin_mm"], sample["tag"], sample["scale"]), ([1000.0, 2030.0, 2516.0], "Lights", [1, 1, 1]))
        nested = [light for light in lights if light["id"] == ids["nested"]]
        self.assertEqual([light["origin_mm"] for light in nested], [[5000.0, 0.0, 1900.0], [6000.0, 0.0, 1900.0]])
        self.assertEqual([light["held_by"] for light in nested], [[{"id": ids["sconce1"], "name": "Sconce 1"}],
                                                                  [{"id": ids["sconce2"], "name": "Sconce 2"}]])
        self.assertEqual(nested[0]["axes"][1], [0, 0, -1])
        self.assertEqual(nested[0]["tags_above"], ["Layer0"])
        tags = {item["tag"]: item for item in info["tags"]}
        self.assertEqual(set(tags), {"Lights", "Layer0"})
        self.assertEqual(tags["Lights"], {"tag": "Lights", "visible_now": True, "shown_in": ["Living Iso"],
                                          "hidden_in": ["Plan Lights Off", "Plan Folder Off"], "not_saved_in": ["Free"]})
        self.assertEqual(tags["Layer0"]["hidden_in"], [])
        self.assertEqual(info["modified"], {"before": False, "after": False})
        self.assertEqual(self.operations(), [])

    def test_info_lists_material_data_that_does_not_parse(self):
        self.fixture()
        code, info = self.run_routine("enscape_info", {"lights": False})
        self.assertEqual(code, 0, info)
        self.assertNotIn("lights", info)
        self.assertEqual(info["materials"]["with_enscape_data"], 3)
        failing = {item["material"]: item for item in info["materials"]["not_parsing"]}
        self.assertEqual(set(failing), {"Stone", "Odd"})
        self.assertIn("Missing attribute value end quote", failing["Stone"]["error"])
        self.assertTrue(failing["Stone"]["start"].startswith('<?xml version="1.0"'))
        self.assertIn("root element is SketchupLight", failing["Odd"]["error"])
        self.assertEqual(info["other_enscape_data"], {"definitions": {"Enscape.Material": 1},
                                                      "instances": {"Enscape.Instance": 1}, "model": []})
        code, full = self.run_routine("enscape_info", {"lights": False, "materials": "full"})
        self.assertEqual(code, 0, full)
        self.assertEqual(full["materials"]["settings"], [{"material": "Oak", "settings": {
            "Type": "GENERIC", "Roughness": 0.9,
            "DiffuseTexture": {"Source": "SKETCHUP", "Filepath": "C:/Projects/house/textures/oak.jpg"}}}])

    def test_info_out_writes_a_new_file_and_never_replaces_one(self):
        self.fixture()
        target = self.folder / "info/enscape.json"
        code, reply = self.run_routine("enscape_info", {"out": target.as_posix()})
        self.assertEqual(code, 0, reply)
        self.assertEqual((reply["written"], reply["lights"], reply["materials_not_parsing"]),
                         (target.as_posix(), 4, ["Stone", "Odd"]))
        written = target.read_bytes()
        self.assertEqual(len(json.loads(written)["lights"]), 4)
        code, error = self.run_routine("enscape_info", {"out": target.as_posix()})
        self.assertEqual(code, 1)
        self.assertIn("already exists", error)
        self.assertEqual(target.read_bytes(), written)

    def test_material_write_backs_up_then_writes_in_one_undo_step(self):
        self.fixture()
        original = self.material("Stone")
        self.assertEqual(original, CUT)
        backup = self.folder / "backup/stone.json"
        code, reply = self.run_routine("enscape_material_write", {
            "material": "Stone", "data": SOUND, "backup": backup.as_posix(), "expect_model": "sample.skp"})
        self.assertEqual(code, 0, reply)
        self.assertEqual(reply, {"material": "Stone", "bytes": len(("\ufeff" + SOUND).encode()), "bom_added": True,
                                 "backup": backup.as_posix(), "parses": True, "still_failing": ["Odd"], "modified": True})
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8"))["data"], original)
        self.assertEqual(self.material("Stone"), "\ufeff" + SOUND)
        self.assertEqual(self.operations(), [["start", "Write Enscape material data"], ["commit"]])

    def test_material_write_refuses_and_changes_nothing(self):
        kept = self.folder / "kept.json"
        kept.write_text("{}", encoding="utf-8")
        fresh = (self.folder / "never/written.json").as_posix()
        cases = [
            ({"material": "Stone", "data": SOUND}, 'missing argument "backup"'),
            ({"material": "Stone", "data": SOUND, "backup": ""}, 'missing argument "backup"'),
            ({"material": "Stone", "data": CUT, "backup": fresh}, "Missing attribute value end quote"),
            ({"material": "Stone", "data": "<SketchupLight/>", "backup": fresh}, "not SketchupMaterial"),
            ({"material": "Stone", "data": SOUND, "backup": kept.as_posix()}, "already exists"),
            ({"material": "Stone", "data": SOUND, "backup": fresh, "expect_model": "other.skp"}, "nothing was done"),
            ({"material": "Stone", "data": SOUND, "data_file": fresh, "backup": fresh}, "not both"),
            ({"material": "Slate", "data": SOUND, "backup": fresh}, "no material named Slate"),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.fixture()
                code, error = self.run_routine("enscape_material_write", args)
                self.assertEqual(code, 1)
                self.assertIn(expected, error)
                self.assertEqual(self.material("Stone"), CUT)
                self.assertEqual(self.operations(), [])
                self.assertFalse(Path(fresh).exists())
                self.assertEqual(kept.read_text(encoding="utf-8"), "{}")

    def test_copy_light_puts_a_copy_in_each_host_in_the_sample_pose(self):
        ids = self.fixture()
        code, reply = self.run_routine("enscape_copy_light", {
            "source": ids["sample"], "relative_to": ids["pendant1"],
            "hosts": [ids["pendant2"], ids["pendant3"], ids["pendant4"]],
            "tag": "host", "name": "Light {n}", "expect_model": "sample.skp"})
        self.assertEqual(code, 0, reply)
        placed = reply["placed"]
        self.assertEqual([(item["host"], item["name"], item["tag"]) for item in placed],
                         [(ids["pendant2"], "Light 1", "Pendants"), (ids["pendant3"], "Light 2", "Pendants")])
        self.assertEqual([item["origin_mm"] for item in placed], [[2030.0, 2000.0, 2516.0], [3000.0, 2030.0, 2516.0]])
        self.assertEqual(reply["skipped"], [{"host": ids["pendant4"], "name": "Pendant 4",
                                             "why": "a light already sits inside its box"}])
        self.assertEqual((reply["definition"], reply["instances"]), ("Enscape.PointLight", 4))
        self.assertIn("share its settings", reply["shared"])
        self.assertEqual(self.operations(), [["start", "Copy Enscape light"], ["commit"]])
        code, info = self.run_routine("enscape_info", {"materials": False})
        axes = {light["id"]: light["axes"][0] for light in info["lights"]}
        self.assertEqual([axes[item["id"]] for item in placed], [[0, -1, 0], [1, 0, 0]])

    def test_copy_light_to_points_keeps_the_sample_turn_or_takes_axes(self):
        ids = self.fixture()
        code, reply = self.run_routine("enscape_copy_light", {
            "source": ids["sample"],
            "at": [[100, 200, 300], {"point_mm": [400, 500, 600], "axes": [[1, 0, 0], [0, 0, -1], [0, 1, 0]]}]})
        self.assertEqual(code, 0, reply)
        self.assertEqual([(item["origin_mm"], item["tag"], item["name"]) for item in reply["placed"]],
                         [([100.0, 200.0, 300.0], "Lights", ""), ([400.0, 500.0, 600.0], "Lights", "")])
        code, info = self.run_routine("enscape_info", {"materials": False})
        axes = {light["id"]: light["axes"] for light in info["lights"]}
        self.assertEqual(axes[reply["placed"][0]["id"]], [[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        self.assertEqual(axes[reply["placed"][1]["id"]], [[1, 0, 0], [0, 0, -1], [0, 1, 0]])

    def test_copy_light_refuses_before_changing_anything(self):
        ids = self.fixture()
        hosts = {"relative_to": ids["pendant1"], "hosts": [ids["pendant2"]]}
        cases = [
            ({"source": ids["pendant1"], **hosts}, "not an Enscape light"),
            ({"source": ids["nested"], "at": [[0, 0, 0]]}, "no single place"),
            ({"source": ids["sample"], **hosts, "tag": "Nope"}, "no tag named Nope"),
            ({"source": ids["sample"], **hosts, "at": [[0, 0, 0]]}, "not both"),
            ({"source": ids["sample"], "at": [[0, 0, 0]], "tag": "host"}, 'needs "hosts"'),
            ({"source": ids["sample"], "at": [{"point_mm": [0, 0, 0], "axes": [[1, 0, 0], [1, 1, 0], [0, 0, 1]]}]},
             "not perpendicular"),
            ({"source": ids["sample"], "at": [{"point_mm": [0, 0, 0], "axes": [[1, 0, 0], [0, 1, 0], [0, 0, -1]]}]},
             "right-handed"),
            ({"source": ids["sample"], **hosts, "expect_model": "other.skp"}, "nothing was done"),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                code, error = self.run_routine("enscape_copy_light", args)
                self.assertEqual(code, 1)
                self.assertIn(expected, error)
                self.assertEqual(self.operations(), [])
                self.assertEqual(self.ruby("Sketchup.active_model.definitions['Enscape.PointLight'].instances.size"), 2)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
