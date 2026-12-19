#!/usr/bin/env python3
"""Tests for scripts/layout_file.py on a small .layout built here, with invented names, the way LayOut lays one out."""

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
COMMON = (Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]).resolve()
SCRIPT = COMMON / "skills/use-layout/scripts/layout_file.py"

NS = 'xmlns:l="http://sketchup.google.com/schemas/layout/1.0/layout" ' \
     'xmlns:ld="http://sketchup.google.com/schemas/layout/1.0/layoutdocument" ' \
     'xmlns:r="http://sketchup.google.com/schemas/layout/1.0/references" ' \
     'xmlns:e="http://sketchup.google.com/schemas/layout/1.0/entities"'
GREEN_ABGR = (0xFF << 24) | (60 << 16) | (150 << 8) | 30
GREY_ABGR = (0xFF << 24) | (64 << 16) | (64 << 8) | 64
RTF = r"{\rtf1\ansi\ansicpg1252\deff0{\fonttbl{\f0\fnil\fcharset0 Arial;}{\f1\fnil Verdana;}}" \
      r"{\colortbl ;\red200\green40\blue40;}{\*\generator Riched20 10.0}\viewkind4\uc1 \pard\cf1\b\f0\fs20 %s\par}"


def rtf(words):
    return RTF % words


def text(ident, x, y, words, extra=""):
    return ('<e:rtfText id="id%d" anchorType="0" growMode="1"><e:placedFileReference>'
            '<e:rectangleBase x="%s" y="%s" width="2" height="0.5"><e:graphicEntity shouldFill="0" shouldStroke="0"><e:entity/>'
            '</e:graphicEntity>%s</e:rectangleBase></e:placedFileReference><e:rtfTextRep>%s</e:rtfTextRep></e:rtfText>'
            % (ident, x, y, extra, words))


def path(ident, points, stroke=GREEN_ABGR):
    return ('<e:path id="id%d" rotationAngle="0"><e:graphicEntity strokeColor="%d" strokeWidth="0.5"><e:entity/>'
            '</e:graphicEntity><e:elements>0,1</e:elements><e:points2f>%s</e:points2f>'
            '<e:arrowData startArrowType="0" startArrowSize="1" endArrowType="0" endArrowSize="1"/></e:path>'
            % (ident, stroke, points))


def dimension(ident, words, y, noise=0.0, auto="0"):
    line = lambda name, points: ('<e:%s id="id%d"><e:graphicEntity strokeColor="4278190335" strokeWidth="0.3"><e:entity/>'
                                 '</e:graphicEntity><e:elements>0,1</e:elements><e:points2f>%s</e:points2f></e:%s>'
                                 % (name, ident + 100, points, name))
    return ('<e:linearDimension id="id%d" autoScale="%s" scale="0.02" dimensionString="%s">'
            '<e:graphicEntity><e:entity/></e:graphicEntity>'
            '<e:dimensionText id="id%d"><e:placedFileReference><e:rectangleBase x="1.8" y="%s" width="0.4" height="0.1">'
            '<e:graphicEntity shouldFill="0" shouldStroke="0"><e:entity/></e:graphicEntity></e:rectangleBase>'
            '</e:placedFileReference><e:rtfTextRep>%s</e:rtfTextRep></e:dimensionText>'
            '<ld:startConnectionPoint x="%s" y="%s"/><ld:endConnectionPoint x="3" y="%s"/>%s%s%s</e:linearDimension>'
            % (ident, auto, words, ident + 50, y - 0.3, rtf(words), 1 + noise, y, y,
               line("extensionLine1", "1,%s,1,%s" % (y, y - 0.25)), line("extensionLine2", "3,%s,3,%s" % (y, y - 0.25)),
               line("dimensionLine", "1,%s,3,%s" % (y - 0.2, y - 0.2))))


