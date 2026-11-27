# Driving SketchUp and LayOut

Read before the first script call in a session, before writing Ruby for `eval`, and when a call fails.

Signatures below come from the SketchUp Ruby API documentation (ruby.sketchup.com) and its issue tracker, as they stand for SketchUp 2026. Items under "Calibrate on a new machine" are behaviours the documentation leaves open: check them once per machine before trusting generated sheets.

## Contents

- How the pieces fit
- Client
- Routines
- Composing sheets
- Writing Ruby for eval
- What scripts cannot do
- Calibrate on a new machine

## How the pieces fit

- SketchUp has no outside API. The bridge is a small extension inside SketchUp that listens on `127.0.0.1`, takes one JSON request per connection and runs it on SketchUp's main thread.
- The bridge writes its port and a random token to `~/.sketchup-bridge.json` at start. The client reads that file; a request without the token is refused.
- LayOut has no live API. The LayOut Ruby API runs inside SketchUp and reads and writes `.layout` files. Nothing reaches a document that is open in the LayOut app, and saving a file that LayOut has open raises.
- A call blocks SketchUp's interface until it returns. Rendering viewports and exporting take from seconds to minutes.
- After each reply the bridge runs Ruby's collector, which is what releases the LayOut documents a routine opened. Bridge 0.1.0 did not: every call kept its document, and SketchUp died in the third build of a 1 GB document. `status` shows the bridge version; after `install`, SketchUp must restart to load it.
- A SketchUp that dies leaves its documents' working folders in `%LOCALAPPDATA%/SketchUp/SketchUp <year>/LayOut/working`. The folder also serves the LayOut app, so ask before deleting anything there.

## Client

```bash
python3 {baseDir}/scripts/sketchup.py install            # copy the bridge into SketchUp's Plugins folder
python3 {baseDir}/scripts/sketchup.py status             # SketchUp version, bridge version, open model
python3 {baseDir}/scripts/sketchup.py routines           # routines this skill ships
python3 {baseDir}/scripts/sketchup.py run model_info
python3 {baseDir}/scripts/sketchup.py --timeout 900 run model_survey --args '{"depth": 4}' > levantamento.json
python3 {baseDir}/scripts/sketchup.py run scenes --args - < cenas.json
python3 {baseDir}/scripts/sheets.py lint pranchas.json   # text that would leave the sheet
python3 {baseDir}/scripts/sketchup.py eval 'Sketchup.active_model.title'
python3 {baseDir}/scripts/sketchup.py --timeout 1800 run layout_export --args '{"layout": "...", "pdf": "..."}'
```

On Windows the interpreter may be `python` or `py`. `--args -` and `eval -` read UTF-8 from standard input, and `--args-file` and `eval --file` from a file, which avoids shell quoting. Results print as JSON on stdout; errors go to stderr with exit code 1. Pass absolute paths with forward slashes.

### PowerShell

Agents on Windows, such as the ChatGPT desktop app, run commands in PowerShell. Pass arguments and Ruby in UTF-8 files, never inline or through a pipe:

```powershell
python {baseDir}/scripts/sketchup.py run scenes --args-file C:/projeto/executivo/specs/cenas.json
python {baseDir}/scripts/sketchup.py eval --file C:/projeto/executivo/specs/ler.rb
python {baseDir}/scripts/sketchup.py --out C:/projeto/executivo/levantamento.json run model_survey --args-file C:/projeto/executivo/specs/survey.json
```

- There is no `<` in PowerShell, and Windows PowerShell 5.1 pipes text to a program in ASCII: accents turn into `?` before the client reads them.
- Windows PowerShell 5.1 strips the inner double quotes of an argument passed to a program, so `--args '{"depth": 4}'` arrives broken.
- It decodes a program's output in the console code page, and `>` writes UTF-16. Save replies with `--out`, which writes UTF-8; read them back from that file when accents look garbled on screen. The client reads argument files with or without a byte order mark.

Three kinds of failure:

| Message contains | Meaning | Next step |
|---|---|---|
| `nothing was sent` | SketchUp closed, bridge stopped or not installed, or a local mistake | fix and call again |
| an exception class, such as `ArgumentError: ...` | the Ruby ran and raised; the routine's operation was rolled back | read the message, correct the arguments |
| `may have run` | the reply was lost or timed out after sending | inspect the model or the output folder before any retry |

