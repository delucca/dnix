#!/usr/bin/env python3
"""Compose the specification layout_build takes: pages, plan and elevation viewports with chains of dimensions,
callouts, marks and tables, and a check for text that would leave the sheet.

As a library: build Page objects, add a Plan or an Elevation to each, and pass the pages to document().
As a command: sheets.py lint <spec.json> [--left MM] [--right MM] prints what would cross the frame; exit 1 if any.

Model coordinates are millimetres. Paper coordinates are millimetres from the top left corner of the page.
"""

import argparse
import json
import sys
from pathlib import Path

DARK, WHITE = [64, 64, 64], [255, 255, 255]
# Width of a character and height of a line of ordinary text, in millimetres per point of size: averages measured
# on exported sheets.
CHARACTER_MM_PER_PT = 0.178
LINE_MM_PER_PT = 0.43
# looking -> (axis the view is wide along, +1 when that axis grows to the right of the view, normal of the kept side)
LOOKING = {
    "west": ("y", 1, [-1, 0, 0]),
    "east": ("y", -1, [1, 0, 0]),
    "south": ("x", -1, [0, -1, 0]),
    "north": ("x", 1, [0, 1, 0]),
}


def title(x, y, name, scale=None, units=None, small=False, font=None, light_font=None, color=None):
    """The name of a drawing with its scale and units under it."""
    big, light, step = (10, 8, 4.4) if small else (14, 11, 6.2)
    lines = [{"text": name, "at": [x, y], "size_pt": big, "color": color or DARK, "bold": font is None}]
    if font:
        lines[0]["font"] = font
    row = y + step
    for line in (scale, units):
        if line:
            item = {"text": line, "at": [x, row], "size_pt": light, "color": color or DARK}
            if light_font:
                item["font"] = light_font
            lines.append(item)
            row += step * 0.76
    return lines


def note(x, y, text, color=None, size=6, bold=False):
    item = {"text": text, "at": [x, y], "size_pt": size, "bold": bold}
    if color:
        item["color"] = color
    return item


def table(x, y, columns, rows, row_mm=3.7, size=6):
    """A table whose rows grow with the line breaks written in their cells."""
    heights = [row_mm * max(str(cell).count("\n") + 1 for cell in row) for row in rows]
    return {"at_mm": [x, y], "columns_mm": columns, "row_mm": heights, "rows": rows, "size_pt": size}


class Page:
    def __init__(self, name, clear=True):
        self.spec = {"name": name, "clear": clear, "viewports": [], "images": [], "shapes": [], "tables": [],
                     "dimensions": [], "labels": [], "texts": []}

    def add(self, key, *items):
        for item in items:
            self.spec[key] += item if isinstance(item, list) else [item]
        return self


class Plan:
    """A plan viewport seen from above with model +y up, and what is drawn over it.

    The camera target of the scene lands on the centre of the frame, so "centre" is that target as (x, y).
    "rotate" is the quarter turn the viewport gets on the sheet: 0 keeps model +y up, 90 puts it to the right.
    A ceiling plan seen from below and mirrored lands in the same place as the plan seen from above.
    """

    def __init__(self, page, scene, frame, centre, scale=50, rotate=90, mirror=False, vid="p", z=0, render="raster",
                 background=False):
        if rotate not in (0, 90):
            raise ValueError("rotate must be 0 or 90")
        self.page, self.scale, self.rotate, self.vid, self.z, self.frame = page, scale, rotate, vid, z, frame
        self.cx, self.cy = frame[0] + frame[2] / 2.0, frame[1] + frame[3] / 2.0
        self.xc, self.yc = centre
        viewport = {"id": vid, "scene": scene, "frame_mm": frame, "scale": scale, "render": render, "rotate": rotate}
        if not background:
            viewport["background"] = False
        if mirror:
            viewport["mirror"] = True
        page.add("viewports", viewport)

    def paper(self, x, y):
        dx, dy = (x - self.xc) / self.scale, (y - self.yc) / self.scale
        return (self.cx + dy, self.cy + dx) if self.rotate == 90 else (self.cx + dx, self.cy - dy)

    def _chain(self, points, at, along_page_x):
        for start, end in zip(points, points[1:]):
            self.page.add("dimensions", {"viewport": self.vid, "from": start, "to": end,
                                         "at": [0, at] if along_page_x else [at, 0]})

    def along_x(self, xs, y, at):
        """A chain of dimensions between model x values at one y; "at" is where its line sits on the page."""
        self._chain([[x, y, self.z] for x in xs], at, self.rotate == 0)

    def along_y(self, ys, x, at):
        """A chain of dimensions between model y values at one x; "at" is where its line sits on the page."""
        self._chain([[x, y, self.z] for y in ys], at, self.rotate == 90)

    def callout(self, x, y, text, ax, ay, **extra):
        """A callout to a model point whose text starts, or ends when it is left of the point, at (ax, ay)."""
        px, py = self.paper(x, y)
        self.page.add("labels", {"viewport": self.vid, "target": [x, y, self.z], "offset_mm": [ax - px, ay - py],
                                 "text": text, "anchor_mm": [ax, ay], **extra})

    def text(self, x, y, text, size=6, bold=False, color=None, anchor="center", dx=0, dy=0):
        item = {"viewport": self.vid, "at": [x, y, self.z], "offset_mm": [dx, dy], "text": text, "size_pt": size,
                "bold": bold, "anchor": anchor}
        if color:
            item["color"] = color
        self.page.add("texts", item)

    def mark(self, x, y, code, color=None, radius=2.1):
        """A code in a circle, to tie a place on the drawing to a row of a table."""
        self.page.add("shapes", {"kind": "circle", "viewport": self.vid, "center": [x, y, self.z], "radius_mm": radius,
                                 "fill": WHITE, "color": color or DARK, "stroke_pt": 0.5})
        self.text(x, y, str(code), size=5.5, bold=True, color=color or DARK)

    def line(self, points, **style):
        self.page.add("shapes", {"kind": "line", "viewport": self.vid, "points": [[x, y, self.z] for x, y in points], **style})

    def area(self, points, **style):
        self.page.add("shapes", {"kind": "polygon", "viewport": self.vid, "points": [[x, y, self.z] for x, y in points], **style})