def document(offset=0, noise=0.0, render_time="2026-01-01T00:00:00Z", plan_words=r"Caf\'e9 counter\par Line 2 \u8364?",
             details_name="Details", drop_ellipse=False, path_stroke=GREEN_ABGR, extra_page=False):
    """The XML entries of a two-page document. offset renumbers every id and noise shifts coordinates by a hair, as
    a save in LayOut does."""
    n = lambda value: value + offset
    ellipse = ('' if drop_ellipse else
               '<e:ellipse id="id%d"><e:rectangleBase x="1" y="2" width="0.2" height="0.2"><e:graphicEntity fillColor="%d" '
               'strokeColor="%d" strokeWidth="0.3"><e:entity/></e:graphicEntity><e:affineTransform m11="1" m12="0" m21="0" '
               'm22="1" tx="%s" ty="0.5"/></e:rectangleBase></e:ellipse>' % (n(103), GREEN_ABGR, GREY_ABGR, 1 + noise))
    viewport = ('<e:skpModelRef id="id%d" defaultPageName="Floor plan" cameraModified="0" styleModified="1" '
                'effectsModified="0" tagsModified="0" displayBackground="0" lastRenderTime="%s"><e:placedFileReference>'
                '<e:rectangleBase x="14" y="1" width="8" height="10"><e:graphicEntity shouldFill="0" shouldStroke="0">'
                '<e:entity/></e:graphicEntity><e:affineTransform m11="-8.1e-08" m12="-1" m21="1" m22="-8.1e-08" '
                'tx="%s" ty="-14"/></e:rectangleBase><e:clipMask><e:rectangle id="id%d"><e:rectangleBase x="4" y="1" '
                'width="6" height="5"><e:graphicEntity isClipMask="1"><e:entity/></e:graphicEntity></e:rectangleBase>'
                '</e:rectangle></e:clipMask></e:placedFileReference><e:renderingOptions><e:entry key="RenderMode" type="3" '
                'value="2"/></e:renderingOptions><r:skpFileReference r:id="id%d"/></e:skpModelRef>'
                % (n(100), render_time, 14.5 + noise, n(110), n(30)))
    table = ('<e:table id="id%d" rowCount="2" columnCount="2" width_0="1" width_1="2" height_0="0.2" height_1="0.2">'
             '<e:rectangleBase x="5" y="5" width="3" height="0.4"><e:graphicEntity strokeColor="%d" strokeWidth="0.3">'
             '<e:entity/></e:graphicEntity></e:rectangleBase>%s</e:table>'
             % (n(107), GREY_ABGR, "".join('<e:cell_%d>%s</e:cell_%d>' % (index, text(n(120 + index), 5, 5, rtf(words)), index)
                                           for index, words in ((0, "Item"), (1, "Description"), (3, "Sink")))))
    group = '<e:group name="">%s%s</e:group>' % (path(n(108), "6,6,7,6", path_stroke), text(n(109), 6, 6.2, rtf("A")))
    plan_ids = [100, 101, 102, 103, 104, 105, 106, 107, 108, 109]
    plan = ('<page xmlns="http://sketchup.google.com/schemas/layout/1.0/page" %s><layerEntityManager><entityList>%s'
            '</entityList><layerInstanceManager><ld:layerInstance><ld:layerDefinition l:ref="id6"/><ld:entityList>%s'
            '</ld:entityList></ld:layerInstance></layerInstanceManager></layerEntityManager></page>'
            % (NS, viewport + text(n(101), 1, 10, rtf(plan_words)) + path(n(102), "1,1,3,1", path_stroke) + ellipse
               + dimension(n(104), "&lt;&gt;", 5, noise) + dimension(n(105), "2,54", 6) + dimension(n(106), "3,00", 7)
               + table + group,
               "".join('<e:entity l:ref="id%d"/>' % n(ident) for ident in plan_ids)))
    details = ('<page xmlns="http://sketchup.google.com/schemas/layout/1.0/page" %s><layerEntityManager><entityList>%s'
               '</entityList><layerInstanceManager/></layerEntityManager></page>' % (NS, text(n(200), 2, 2, rtf("Notes"))))
    refs = [("page", n(10), "pages/page%d.xml" % n(10)), ("page", n(20), "pages/page%d.xml" % n(20))]
    page_refs = '<ld:pageRef r:id="id%d" id="id%d" name="Plan"/><ld:pageRef r:id="id%d" id="id%d" name="%s"/>' % (
        n(10), n(11), n(20), n(21), details_name)
    entries = {"pages/page%d.xml" % n(10): plan, "pages/page%d.xml" % n(20): details}
    if extra_page:
        page_refs += '<ld:pageRef r:id="id%d" id="id%d" name="Cover"/>' % (n(40), n(41))
        refs.append(("page", n(40), "pages/page%d.xml" % n(40)))
        entries["pages/page%d.xml" % n(40)] = details.replace("Notes", "Cover")
    entries["document.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?><layoutDocument '
        'xmlns="http://sketchup.google.com/schemas/layout/1.0/layoutdocument" %s '
        'xmlns:n0="http://sketchup.google.com/schemas/layout/1.0/page"><ld:pageInfo width="16.535433" height="11.692913"/>'
        '<ld:layerManager><ld:layerDefinition id="id4" name="Frame" visible="1" locked="1" shared="1"/>'
        '<ld:layerDefinition id="id6" name="Default" visible="1" locked="0" shared="0"/></ld:layerManager>'
        '<n0:layerEntityManager><n0:entityList>%s</n0:entityList><n0:layerInstanceManager><ld:layerInstance>'
        '<ld:layerDefinition l:ref="id4"/><ld:entityList><e:entity l:ref="id%d"/></ld:entityList></ld:layerInstance>'
        '</n0:layerInstanceManager></n0:layerEntityManager><ld:pageManager>%s</ld:pageManager><ld:autoTextManager>'
        '<ld:entityList><ld:autoTextDefinition name="PageNumber" type="2"/><ld:autoTextDefinition name="Client" type="3"/>'
        '</ld:entityList></ld:autoTextManager></layoutDocument>'
        % (NS, text(n(50), 1, 11, rtf("Sheet &lt;PageNumber&gt;")), n(50), page_refs))
    entries["references.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?><references xmlns="http://sketchup.google.com/schemas/layout/1.0/references" '
        'xmlns:r="http://sketchup.google.com/schemas/layout/1.0/references">%s<r:skpFileReference r:id="id%d" type="0" '
        'internalTarget="ref/123_House_%d.skp" externalTarget="C:/Projects/house/house.skp" '
        'modificationDate="2026-01-01T00:00:00Z"/></references>'
        % ("".join('<r:pageFileReference r:id="id%d" type="0" internalTarget="%s" modificationDate="2026-01-02T00:00:00Z"/>'
                   % (ident, target) for _, ident, target in refs), n(30), n(30)))
    entries["documentProperties.xml"] = (
        '<documentProperties xmlns:dp="http://sketchup.google.com/schemas/1.0/documentproperties">'
        '<dp:generator name="LayOut" version="26.1.0"/></documentProperties>')
    entries["ref/123_House_%d.skp" % n(30)] = "x" * 1000
    return entries


