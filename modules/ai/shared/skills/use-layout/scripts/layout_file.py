#!/usr/bin/env python3
"""Read a LayOut .layout file as the zip it is, with neither SketchUp nor LayOut running. Writes nothing but --out.

  layout_file.py pages FILE                  pages in order: name, id, what each holds, which stored model it reads
  layout_file.py refs FILE                   the models stored in the file: paths, sizes, the pages that read them
  layout_file.py entities FILE --page N [--kind K]
                                             every entity of page N (from 1, or "shared"): kind, layer, frame in mm,
                                             text, font, colours, a dimension's text, points and length, a viewport's
                                             scene, turn and modified flags
  layout_file.py diff A B [--page N]         pages added, removed, renamed or moved, and per page the entities that
                                             differ once ids and float noise are set aside

Every command takes --out FILE: the JSON goes to that new UTF-8 file instead of standard output.
Entities are listed in the file's order, which is the order layout_inspect gives them; "i" is the same address.
The file stores positions in inches from the top left of the page, colours as 0xAABBGGRR and text as RTF.
Python 3.8 or newer, standard library only.
"""

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

NS = "http://sketchup.google.com/schemas/layout/1.0/"
LD = "{%slayoutdocument}" % NS
E = "{%sentities}" % NS
R = "{%sreferences}" % NS
L = "{%slayout}" % NS
DP = "{http://sketchup.google.com/schemas/1.0/documentproperties}"
MM = 25.4
KINDS = {
    "rtfText": "FormattedText",
    "path": "Path",
    "ellipse": "Ellipse",
    "rectangle": "Rectangle",
    "linearDimension": "LinearDimension",
    "angularDimension": "AngularDimension",
    "table": "Table",
    "skpModelRef": "SketchUpModel",
    "group": "Group",
    "image": "Image",
    "label": "Label",
}
FLAGS = ("camera", "style", "effects", "tags")
UNIT_MM = (1000.0, 10.0, 1.0)
NOISE_KEYS = {"id", L + "ref", R + "id", "internalTarget", "externalTarget"}


class Failure(Exception):
    pass


def local(tag):
    return tag.rsplit("}", 1)[-1]


def mm(value):
    return round(float(value) * MM, 2)


def colour(value):
    """0xAABBGGRR, as LayOut stores it, to [r, g, b, a]."""
    if value is None:
        return None
    number = int(value) & 0xFFFFFFFF
    return [number & 255, (number >> 8) & 255, (number >> 16) & 255, (number >> 24) & 255]


def affine(element):
    found = element.find(E + "affineTransform")
    if found is None:
        return None
    return [float(found.get(key, default)) for key, default in
            (("m11", 1), ("m12", 0), ("m21", 0), ("m22", 1), ("tx", 0), ("ty", 0))]


def box(points):
    if not points:
        return None
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def rectangle_corners(base):
    """The four corners of a rectangleBase, in page inches: x' = m11 x + m12 y + tx, y' = m21 x + m22 y + ty."""
    x, y, width, height = (float(base.get(key, 0)) for key in ("x", "y", "width", "height"))
    corners = [(x, y), (x + width, y), (x, y + height), (x + width, y + height)]
    matrix = affine(base)
    if matrix:
        m11, m12, m21, m22, tx, ty = matrix
        corners = [(m11 * px + m12 * py + tx, m21 * px + m22 * py + ty) for px, py in corners]
    return corners


def path_points(element):
    found = element.find(E + "points2f")
    if found is None or not (found.text or "").strip():
        return []
    values = [float(part) for part in found.text.split(",")]
    return list(zip(values[0::2], values[1::2]))


def frame_mm(bounds):
    if bounds is None:
        return None
    x0, y0, x1, y1 = bounds
    return [mm(x0), mm(y0), mm(x1 - x0), mm(y1 - y0)]


def union(*bounds):
    present = [found for found in bounds if found]
    if not present:
        return None
    return [min(b[0] for b in present), min(b[1] for b in present), max(b[2] for b in present), max(b[3] for b in present)]


def intersection(first, second):
    x0, y0 = max(first[0], second[0]), max(first[1], second[1])
    x1, y1 = min(first[2], second[2]), min(first[3], second[3])
    return [x0, y0, max(x0, x1), max(y0, y1)]