def elevation_scenes(views, base=None, style=None, tags_off=None, aspect=1.55, section_prefix="Plano "):
    """The argument of the scenes routine for a list of elevations and sections, and the facts Elevation needs.

    Each view: {"name", "looking": west|east|south|north, "plane": where the cut sits on the axis looked along,
    "h": (low, high) of the other horizontal axis, "z": (low, high)}.
    """
    scenes, meta = [], {}
    for view in views:
        axis, _, normal = LOOKING[view["looking"]]
        depth_axis = 1 if axis == "x" else 0
        low, high = view["h"]
        z0, z1 = view["z"]
        centre, zc = (low + high) / 2.0, (z0 + z1) / 2.0
        eye, target, point = [0, 0, zc], [0, 0, zc], [0, 0, 0]
        eye[1 - depth_axis] = target[1 - depth_axis] = centre
        # The camera stands on the side the section plane removes and looks at the side it keeps.
        eye[depth_axis] = view["plane"] - normal[depth_axis] * 40000
        target[depth_axis] = view["plane"] + normal[depth_axis] * 1000
        point[depth_axis] = view["plane"]
        scene = {"name": view["name"],
                 "section": {"name": section_prefix + view["name"], "point_mm": point, "normal": normal},
                 "camera": {"eye_mm": eye, "target_mm": target, "up": [0, 0, 1],
                            "height_mm": round(max(z1 - z0, (high - low) / aspect) * 1.12)}}
        for key, value in (("base", base), ("style", style), ("tags_off", tags_off)):
            if value:
                scene[key] = value
        scenes.append(scene)
        meta[view["name"]] = {"looking": view["looking"], "plane": view["plane"], "h": [low, high], "z": [z0, z1],
                              "centre": centre, "zc": zc}
    return {"scenes": scenes}, meta


class Elevation:
    """An elevation or section viewport made by elevation_scenes, with chains of widths and heights around it."""

    def __init__(self, page, vid, scene, meta, cx, cy, scale=25, margin=1.5, render="raster", background=False):
        info = meta[scene]
        self.page, self.vid, self.scale, self.cx, self.cy = page, vid, scale, cx, cy
        self.axis, self.sign, normal = LOOKING[info["looking"]]
        self.h0, self.h1 = info["h"]
        self.z0, self.z1 = info["z"]
        self.hc, self.zc = info["centre"], info["zc"]
        # Any depth on the kept side of the section plane: a parallel view ignores it.
        self.depth = info["plane"] + 1000 * normal[1 if self.axis == "x" else 0]
        width = (self.h1 - self.h0) / scale + 2 * margin
        height = (self.z1 - self.z0) / scale + 2 * margin
        self.frame = [cx - width / 2, cy - height / 2, width, height]
        self.left, self.right = self.frame[0], self.frame[0] + width
        self.top, self.bottom = self.frame[1], self.frame[1] + height
        viewport = {"id": vid, "scene": scene, "frame_mm": self.frame, "scale": scale, "render": render}
        if not background:
            viewport["background"] = False
        page.add("viewports", viewport)

    def px(self, h):
        return self.cx + self.sign * (h - self.hc) / self.scale

    def py(self, z):
        return self.cy - (z - self.zc) / self.scale

    def point(self, h, z):
        return [self.depth, h, z] if self.axis == "y" else [h, self.depth, z]

    def widths(self, hs, row, z=None):
        """A chain of horizontal dimensions; "row" is the page y of its line."""
        z = self.z0 if z is None else z
        for start, end in zip(hs, hs[1:]):
            self.page.add("dimensions", {"viewport": self.vid, "from": self.point(start, z), "to": self.point(end, z),
                                         "at": [0, row]})

    def heights(self, zs, column, h=None):
        """A chain of vertical dimensions; "column" is the page x of its line."""
        h = self.h0 if h is None else h
        for start, end in zip(zs, zs[1:]):
            self.page.add("dimensions", {"viewport": self.vid, "from": self.point(h, start), "to": self.point(h, end),
                                         "at": [column, 0]})

    def callout(self, h, z, text, ax, ay, **extra):
        """A callout whose text starts, or ends when it is left of the target, at (ax, ay) on the page."""
        self.page.add("labels", {"viewport": self.vid, "target": self.point(h, z),
                                 "offset_mm": [ax - self.px(h), ay - self.py(z)], "text": text, "anchor_mm": [ax, ay],
                                 **extra})


