# The LayOut Ruby API

Read before writing Ruby against a `.layout` through `use-sketchup`'s `eval --file`, when a routine raises, and before telling the user a sheet cannot be changed by script.

A fact marked **measured** was seen on LayOut 2026.1 for Windows, inside SketchUp 2026.1. A fact marked **docs** comes from the API documentation (ruby.sketchup.com) and was not run here. Nothing was run on macOS.

## Contents

- How LayOut is reached
- Calls by need
- Dimensions
- Tables and texts
- Viewports
- Auto-text, paper and layers
- Export
- Memory, time and working folders
- What scripts cannot do
- The template that keeps its own model
- Calibrate on a new machine

## How LayOut is reached

- LayOut has no live API. The `Layout` module runs inside SketchUp and reads and writes `.layout` files; LayOut itself has only a C API. `Sketchup.send_to_layout(file)` only opens a file in the LayOut app.
- Nothing reaches a document open in the LayOut app, and `Document#save` raises when LayOut has the file open (docs, since 2019). Every routine writes a new file.
- `Layout::Document.open(path)` reads a file; `Layout::Document.new(path)` makes a new, untitled document from it as a template, and `save` without a path raises on it. `layout_edit` uses `new`, so the source is never the file written.
- A document made with `Layout::Document.new` and no template already holds a `Default` layer and the built-in auto-texts (`Author`, `Company` and others) (measured).

## Calls by need

| Need | Call |
|---|---|
| Pages and layers | `document.pages.add(name)`, `document.pages.reorder(page, index)`, `document.layers.add(name, shared)`, `document.layers.reorder(layer, index)`, `page.set_layer_visibility(layer, bool)` |
| Entities of a page | `page.nonshared_entities`; `document.shared_entities` for those on shared layers; `group.entities` inside a group |
| Add or remove | `document.add_entity(entity, layer, page)`, or `(entity, layer)` on a shared layer; `document.remove_entity(entity)` |
| Viewport | `Layout::SketchUpModel.new(skp_path, Geom::Bounds2d.new(x, y, w, h))`, then `add_entity` |
| Where a model point lands | `viewport.model_to_paper_point(point3d)` |
| Move, turn, mirror, resize | `entity.transform!(Geom::Transformation2d.translation(vector))`, `.rotation(centre, radians)`, `.scaling(centre, sx, sy)`; there is no bounds setter |
| Crop a viewport | `viewport.clip_mask = Layout::Rectangle.new(bounds)`, with a rectangle not yet in the document |
| Text | `Layout::FormattedText.new(text, point2d, Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT)` |
| Table | `Layout::Table.new(bounds, rows, columns)`, `table[row, column].data = formatted_text` |
| Style of an entity | read `entity.style`, change it, assign it back, after `add_entity`: `add_entity` resets a style set before it (measured) |
| Lock | `entity.locked?`, `entity.locked = false`; `layer.locked = false` before changing anything on a locked layer |
| Explicit transform | `entity.transformation` gives a `Geom::Transformation2d` or nil, `to_a` six values `[m11, m12, m21, m22, tx, ty]` (docs: `set!` takes that order; not run) |
| Methods a class has | `Layout::LinearDimension.instance_methods(false)` through `eval`: how the facts below were found |

Lengths are inches; the routines take millimetres and convert. Page y grows downwards.

## Dimensions

