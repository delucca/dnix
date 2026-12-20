# Building sheets

Read before composing a `layout_build` argument. `layout_build`'s header comment lists every key with an example; `assets/layout-spec-example.json` is a whole argument for an A3 document of three pages.

Facts marked measured were seen on LayOut 2026.1 for Windows inside SketchUp 2026.1.

## Contents

- What a drawing needs from the model
- What a page can hold
- Matching the pages already there
- Points on paper and in the model
- sheets.py
- Viewports: render, scale, line weight
- Layers the routines write on
- Standard views, anchor and clip
- Detail sheets from one scene per piece
- Elevations
- Perspectives
- Drafts and the build loop
- Time against file size

## What a drawing needs from the model

- One scene per drawing: tags, style, camera and section plane are set in the scene, because a viewport cannot override them by script. Scenes are `use-sketchup` work, even when a sheet is the reason.
- The model must be saved after the scenes are made: LayOut reads the file on disk, so a scene not saved does not exist for it.
- Always name the model's file as `model`. Without it `layout_build` and `layout_edit` take whatever model is open in SketchUp, and another project open there, with scenes of the same names, builds the drawings of the wrong project without an error.
- Every number on a sheet comes from the model, through `use-sketchup`'s `find`, `rays`, `model_survey` or `model_info`, or from the user. Never from an image.

## What a page can hold

| Key | Makes | Notes |
|---|---|---|
| `viewports` | a drawing from a scene | `id` names it for the items below; `scale`, `render`, `rotate` (quarter turns), `mirror`, `background`, `clip_mm`, `view`, `anchor`, `title` |
| `dimensions` | a linear dimension | `from` and `to`, and `at`, a point its line passes through; the value shown comes back in the reply |
| `labels` | a callout | a dot on `target`, a leader, and text with a shelf under its first line; `offset_mm` places the text from the target |
| `tables` | a schedule | `columns_mm`, one row height or a list, `header_rows` in bold; an empty cell stays empty |
| `shapes` | line, polygon, rect, circle | `fill`, `color`, `stroke_pt`, `dash`; for marks, hatched areas, tile grids, level tags |
| `texts` | a text | `font`, `size_pt`, `bold`, `color`, `anchor`, `rotate` |
| `images` | a picture | `path` and `frame_mm` |
| `clear`, `remove_kinds`, `remove`, `shift_existing` | edits to a page that came from the template | everything, some kinds, or the entities that match; or move what is there |
| `insert_at` | a new page between the template's pages | position from 1; only for pages beyond the template's |

Pages follow the template's pages by index: the first spec is the template's first page. A label or text with empty words raises: leave it out. Tables are drawn before shapes, so a symbol drawn in a cell stays visible.

## Matching the pages already there

New pages sit beside the user's own: a set whose type sizes and colours change from page to page reads as unfinished, and fixing it later means restyling every page.

1. Read one or two of the user's finished pages with `layout_inspect` and `detail`, or `layout_file.py entities` without SketchUp: the font and size of each kind of text (title, subtitle, callout, table, note), the colours, the dimension text and lines, the strokes, and where the title, the legend and the drawing sit on the paper.
2. Pass what it shows: `defaults` (`font`, `text_pt`, `color`, `dimension_color`, `stroke_pt`, `units`, `precision`, `decimal_mark`) for what most items share, and the items' own keys (`font`, `size_pt`, `bold`, `color`) for titles and whatever differs. A font's weight is part of its family name (`api.md`).
3. Keep one size per kind of text across the whole set.
4. Place titles, legends and drawings where the user's pages have them.
5. Before building the rest, look at a new page beside one of theirs on one contact sheet (`page_images.py sheet`).

Dimension arrows and the look of pages already there are not build keys: `layout_edit`'s `dimension`, `text` and `table` ops restyle them.

## Points on paper and in the model

- Paper points are `[x, y]` in millimetres from the top left of the page.
- A model point is `[x, y, z]` in model millimetres with `"viewport"` naming the `id` of a viewport on the same page. It keeps working when the viewport is turned or mirrored.
- The scene camera's target lands on the frame centre, and `scale` is paper over model: at 1:50 a 1000 mm edge is 20 mm on paper (measured).
- `layout_inspect` with `points` gives where model points land through a viewport of an existing document.