## Routines

Each routine's header comment lists every argument. `run <name>` with no arguments prints the missing one.

| Routine | Does | Changes |
|---|---|---|
| `model_info` | tags, scenes, styles, section planes, guides, top-level objects with bounds in mm and persistent ids | nothing |
| `model_survey` | every group and component down to a depth, with its box in world mm and its materials; plan corners of simple solids such as walls; every material with total, floor and wall area and its texture size | nothing |
| `screenshot` | PNG of the view, optionally after switching to a scene | the active scene, when `scene` is given |
| `scenes` | creates scenes from a list: from scratch or from an existing scene, with a camera given outright or a view, a section plane, visible tags, a style | the model, in one undo step |
| `tags` | moves top-level objects to tags by persistent id, creating the tags that are missing | the model, in one undo step |
| `layout_build` | builds a new `.layout` from a page list: viewports by scene and scale, turned or mirrored; dimensions, callouts, tables, shapes, texts and images; edits to template pages | writes a new file |
| `layout_inspect` | pages, layers, and each entity's kind, layer, frame, scene, scale and modified flags | nothing |
| `layout_export` | PDF and one PNG per page, with the paper colour printed in the PNG | writes new files |

No routine replaces an existing file: give a new name for every output. `assets/layout-spec-exemplo.json` is a complete `layout_build` argument for an A3 sheet.

Paper coordinates in the arguments are millimetres from the top left corner of the page. The routines convert to the API's inches.

`model_survey` walks every face: a 570 MB model took 100 seconds. Tag visibility belongs to the active scene, so it reports only the hidden flag. A wall whose face is reversed shows its back material: read both sides before naming a finish.

## Composing sheets

`layout_build` takes one JSON object; its header comment lists every key. What a page can hold:

