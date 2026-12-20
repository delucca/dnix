# Changing a document someone works in

Read before touching a `.layout` the user has worked in, and before telling them which file is current.

Facts marked measured were seen on LayOut 2026.1 for Windows.

## Contents

- The file is a zip
- Reading a document: layout_file.py and layout_inspect
- layout_edit, with an example
- The template route
- Working beside an open file
- Proving the other pages unchanged
- The user's hand edits
- The file name printed on the sheets
- What the routines write and what stays manual
- How the user adopts a new file

## The file is a zip

`layout_file.py` reads it with neither program running, which suits a file of gigabytes and a file open in LayOut. It never writes into the zip.

- Entries (measured): `document.xml` (pages in order, layers, auto-text, paper, the shared entities), `pages/pageNNNN.xml` (one per page), `references.xml` (what each page entry and each stored file is), `documentProperties.xml` (the LayOut version that wrote it), `styleManager.xml`, `doc_thumbnail.png`, and `ref/` with the stored `.skp` copies, page thumbnails and `.style` files.
- The page map: each `ld:pageRef` in `document.xml` carries a page's name and an `r:id`; that id's `r:pageFileReference` in `references.xml` names the page entry.
- Stored models: each `r:skpFileReference` in `references.xml` names a stored copy under `ref/` and the path it was linked from. A viewport names its copy by id, so `layout_file.py pages` says which model each page reads, and `refs` gives each copy's size.
- Positions are inches from the top left of the page. A text, rectangle, ellipse, image or viewport keeps its rectangle and, once moved or turned, an `e:affineTransform` with `x' = m11 x + m12 y + tx`, `y' = m21 x + m22 y + ty`; a path's points are written as they are. A clipped viewport ends at its clip mask. Read this way, the frames of 2153 entities of a 30-page document matched the frames the API gave for the same file, in the same order (measured).
- Colours are stored `0xAABBGGRR`: red is `value & 255` (measured; read the other way, no symbol matched its palette).
- Text is RTF: `\'e7` escapes in code page 1252, `\uN` for other characters, `\par` between lines.
- A dimension stores its connection points, its lines and `dimensionString`, which reads `<>` when it shows the measured length.
- A group has no id; its members are listed inside it. A page lists which layer holds each entity by id.
- LayOut keeps `Backup of <name>.layout` beside a file it saves: the state before the user's last save (measured).
- Every save rewrites every page entry, so comparing entry CRCs marks every page changed (measured).

## Reading a document: layout_file.py and layout_inspect

- `layout_file.py pages FILE`, then `entities FILE --page N`, cost no SketchUp time. Start there.
- `layout_inspect` opens the document in SketchUp, which takes minutes on a large file. It adds what the API computes: a dimension's shown text even when the file stores `<>`, fonts as LayOut resolves them, `detail` for dimension points, scale and measured length, table geometry, strokes and viewport turns, and `points` for where model points land through a viewport.
- Both give each entity its address `i`: its index on the page, or `[i, j]` for member `j` of group `i`. An edit is written from these addresses, with the kind, `frame_mm` and, for a dimension, the text read beside each.
- A dimension flagged `disagrees` shows a number that is its measured length in no unit: typed by hand, or measured wrong. Ask before changing it.

## layout_edit, with an example

`layout_edit` opens the source as a template, so the source is never written, and saves a new file. Every op addresses its entity by `i` with `seen`, or by `match` with a `count`. It checks every `seen`, every `count` and every op's arguments before the first change; on any mismatch it saves nothing and lists every problem. Viewports move first, then each dimension asked to move is placed by its four points; a dimension connected by one end is let go, keeping its scale, before it is placed. The reply counts each op and lists every dimension nobody asked to change whose text, scale or measured length moved: read that list before handing the file over.

Page 15 of a document: the user asked to drop the three green spot circles, correct one dimension's words, and lower the plan by 5 mm with its title.

```json
{
  "source": "C:/Projects/house/drafts/house-copy-2026-12-04.layout",
  "output": "C:/Projects/house/R05/house.layout",
  "pages": [{
    "page": 15,
    "ops": [
      { "op": "remove", "match": { "kind": "Ellipse", "color": [140, 190, 70], "count": 3 } },
      { "op": "dimension", "i": 41,
        "seen": { "kind": "LinearDimension", "frame_mm": [142.9, 69.5, 8.0, 19.7], "text": "0,98" }, "text": "1,00" },
      { "op": "move", "i": 0, "seen": { "kind": "SketchUpModel", "frame_mm": [50.2, 66.7, 208.6, 120.6] }, "by_mm": [0, 5] },
      { "op": "move", "i": 1, "seen": { "kind": "FormattedText", "frame_mm": [50.2, 190.1, 40.3, 4.2] }, "by_mm": [0, 5] }
    ],
    "add": { "texts": [{ "text": "Spots removed in R05", "at": [300, 200], "size_pt": 6 }] }
  }],
  "export": { "png_folder": "C:/Projects/house/check/R05", "dpi": 170, "pages": "15" }
}
```