def write(folder, name, entries):
    target = Path(folder) / name
    with zipfile.ZipFile(str(target), "w") as archive:
        for entry, body in entries.items():
            archive.writestr(entry, body)
    return target


def run(*args):
    done = subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout, done.stderr


class Fixture(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = write(self.folder.name, "house.layout", document())

    def json(self, *args):
        code, out, err = run(*args)
        self.assertEqual(code, 0, err)
        return json.loads(out)


class PagesTests(Fixture):
    def test_pages_come_in_order_with_what_each_holds_and_the_model_it_reads(self):
        found = self.json("pages", self.file)
        self.assertEqual(found["paper_mm"], [420.0, 297.0])
        self.assertEqual(found["written_by"], "26.1.0")
        self.assertEqual([(page["number"], page["name"], page["id"]) for page in found["pages"]],
                         [(1, "Plan", "id10"), (2, "Details", "id20")])
        self.assertEqual(found["pages"][0]["holds"], {"Ellipse": 1, "FormattedText": 1, "Group": 1, "LinearDimension": 3,
                                                      "Path": 1, "SketchUpModel": 1, "Table": 1})
        self.assertEqual(found["pages"][0]["models"], ["ref/123_House_30.skp"])
        self.assertEqual(found["pages"][1]["models"], [])
        self.assertEqual(found["layers"][0], {"name": "Frame", "shared": True, "locked": True})
        self.assertEqual(found["shared"], {"FormattedText": 1})
        self.assertEqual(found["auto_text"], ["PageNumber", "Client"])

    def test_refs_give_each_stored_model_its_size_and_readers(self):
        found = self.json("refs", self.file)
        self.assertEqual(found["models"], [{"id": "id30", "stored": "ref/123_House_30.skp", "bytes": 1000,
                                            "linked_to": "C:/Projects/house/house.skp",
                                            "modified": "2026-01-01T00:00:00Z", "pages": [1]}])


class EntitiesTests(Fixture):
    def entities(self, *extra):
        return self.json("entities", self.file, "--page", 1, *extra)["entities"]

    def test_frames_apply_the_stored_transform_and_a_viewport_ends_at_its_clip(self):
        found = self.entities()
        viewport, ellipse = found[0], found[3]
        self.assertEqual(viewport["frame_mm"], [101.6, 25.4, 152.4, 127.0])
        self.assertEqual((viewport["rotation"], viewport["mirrored"]), (90.0, False))
        self.assertEqual(viewport["clip_mm"], [101.6, 25.4, 152.4, 127.0])
        self.assertEqual(viewport["modified"], ["style"])
        self.assertEqual(viewport["scene"], "Floor plan")
        self.assertEqual(viewport["model"], "ref/123_House_30.skp")
        self.assertFalse(viewport["background"])
        self.assertEqual(ellipse["frame_mm"], [50.8, 63.5, 5.08, 5.08])
        self.assertEqual([entity["layer"] for entity in found[:3]], ["Default"] * 3)

    def test_colours_are_read_as_abgr(self):
        found = self.entities()
        self.assertEqual(found[2]["stroke"], [30, 150, 60, 255])
        self.assertEqual(found[3]["fill"], [30, 150, 60, 255])
        self.assertEqual(found[3]["stroke"], [64, 64, 64, 255])
        self.assertEqual(found[2]["stroke_pt"], 0.5)

    def test_text_is_decoded_from_rtf_with_its_look(self):
        words = self.entities()[1]
        self.assertEqual(words["text"], "Caf\u00e9 counter\nLine 2 \u20ac")
        self.assertEqual((words["fonts"], words["sizes_pt"], words["bold"], words["colours"]),
                         (["Arial"], [10.0], True, [[200, 40, 40]]))

    def test_a_dimension_gives_its_text_points_and_measured_length(self):
        auto, agrees, wrong = self.entities()[4:7]
        self.assertEqual(auto["text"], "<>")
        self.assertEqual(auto["points_mm"], [[25.4, 127.0], [76.2, 127.0], [25.4, 121.92], [76.2, 121.92]])
        self.assertEqual(auto["length_mm"], 2540.0)
        self.assertEqual(auto["frame_mm"], [25.4, 120.65, 50.8, 6.35])
        self.assertNotIn("disagrees", agrees)
        self.assertTrue(wrong["disagrees"])

    def test_a_dimension_with_auto_scale_has_no_measured_length(self):
        entries = document()
        key = "pages/page10.xml"
        entries[key] = entries[key].replace('id="id106" autoScale="0"', 'id="id106" autoScale="1"')
        auto = write(self.folder.name, "auto.layout", entries)
        found = self.json("entities", auto, "--page", 1)["entities"][6]
        self.assertTrue(found["auto_scale"])
        self.assertNotIn("length_mm", found)
        self.assertNotIn("disagrees", found)

    def test_a_table_gives_its_geometry_and_cells(self):
        table = self.entities()[7]
        self.assertEqual((table["rows"], table["columns"]), (2, 2))
        self.assertEqual((table["columns_mm"], table["rows_mm"]), ([25.4, 50.8], [5.08, 5.08]))
        self.assertEqual(table["cells"], [["Item", "Description"], [None, "Sink"]])

    def test_group_members_carry_their_address_and_the_kind_filter_reaches_them(self):
        group = self.entities()[8]
        self.assertEqual([member["i"] for member in group["members"]], [[8, 0], [8, 1]])
        self.assertEqual(group["layer"], "Default")
        self.assertEqual(group["frame_mm"], [152.4, 152.4, 50.8, 17.78])
        paths = self.entities("--kind", "Path")
        self.assertEqual([entity["i"] for entity in paths], [2, [8, 0]])

    def test_shared_entities_are_a_page_of_their_own(self):
        found = self.json("entities", self.file, "--page", "shared")
        self.assertEqual(found["page"], "shared")
        self.assertEqual(found["entities"][0]["text"], "Sheet <PageNumber>")
        self.assertEqual(found["entities"][0]["layer"], "Frame")

    def test_out_writes_a_new_file_and_never_replaces_one(self):
        target = Path(self.folder.name) / "plan.json"
        written = self.json("entities", self.file, "--page", 1, "--out", target)
        self.assertEqual(written["written"], str(target))
        self.assertEqual(len(json.loads(target.read_text(encoding="utf-8"))["entities"]), 9)
        code, _, err = run("entities", self.file, "--page", 1, "--out", target)
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)

    def test_a_page_out_of_range_or_a_file_that_is_not_a_layout_is_refused(self):
        code, _, err = run("entities", self.file, "--page", 3)
        self.assertEqual((code, "has 2 pages, not 3" in err), (1, True))
        plain = Path(self.folder.name) / "notes.layout"
        plain.write_text("not a zip", encoding="utf-8")
        code, _, err = run("pages", plain)
        self.assertEqual((code, "a .layout file starts with PK" in err), (1, True))
        empty = write(self.folder.name, "empty.layout", {"other.xml": "<a/>"})
        code, _, err = run("pages", empty)
        self.assertEqual((code, "not a LayOut document" in err), (1, True))