- `Layout::LinearDimension.new(start, finish, height)` puts a positive height on the side `(dy, -dx)` of the direction of travel (measured). Since LayOut 2026.0 a fourth argument takes `DIMENSION_LINE_ALIGNED`, `_VERTICAL` or `_HORIZONTAL` (docs).
- With `auto_scale = false` and `scale = 1.0 / 50`, a dimension between page points shows the model length. `style.set_dimension_units(Layout::Style::DECIMAL_METERS, 0.01)` with `suppress_dimension_units = true` shows 5750 mm as `5.75`; there is no `dimension_units=` (measured).
- Stroke, arrows, colour and font live in sub-styles: `style.get_sub_style(Layout::Style::DIMENSION_LINE)`, `DIMENSION_START_EXTENSION_LINE`, `DIMENSION_END_EXTENSION_LINE`, `DIMENSION_LEADER_LINE` and `DIMENSION_TEXT`, then `set_sub_style` and `dimension.style = style`. Set on the style itself they change nothing (measured). Arrows tried: `ARROW_SLASH_RIGHT`, `ARROW_SLASH_LEFT`, `ARROW_FILLED_CIRCLE`, `ARROW_OVERRUN`, `ARROW_T`, `ARROW_FILLED_TRIANGLE`.
- `start_offset_length` and `end_offset_length` set the gap of the extension lines; `dimension_vertical_alignment = Layout::Style::DIMENSION_TEXT_ABOVE` puts the text above the line (measured).
- The words: `dimension.text.display_text` is what shows (`"5.75"`); `plain_text` gives `<>`, the placeholder of the measured value; there is no `text.text` (measured).
- New words that keep the placed text: `words = dimension.text`, keep `style = words.style`, `words.plain_text = "0,78"`, `words.apply_style(style)`, `dimension.custom_text = true`, `dimension.text = words`. `plain_text=` resets the style to Arial 10, which is why the style read before goes back on. A new `FormattedText` assigned instead keeps its own position and gets a leader (measured). Custom words are fixed text: the dimension no longer shows a new length when it is stretched.
- The value follows the PC's decimal mark: a PC set to a point shows `10.15` (measured). `layout_build` takes `defaults.decimal_mark` and writes the value as fixed text with that mark.
- The four points are `start_connection_point`, `end_connection_point`, `start_extent_point` and `end_extent_point`; the extent points carry the measured direction. Judge a dimension by these and `text.display_text`, never by `bounds` (measured).
- Connected to the model: `Layout::ConnectionPoint.new(viewport, model_point, entity.persistent_id.to_s)` for each end, then `dimension.connect(start, finish)`. A connection point without a persistent id draws as disconnected, in red. Such a dimension follows the geometry; exploding a component, erasing geometry or changing the viewport's camera disconnects it (LayOut's help). The routines draw between page points instead: right when built, not updated when the model changes.
- `transform!` on a viewport carries every dimension connected to it. One connected by one end only has that end moved, and moved twice when the dimension is also moved itself (measured). Before setting its points: `scale = d.scale; d.disconnect; d.auto_scale = false; d.scale = scale`. The scripts that did this set the four points twice in a row; why one pass was not enough is not recorded, and `layout_edit` keeps the second pass.
- A dimension with auto scale takes its scale from what it is connected to; its stored `scale` can read 1.0 (measured on the user's own dimensions).

## Tables and texts

- `Layout::FormattedText.new("")` raises `ArgumentError: The passed in string is empty`: skip empty cells and empty labels (measured).
- A table sets its column widths one by one with `table.get_column(i).width = inches`, and row heights with `get_row(i).height`; the bounds given to `new` do not stretch them. `rows, columns = table.dimensions`. A cell's words are a copy: change `table[r, c].data` and assign it back (measured).
- A row must be taller than its font: a two-line cell at 5.5 pt needs a 4.6 mm row. At 4.2 mm the second line is cut even at 5.0 pt, because the cell padding does not shrink with the font (measured).
- Restyle words: `style = text.style`, set `font_family`, `font_size`, `text_bold`, `text_color`, then `text.apply_style(style)`. When the words change, `grow_mode = Layout::FormattedText::GROW_MODE_UNBOUNDED` lets the box fit them; then move it by its `bounds` before and after to keep a corner in place (measured).
- Fonts are family names that carry the weight: `font_family = 'Montserrat'` reads back as `Montserrat Medium`, and `Montserrat SemiBold` or `Montserrat Light` select a weight (measured).
- `Layout::Label` placed its text away from the bounds it was given (measured); a callout is a path and a text instead.
- Shapes: `Layout::Path.new(a, b)`, `append_point`, `close`; `Layout::Rectangle`, `Layout::Ellipse`. There is no arc among the routines' shapes. Fill: `style.solid_filled = true`, `style.fill_color`, `style.stroked = false` to drop the stroke (measured). Stroke patterns: `STROKE_PATTERN_SOLID`, `_DASH`, `_DOT`, `_DASH_DOT` and more (docs); `_SHORT_DASH` exists in 2026.1 (measured), though the docs list leaves it out.

## Viewports

- Scene index 0 of `viewport.scenes` is the last saved view, so scene N of the model is index N + 1. Take `viewport.scenes.index(name)` (docs; the routines do).
- `scale=` takes paper over model (`1.0 / 50`) and needs `perspective = false`; a 1000 mm edge then lands 20.0 mm apart and `scale` reads 0.02 (measured). `preserve_scale_on_resize = true` keeps it.
- The scene camera's target lands on the frame centre (measured). `view =` takes `TOP_VIEW`, `BOTTOM_VIEW`, `FRONT_VIEW`, `BACK_VIEW`, `LEFT_VIEW`, `RIGHT_VIEW`, `ISO_VIEW`; a standard view also centres on the target and keeps the scale.
- `model_to_paper_point` answers from the last render: after a view or scale change it still maps the old camera, which looks like a squashed drawing. Call `viewport.render if viewport.render_needed?` first (measured). It regressed in 2022 and 2023 builds and was fixed by 2025 (docs, issues 908 and 943); on 2026.1 it was exact.
- Turning: `transform!(Geom::Transformation2d.rotation(centre, turns * Math::PI / 2))` turns it clockwise on the sheet; build the frame with width and height swapped around the same centre; mirror with `scaling(centre, -1, 1)` before turning, so a mirrored ceiling plan matches the plan turned the same way. `model_to_paper_point` follows the turn and the mirror (measured).
- In the file a turned viewport stores `m11 = 0, m12 = -1, m21 = 1, m22 = 0` for a quarter turn clockwise (measured); `layout_file.py` and `layout_inspect` with `detail` read the turn from it.
- `clip_mask` crops; a clipped viewport's `bounds` end at the clip (measured).
- `scale=` recentres the view: neither `transform!` nor `preserve_scale_on_resize = false` keeps the drawing with the frame, and growing the frame first loses part of the drawing (measured). To change a view's scale, replace it:
  1. record a model probe point's paper position with `model_to_paper_point`, and the old view's scene, standard view, `render_mode` and `line_weight`;
  2. disconnect its dimensions, keeping their scale (above), and `remove_entity` the view;
  3. `Layout::SketchUpModel.new(skp, large_bounds)`, `add_entity` on the viewport layer, `current_scene`, `view`, `perspective = false`, `scale`, `render_mode`, `line_weight`, `display_background = false`, a rotation if any;
  4. render, translate until the probe lands where it was, set `clip_mask`, render again.
  `layout_edit` does not do this; write it as an `eval`.
- A viewport's methods in 2026: `camera_modified?`, `layers_modified?`, `style_modified?`, `clip_mask=`, `current_scene=`, `dash_scale=`, `display_background=`, `line_weight=`, `perspective=`, `preserve_scale_on_resize=`, `render_mode=`, `render_needed?`, `reset_camera`, `reset_layers`, `reset_style`, `scale=`, `view=` (measured).

## Auto-text, paper and layers

- Custom auto-text: `document.auto_text_definitions.add(name, Layout::AutoTextDefinition::TYPE_CUSTOM_TEXT)`, `definition.custom_text = value`; a text shows it through `definition.tag`. It is the only kind a script fills; the model-bound kinds (scene name, scale, section name and others) exist in every document and cannot be added or changed (docs). `FormattedText#display_text(page)` shows what resolved.
- Page number and count: `TYPE_PAGE_NUMBER` and `TYPE_PAGE_COUNT`, `number_style = NUMBER_STYLE_ARABIC_PADDED`; both need `start_page = document.pages.first` and `start_index = 1`, or the count starts elsewhere (measured). Tags `<PageNumber>` and `<PageCount>`.
- Paper: `info = document.page_info`; `width` and `height` in inches, refused outside 1 to 200; there is no paper by name (A3 is 16.535 x 11.693 in) (docs). Margins: `left_margin` and the others; `color`, `print_paper_color`, `show_margins` (measured).
- A shared layer shows on every page: `document.layers.add(name, true)`; what is on it is in `document.shared_entities`. Unlock the layer before removing from it, and lock it again after (measured).
- `get_attribute` and `set_attribute` work on documents, pages and entities since LayOut 2026.0 (docs): a routine could tag what it made.
- LayOut's label tool reads only some attribute dictionaries of the model (`dynamic_attributes`, `SU_DefinitionSet`, `SU_InstanceSet`) (a 2020 forum post, not verified on 2026).

## Export

- Resolution is set on the document, not passed: `document.page_info.output_resolution = Layout::PageInfo::RESOLUTION_HIGH` (or `image_output_resolution`) before `export`; it stopped being an export option in 2023.1 (docs). Image export takes `dpi:`.
- `page_range: "1,3-5"` counts from 1 (LayOut 2024.0); `start_page` and `end_page` count from 0 (docs). The folder must exist; `layout_export` creates it.
- A document made from nothing has transparent paper, and a PNG of paper that is not printed is transparent: most viewers show it black. Set `page_info.color` to white and `print_paper_color = true`; a template-based document exported black pages until that was set before exporting (measured).
- PNG names: one page writes the given name; several write `<stem>_<n>_<page name>.png` with `n` padded to the digits of the page count, even when one page of many is exported (measured with another stem). The routines use `page.png`.
- Raster export of very large pages can fail with "Rendering failed": use vector or hybrid, or a lower quality (docs).
- Formats: `.pdf`, `.png`, `.jpg`. DWG is exported by the user in LayOut.

## Memory, time and working folders

- The bridge frees what a call opened after each reply (`use-sketchup`'s `references/bridge.md`). Bridge 0.1.0 did not, and SketchUp died in the third build of a 1 GB document: `status` must show bridge 0.1.1 or newer before a long series (measured).
- Inspecting a 550 MB document added 2.5 GB to SketchUp's private memory the first time and 26 MB the next; after a 24-page build SketchUp held 20 to 21 GB (measured).
- Opening a 1.65 GB document read-only needed the client's `--timeout 900` (measured). Times by file size are in `build.md`.
- A SketchUp that dies leaves the documents' working folders in `%LOCALAPPDATA%/SketchUp/SketchUp <year>/LayOut/working` (103 folders, 11 GB once). The LayOut app uses the same folder: ask before deleting anything there.
- On macOS, keeping one document open across several models in one run has crashed SketchUp (docs, issue tracker; not seen here).

## What scripts cannot do

| Wanted | Instead |
|---|---|
| Touch a document open in LayOut | write a new file; the user opens it |
| Update or relink a model reference | the user does it in LayOut: File > Document Setup > References. No method exists in `Layout::Document` or `Layout::SketchUpModel` (checked against the docs) |
| Tag, style or camera override per viewport | one scene per drawing, made with `use-sketchup` |
| Dimensions that follow the model | page-point dimensions with the viewport's scale, rebuilt when the model changes; or connection points (above) |
| Drop the model a template refers to | removing its viewports leaves the reference in the file: see the next section |
| Insert scrapbook symbols | the user places them; texts and plain shapes can be scripted |
| Link a table to a spreadsheet | fill the table cell by cell; a linked table loses edits made in it when its reference updates (LayOut's help) |
| Named hatch patterns | image pattern fills only |
| DWG export | the user exports from LayOut |
| Open the result in LayOut and look | export and read the pages; say that nothing was seen in the LayOut app |

## The template that keeps its own model

- A template that already refers to the model keeps its own stored copy of it, and `add_entity` links every new viewport of the same path to that copy (measured: a fresh `SketchUpModel` saw a new scene, and lost it once added to a document made from the template). Scenes saved after the template's last update are then missing: `layout_build` raises `no scene named ... as the template stores it`.
- Way out 1: the user opens the template in LayOut, updates the reference (File > Document Setup > References) and saves it. LayOut also offers the update when it opens a document whose model changed; accepting it changes no sheet when no viewport uses the changed scenes, and the update lasts only once the user saves in LayOut (measured).
- Way out 2: save the model under a new path (`use-sketchup`'s `save` with `as`): new viewports load it fresh, the template's own pages keep the old copy until the user relinks them, and the file carries both models (measured).
- The cost is file size. A 554 MB template gave 1.1 GB outputs; one file reached 2.2 GB holding three copies of the model. Building without a template, or on a template that holds only a frame and title block, avoids it. Whether a relink in LayOut shrinks the file was not verified.

## Calibrate on a new machine

On the throwaway box of `use-sketchup`'s calibration, saved, with its top-view scene cut at 500 mm. Each expected result was measured on LayOut 2026.1 for Windows; another release or macOS may differ. Report every difference: placing on the sheet depends on these.

1. `layout_build`, no template: that scene at scale 50 in a 100 x 100 mm frame. Then `layout_inspect` with `points` for two ends of a 1000 mm edge. Expected: 20.0 mm apart; the scene name, `scale` 0.02 and no modified flag.
2. A second page of the same scene with `"mirror": true`, and a third with `"rotate": 90`, `layout_inspect` with `detail`. Expected: the small box changes side and the scale stays; `rotation` 90 and `mirrored` true where built so.
3. `layout_export` to PNG. Expected: `page_1_<name>.png` and the next pages, numbers padded to the page count, white paper.
4. `layout_file.py entities` on the built file. Expected: the same kinds, order and frames as `layout_inspect`.
5. Open the built file in LayOut, change the box in SketchUp, save, reopen in LayOut. Expected: LayOut offers to update the reference. Only the user can see this.