## sheets.py

`scripts/sheets.py` writes the `layout_build` argument from Python:

```python
import sheets
page = sheets.Page("Ground floor - Plumbing")
plan = sheets.Plan(page, "Ground floor - Plumbing", frame=[47.6, -4.1, 208.9, 207.0], centre=(-3098, 12014), scale=50, rotate=90, z=1200)
plan.along_y([6932, 13981, 17082], x=-4831, at=58.4)        # a chain on a row above the drawing
plan.mark(-3683, 13981, 1)                                  # a code that a table row explains
plan.callout(-3683, 13981, "Countertop basin", 150, 120)    # text starting at 150, 120 on the page
page.add("tables", sheets.table(150, 8, [8, 70, 30], [["No.", "Fixture", "Water"], ["1", "Kitchen sink", "50 to 60"]]))
spec = sheets.document("C:/Projects/house/sheets/house-R01.layout", [page], template="C:/Projects/office/a3-template.layout")
problems = [line for item in spec["pages"] for line in sheets.lint(item)]
```

- `Plan` needs the scene camera's target as `centre`, from `use-sketchup`'s `model_info`.
- `elevation_scenes` turns a list of walls (side looked at, where the cut sits, horizontal and vertical range) into the argument of `use-sketchup`'s `scenes` routine and the facts `Elevation` needs; `section_prefix` (default `"Plano "`) starts the name of each section plane; `Elevation` then places the viewport and gives `widths`, `heights` and `callout`.
- `sheets.py lint SPEC.json` estimates text width and lists callouts, texts and table cells that would leave the frame or a cell; it exits 1 when it finds one. Its limits default to A4 landscape (`--left 17.5 --right 289.5 --bottom 196`): pass the frame of the paper in use. Read what it says and decide; do not chain the build to its exit code, because one estimate is loose (a table reported at x = 290 mm was fine). It cannot see text that lands on a drawing: the export shows that.

## Viewports: render, scale, line weight

| Render | Gives | For |
|---|---|---|
| `vector` | sharp lines at any scale, no textures | plans, elevations, sections, details |
| `hybrid` | vector lines over textured faces | elevations that show finishes |
| `raster` | what SketchUp's screen shows | perspectives |

