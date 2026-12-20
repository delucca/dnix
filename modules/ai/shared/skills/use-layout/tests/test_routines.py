#!/usr/bin/env python3
"""The LayOut routines without SketchUp: syntax, headers and load lines, the client's listing, and the matcher and the
dimension checks of layout_kit.rb run under plain Ruby on plain data."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
COMMON = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]).resolve()
SKILL = COMMON / "skills/use-layout"
RUBY_FOLDER = SKILL / "scripts/ruby"
LAYOUT_KIT = RUBY_FOLDER / "layout_kit.rb"
KIT = COMMON / "skills/use-sketchup/scripts/ruby/kit.rb"
CLIENT = COMMON / "skills/use-sketchup/scripts/sketchup.py"
RUBY = shutil.which("ruby")
ROUTINES = {"layout_build", "layout_edit", "layout_export", "layout_inspect"}
KIT_LOAD_LINE = "load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')"
LAYOUT_KIT_LOAD_LINE = "load File.join(File.dirname(__FILE__), 'layout_kit.rb')"
RUNNER = """
require 'json'
load ARGV[0]
cases = JSON.parse(STDIN.read)
puts JSON.generate(cases.map { |c|
  begin
    { 'value' => SUBridge::LayoutKit.public_send(c['call'], *c['args']) }
  rescue StandardError => e
    { 'error' => "#{e.class}: #{e.message}" }
  end
})
"""

# A document with layers and nothing else, enough for the Builder to choose and make layers outside SketchUp.
BUILDER_RUNNER = """
require 'json'
load ARGV[0]
load ARGV[1]
class FakeLayer
  attr_reader :name
  def initialize(name, shared)
    @name = name
    @shared = shared
  end
end
class FakeLayers
  def initialize(names)
    @list = names.map { |name| FakeLayer.new(name, false) }
  end
  def each(&block)
    @list.each(&block)
  end
  def add(name, shared)
    @list << FakeLayer.new(name, shared)
    @list.last
  end
  def names
    @list.map(&:name)
  end
end
class FakeDocument
  attr_reader :layers, :added
  def initialize(names)
    @layers = FakeLayers.new(names)
    @added = []
  end
  def add_entity(entity, layer, page = nil)
    @added << [entity, layer.name]
  end