class DiffTests(Fixture):
    def diff(self, entries, *extra):
        other = write(self.folder.name, "other.layout", entries)
        return self.json("diff", self.file, other, *extra)

    def test_a_resave_with_new_ids_float_noise_and_a_new_render_time_differs_in_nothing(self):
        found = self.diff(document(offset=1000, noise=3e-7, render_time="2026-02-02T10:00:00Z"))
        self.assertEqual(found["changed"], [])
        self.assertEqual(found["unchanged_pages"], 2)
        self.assertEqual((found["pages_added"], found["pages_removed"], found["pages_renamed"]), ([], [], []))

    def test_edits_show_as_changed_removed_and_added_entities_and_renamed_pages(self):
        found = self.diff(document(plan_words="Coffee counter", details_name="Details and notes", drop_ellipse=True,
                                   path_stroke=(0xFF << 24) | (60 << 16) | (150 << 8) | 31, extra_page=True))
        self.assertEqual(found["pages_renamed"], [{"number": 2, "from": "Details", "to": "Details and notes"}])
        self.assertEqual(found["pages_added"], [{"number": 3, "name": "Cover"}])
        plan = found["changed"][0]
        self.assertEqual(plan["page"], 1)
        self.assertEqual([entity["kind"] for entity in plan["removed"]], ["Ellipse"])
        self.assertEqual(plan["added"], [])
        what = {entry["a"]["i"]: entry["what"] for entry in plan["changed"]}
        self.assertEqual(sorted(what, key=str), [1, 2, 8])
        self.assertIn("Coffee counter", " ".join(what[1]))
        self.assertTrue(any("strokeColor" in line for line in what[2]), what[2])
        self.assertEqual(found["unchanged_pages"], 1)

    def test_a_page_can_be_compared_alone(self):
        found = self.diff(document(plan_words="Coffee counter"), "--page", 2)
        self.assertEqual((found["changed"], found["unchanged_pages"], found["pages_removed"]), ([], 1, []))
        self.assertNotIn("pages_added", found)

    def test_the_shared_pseudo_page_is_not_a_page_to_compare(self):
        other = write(self.folder.name, "other.layout", document())
        code, _, err = run("diff", self.file, other, "--page", "shared")
        self.assertEqual((code, "diff --page takes a page number or name" in err, "Traceback" in err), (1, True, False))


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=1)