What the ops do beyond the header's list:

- `text` keeps the corner named by `anchor` where it was unless `at_mm` places it; new words make the box grow to fit them.
- `dimension` with `text` keeps the placed words and their style; with `points_mm` it disconnects the dimension, keeping its scale; with `style` it restyles the lines, arrows and words.
- `table` with `cells` keeps each cell's style; an empty cell takes the style of a cell of its column that has words. A cell cannot be emptied (not tried).
- A view whose scale must change is replaced, not rescaled: `layout_edit` does not do it; `api.md` has the recipe.

## The template route

`layout_build` with the user's file, or a copy, as `template` rebuilds pages on it. Template pages match by index. On a template page: `clear` removes everything, `remove_kinds` removes whole kinds, `remove` removes the entities that match with an exact count, `shift_existing` moves what is left. A page beyond the template's goes to its place with `insert_at`; `viewports_below` keeps the new drawings under the template's layer. Prefer `layout_edit` when the change is to a few entities: it keeps everything else as the user left it, and the template route needs the model's scenes as the template stores them (`api.md`).

## Working beside an open file

Nothing reaches a file LayOut has open, and writing a file the user is editing would lose their next save. The route used while the user kept working (measured):

1. Find the current file: the newest of the user's file, its `Backup of`, and the last delivery, by time and size. Ask when it is not clear.
2. Copy it into a drafts folder under a name that carries its time, and compare the copy's size or hash with the original.
3. Read the copy, change it into a new folder: under the same file name when the sheets print it, as a new revision otherwise.
4. Prove the pages nobody asked about unchanged (below), export the changed pages and read them.
5. Just before saying which file is current, check the user's file's size and time again. If it changed, they saved meanwhile: their edits are not in the new file. Say so and offer to redo the change on their new state.

## Proving the other pages unchanged

- `layout_file.py diff OLD NEW` compares page by page once ids, dates, stored file names and float noise are set aside: pages added, removed, renamed or moved, and per page the entities removed, added or changed, with what changed. A page with nothing listed is unchanged.
- Pixels cannot prove it: raster drawings render differently on every export, by 12 thousand to 600 thousand pixels on pages nobody touched (measured). `page_images.py diff` says where to look, not that nothing moved.
- Zip CRCs cannot either: every save rewrites every page.

## The user's hand edits

- They are found by reading the file, never assumed: typed dimension words, a render mode changed from 2 to 6 on a viewport, ambient occlusion turned on, a symbol removed with its number left behind, a symbol whose cross moved without its circle (measured). `layout_file.py diff` against `Backup of <name>.layout`, or against the last delivered file, lists them.
- A rebuild from an older copy loses them. Build on the user's current file, or carry each edit across and say which.
- An edit that leaves the sheet inconsistent (a schedule row for a symbol that is gone) is reported to the user, not fixed silently: it may be on purpose.
- A viewport flagged modified in `layout_inspect` was moved inside LayOut: double-clicking or orbiting in a viewport detaches its camera from the scene, and overriding its tags breaks the scene's tags, so tags added later show there (LayOut's help). Reset the viewport in LayOut, or change the scene.

## The file name printed on the sheets

When a footer shows the file name auto-text, every page differs from the user's file only there once the file name changes (measured). Keep the user's file name and put each revision in its own folder. Renaming a copy changes the footer and nothing else: a pixel difference masked to the footer showed no other change on 26 pages (measured).

## What the routines write and what stays manual

| The routines write | The user does in LayOut |
|---|---|
| pages, their names and order | fine placement and framing by eye |
| viewports tied to scenes, at scale, turned or mirrored | scrapbook symbols |
| titles with the scale | relinking or updating model references |
| dimensions, with each value checked against the model | checking every generated dimension |
| callouts, tables, marks, lines and hatches | what the model does not hold, until it is modelled |
| changes to existing entities, by address | anything only seen on screen in LayOut |
| PDF and page images | DWG export |

Generated dimensions sit between page points: right when built, not updated when the model changes. A changed model means a rebuild of those pages, or the user's own dimensions in LayOut.

## How the user adopts a new file

- The first build writes a new file; from then on that file is the user's. Model changes reach its viewports through LayOut's own reference update, without a rebuild.
- New pages go in a separate new file; the user copies them into theirs, or asks for the change to be made on a copy of theirs.
- Never move, rename or replace the user's file for them unless asked for that action. When asked: check that LayOut does not have it open, that it has not changed since the delivery (size and time, or a hash), copy with a hash check, and keep the old one in a folder they name.
- When the user moves files by hand, warn about same-named files: a delivery once replaced an older same-named file in the user's archive folder (measured).
- Give the one path to open, and say what was not checked: no page was opened in the LayOut app.