def bounds_of(element):
    """Page bounds in inches, as LayOut's own bounds report them: a clipped viewport ends at its clip."""
    tag = local(element.tag)
    if tag in ("ellipse", "rectangle", "table"):
        base = element.find(E + "rectangleBase")
        return box(rectangle_corners(base)) if base is not None else None
    if tag in ("rtfText", "image", "skpModelRef", "label"):
        placed = element.find(E + "placedFileReference")
        base = placed.find(E + "rectangleBase") if placed is not None else None
        if base is None:
            return generic_bounds(element)
        found = box(rectangle_corners(base))
        clip = placed.find(E + "clipMask")
        if clip is not None:
            clip_base = clip.find(".//" + E + "rectangleBase")
            if clip_base is not None:
                found = intersection(found, box(rectangle_corners(clip_base)))
        return found
    if tag == "path":
        return box(path_points(element))
    if tag == "linearDimension":
        # LayOut's bounds of a dimension hold its connection points and its lines, not its text.
        points = [(float(found.get("x")), float(found.get("y"))) for found in
                  (element.find(LD + "startConnectionPoint"), element.find(LD + "endConnectionPoint")) if found is not None]
        for part in ("extensionLine1", "extensionLine2", "dimensionLine"):
            line = element.find(E + part)
            points.extend(path_points(line) if line is not None else [])
        return box(points)
    if tag == "group":
        return union(*(bounds_of(member) for member in element if local(member.tag) in KINDS))
    return generic_bounds(element)


def generic_bounds(element):
    points = []
    for found in element.iter(E + "rectangleBase"):
        points.extend(rectangle_corners(found))
    for found in element.iter(E + "points2f"):
        points.extend(path_points_of(found))
    return box(points)


def path_points_of(points2f):
    values = [float(part) for part in (points2f.text or "").split(",") if part.strip()]
    return list(zip(values[0::2], values[1::2]))


def turn(matrix):
    """Clockwise rotation on the sheet, and whether the entity is flipped left to right before it."""
    m11, m12, m21, m22 = matrix[:4]
    mirrored = m11 * m22 - m12 * m21 < 0
    angle = math.atan2(-m21, -m11) if mirrored else math.atan2(m21, m11)
    degrees = round(math.degrees(angle), 1) % 360
    return (0.0 if degrees == 0 else degrees), mirrored


DESTINATIONS = {"fonttbl", "colortbl", "stylesheet", "info", "generator", "pict", "header", "footer", "pntext", "listtext"}
TOKEN = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}]+)")


def rtf_fonts(rtf):
    table = re.search(r"\{\\fonttbl(.*?)\}\s*(?:\{\\colortbl|\{\\\*|\\)", rtf, re.S)
    found = {}
    for number, name in re.findall(r"\{\\f(\d+)(?:\\[a-zA-Z]+-?\d*)*\s?([^;{}]*);\}", table.group(1) if table else rtf):
        found[number] = name.strip()
    return found


def rtf_colours(rtf):
    table = re.search(r"\{\\colortbl\s*;?(.*?)\}", rtf, re.S)
    if not table:
        return []
    return [[int(r), int(g), int(b)] for r, g, b in re.findall(r"\\red(\d+)\\green(\d+)\\blue(\d+)", table.group(1))]