def document(output, pages, template=None, paper_mm=None, defaults=None, viewports_below=None, model=None):
    """The whole argument of layout_build."""
    spec = {"output": output, "pages": [page.spec if isinstance(page, Page) else page for page in pages]}
    for key, value in (("template", template), ("paper_mm", paper_mm), ("defaults", defaults),
                       ("viewports_below", viewports_below), ("model", model)):
        if value:
            spec[key] = value
    return spec


def _widest(text, size):
    return max(len(line) for line in str(text).split("\n")) * size * CHARACTER_MM_PER_PT


def lint(page, left=17.5, right=289.5, bottom=196.0, default_size=6):
    """What would cross the frame of the sheet or overflow a table cell. Sizes are estimates: look at the export too."""
    found = []
    name = page.get("name", "?")
    for label in page.get("labels", []):
        if "anchor_mm" not in label:
            continue
        width = _widest(label["text"], label.get("size_pt", default_size)) + 1.5
        x = label["anchor_mm"][0]
        to_left = label.get("side", "left" if label["offset_mm"][0] < 0 else "right") == "left"
        edge = x - width if to_left else x + width
        if edge < left or edge > right:
            found.append(f"{name}: callout {str(label['text']).splitlines()[0]!r} reaches x = {edge:.0f} mm")
    for text in page.get("texts", []):
        at = text.get("at") or text.get("at_mm")
        if at and len(at) == 2 and text.get("anchor", "top_left") == "top_left":
            size = text.get("size_pt", default_size)
            edge = at[0] + _widest(text["text"], size)
            if edge > right:
                found.append(f"{name}: text {str(text['text'])[:40]!r} reaches x = {edge:.0f} mm")
            foot = at[1] + (str(text["text"]).count("\n") + 1) * size * LINE_MM_PER_PT
            if foot > bottom:
                found.append(f"{name}: text {str(text['text'])[:40]!r} reaches y = {foot:.0f} mm")
    for item in page.get("tables", []):
        if item["at_mm"][0] + sum(item["columns_mm"]) > right:
            found.append(f"{name}: a table reaches x = {item['at_mm'][0] + sum(item['columns_mm']):.0f} mm")
        for row in item["rows"]:
            for cell, width in zip(row, item["columns_mm"]):
                need = _widest(cell, item.get("size_pt", default_size))
                if need > width - 1.2:
                    found.append(f"{name}: table cell {str(cell)[:36]!r} needs {need:.0f} mm, its column has {width:g}")
    return found


def main(argv=None):
    cli = argparse.ArgumentParser(description="Check a layout_build specification for text that leaves the sheet")
    commands = cli.add_subparsers(dest="command", required=True)
    check = commands.add_parser("lint", help="list callouts, texts and table cells that would not fit")
    check.add_argument("spec", help="JSON file with the argument of layout_build")
    check.add_argument("--left", type=float, default=17.5, help="left limit in mm (default: 17.5)")
    check.add_argument("--right", type=float, default=289.5, help="right limit in mm (default: 289.5, A4 landscape)")
    check.add_argument("--bottom", type=float, default=196.0, help="lower limit in mm (default: 196, A4 landscape)")
    options = cli.parse_args(argv)
    try:
        spec = json.loads(Path(options.spec).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"sheets: cannot read {options.spec}: {exc}", file=sys.stderr)
        return 2
    found = [line for page in spec.get("pages", []) for line in lint(page, options.left, options.right, options.bottom)]
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
