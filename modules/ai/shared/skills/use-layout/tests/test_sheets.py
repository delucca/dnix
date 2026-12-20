#!/usr/bin/env python3
"""Tests for scripts/sheets.py: where model points land on the page, what the helpers emit, and the frame check."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
COMMON = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]).resolve()
SCRIPT = COMMON / "skills/use-layout/scripts/sheets.py"
spec = importlib.util.spec_from_file_location("sheets", SCRIPT)
sheets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sheets)

# A plan viewport measured on a real document: these model points landed at these page millimetres.
FRAME, CENTRE = [47.647, -4.119, 208.893, 207.0], (-3098.1, 12013.6)


class PlanTests(unittest.TestCase):
    def test_a_plan_turned_a_quarter_puts_model_y_along_the_page(self):
        plan = sheets.Plan(sheets.Page("p"), "scene", FRAME, CENTRE, scale=50, rotate=90)
        for (x, y), expected in {(-4831, 7500): (61.82, 64.72), (919, 7500): (61.82, 179.72),
                                 (-4000, 6932): (50.46, 81.34), (-4000, 17082): (253.46, 81.34)}.items():
            px, py = plan.paper(x, y)
            self.assertAlmostEqual(px, expected[0], delta=0.03)
            self.assertAlmostEqual(py, expected[1], delta=0.03)

    def test_a_plan_left_upright_puts_model_y_up_the_page(self):
        plan = sheets.Plan(sheets.Page("p"), "scene", [0, 0, 200, 100], (1000, 2000), scale=50, rotate=0)
        self.assertEqual(plan.paper(1000, 2000), (100.0, 50.0))
        self.assertEqual(plan.paper(2000, 2000), (120.0, 50.0))
        self.assertEqual(plan.paper(1000, 3000), (100.0, 30.0))

    def test_a_chain_sits_on_a_row_or_a_column_by_the_turn_of_the_plan(self):
        for rotate, along_y_at, along_x_at in ((90, [0, 58], [44, 0]), (0, [58, 0], [0, 44])):
            page = sheets.Page("p")
            plan = sheets.Plan(page, "scene", FRAME, CENTRE, rotate=rotate, z=1200)
            plan.along_y([0, 1000, 2500], -500, 58)
            plan.along_x([0, 700], 300, 44)
            dims = page.spec["dimensions"]
            self.assertEqual([(d["from"], d["to"]) for d in dims[:2]],
                             [([-500, 0, 1200], [-500, 1000, 1200]), ([-500, 1000, 1200], [-500, 2500, 1200])])
            self.assertEqual([d["at"] for d in dims], [along_y_at, along_y_at, along_x_at])

    def test_a_callout_keeps_its_page_anchor_and_its_offset_from_the_target(self):
        page = sheets.Page("p")
        plan = sheets.Plan(page, "scene", FRAME, CENTRE)
        plan.callout(-4000, 6932, "Sink", 80, 60)
        label = page.spec["labels"][0]
        self.assertEqual(label["anchor_mm"], [80, 60])
        self.assertAlmostEqual(label["offset_mm"][0], 80 - 50.46, delta=0.03)
        self.assertAlmostEqual(label["offset_mm"][1], 60 - 81.34, delta=0.03)


class ElevationTests(unittest.TestCase):
    VIEWS = [{"name": "West view", "looking": "west", "plane": -2400, "h": (13000, 17000), "z": (1200, 3900)},
             {"name": "East view", "looking": "east", "plane": -1900, "h": (12000, 16000), "z": (1200, 3900)},
             {"name": "South view", "looking": "south", "plane": 14000, "h": (-1000, 1000), "z": (1200, 4200)}]

    def test_the_camera_stands_on_the_removed_side_and_looks_at_the_kept_side(self):
        scenes, meta = sheets.elevation_scenes(self.VIEWS, base="Section", style="Drawing", tags_off=["furniture"])
        west, east, south = scenes["scenes"]
        self.assertEqual(west["section"], {"name": "Plano West view", "point_mm": [-2400, 0, 0], "normal": [-1, 0, 0]})
        self.assertGreater(west["camera"]["eye_mm"][0], -2400)
        self.assertEqual([s["section"]["name"] for s in sheets.elevation_scenes(self.VIEWS, section_prefix="Cut ")[0]["scenes"]],
                         ["Cut West view", "Cut East view", "Cut South view"])
        self.assertLess(west["camera"]["target_mm"][0], -2400)
        self.assertEqual(west["camera"]["eye_mm"][1:], [15000.0, 2550.0])
        self.assertLess(east["camera"]["eye_mm"][0], -1900)
        self.assertGreater(south["camera"]["eye_mm"][1], 14000)
        self.assertEqual(south["section"]["point_mm"], [0, 14000, 0])
        self.assertEqual((west["base"], west["style"], west["tags_off"]), ("Section", "Drawing", ["furniture"]))
        self.assertEqual(meta["West view"]["centre"], 15000.0)

    def test_the_horizontal_axis_runs_right_or_left_by_the_side_looked_at(self):
        _, meta = sheets.elevation_scenes(self.VIEWS)
        page = sheets.Page("p")
        west = sheets.Elevation(page, "a", "West view", meta, 150, 120, scale=25)
        east = sheets.Elevation(page, "b", "East view", meta, 150, 120, scale=25)
        south = sheets.Elevation(page, "c", "South view", meta, 150, 120, scale=25)
        self.assertEqual(west.px(15000), 150)
        self.assertEqual(west.px(16000), 190)
        self.assertEqual(east.px(15000), 110)
        self.assertEqual(south.px(500), 130)
        self.assertEqual(west.py(2550), 120)
        self.assertEqual(west.py(3550), 80)
        self.assertEqual(west.frame, [150 - 81.5, 120 - 55.5, 163.0, 111.0])
        self.assertEqual(west.point(15000, 1300)[1:], [15000, 1300])
        self.assertEqual(south.point(500, 1300)[0::2], [500, 1300])

    def test_widths_and_heights_measure_along_the_view(self):
        _, meta = sheets.elevation_scenes(self.VIEWS)
        page = sheets.Page("p")
        view = sheets.Elevation(page, "a", "West view", meta, 150, 120)
        view.widths([13000, 14000, 17000], 180)
        view.heights([1200, 2150], 60, h=13000)
        dims = page.spec["dimensions"]
        self.assertEqual([d["at"] for d in dims], [[0, 180], [0, 180], [60, 0]])
        self.assertEqual((dims[0]["from"][1:], dims[0]["to"][1:]), ([13000, 1200], [14000, 1200]))
        self.assertEqual((dims[2]["from"][1:], dims[2]["to"][1:]), ([13000, 1200], [13000, 2150]))


class LintTests(unittest.TestCase):
    def page(self):
        page = sheets.Page("Sheet")
        plan = sheets.Plan(page, "scene", FRAME, CENTRE)
        plan.callout(-4000, 12000, "Short text", 200, 30)
        page.add("tables", sheets.table(150, 8, [10, 60], [["Code", "Description"], ["P1", "Porcelain 72 x 72"]]))
        page.add("texts", sheets.note(20, 190, "Check on site."))
        return page

    def test_a_page_that_fits_raises_nothing(self):
        self.assertEqual(sheets.lint(self.page().spec), [])

    def test_text_past_the_frame_and_a_cell_too_narrow_are_named(self):
        page = self.page()
        plan = sheets.Plan(page, "scene", FRAME, CENTRE, vid="q")
        plan.callout(-4000, 12000, "Wall tiling given a name that runs far too long", 262, 80)
        plan.callout(-4000, 16000, "A callout to the left that is also far too long", 40, 80)
        page.add("tables", sheets.table(150, 60, [10, 20], [["R1", "Porcelain floor tile 45 x 120"]]))
        page.add("texts", sheets.note(250, 100, "A note too long to fit inside the sheet edge"))
        page.add("texts", sheets.title(60, 189, "View H", "Scale 1:25", small=True)[1])
        found = sheets.lint(page.spec)
        self.assertEqual(len(found), 5, found)
        self.assertIn("'Scale 1:25' reaches y = 197 mm", found[3])
        self.assertTrue(all(line.startswith("Sheet: ") for line in found))
        self.assertIn("'Wall tiling given a name that runs far too long' reaches x = 314 mm", found[0])
        self.assertIn("reaches x = -12 mm", found[1])
        self.assertIn("needs 31 mm, its column has 20", found[4])

    def test_a_table_grows_its_rows_with_the_line_breaks(self):
        made = sheets.table(10, 10, [20, 30], [["a", "b"], ["c", "d\ne\nf"]], row_mm=4)
        self.assertEqual(made["row_mm"], [4, 12])

    def test_the_command_lists_what_it_finds_and_exits_one(self):
        page = self.page()
        with tempfile.TemporaryDirectory() as folder:
            clean = Path(folder) / "clean.json"
            clean.write_text(json.dumps(sheets.document("C:/x/R00.layout", [page], paper_mm=[297, 210])), encoding="utf-8")
            page.add("texts", sheets.note(260, 100, "A note too long to fit inside the sheet edge"))
            crowded = Path(folder) / "crowded.json"
            crowded.write_text(json.dumps(sheets.document("C:/x/R01.layout", [page])), encoding="utf-8")
            run = lambda *args: subprocess.run([sys.executable, "-B", str(SCRIPT), *args], text=True, capture_output=True, timeout=20)
            self.assertEqual((run("lint", str(clean)).returncode, run("lint", str(clean)).stdout), (0, ""))
            found = run("lint", str(crowded))
            self.assertEqual(found.returncode, 1)
            self.assertIn("Sheet: text 'A note too long to fit inside the sheet ' reaches x =", found.stdout)
            self.assertEqual(run("lint", str(crowded), "--right", "400").returncode, 0)
            self.assertEqual(run("lint", str(clean), "--bottom", "150").returncode, 1)
            self.assertEqual(run("lint", str(Path(folder) / "missing.json")).returncode, 2)

    def test_document_carries_only_what_was_given(self):
        made = sheets.document("C:/x/R00.layout", [sheets.Page("a")], template="C:/x/t.layout", viewports_below="Default")
        self.assertEqual(sorted(made), ["output", "pages", "template", "viewports_below"])
        self.assertEqual(made["pages"][0]["name"], "a")


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
