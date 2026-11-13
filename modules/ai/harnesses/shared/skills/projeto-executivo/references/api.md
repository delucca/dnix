# Driving SketchUp and LayOut

Read before the first script call in a session, before writing Ruby for `eval`, and when a call fails.

Signatures below come from the SketchUp Ruby API documentation (ruby.sketchup.com) and its issue tracker, as they stand for SketchUp 2026. Items under "Calibrate on a new machine" are behaviours the documentation leaves open: check them once per machine before trusting generated sheets.

## Contents

- How the pieces fit
- Client
- Routines
- Writing Ruby for eval
- What scripts cannot do
- Calibrate on a new machine

## How the pieces fit

- SketchUp has no outside API. The bridge is a small extension inside SketchUp that listens on `127.0.0.1`, takes one JSON request per connection and runs it on SketchUp's main thread.
- The bridge writes its port and a random token to `~/.sketchup-bridge.json` at start. The client reads that file; a request without the token is refused.
- LayOut has no live API. The LayOut Ruby API runs inside SketchUp and reads and writes `.layout` files. Nothing reaches a document that is open in the LayOut app, and saving a file that LayOut has open raises.
- A call blocks SketchUp's interface until it returns. Rendering viewports and exporting take from seconds to minutes.

## Client

```bash
python3 {baseDir}/scripts/sketchup.py install            # copy the bridge into SketchUp's Plugins folder
python3 {baseDir}/scripts/sketchup.py status             # SketchUp version, bridge version, open model
python3 {baseDir}/scripts/sketchup.py routines           # routines this skill ships
python3 {baseDir}/scripts/sketchup.py run model_info
python3 {baseDir}/scripts/sketchup.py run scenes --args - < cenas.json
python3 {baseDir}/scripts/sketchup.py eval 'Sketchup.active_model.title'
python3 {baseDir}/scripts/sketchup.py --timeout 1800 run layout_export --args '{"layout": "...", "pdf": "..."}'
```

On Windows the interpreter may be `python` or `py`. `--args -` and `eval -` read UTF-8 from standard input, which avoids shell quoting. Results print as JSON on stdout; errors go to stderr with exit code 1. Pass absolute paths with forward slashes.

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
| `model_info` | tags, scenes, styles, section planes, top-level objects with bounds in mm and persistent ids | nothing |
| `screenshot` | PNG of the view, optionally after switching to a scene | the active scene, when `scene` is given |
| `scenes` | creates scenes from a list: camera, section plane, visible tags, style | the model, in one undo step |
| `layout_build` | builds a new `.layout` from a page list: viewports by scene and scale, titles, texts, auto-text values | writes a new file |
| `layout_inspect` | pages, layers, and each entity's kind, layer, frame, scene, scale and modified flags | nothing |
| `layout_export` | PDF and one PNG per page | writes new files |

No routine replaces an existing file: give a new name for every output. `assets/layout-spec-exemplo.json` is a complete `layout_build` argument for an A3 sheet.

Paper coordinates in the arguments are millimetres from the top left corner of the page. The routines convert to the API's inches.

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
| Tag, style or camera override per viewport | one scene per drawing |
| Update or relink model references | the user does it in LayOut (File > Document Setup > References) |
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