- Raster rendering of a plainly painted wall came out white where SketchUp showed a tint, and a PDF carries raster drawings as images (measured).
- A scale needs an orthographic view; `layout_build` sets it and keeps it on resize.
- A viewport's line weight multiplies each tag's line weight (LayOut's help): set weights per tag in the model and keep the viewport at 1.

## Layers the routines write on

- Four layers, made when missing, in this order, above the template's layers: `Viewports` for drawings, `AI drawing` for shapes, tables, images and leaders, `AI dimensions` for dimensions, `AI text` for texts.
- `defaults.layers` names any of the four: `{"viewports": ..., "drawing": ..., "dimensions": ..., "text": ...}`. When a document already holds the layers of an earlier build under other names, which `layout_inspect` lists, pass those names, so no second set appears.
- `layout_edit` makes them only when a page adds items without naming a `layer` of its own.
- `viewports_below` puts `Viewports` under a layer of the template, so the template's own drawing stays on top.
- Whatever the user made by hand stays on the template's layers; a page rebuilt with `clear` loses it. See `edit.md`.

What an office template holds, by LayOut's help:

- a shared layer with the frame and the title block, shown on every page;
- auto-text for the page number, the page count, the page name, and custom fields such as client, address, revision and date;
- its dimension and text styles, its scrapbooks, and the paper size and margins.

## Standard views, anchor and clip

- `view` draws a standard view of the scene (`top`, `front`, `back`, `left`, `right`, `bottom`, `iso`); the scene's tags and hidden objects stay, and it centres on the scene camera's target at the viewport's scale.
- `anchor` moves the whole viewport, frame included, so its `model` point lands on `at_mm`. When the point is far from the camera's target, the frame moves off the clip and the drawing comes out cut along one side: this happened again after it was written down (measured, twice). With `anchor`, `clip_mm` and `scale`, leave out `frame_mm`: the routine finds where the point lands, makes a frame around that place large enough to hold the clip, and anchors it. With a `frame_mm` that leaves the clip outside after anchoring, it raises before saving.
- `layout_build` renders before anchoring, because `model_to_paper_point` keeps the previous camera until a render.
- A standard view draws everything the scene leaves visible along the line of sight, so a door in another room can stand in front of the cabinets. Isolate the piece in its scene with `use-sketchup`. A detail scene that hides a box, a mirror or another piece cannot show it in a standard view: draw that view with shapes and dimensions between page points, from the numbers the model gave, and keep the plan as a viewport.
- A top view of something under a stair or a wall cabinet shows only the top: make a second scene without the covering tag, or draw the hidden outlines dashed.
- Guides draw dashed in viewports when the style shows them; an infinite guide along one axis crosses every elevation and perspective that looks along it, on every sheet that uses those scenes. `use-sketchup`'s `model_info` lists guides.

## Detail sheets from one scene per piece

A piece of joinery or stone can have one perspective scene that shows only it, with its plan and elevations drawn as standard views of that scene, anchored and clipped (above). Turning a standard view so plan and elevation line up:

| Choice | Effect on the sheet |
|---|---|
| `rotate` 90 | model x points down, model y to the right |
| `rotate` 270 | model x points up, model y to the left |
| `left` view (looking along +x) | model y runs right to left |
| `right` view | model y runs left to right |
| `front` view | model x runs left to right |
| `back` view | model x runs right to left |

Choose the turn that puts the wall at the top of the plan and lines the plan up with the elevation under it.

## Elevations

The recipe used for nine elevations (measured): one viewport per elevation with `scale` 50 (or 25), `view` the side looked at, `anchor` a model point on the floor line at its place on the sheet, and `clip_mm` the elevation's rectangle; no `frame_mm`. Dimensions and callouts then take model points through the viewport's `id`.

## Perspectives

A perspective keeps the scene camera's framing at the frame's aspect ratio. Built at the size of its place on the sheet it came out small and 7 to 8 mm low: build the frame 1.15 to 1.8 times larger, move it, and crop it to its place with `clip_mm` (measured). A scene whose camera frames the piece needs little of this.

## Drafts and the build loop

1. Build two or three pages first, without a template, on blank paper of the right size, with `export` in the same call: a page takes seconds to a minute there, against minutes on a large template.
2. Read every exported page (`check.md`), fix, and build again under a new name.
3. When a few pages of a large document change, draft only those pages alone, with a rectangle drawn where the template's frame sits, before the full build.
4. The full build, on the template, under a new name, with `export`. Compare each dimension value the reply lists with the model.

`export` in `layout_build` exports the document just saved, in the same call: `png_folder` (created, must not hold files), `dpi`, `pdf`, `quality`, `pages`. Every output takes a new name, and a revision goes to its own folder when the sheets print the file name (`edit.md`).

## Time against file size

Quote a job's time from this table and the file's size, never from hope: a build quoted at 30 to 40 minutes held the user's SketchUp about two hours (measured). Every call holds SketchUp until it returns.

| Job | Time measured |
|---|---|
| a page without a template | 10 to 20 s; with a 200 dpi PNG export, 2 pages in 1.5 min; a draft page of a large project about 1 min |
| 13 pages on a 554 MB template | 3 min |
| 24 to 26 pages on a 0.55 to 1.65 GB template | 10 to 13 min |
| 26 pages on a 2.2 GB file, with PNG and PDF | 11 to 17 min |
| opening and saving a 2.2 GB file | 2 to 7 min; a change of two pages still rewrites the whole file, about 3 min |
| PNG export on a 2.2 GB file | 3 to 7 min, even for one page; 26 pages at 180 dpi about 3 min |
| PNG export, 13 to 24 pages on a 0.55 GB file | 30 to 60 s |
| PDF of 24 to 26 pages | 19 s at medium and 49 s at high on 0.55 GB; 2 to 7 min on 1.1 to 2.2 GB |