def rtf(text):
    """Plain text and its look: fonts, sizes in points, bold, and the colours it uses."""
    fonts = rtf_fonts(text)
    colours = rtf_colours(text)
    codepage = "cp%s" % (re.search(r"\\ansicpg(\d+)", text).group(1) if re.search(r"\\ansicpg(\d+)", text) else "1252")
    out = []
    used_fonts, sizes, used_colours = [], [], []
    bold = False
    depth = 0
    skip_depth = None
    fresh_group = False
    unicode_skip = 1
    pending = 0
    raw = bytearray()

    def flush():
        if raw:
            out.append(bytes(raw).decode(codepage, errors="replace"))
            raw.clear()

    for word, number, hexed, symbol, brace, plain in TOKEN.findall(text):
        if brace:
            flush()
            if brace == "{":
                depth += 1
                fresh_group = True
            else:
                if skip_depth is not None and depth == skip_depth:
                    skip_depth = None
                depth -= 1
            continue
        starts_group, fresh_group = fresh_group, False
        if skip_depth is not None:
            continue
        if symbol == "*" and starts_group:
            skip_depth = depth
            continue
        if word in DESTINATIONS and starts_group:
            skip_depth = depth
            continue
        if pending:
            # The characters after \uN stand in for readers without Unicode.
            if hexed or plain:
                if plain:
                    taken = plain[:pending]
                    pending -= len(taken)
                    plain = plain[len(taken):]
                    if not plain:
                        continue
                else:
                    pending -= 1
                    continue
        if hexed:
            raw.extend(bytes([int(hexed, 16)]))
            continue
        flush()
        if word:
            value = int(number) if number else None
            if word in ("par", "line"):
                out.append("\n")
            elif word == "tab":
                out.append("\t")
            elif word == "u" and value is not None:
                out.append(chr(value + 65536 if value < 0 else value))
                pending = unicode_skip
            elif word == "uc" and value is not None:
                unicode_skip = value
            elif word == "f" and value is not None:
                name = fonts.get(str(value))
                if name and name not in used_fonts:
                    used_fonts.append(name)
            elif word == "fs" and value is not None:
                if value / 2 not in sizes:
                    sizes.append(value / 2)
            elif word == "b":
                bold = bold or value != 0
            elif word == "cf" and value:
                if 0 < value <= len(colours) and colours[value - 1] not in used_colours:
                    used_colours.append(colours[value - 1])
        elif symbol:
            out.append({"~": "\u00a0", "-": "", "_": "-"}.get(symbol, symbol))
        elif plain:
            out.append(plain.replace("\r", "").replace("\n", ""))
    flush()
    words = "".join(out).strip("\n")
    return {"text": words, "fonts": used_fonts, "sizes_pt": sorted(sizes), "bold": bold, "colours": used_colours}