| Key | Makes | Notes |
|---|---|---|
| `viewports` | a drawing from a scene | `id` names it for the items below; `scale`, `render`, `rotate` (quarter turns), `mirror`, `background`, `clip_mm` (crop on the page; the camera target stays at the frame centre), `view` (a standard view of the scene: `top`, `front`, `back`, `left`, `right`, `bottom`, `iso`; the scene's tags and hidden objects stay), `anchor` (`model` point in mm and `at_mm` page point: moves the drawing so the point lands there; make the frame large enough around the camera target, then crop with `clip_mm`) |
| `dimensions` | a linear dimension | `from` and `to`, and `at`: a point its line passes through; the value shown comes back in the reply |
| `labels` | a callout | a dot on `target`, a leader, and text with a shelf under its first line; `offset_mm` places the text from the target |
| `tables` | a schedule | `columns_mm`, one row height or a list, `header_rows` in bold; an empty cell stays empty |
| `shapes` | line, polygon, rect, circle | `fill`, `color`, `stroke_pt`, `dash`; for marks, hatched areas, tile grids, level tags |
| `texts` | a text | `font`, `size_pt`, `bold`, `color`, `anchor`, `rotate` |
| `images` | a picture | `path` and `frame_mm` |
| `clear`, `remove_kinds`, `shift_existing` | edits to a page that came from the template | remove everything, remove some kinds, or move what is there |
| `insert_at` | a new page between the template's pages | position counting from 1; only for pages beyond the template's |

A point is `[x, y]` in page millimetres, or `[x, y, z]` in model millimetres with `"viewport"` naming the viewport it is seen through. Model points keep working when the viewport is turned or mirrored.

`scripts/sheets.py` writes these objects:

```python
import sheets
page = sheets.Page("Terreo - Hidraulica")
plan = sheets.Plan(page, "Terreo - Hidraulica", frame=[47.6, -4.1, 208.9, 207.0], centre=(-3098, 12014), scale=50, rotate=90, z=1200)
plan.along_y([6932, 13981, 17082], x=-4831, at=58.4)        # a chain on a row above the drawing
plan.mark(-3683, 13981, 1)                                  # a code that a table row explains
plan.callout(-3683, 13981, "Cuba de sobrepor", 150, 120)    # text starting at 150, 120 on the page
page.add("tables", sheets.table(150, 8, [8, 70, 30], [["Nº", "Aparelho", "Água"], ["1", "Cuba da cozinha", "50 a 60"]]))
spec = sheets.document("C:/.../projeto-executivo-R00.layout", [page], template="C:/.../prancha.layout")
problems = [line for item in spec["pages"] for line in sheets.lint(item)]
```

- `Plan` needs the camera target of the scene as `centre`: it lands on the centre of the frame. Read it with `eval` from `page.camera.target`.
- `elevation_scenes` turns a list of walls (side looked at, where the cut sits, horizontal and vertical range) into the argument of `scenes` and the facts `Elevation` needs. `Elevation` then places the viewport and gives `widths`, `heights` and `callout`.
- `lint` estimates text width, so it catches text that leaves the frame or a cell, not text that lands on a drawing: read the export for that.
- Build a few pages without a template first: a page takes 10 to 20 seconds, a template of several hundred megabytes adds minutes.

Measured on LayOut 2026.1 for Windows:

- `Layout::LinearDimension.new(start, finish, height)` puts a positive height on the side `(dy, -dx)` of the direction of travel, with page y growing downwards. With `auto_scale = false` and `scale = 1.0 / 50`, a dimension between page points shows the model length.
- Stroke, arrows and font of a dimension live in sub-styles: `style.get_sub_style(Layout::Style::DIMENSION_LINE)` and its siblings, then `set_sub_style`. Setting them on the style itself changes nothing.
- `viewport.model_to_paper_point` follows a viewport that was turned or mirrored with `transform!`.
- `Layout::Label` placed its text away from the bounds it was given; the callout is a path and a text instead.
- `Layout::FormattedText.new("")` raises. A table sets column widths one by one; the given bounds do not stretch them.
- A document made from nothing has transparent paper, and so does a PNG exported with `print_paper_color` off.
- Raster rendering of a plain painted wall came out white where SketchUp showed a tint.

### Detail sheets from one scene per piece

Joinery and stone pages can follow the designer's own habit: one perspective scene per piece, with the walls hidden, and its plan and elevations drawn as standard views of that scene in LayOut. Measured on LayOut 2026.1 for Windows:

- `anchor` moves the whole viewport, frame included. When the anchored point lies far from the scene camera's target, as in an enlarged plan of one room taken from the whole-floor plan scene at 1:25, a frame the size of the sheet ends up beside the clip and the drawing comes out cut. A frame of 1100 x 800 mm worked there.
- A standard view (`view`) centres on the scene camera's target and keeps the viewport scale. Pin it with `anchor`, using a frame of about 300 x 240 mm around the page centre, then crop with `clip_mm`. `layout_build` renders before it anchors, because `model_to_paper_point` keeps the previous camera until a render; a missing render leaves the drawing off its place and cropped, which looks like a squashed drawing.
- A standard view draws everything the scene leaves visible along the line of sight, so a door in another room can stand in front of the cabinets. Isolate the piece with `tags_only`. Untagged top-level objects stay visible whatever the tags say: cut them away with a section plane, in a style that displays section cuts (`rendering_options['DisplaySectionCuts']`), because a style with section cuts off ignores the active plane. A parallel camera placed inside the room does not help, since SketchUp still draws what is behind its eye.
- A detail scene that hides a box, a mirror or another piece cannot show it in a standard view. Draw that view with shapes and dimensions between page points, from the numbers `model_survey` or an `eval` gave, and keep the plan as a viewport.
- Guides draw dashed in viewports when the style shows them. An infinite guide along one axis crosses every elevation and perspective that looks along it, on every sheet that uses those scenes.
- A top view of something under a stair or a wall cabinet shows only the top. Make a second scene without the covering tag for the plan, or draw the hidden outlines dashed.
- A perspective viewport keeps the scene camera's framing at the frame's aspect ratio. When the piece comes out small, build the frame k times larger (1.15 to 1.8), shift it, and crop it to the wanted frame with `clip_mm`. A scene whose camera frames the piece needs little of this.
- Turning: `rotate` 90 puts model x down and y to the right, 270 puts x up and y to the left. Choose the turn that puts the wall at the top of the plan and lines the plan up with the elevation under it: `left` view (looking +x) runs model y from right to left, `right` runs it left to right, `front` runs x left to right, `back` right to left.

Reading and saving the user's model:

- When the user's model is open, read it in place with an `eval` that changes nothing. When another model is open, `model.definitions.load(path)` inside `start_operation` and `abort_operation` reads it without opening it; check `model.path` first so the abort never hits the user's model.
- A group's material shows only on faces left with the default material. When a front's faces carry one material and its group another, the face material is what the model shows: name it, and ask about the other.
- `screenshot` with `scene` leaves that scene active. Before saving, select again the scene the user had active, so the model opens where they left it.
- SketchUp keeps one `.skb` backup, the version before the last save. Copy the `.skp` to a folder outside the synced one before the first save, and say where the copy is.

## Writing Ruby for eval

- Return a value JSON can carry: hashes, arrays, strings, numbers. Other objects come back as their `to_s`.
- Lengths are inches inside the API. Write `1500.mm`; convert results with `value.to_mm`.
- Wrap every model change in one operation, so one undo reverts it. Scene changes outside an operation flood the undo stack since SketchUp 2026:

```ruby
model = Sketchup.active_model
model.start_operation('Hide furniture tag in plan scene', true)
page = model.pages.find { |candidate| candidate.name == 'PL 04 Pontos elétricos' }
page.set_visibility(model.layers['mob.solto'], false)
model.commit_operation
```

- Never open a dialog (`UI.messagebox`, `UI.inputbox`, file panels): the call then waits for a click on the other machine.
- Never call `Sketchup.send_action`, `Model#save`, `Model#close` or `exit` unless the user asked for exactly that.
- Routines live in `scripts/ruby/`. Prefer improving a routine over repeating a long `eval`.

Model side:

| Need | Call |
|---|---|
| Add a scene | `model.pages.add(name, flags)`; flags such as `PAGE_USE_CAMERA \| PAGE_USE_LAYER_VISIBILITY \| PAGE_USE_SECTION_PLANES \| PAGE_USE_RENDERING_OPTIONS` |
| Update a scene from the current view | `page.update(flags)` |
| Tag visibility in one scene | `page.set_visibility(tag_or_folder, true_or_false)`; the scene must save tag visibility |
| Bind a style to a scene | `page.use_style = model.styles['DOC Linhas']` |
| Parallel camera | `Sketchup::Camera.new(eye, target, up, false)`; `camera.height = ...` is the parallel zoom |
| Section plane | `model.entities.add_section_plane(point, vector)`, then `plane.activate`; `model.entities.active_section_plane = nil` clears it |
| Planes a scene remembers | `page.active_section_planes` (SketchUp 2026) |
| Tags and folders | `model.layers.add(name)`, `model.layers.add_folder(name)`, `folder.add_layer(tag)` |
| Areas and lengths | `face.area` is in square inches, `edge.length` a Length; pass the parent transformation for scaled groups |
| Stable reference to an object | `entity.persistent_id` |
| Copy of the model | `model.save_copy(path)`; the open document keeps its own path |

LayOut side, all inside SketchUp:

| Need | Call |
|---|---|
| New document from a template | `Layout::Document.new(template_path)`; it has no path until saved |
| Open, save, export | `Layout::Document.open(path)`, `document.save(new_path)`, `document.export(path, page_range: '1,3-5')`; `.pdf`, `.png`, `.jpg`; the folder must exist |
| Pages and layers | `document.pages.add(name)`, `document.layers.add(name, shared)`, `page.set_layer_visibility(layer, bool)` |
| Viewport | `Layout::SketchUpModel.new(skp_path, Geom::Bounds2d.new(x, y, w, h))`, `document.add_entity(viewport, layer, page)` |
| Scene, scale, mode | `viewport.current_scene = viewport.scenes.index(name)`, `viewport.perspective = false`, `viewport.scale = 1.0 / 50`, `viewport.render_mode = Layout::SketchUpModel::VECTOR_RENDER`, `viewport.render` |
| Where a model point lands on paper | `viewport.model_to_paper_point(point3d)` |
| Move or resize a viewport | `viewport.transform!(Geom::Transformation2d...)`; there is no bounds setter |
| Crop | `viewport.clip_mask = Layout::Rectangle.new(bounds)`, with a rectangle not yet in the document |
| Text | `Layout::FormattedText.new(text, point2d, Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT)` |
| Custom auto-text | `document.auto_text_definitions.add(name, Layout::AutoTextDefinition::TYPE_CUSTOM_TEXT)`, then `definition.custom_text = value`; put `definition.tag` in a text |
| Table | `Layout::Table.new(bounds, rows, columns)`, `table[row, column].data = formatted_text` |
| Style of an entity | read `entity.style`, change it, assign it back; do this after `add_entity`, which resets earlier styles |

Dimension tied to the model, so it follows the geometry:

```ruby
start = Layout::ConnectionPoint.new(viewport, point_a, object_a.persistent_id.to_s)
finish = Layout::ConnectionPoint.new(viewport, point_b, object_b.persistent_id.to_s)
dimension = Layout::LinearDimension.new(Geom::Point2d.new(1, 1), Geom::Point2d.new(2, 1), 0.4)
document.add_entity(dimension, cotas_layer, page)
dimension.connect(start, finish)
style = dimension.style
style.set_dimension_units(Layout::Style::DECIMAL_CENTIMETERS, 0.1)
dimension.style = style
```

A connection point without a persistent id draws as disconnected (red) in LayOut. `point_a` and `point_b` are model-space points; the third argument of `LinearDimension.new` is the distance from the points to the dimension line, in paper inches. Put generated dimensions on the layer `IA cotas` and tell the user to check every one.

## What scripts cannot do

| Wanted | Instead |
|---|---|
| Touch a document open in LayOut | write a new file; the user opens it |
| Dimensions that follow the model | dimensions between page points with the viewport's scale: right when built, not updated when the model changes |
| Drop the model a template refers to | removing its viewports leaves the reference in the file; build without the template, or accept a file with two models |
| Tag, style or camera override per viewport | one scene per drawing |
| Update or relink model references | the user does it in LayOut (File > Document Setup > References). A template that already refers to the model by the same path keeps its own copy, and `add_entity` links every new viewport to that copy: scenes saved after its last update are missing until the reference is updated. A model saved under another path, such as a `v2` copy, loads fresh: the new pages read it, the template's own pages keep the old copy until the user relinks them, and the file carries both models |
| Insert scrapbook symbols | the user places them; texts and plain shapes can be scripted |
| Link a table to a spreadsheet | fill the table cell by cell, or the user imports the file |
| Named LayOut hatch patterns | image pattern fills only |
| DWG export | the user exports from LayOut |

Known traps: `Layout::SketchUpModel#scale=` requires an orthographic view. `document.save` with no path raises on a document made from a template. Raster export of very large pages can fail with "Rendering failed": use vector or hybrid, or lower the quality. On macOS, keeping one document open across several models in one run has crashed SketchUp.

## Calibrate on a new machine

Run once after installing, on a throwaway model: a 1000 x 1000 x 1000 mm box at the origin with a small second box beside one corner, saved to disk. Keep the results in the office standard file. The expected results below were measured on SketchUp 2026.1 for Windows; another release or macOS may differ, which is why the check exists.

1. `status` answers, and `eval '1 + 1'` returns 2.
2. Create a scene with `scenes`: view `top`, section at `[0, 0, 500]` with normal `[0, 0, -1]`. Take a `screenshot` from an angle. Expected: the lower half remains, with the cut face on top. The normal points to the side that is kept.
3. `layout_build` with that scene at scale 50 in a 100 x 100 mm frame. Expected: `model_to_paper_point` puts the two ends of a 1000 mm edge 20 mm apart, so `scale=` takes paper over model.
4. `layout_inspect` on the result reports the scene name, scale 0.02 and no modified flag.
5. Build a second page with `"mirror": true` and export. Expected: the small box changes side, and the scale stays.
6. `layout_export` to PNG. Expected: a one-page document writes `pagina.png`; a longer one writes `pagina_<n>_<page name>.png`.
7. Open the generated file in LayOut, change the box in SketchUp, save, and confirm LayOut offers to update the reference.

Stop and report if any result differs: later phases depend on these.
