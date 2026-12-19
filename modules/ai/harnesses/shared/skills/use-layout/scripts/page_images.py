# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==13.0.0"]
# [tool.uv]
# exclude-newer = "2026-12-19T00:00:00Z"
# ///
"""Contact sheets, crops and pixel differences of exported LayOut pages. The one script of this skill with a
dependency: run it with `uv run`, which installs Pillow from the block above.

  page_images.py sheet FOLDER OUT [--cols N] [--pages A-B]     every page of an export on one image, numbered
  page_images.py crop PNG OUT --mm X0,Y0,X1,Y1 --dpi N [--zoom K]
                                                                a region given in paper millimetres, enlarged K times
  page_images.py diff A B [--mask-mm X0,Y0,X1,Y1 ...] [--dpi N] [--out F]
                                                                the regions that changed, in paper millimetres; A and B
                                                                are two PNGs, or two export folders paired by page number

Pages are found by the number LayOut puts in an export's file names (page_07_Name.png); page.png is a one-page export.
A difference shows where pixels changed. It cannot show that a page is unchanged: raster drawings render differently
on every export.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

MM_PER_INCH = 25.4
SHEET_WIDTH = 2400
THRESHOLD = 45
TILE_MM = 2.0
MIN_PIXELS = 25


class Failure(Exception):
    pass


def page_number(path):
    found = re.search(r"_(\d+)_", path.name)
    return int(found.group(1)) if found else 1


def pages_in(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise Failure("no folder at %s" % folder)
    found = sorted(folder.glob("*.png"), key=lambda path: (page_number(path), path.name))
    if not found:
        raise Failure("no PNG in %s" % folder)
    return found


def span(text, count):
    if not text:
        return 1, count
    first, _, last = text.partition("-")
    return int(first), int(last or first)


def numbers(text, size):
    values = [float(part) for part in text.split(",")]
    if len(values) != size:
        raise Failure("expected %d numbers separated by commas, got %r" % (size, text))
    return values


def sheet(folder, out, cols=4, pages=None):
    found = pages_in(folder)
    first, last = span(pages, page_number(found[-1]))
    chosen = [path for path in found if first <= page_number(path) <= last]
    if not chosen:
        raise Failure("no page between %d and %d in %s" % (first, last, folder))
    with Image.open(chosen[0]) as sample:
        aspect = sample.height / sample.width
    cell_width = SHEET_WIDTH // cols
    cell_height = int(cell_width * aspect) + 22
    rows = -(-len(chosen) // cols)
    canvas = Image.new("RGB", (cell_width * cols, cell_height * rows), (119, 119, 119))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    for index, path in enumerate(chosen):
        with Image.open(path) as page:
            thumb = page.convert("RGB").resize((cell_width - 6, cell_height - 28), Image.Resampling.LANCZOS)
        x, y = (index % cols) * cell_width, (index // cols) * cell_height
        canvas.paste(thumb, (x + 3, y + 3))
        draw.text((x + 4, y + cell_height - 22), "%d  %s" % (page_number(path), path.stem[:60]), fill=(255, 255, 255), font=font)
    canvas.save(out)
    return {"written": str(out), "pages": [page_number(path) for path in chosen], "size": list(canvas.size)}


def crop(png, out, box_mm, dpi, zoom=1.0):
    scale = dpi / MM_PER_INCH
    x0, y0, x1, y1 = box_mm
    with Image.open(png) as page:
        region = [int(round(value * scale)) for value in (x0, y0, x1, y1)]
        if region[2] <= region[0] or region[3] <= region[1]:
            raise Failure("the region %s is empty" % box_mm)
        if region[2] > page.width or region[3] > page.height:
            raise Failure("the region %s mm reaches past the page, %.1f x %.1f mm at %s dpi"
                          % (box_mm, page.width / scale, page.height / scale, dpi))
        piece = page.convert("RGB").crop(region)
    if zoom != 1:
        piece = piece.resize((int(piece.width * zoom), int(piece.height * zoom)), Image.Resampling.LANCZOS)
    piece.save(out)
    return {"written": str(out), "pixels": list(piece.size)}


def resolution(image, dpi):
    if dpi:
        return float(dpi)
    stored = image.info.get("dpi")
    if stored and stored[0]:
        return float(stored[0])
    raise Failure("the PNG does not say its resolution: pass --dpi, the dpi it was exported at")


def regions(first, second, masks_mm, dpi):
    """Changed regions in paper mm, grouped by tiles of TILE_MM: blurred grey levels that differ by more than THRESHOLD."""
    if first.size != second.size:
        raise Failure("the pages differ in size, %s against %s pixels: export both at one dpi" % (first.size, second.size))
    scale = dpi / MM_PER_INCH
    a = first.convert("L").filter(ImageFilter.GaussianBlur(2))
    b = second.convert("L").filter(ImageFilter.GaussianBlur(2))
    changed = ImageChops.difference(a, b).point(lambda value: 255 if value > THRESHOLD else 0)
    if masks_mm:
        draw = ImageDraw.Draw(changed)
        for x0, y0, x1, y1 in masks_mm:
            draw.rectangle([x0 * scale, y0 * scale, x1 * scale, y1 * scale], fill=0)
    tile = max(1, int(round(TILE_MM * scale)))
    columns, rows = -(-changed.width // tile), -(-changed.height // tile)
    padded = Image.new("L", (columns * tile, rows * tile), 0)
    padded.paste(changed, (0, 0))
    # Each tile's mean, times its area, is how many of its pixels changed.
    means = padded.resize((columns, rows), Image.Resampling.BOX).tobytes()
    counts = [value * tile * tile // 255 for value in means]
    seen = set()
    found = []
    for start in range(len(counts)):
        if not counts[start] or start in seen:
            continue
        stack, cells = [start], []
        seen.add(start)
        while stack:
            cell = stack.pop()
            cells.append(cell)
            row, column = divmod(cell, columns)
            for d_row in (-1, 0, 1):
                for d_column in (-1, 0, 1):
                    r, c = row + d_row, column + d_column
                    other = r * columns + c
                    if 0 <= r < rows and 0 <= c < columns and counts[other] and other not in seen:
                        seen.add(other)
                        stack.append(other)
        pixels = sum(counts[cell] for cell in cells)
        if pixels < MIN_PIXELS:
            continue
        cell_rows = [cell // columns for cell in cells]
        cell_columns = [cell % columns for cell in cells]
        box = [min(cell_columns) * tile / scale, min(cell_rows) * tile / scale,
               (max(cell_columns) + 1) * tile / scale, (max(cell_rows) + 1) * tile / scale]
        found.append({"mm": [round(value, 1) for value in box], "pixels": pixels})
    return sorted(found, key=lambda region: -region["pixels"])


def diff_pair(first_path, second_path, masks_mm, dpi, out=None):
    with Image.open(first_path) as first, Image.open(second_path) as second:
        used_dpi = resolution(second, dpi)
        found = regions(first, second, masks_mm, used_dpi)
        result = {"a": str(first_path), "b": str(second_path), "dpi": used_dpi, "regions": found}
        if out:
            marked = second.convert("RGB")
            draw = ImageDraw.Draw(marked)
            scale = used_dpi / MM_PER_INCH
            for region in found:
                x0, y0, x1, y1 = region["mm"]
                draw.rectangle([x0 * scale, y0 * scale, x1 * scale, y1 * scale], outline=(255, 0, 0), width=3)
            marked.save(out)
            result["written"] = str(out)
    return result


def diff(first, second, masks_mm, dpi, out=None):
    first, second = Path(first), Path(second)
    if first.is_dir() != second.is_dir():
        raise Failure("compare two PNGs or two folders, not one of each")
    if not first.is_dir():
        return diff_pair(first, second, masks_mm, dpi, out)
    if out:
        Path(out).mkdir(parents=False, exist_ok=False)
    a_pages = {page_number(path): path for path in pages_in(first)}
    b_pages = {page_number(path): path for path in pages_in(second)}
    report = {"only_in_a": sorted(set(a_pages) - set(b_pages)), "only_in_b": sorted(set(b_pages) - set(a_pages)), "pages": []}
    for number in sorted(set(a_pages) & set(b_pages)):
        marked = Path(out) / ("page_%02d.png" % number) if out else None
        found = diff_pair(a_pages[number], b_pages[number], masks_mm, dpi, marked)
        report["pages"].append({"page": number, "regions": found["regions"]})
    report["changed_pages"] = [entry["page"] for entry in report["pages"] if entry["regions"]]
    return report


def new_path(path):
    if Path(path).exists():
        raise Failure("%s already exists: choose another name, a file is never replaced" % path)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command")
    one = sub.add_parser("sheet")
    one.add_argument("folder")
    one.add_argument("out")
    one.add_argument("--cols", type=int, default=4)
    one.add_argument("--pages")
    one = sub.add_parser("crop")
    one.add_argument("png")
    one.add_argument("out")
    one.add_argument("--mm", required=True)
    one.add_argument("--dpi", type=float, required=True)
    one.add_argument("--zoom", type=float, default=1.0)
    one = sub.add_parser("diff")
    one.add_argument("a")
    one.add_argument("b")
    one.add_argument("--mask-mm", action="append", default=[])
    one.add_argument("--dpi", type=float)
    one.add_argument("--out")
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 1
    try:
        if args.command == "sheet":
            result = sheet(args.folder, new_path(args.out), args.cols, args.pages)
        elif args.command == "crop":
            result = crop(args.png, new_path(args.out), numbers(args.mm, 4), args.dpi, args.zoom)
        else:
            masks = [numbers(mask, 4) for mask in args.mask_mm]
            result = diff(args.a, args.b, masks, args.dpi, new_path(args.out) if args.out else None)
        print(json.dumps(result, ensure_ascii=False, indent=1))
    except (Failure, OSError, ValueError) as error:
        print("page_images: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