class Document:
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.is_file():
            raise Failure("no file at %s" % path)
        try:
            self.zip = zipfile.ZipFile(str(self.path))
        except zipfile.BadZipFile:
            raise Failure("%s is not a zip: a .layout file starts with PK, this one does not" % path)
        names = set(self.zip.namelist())
        for needed in ("document.xml", "references.xml"):
            if needed not in names:
                raise Failure("%s has no %s: not a LayOut document" % (path, needed))
        self.names = names
        self.document = self.xml("document.xml")
        self.references = self.xml("references.xml")
        self.layers = {}
        for definition in self.document.iter(LD + "layerDefinition"):
            if definition.get("name") is not None:
                self.layers[definition.get("id")] = {
                    "name": definition.get("name"),
                    "shared": definition.get("shared") == "1",
                    "locked": definition.get("locked") == "1",
                }
        self.files = {}
        for reference in self.references:
            self.files[reference.get(R + "id")] = reference
        self.pages = []
        for number, ref in enumerate(self.document.iter(LD + "pageRef"), 1):
            target = self.files.get(ref.get(R + "id"))
            entry = target.get("internalTarget") if target is not None else "pages/page%s.xml" % ref.get(R + "id")[2:]
            self.pages.append({"number": number, "name": ref.get("name"), "id": ref.get(R + "id"), "entry": entry,
                               "modified": target.get("modificationDate") if target is not None else None})
        self._page_xml = {}

    def xml(self, name):
        with self.zip.open(name) as handle:
            return ET.parse(handle).getroot()

    def page_root(self, page):
        if page["entry"] not in self._page_xml:
            if page["entry"] not in self.names:
                raise Failure("page %s (%s) points at %s, which the file does not hold" % (page["number"], page["name"], page["entry"]))
            self._page_xml[page["entry"]] = self.xml(page["entry"])
        return self._page_xml[page["entry"]]

    def find_page(self, value):
        if str(value) == "shared":
            return None
        try:
            number = int(value)
        except ValueError:
            named = [page for page in self.pages if page["name"] == value]
            if len(named) != 1:
                raise Failure("%d pages are named %r" % (len(named), value))
            return named[0]
        if not 1 <= number <= len(self.pages):
            raise Failure("the document has %d pages, not %d" % (len(self.pages), number))
        return self.pages[number - 1]

    def holder(self, page):
        """The element holding the entity list and layer instances of a page, or of the shared layers."""
        root = self.document if page is None else self.page_root(page)
        for manager in root.iter():
            if local(manager.tag) == "layerEntityManager":
                return manager
        raise Failure("no entity list for %s" % ("the shared layers" if page is None else "page %s" % page["number"]))

    def top_entities(self, page):
        manager = self.holder(page)
        for child in manager:
            if local(child.tag) == "entityList":
                return [element for element in child if local(element.tag) != "entity"]
        return []

    def layer_of_ids(self, page):
        found = {}
        manager = self.holder(page)
        for instance in manager.iter(LD + "layerInstance"):
            definition = instance.find(LD + "layerDefinition")
            layer = self.layers.get(definition.get(L + "ref")) if definition is not None else None
            listed = instance.find(LD + "entityList")
            if layer is None or listed is None:
                continue
            for item in listed:
                found[item.get(L + "ref")] = layer["name"]
        return found

    def model_of(self, element):
        reference = element.find(R + "skpFileReference")
        target = self.files.get(reference.get(R + "id")) if reference is not None else None
        return target.get("internalTarget") if target is not None else None

    def entities(self, page):
        layers = self.layer_of_ids(page)
        listed = []
        for i, element in enumerate(self.top_entities(page)):
            record = self.describe(element, i, layers)
            if local(element.tag) == "group":
                members = [member for member in element if local(member.tag) in KINDS]
                record["members"] = [self.describe(member, [i, j], layers) for j, member in enumerate(members)]
                record["layer"] = next((member["layer"] for member in record["members"] if member["layer"]), None)
            listed.append(record)
        return listed

    def describe(self, element, address, layers):
        tag = local(element.tag)
        record = {"i": address, "kind": KINDS.get(tag, tag), "layer": layers.get(element.get("id")),
                  "frame_mm": frame_mm(bounds_of(element))}
        graphic = element.find(".//" + E + "graphicEntity")
        if tag in ("path", "ellipse", "rectangle") and graphic is not None:
            if graphic.get("shouldStroke") != "0" and graphic.get("strokeColor") is not None:
                record["stroke"] = colour(graphic.get("strokeColor"))
                record["stroke_pt"] = float(graphic.get("strokeWidth", 1))
            if graphic.get("shouldFill") != "0" and graphic.get("fillColor") is not None:
                record["fill"] = colour(graphic.get("fillColor"))
        if tag == "rtfText":
            body = element.find(E + "rtfTextRep")
            record.update(rtf(body.text or "") if body is not None else {"text": ""})
        elif tag == "linearDimension":
            record.update(self.dimension(element))
        elif tag == "skpModelRef":
            record["scene"] = element.get("defaultPageName")
            base = element.find(E + "placedFileReference/" + E + "rectangleBase")
            matrix = affine(base) if base is not None else None
            record["rotation"], record["mirrored"] = turn(matrix) if matrix else (0.0, False)
            record["modified"] = [flag for flag in FLAGS if element.get(flag + "Modified") == "1"]
            record["model"] = self.model_of(element)
            clip = element.find(E + "placedFileReference/" + E + "clipMask")
            clip_base = clip.find(".//" + E + "rectangleBase") if clip is not None else None
            record["clip_mm"] = frame_mm(box(rectangle_corners(clip_base))) if clip_base is not None else None
            record["background"] = element.get("displayBackground") != "0"
        elif tag == "table":
            record.update(self.table(element))
        return record

    def dimension(self, element):
        start, end = element.find(LD + "startConnectionPoint"), element.find(LD + "endConnectionPoint")
        line = element.find(E + "dimensionLine")
        extent = path_points(line) if line is not None else []
        points = []
        if start is not None and end is not None and len(extent) >= 2:
            points = [[mm(start.get("x")), mm(start.get("y"))], [mm(end.get("x")), mm(end.get("y"))],
                      [mm(extent[0][0]), mm(extent[0][1])], [mm(extent[-1][0]), mm(extent[-1][1])]]
        scale = float(element.get("scale", 0) or 0)
        words = element.get("dimensionString")
        automatic = element.get("autoScale") == "1"
        found = {"text": words, "points_mm": points, "scale": scale, "auto_scale": automatic}
        # With auto scale LayOut takes the scale from what the dimension is connected to, and the stored one can read 1.
        if points and scale > 0 and not automatic:
            length = math.hypot(points[3][0] - points[2][0], points[3][1] - points[2][1]) / scale
            found["length_mm"] = round(length, 1)
            if words and words != "<>" and disagrees(words, length):
                found["disagrees"] = True
        return found

    def table(self, element):
        rows, columns = int(element.get("rowCount", 0)), int(element.get("columnCount", 0))
        cells = []
        for row in range(rows):
            line = []
            for column in range(columns):
                cell = element.find(E + "cell_%d" % (row * columns + column))
                body = cell.find(".//" + E + "rtfTextRep") if cell is not None else None
                line.append(rtf(body.text or "")["text"] if body is not None else None)
            cells.append(line)
        return {"rows": rows, "columns": columns,
                "columns_mm": [mm(element.get("width_%d" % c, 0)) for c in range(columns)],
                "rows_mm": [mm(element.get("height_%d" % r, 0)) for r in range(rows)], "cells": cells}

    def page_models(self, page):
        found = []
        for element in self.page_root(page).iter(E + "skpModelRef"):
            model = self.model_of(element)
            if model and model not in found:
                found.append(model)
        return found


