#!/usr/bin/env python3
"""Tests for scripts/page_images.py on pages drawn here. Run them with a Python that has Pillow."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

sys.dont_write_bytecode = True
COMMON = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]).resolve()
SCRIPT = COMMON / "skills/use-layout/scripts/page_images.py"
DPI = 50
PX = DPI / 25.4


def page(path, boxes_mm=(), size_mm=(297, 210), dpi=DPI):
    image = Image.new("RGB", (round(size_mm[0] * PX), round(size_mm[1] * PX)), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle([10 * PX, 10 * PX, 287 * PX, 200 * PX], outline="black", width=2)
    for x0, y0, x1, y1 in boxes_mm:
        draw.rectangle([x0 * PX, y0 * PX, x1 * PX, y1 * PX], fill="black")
    image.save(path, dpi=(dpi, dpi))
    return path


def run(*args):
    done = subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout, done.stderr


class Fixture(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def json(self, *args):
        code, out, err = run(*args)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def export(self, name, pages):
        folder = self.root / name
        folder.mkdir()
        for number, boxes in pages.items():
            page(folder / ("page_%02d_Sheet %d.png" % (number, number)), boxes)
        return folder


class SheetTests(Fixture):
    def test_a_contact_sheet_holds_the_pages_in_their_number_order(self):
        folder = self.export("R01", {number: () for number in (1, 2, 9, 10, 11)})
        found = self.json("sheet", folder, self.root / "sheet.png", "--cols", 2)
        self.assertEqual(found["pages"], [1, 2, 9, 10, 11])
        with Image.open(self.root / "sheet.png") as image:
            self.assertEqual(image.width, 2400)
            self.assertEqual(image.height, found["size"][1])
        self.assertEqual(found["size"][1], 3 * (int(1200 * round(210 * PX) / round(297 * PX)) + 22))

    def test_a_range_picks_pages_and_an_existing_output_is_refused(self):
        folder = self.export("R01", {number: () for number in (1, 2, 3)})
        self.assertEqual(self.json("sheet", folder, self.root / "two.png", "--pages", "2-3")["pages"], [2, 3])
        code, _, err = run("sheet", folder, self.root / "two.png")
        self.assertEqual((code, "already exists" in err), (1, True))


class CropTests(Fixture):
    def test_a_crop_takes_paper_millimetres_at_the_export_dpi_and_zooms(self):
        source = page(self.root / "page.png", [(100, 50, 120, 60)])
        found = self.json("crop", source, self.root / "crop.png", "--mm", "95,45,125,65", "--dpi", DPI, "--zoom", 2)
        expected = [round(30 * PX) * 2, round(20 * PX) * 2]
        self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(found["pixels"], expected)), found)
        with Image.open(self.root / "crop.png") as image:
            centre = image.getpixel((image.width // 2, image.height // 2))
        self.assertEqual(centre, (0, 0, 0))

    def test_a_region_past_the_page_is_refused(self):
        source = page(self.root / "page.png")
        code, _, err = run("crop", source, self.root / "crop.png", "--mm", "250,150,320,200", "--dpi", DPI)
        self.assertEqual((code, "reaches past the page" in err), (1, True))


class DiffTests(Fixture):
    def test_identical_pages_have_no_region(self):
        first = page(self.root / "a.png", [(100, 50, 120, 60)])
        second = page(self.root / "b.png", [(100, 50, 120, 60)])
        self.assertEqual(self.json("diff", first, second)["regions"], [])

    def test_a_change_is_reported_where_it_is_on_the_paper(self):
        first = page(self.root / "a.png")
        second = page(self.root / "b.png", [(100, 50, 120, 60)])
        found = self.json("diff", first, second, "--out", self.root / "marked.png")
        self.assertEqual(len(found["regions"]), 1)
        x0, y0, x1, y1 = found["regions"][0]["mm"]
        for value, wanted in ((x0, 100), (y0, 50), (x1, 120), (y1, 60)):
            self.assertLessEqual(abs(value - wanted), 4, found["regions"])
        self.assertTrue((self.root / "marked.png").is_file())

    def test_a_masked_region_is_left_out(self):
        first = page(self.root / "a.png")
        second = page(self.root / "b.png", [(100, 50, 120, 60), (20, 190, 60, 195)])
        found = self.json("diff", first, second, "--mask-mm", "15,185,70,200")
        self.assertEqual(len(found["regions"]), 1)
        self.assertLess(found["regions"][0]["mm"][1], 100)

    def test_the_resolution_comes_from_the_file_or_from_dpi(self):
        first = page(self.root / "a.png", dpi=0)
        second = page(self.root / "b.png", [(100, 50, 120, 60)], dpi=0)
        code, _, err = run("diff", first, second)
        self.assertEqual((code, "--dpi" in err), (1, True))
        self.assertEqual(len(self.json("diff", first, second, "--dpi", DPI)["regions"]), 1)

    def test_pages_of_another_size_are_refused(self):
        first = page(self.root / "a.png")
        second = page(self.root / "b.png", size_mm=(420, 297))
        code, _, err = run("diff", first, second)
        self.assertEqual((code, "differ in size" in err), (1, True))

    def test_two_exports_are_compared_page_by_page(self):
        first = self.export("R01", {1: (), 2: (), 3: ()})
        second = self.export("R02", {1: (), 2: [(100, 50, 120, 60)], 4: ()})
        found = self.json("diff", first, second)
        self.assertEqual(found["changed_pages"], [2])
        self.assertEqual((found["only_in_a"], found["only_in_b"]), ([3], [4]))


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=1)