end
cases = JSON.parse(STDIN.read)
puts JSON.generate(cases.map { |c|
  begin
    document = FakeDocument.new(c['layers'])
    builder = SUBridge::LayoutKit::Builder.new(document, c['defaults'])
    builder.standard_layers if c['standard']
    c['place'].each { |entity, role| builder.place(entity, role) }
    { 'layers' => document.layers.names, 'added' => document.added }
  rescue StandardError => e
    { 'error' => "#{e.class}: #{e.message}" }
  end
})
"""

SIGNATURES = [
    {"i": 0, "kind": "SketchUpModel", "frame_mm": [25, 15, 370, 230]},
    {"i": 1, "kind": "Ellipse", "frame_mm": [119.5, 79.2, 2, 2], "stroke": [64, 64, 64], "fill": [140, 190, 70]},
    {"i": 2, "kind": "Ellipse", "frame_mm": [119.6, 79.3, 2, 2], "stroke": [64, 64, 64], "fill": [230, 120, 200]},
    {"i": 3, "kind": "Path", "frame_mm": [10, 10, 50, 0], "stroke": [30, 150, 60]},
    {"i": 4, "kind": "FormattedText", "frame_mm": [25, 250, 60, 4], "text": "PENDANT HEIGHTS\nfrom the floor",
     "text_color": [0, 0, 0]},
    {"i": 5, "kind": "Group", "frame_mm": [90, 90, 5, 5]},
    {"i": [5, 0], "kind": "Path", "frame_mm": [90, 92, 5, 0], "stroke": [30, 150, 60]},
    {"i": 6, "kind": "LinearDimension", "frame_mm": [100, 60, 20, 4], "text": "0,78"},
    {"i": 7, "kind": "Table", "frame_mm": [200, 20, 92, 10], "rows": 2, "columns": 3},
]
SEEN = [[s["kind"], s["frame_mm"]] for s in SIGNATURES if isinstance(s["i"], int)]


def call(cases):
    with tempfile.TemporaryDirectory() as folder:
        runner = Path(folder) / "runner.rb"
        runner.write_text(RUNNER, encoding="utf-8")
        done = subprocess.run([RUBY, str(runner), str(LAYOUT_KIT)], input=json.dumps(cases), capture_output=True,
                              text=True, timeout=60)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def one(name, *args):
    return call([{"call": name, "args": list(args)}])[0]


def routine_files():
    return sorted(path for path in RUBY_FOLDER.glob("*.rb") if not path.name.endswith("kit.rb"))


class FileTests(unittest.TestCase):
    def test_the_skill_ships_the_four_routines_and_its_kit(self):
        self.assertEqual({path.stem for path in routine_files()}, ROUTINES)
        self.assertTrue(LAYOUT_KIT.is_file())

    @unittest.skipUnless(RUBY, "ruby is not on PATH")
    def test_every_ruby_file_parses(self):
        for path in sorted(RUBY_FOLDER.glob("*.rb")):
            done = subprocess.run([RUBY, "-c", str(path)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, f"{path.name}: {done.stderr}")

    def test_every_routine_loads_the_kit_by_a_line_that_resolves(self):
        for path in routine_files():
            text = path.read_text(encoding="utf-8")
            self.assertIn(KIT_LOAD_LINE, text, path.name)
            self.assertIn(LAYOUT_KIT_LOAD_LINE, text, path.name)
            self.assertTrue((path.parent / ".." / ".." / ".." / "use-sketchup/scripts/ruby/kit.rb").resolve().is_file())
            self.assertTrue((path.parent / "layout_kit.rb").is_file())

    def test_every_routine_opens_with_a_sentence_and_its_arguments(self):
        for path in routine_files():
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "# frozen_string_literal: true", path.name)
            first = next(line for line in lines[1:] if line.startswith("#"))
            self.assertGreater(len(first), 40, path.name)
            self.assertTrue(first.rstrip().endswith("."), f"{path.name}: {first}")
            header = "\n".join(line for line in lines if line.startswith("#"))
            self.assertIn("args: {", header, path.name)

    def test_the_client_lists_the_routines_under_this_skill(self):
        done = subprocess.run([sys.executable, "-B", str(CLIENT), "routines"], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        listed = {item["name"]: item for item in json.loads(done.stdout)}
        for name in ROUTINES:
            self.assertEqual(listed[name]["skill"], "use-layout")
        self.assertNotIn("layout_kit", listed)


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class LayerTests(unittest.TestCase):
    def build(self, cases):
        with tempfile.TemporaryDirectory() as folder:
            runner = Path(folder) / "builder.rb"
            runner.write_text(BUILDER_RUNNER, encoding="utf-8")
            done = subprocess.run([RUBY, str(runner), str(KIT), str(LAYOUT_KIT)], input=json.dumps(cases),
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_four_layers_default_to_english_names_and_any_can_be_renamed(self):
        self.assertEqual(one("layer_names", {})["value"],
                         {"viewports": "Viewports", "drawing": "AI drawing", "dimensions": "AI dimensions", "text": "AI text"})
        renamed = one("layer_names", {"font": "Arial", "layers": {"drawing": "Drawing", "text": "Notes"}})["value"]
        self.assertEqual(renamed, {"viewports": "Viewports", "drawing": "Drawing", "dimensions": "AI dimensions", "text": "Notes"})
        for given, words in (({"layers": {"drawings": "x"}}, "unknown key"), ({"layers": {"text": " "}}, "names no layer"),
                             ({"layers": ["Notes"]}, "is an object")):
            self.assertIn(words, one("layer_names", given).get("error", ""), given)

    def test_the_builder_writes_on_the_names_given_and_reuses_layers_already_there(self):
        fresh, existing, wrong = self.build([
            {"layers": [], "defaults": {}, "standard": True, "place": [["note", "text"], ["plan", "viewports"]]},
            {"layers": ["Default", "Drawing"], "defaults": {"layers": {"drawing": "Drawing", "dimensions": "Dims"}},
             "standard": True, "place": [["chain", "dimensions"], ["mark", "drawing"]]},
            {"layers": [], "defaults": {"layers": {"drawings": "x"}}, "standard": False, "place": []},
        ])
        self.assertEqual(fresh["layers"], ["Viewports", "AI drawing", "AI dimensions", "AI text"])
        self.assertEqual(fresh["added"], [["note", "AI text"], ["plan", "Viewports"]])
        self.assertEqual(existing["layers"], ["Default", "Drawing", "Viewports", "Dims", "AI text"])
        self.assertEqual(existing["added"], [["chain", "Dims"], ["mark", "Drawing"]])
        self.assertIn("unknown key", wrong["error"])

    def test_standard_layers_are_made_only_for_items_added_without_a_layer(self):
        cases = [([{"page": "shared", "layer": "Title block", "add": {"texts": [{"text": "R04"}]}}], False),
                 ([{"page": 2, "ops": [{"op": "remove"}]}], False),
                 ([{"page": 2, "add": {"texts": [{"text": "R04"}]}}], True),
                 ([{"page": "shared", "layer": "Title block", "add": {}}, {"page": 3, "add": {}}], True)]
        results = call([{"call": "standard_layers_needed?", "args": [specs]} for specs, _ in cases])
        self.assertEqual([result["value"] for result in results], [expected for _, expected in cases])

    def test_a_second_load_starts_clean(self):
        source = LAYOUT_KIT.read_text(encoding="utf-8")
        older = source.replace("    MATCH_WITHIN_MM = 0.5\n", "    MATCH_WITHIN_MM = 0.9\n").replace(
            "    module_function\n", "    module_function\n\n    def leftover\n      true\n    end\n", 1)
        self.assertNotEqual(older, source)
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / "layout_kit.rb"
            first.write_text(older, encoding="utf-8")
            script = "load ARGV[0]\nload ARGV[1]\nload ARGV[1]\nputs [SUBridge::LayoutKit::MATCH_WITHIN_MM, SUBridge::LayoutKit.respond_to?(:leftover)].inspect\n"
            done = subprocess.run([RUBY, "-w", "-e", script, str(first), str(LAYOUT_KIT)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "[0.5, false]")
        self.assertNotIn("already initialized constant", done.stderr)


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class MatcherTests(unittest.TestCase):
    def found(self, criterion):
        result = one("select_all", SIGNATURES, [criterion], "page 2")
        self.assertNotIn("error", result, result)
        hits, problems = result["value"]
        return [hit["i"] for hit in hits[0]], problems

    def test_near_finds_the_entities_whose_centre_lies_within_the_tolerance(self):
        self.assertEqual(self.found({"kind": "Ellipse", "near_mm": [120.5, 80.2], "count": 2}), ([1, 2], []))
        hits, problems = self.found({"kind": "Ellipse", "near_mm": [120.5, 80.2], "within_mm": 0.05, "count": 1})
        self.assertEqual((hits, problems), ([1], []))

    def test_a_count_that_does_not_match_is_a_problem_naming_what_was_found(self):
        hits, problems = self.found({"kind": "Ellipse", "near_mm": [120.5, 80.2], "count": 1})
        self.assertEqual(hits, [1, 2])
        self.assertEqual(len(problems), 1)
        self.assertIn("found 2, expected 1", problems[0])
        self.assertIn("page 2", problems[0])

    def test_colour_matches_stroke_or_fill_and_reaches_into_groups(self):
        self.assertEqual(self.found({"kind": "Path", "color": [30, 150, 60], "count": 2}), ([3, [5, 0]], []))
        self.assertEqual(self.found({"color": [230, 120, 200, 255], "count": 1}), ([2], []))

    def test_text_matches_the_start_of_the_words(self):
        self.assertEqual(self.found({"text": "PENDANT", "count": 1}), ([4], []))
        hits, problems = self.found({"text": "HEIGHTS", "count": 1})
        self.assertEqual(hits, [])
        self.assertIn("found 0", problems[0])

    def test_frame_matches_every_value_within_the_tolerance(self):
        self.assertEqual(self.found({"frame_mm": [25.3, 15, 370, 230], "count": 1}), ([0], []))
        self.assertEqual(self.found({"frame_mm": [25.6, 15, 370, 230], "count": 1})[0], [])

    def test_a_criterion_with_a_typo_no_filter_or_no_count_is_refused(self):
        for criterion, words in (({"colour": [0, 0, 0], "count": 1}, "unknown match key"),
                                 ({"count": 1}, "needs one of"),
                                 ({"kind": "Path"}, "count")):
            result = one("select_all", SIGNATURES, [criterion], "page 2")
            self.assertIn("ArgumentError", result.get("error", ""), criterion)
            self.assertIn(words, result["error"])


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class SeenTests(unittest.TestCase):
    def test_an_entity_is_seen_by_kind_frame_and_text(self):
        table = SIGNATURES[8]
        dimension = SIGNATURES[7]
        self.assertIsNone(one("seen_problem", table, {"kind": "Table", "frame_mm": [200.1, 20, 92, 10]})["value"])
        self.assertIn("not Path", one("seen_problem", table, {"kind": "Path", "frame_mm": [200, 20, 92, 10]})["value"])
        self.assertIn("has frame", one("seen_problem", table, ["Table", [200.3, 20, 92, 10]])["value"])
        self.assertIn("reads", one("seen_problem", dimension, {"kind": "LinearDimension", "frame_mm": [100, 60, 20, 4], "text": "0.78"})["value"])

    def test_a_page_is_seen_entity_by_entity_in_order(self):
        self.assertEqual(one("page_seen_problems", SIGNATURES, SEEN, "page 2")["value"], [])
        self.assertIn("holds 8 entities", one("page_seen_problems", SIGNATURES, SEEN[:-1], "page 2")["value"][0])
        moved = [list(pair) for pair in SEEN]
        moved[3] = ["Path", [10, 11, 50, 0]]
        problems = one("page_seen_problems", SIGNATURES, moved, "page 2")["value"]
        self.assertEqual(len(problems), 1)
        self.assertIn("entity 3", problems[0])


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class PlanTests(unittest.TestCase):
    def plan(self, ops):
        result = one("plan_ops", SIGNATURES, ops, "page 2")
        self.assertNotIn("error", result, result)
        return result["value"]

    def test_a_sound_plan_resolves_every_op_and_has_no_problem(self):
        resolved, problems = self.plan([
            {"op": "remove", "i": 8 - 1, "seen": {"kind": "Table", "frame_mm": [200, 20, 92, 10]}},
            {"op": "move", "match": {"kind": "Ellipse", "near_mm": [120.5, 80.2], "count": 2}, "by_mm": [0, 5]},
            {"op": "text", "i": 4, "seen": {"kind": "FormattedText", "frame_mm": [25, 250, 60, 4]}, "words": "HEIGHTS"},
            {"op": "dimension", "i": 6, "seen": {"kind": "LinearDimension", "frame_mm": [100, 60, 20, 4], "text": "0,78"},
             "text": "0,80", "points_mm": [[100, 64], [120, 64], [100, 61], [120, 61]]},
            {"op": "style", "match": {"kind": "Path", "color": [30, 150, 60], "count": 2}, "dash": "dash"},
        ])
        self.assertEqual(problems, [])
        self.assertEqual([entry["targets"] for entry in resolved], [[7], [1, 2], [4], [6], [3, [5, 0]]])

    def test_every_problem_of_a_page_is_listed_before_any_change(self):
        resolved, problems = self.plan([
            {"op": "remove", "i": 7},
            {"op": "remove", "i": 7, "seen": {"kind": "Table", "frame_mm": [210, 20, 92, 10]}},
            {"op": "text", "i": 7, "seen": {"kind": "Table", "frame_mm": [200, 20, 92, 10]}, "words": "x"},
            {"op": "rotate", "i": 0},
            {"op": "move", "i": 0, "seen": {"kind": "SketchUpModel", "frame_mm": [25, 15, 370, 230]}, "by": [1, 0]},
            {"op": "move", "match": {"kind": "Ellipse", "near_mm": [120.5, 80.2], "count": 3}, "by_mm": [0, 1]},
            {"op": "text", "i": 4, "seen": {"kind": "FormattedText", "frame_mm": [25, 250, 60, 4]}, "words": ""},
            {"op": "dimension", "i": 6, "seen": {"kind": "LinearDimension", "frame_mm": [100, 60, 20, 4]},
             "points_mm": [[0, 0], [1, 0], [0, 1]]},
            {"op": "table", "i": 7, "seen": {"kind": "Table", "frame_mm": [200, 20, 92, 10]},
             "cells": [[5, 0, "x"]], "columns_mm": [10, 20]},
            {"op": "style", "by_mm": [1, 1]},
            {"op": "remove", "i": 4, "seen": {"kind": "FormattedText", "frame_mm": [25, 250, 60, 4]}},
        ])
        expected = [
            "op 1 (remove): an op by \"i\" needs \"seen\"",
            "op 2 (remove): entity 7 has frame",
            "op 3 (text): text does not apply to Table",
            "op 4 (rotate): unknown op",
            "op 5 (move): unknown key \"by\"",
            "op 5 (move): move needs one of by_mm",
            "op 6 (move): ",
            "op 7 (text): words cannot be empty",
            "op 8 (dimension): points_mm is four",
            "op 9 (table): cell [5, 0] is outside a table of 2 x 3",
            "op 9 (table): columns_mm has 2 widths, the table has 3 columns",
            "op 10 (style): unknown key \"by_mm\"",
            "op 10 (style): address the entity",
            "entity 4 is both removed and changed",
        ]
        for words in expected:
            self.assertTrue(any(words in problem for problem in problems), f"{words!r} not in {problems}")
        self.assertTrue(any("found 2, expected 3" in problem for problem in problems))


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class DimensionTests(unittest.TestCase):
    POINTS = [[0, 0], [20, 0], [0, 5], [20, 5]]

    def test_the_measured_length_is_the_extent_on_paper_over_the_scale(self):
        self.assertAlmostEqual(one("measured_mm", self.POINTS, 0.02)["value"], 1000.0)
        self.assertIsNone(one("measured_mm", self.POINTS, 0)["value"])

    def test_a_text_agrees_when_it_is_the_length_in_some_unit_at_its_precision(self):
        cases = [("1.00", False), ("1,00 m", False), ("100", False), ("1000", False), ("1,001", False),
                 ("0,99", True), ("3.00 span", True), ("<>", None), ("", None)]
        results = call([{"call": "disagrees?", "args": [text, 1000.0]} for text, _ in cases])
        self.assertEqual([result["value"] for result in results], [expected for _, expected in cases])

    def test_a_decimal_mark_is_swapped_between_digits_only(self):
        cases = [("5.75", ",", "5,75"), ("5,75", ".", "5.75"), ("A.B 2.5", ",", "A.B 2,5"), ("12", ",", "12")]
        results = call([{"call": "with_decimal_mark", "args": [text, mark]} for text, mark, _ in cases])
        self.assertEqual([result["value"] for result in results], [expected for _, _, expected in cases])
        self.assertIn("ArgumentError", one("with_decimal_mark", "5.75", ";")["error"])

    def test_changes_list_dimensions_whose_text_scale_or_length_moved_and_skip_the_asked(self):
        state = lambda text, points, scale=0.02: {"text": text, "points": points, "scale": scale}
        stretched = [[0, 0], [21, 0], [0, 5], [21, 5]]
        noisy = [[0.01, 0], [20.01, 0], [0.01, 5], [20.02, 5]]
        before = {"a": state("1,00", self.POINTS), "b": state("1,00", self.POINTS), "c": state("1,00", self.POINTS),
                  "d": state("1,00", self.POINTS), "e": state("1,00", self.POINTS), "f": state("1,00", self.POINTS)}
        after = {"a": state("1,00", noisy), "b": state("1,05", self.POINTS), "c": state("1,00", stretched),
                 "d": state("1,00", self.POINTS, 0.04), "e": state("2,00", stretched)}
        changes = one("dimension_changes", before, after, ["e"])["value"]
        self.assertEqual([change["i"] for change in changes], ["b", "c", "d", "f"])
        self.assertEqual(changes[0]["text"], ["1,00", "1,05"])
        self.assertEqual(changes[1]["length_mm"], [1000.0, 1050.0])
        self.assertEqual(changes[2]["scale"], [0.02, 0.04])
        self.assertTrue(changes[3]["gone"])


@unittest.skipUnless(RUBY, "ruby is not on PATH")
class GeometryTests(unittest.TestCase):
    def test_an_anchored_frame_is_centred_where_the_anchor_puts_the_drawing_and_holds_the_clip(self):
        clip = [30, 40, 300, 180]
        frame = one("anchor_frame", clip, [10, -20], [120, 80])["value"]
        self.assertEqual(frame, [-115.0, -25.0, 450.0, 250.0])
        self.assertFalse(one("clip_outside?", frame, clip)["value"])
        self.assertTrue(one("clip_outside?", [0, 0, 297, 210], clip)["value"])

    def test_a_turn_reads_clockwise_degrees_and_a_mirror_from_the_matrix(self):
        cases = [([1, 0, 0, 1, 0, 0], 0.0, False), ([0, -1, 1, 0, 3, 4], 90.0, False),
                 ([-8.156e-08, -1, 1, -8.156e-08, 0, 0], 90.0, False), ([0, 1, -1, 0, 0, 0], 270.0, False),
                 ([-1, 0, 0, 1, 0, 0], 0.0, True), ([0, -1, -1, 0, 0, 0], 90.0, True)]
        results = call([{"call": "turn", "args": [values]} for values, _, _ in cases])
        self.assertEqual([(r["value"]["rotation"], r["value"]["mirrored"]) for r in results],
                         [(rotation, mirrored) for _, rotation, mirrored in cases])

    def test_pages_are_read_from_a_range_or_a_list(self):
        self.assertEqual(one("page_numbers", "1,3-5", 6)["value"], [1, 3, 4, 5])
        self.assertEqual(one("page_numbers", [2, 2], 6)["value"], [2])
        self.assertIn("6 pages, not 7", one("page_numbers", "7", 6)["error"])

    def test_an_export_that_would_replace_a_file_is_refused_before_the_build(self):
        with tempfile.TemporaryDirectory() as folder:
            full = Path(folder) / "full"
            full.mkdir()
            (full / "page.png").write_bytes(b"x")
            (Path(folder) / "empty").mkdir()
            pdf = Path(folder) / "sheets.pdf"
            pdf.write_bytes(b"x")
            cases = [({}, "needs"), ({"pdf": str(pdf)}, "already exists"), ({"png_folder": str(full)}, "holds files"),
                     ({"png_folder": str(Path(folder) / "empty")}, None), ({"png_folder": str(Path(folder) / "new")}, None),
                     ({"pdf": str(Path(folder) / "new.pdf"), "quality": "best"}, "quality")]
            results = call([{"call": "export_problems", "args": [spec]} for spec, _ in cases])
        for (spec, words), result in zip(cases, results):
            if words is None:
                self.assertEqual(result["value"], [], spec)
            else:
                self.assertTrue(any(words in problem for problem in result["value"]), (spec, result))
        self.assertEqual(one("export_problems", None)["value"], [])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=1)