def disagrees(text, length_mm):
    """True when the number in the text is the length in none of m, cm and mm, at its precision with 1 mm to spare."""
    match = re.search(r"-?\d+(?:[.,]\d+)?", text or "")
    if not match:
        return False
    digits = match.group(0)
    decimals = len(re.split(r"[.,]", digits)[1]) if re.search(r"[.,]", digits) else 0
    value = float(digits.replace(",", "."))
    return not any(abs(value - length_mm / per) <= 0.5 * 10 ** -decimals + 1.0 / per for per in UNIT_MM)


def pages(document):
    properties = document.xml("documentProperties.xml") if "documentProperties.xml" in document.names else None
    generator = properties.find(DP + "generator") if properties is not None else None
    info = document.document.find(LD + "pageInfo")
    listed = []
    for page in document.pages:
        holds = Counter(KINDS.get(local(element.tag), local(element.tag)) for element in document.top_entities(page))
        listed.append(dict(page, holds=dict(sorted(holds.items())), models=document.page_models(page)))
    return {
        "file": str(document.path),
        "written_by": generator.get("version") if generator is not None else None,
        "paper_mm": [mm(info.get("width")), mm(info.get("height"))] if info is not None else None,
        "layers": list(document.layers.values()),
        "auto_text": [item.get("name") for item in document.document.iter(LD + "autoTextDefinition")],
        "shared": dict(Counter(KINDS.get(local(element.tag), local(element.tag)) for element in document.top_entities(None))),
        "pages": listed,
    }


def refs(document):
    readers = {}
    for page in document.pages:
        for model in document.page_models(page):
            readers.setdefault(model, []).append(page["number"])
    models = []
    for reference in document.references.iter(R + "skpFileReference"):
        stored = reference.get("internalTarget")
        if stored is None:
            continue
        size = document.zip.getinfo(stored).file_size if stored in document.names else None
        models.append({"id": reference.get(R + "id"), "stored": stored, "bytes": size,
                       "linked_to": reference.get("externalTarget"), "modified": reference.get("modificationDate"),
                       "pages": readers.get(stored, [])})
    return {"file": str(document.path), "bytes": document.path.stat().st_size, "models": models}


def entities(document, page_value, kind=None):
    page = document.find_page(page_value)
    listed = document.entities(page)
    if kind:
        flat = []
        for record in listed:
            if record["kind"] == kind:
                flat.append(record)
            flat.extend(member for member in record.get("members", []) if member["kind"] == kind)
        listed = flat
    return {"file": str(document.path), "page": page["number"] if page else "shared",
            "name": page["name"] if page else None, "entities": listed}


def canonical(element):
    """An entity with ids, dates and stored file names set aside, numbers at five significant digits, text decoded."""
    tag = local(element.tag)
    if tag == "rtfTextRep":
        look = rtf(element.text or "")
        return [tag, look["text"], look["fonts"], look["sizes_pt"], look["bold"], look["colours"]]
    attributes = sorted((local(key), number(value)) for key, value in element.attrib.items()
                        if key not in NOISE_KEYS and not key.endswith("Time") and not key.endswith("Date"))
    text = (element.text or "").strip()
    if text and re.fullmatch(r"[-0-9.,eE+\s]+", text):
        text = [number(part) for part in text.split(",")]
    return [tag, attributes, text, [canonical(child) for child in element]]


def number(value):
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        # Colours are whole numbers whose low digits hold the red channel: never round them.
        return int(value)
    try:
        found = float(value)
    except (TypeError, ValueError):
        return value
    if abs(found) < 1e-6:
        return 0.0
    return float("%.5g" % found)


def close(first, second):
    if isinstance(first, float) and isinstance(second, float):
        return math.isclose(first, second, rel_tol=2e-4, abs_tol=1e-5)
    if isinstance(first, list) and isinstance(second, list):
        return len(first) == len(second) and all(close(a, b) for a, b in zip(first, second))
    if isinstance(first, tuple) and isinstance(second, tuple):
        return len(first) == len(second) and all(close(a, b) for a, b in zip(first, second))
    return first == second


def differences(first, second, where=""):
    """What differs between two canonical entities, as "path@attribute: before -> after" lines."""
    if first[0] == "rtfTextRep" or second[0] == "rtfTextRep":
        names = ("text", "fonts", "sizes_pt", "bold", "colours")
        return ["%s/text %s: %r -> %r" % (where, name, a, b) for name, a, b in zip(names, first[1:], second[1:]) if not close(a, b)]
    tag = first[0]
    before, after = dict(first[1]), dict(second[1])
    here = "%s/%s" % (where, before.get("key", tag) if tag == "entry" else tag)
    found = ["%s@%s: %r -> %r" % (here, name, before.get(name), after.get(name))
             for name in sorted(set(before) | set(after)) if not close(before.get(name), after.get(name))]
    if not close(first[2], second[2]):
        found.append("%s: %r -> %r" % (here, first[2], second[2]))
    if len(first[3]) != len(second[3]):
        found.append("%s: %d parts -> %d" % (here, len(first[3]), len(second[3])))
    else:
        for a, b in zip(first[3], second[3]):
            if a[0] == b[0]:
                found.extend(differences(a, b, here))
            else:
                found.append("%s: %s -> %s" % (here, a[0], b[0]))
    return found


def short(record):
    found = {key: record[key] for key in ("i", "kind", "layer", "frame_mm") if key in record}
    for key in ("text", "scene", "length_mm", "stroke", "fill"):
        if record.get(key) not in (None, "", []):
            found[key] = record[key][:80] if isinstance(record[key], str) else record[key]
    return found


def compare_entities(first, first_page, second, second_page):
    a_elements = first.top_entities(first_page)
    b_elements = second.top_entities(second_page)
    a_records = first.entities(first_page)
    b_records = second.entities(second_page)
    a_keys = [canonical(element) for element in a_elements]
    b_keys = [canonical(element) for element in b_elements]
    pool = {}
    for index, key in enumerate(b_keys):
        pool.setdefault(json.dumps(key), []).append(index)
    left, taken = [], set()
    for index, key in enumerate(a_keys):
        matches = pool.get(json.dumps(key))
        if matches:
            taken.add(matches.pop(0))
        else:
            left.append(index)
    right = [index for index in range(len(b_keys)) if index not in taken]
    removed = []
    for index in left:
        twin = next((other for other in right if close(a_keys[index], b_keys[other])), None)
        if twin is None:
            removed.append(index)
        else:
            right.remove(twin)
    # An entity of the same kind in the same place, or with the same words, was changed rather than replaced.
    changed = []
    for rule in ("place", "words"):
        for index in list(removed):
            first = a_records[index]
            for other in right:
                second = b_records[other]
                if first["kind"] != second["kind"]:
                    continue
                if rule == "place":
                    paired = first["frame_mm"] and second["frame_mm"] and all(
                        abs(a - b) <= 0.5 for a, b in zip(first["frame_mm"], second["frame_mm"]))
                else:
                    paired = bool(first.get("text")) and first.get("text") == second.get("text")
                if paired:
                    changed.append({"a": short(first), "b_i": second["i"],
                                    "what": differences(a_keys[index], b_keys[other])[:12]})
                    removed.remove(index)
                    right.remove(other)
                    break
    return {"removed": [short(a_records[index]) for index in removed],
            "added": [short(b_records[index]) for index in right],
            "changed": changed,
            "same": len(a_keys) - len(removed) - len(changed)}


def diff(first, second, page_value=None):
    report = {"a": str(first.path), "b": str(second.path)}
    if page_value is None:
        a_info, b_info = first.document.find(LD + "pageInfo"), second.document.find(LD + "pageInfo")
        a_paper = [mm(a_info.get("width")), mm(a_info.get("height"))]
        b_paper = [mm(b_info.get("width")), mm(b_info.get("height"))]
        if a_paper != b_paper:
            report["paper_mm"] = [a_paper, b_paper]
        a_layers = [layer["name"] for layer in first.layers.values()]
        b_layers = [layer["name"] for layer in second.layers.values()]
        report["layers_added"] = [name for name in b_layers if name not in a_layers]
        report["layers_removed"] = [name for name in a_layers if name not in b_layers]
    pairs = []
    unmatched_b = list(second.pages)
    a_pages = first.pages
    if page_value is not None:
        page = first.find_page(page_value)
        if page is None:
            raise Failure("diff --page takes a page number or name")
        a_pages = [page]
    removed_pages = []
    for page in a_pages:
        twin = next((other for other in unmatched_b if other["id"] == page["id"]), None)
        if twin is None:
            twin = next((other for other in unmatched_b if other["name"] == page["name"]), None)
        if twin is None:
            removed_pages.append({"number": page["number"], "name": page["name"]})
            continue
        unmatched_b.remove(twin)
        pairs.append((page, twin))
    report["pages_removed"] = removed_pages
    if page_value is None:
        report["pages_added"] = [{"number": page["number"], "name": page["name"]} for page in unmatched_b]
    report["pages_renamed"] = [{"number": b["number"], "from": a["name"], "to": b["name"]} for a, b in pairs if a["name"] != b["name"]]
    report["pages_moved"] = [{"name": b["name"], "from": a["number"], "to": b["number"]} for a, b in pairs if a["number"] != b["number"]]
    changed = []
    for a, b in pairs:
        found = compare_entities(first, a, second, b)
        if found["removed"] or found["added"] or found["changed"]:
            changed.append(dict({"page": b["number"], "name": b["name"]}, **found))
    if page_value is None:
        found = compare_entities(first, None, second, None)
        if found["removed"] or found["added"] or found["changed"]:
            changed.append(dict({"page": "shared"}, **found))
    report["unchanged_pages"] = len(pairs) - len([entry for entry in changed if entry["page"] != "shared"])
    report["changed"] = changed
    return report


def write(result, out):
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if out:
        target = Path(out)
        if target.exists():
            raise Failure("%s already exists: choose another name, a file is never replaced" % out)
        with open(str(target), "x", encoding="utf-8") as handle:
            handle.write(text)
        return json.dumps({"written": str(target), "bytes": target.stat().st_size})
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command")
    for name in ("pages", "refs"):
        one = sub.add_parser(name)
        one.add_argument("file")
        one.add_argument("--out")
    one = sub.add_parser("entities")
    one.add_argument("file")
    one.add_argument("--page", required=True)
    one.add_argument("--kind")
    one.add_argument("--out")
    one = sub.add_parser("diff")
    one.add_argument("a")
    one.add_argument("b")
    one.add_argument("--page")
    one.add_argument("--out")
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 1
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "pages":
            result = pages(Document(args.file))
        elif args.command == "refs":
            result = refs(Document(args.file))
        elif args.command == "entities":
            result = entities(Document(args.file), args.page, args.kind)
        else:
            result = diff(Document(args.a), Document(args.b), args.page)
        print(write(result, args.out))
    except (Failure, ET.ParseError, KeyError, OSError) as error:
        print("layout_file: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
