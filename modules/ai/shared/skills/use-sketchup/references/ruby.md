# Writing Ruby for eval

Read before writing Ruby for `eval` or a one-off `.rb` file. Signatures come from the SketchUp Ruby API documentation (ruby.sketchup.com) for SketchUp 2026; facts marked with a version were seen on SketchUp 2026.1 for Windows.

## Contents

- Rules
- The kit
- Model side
- Reading
- Changing
- Geometry inside groups
- Saving and switching models

## Rules

- The API calls tags layers (`model.layers`, `entity.layer`) and scenes pages (`model.pages`, `Sketchup::Page`); this skill says tag and scene.
- Prefer a routine: `find`, `rays`, `model_info` and `model_survey` answer most reads. For a one-off, write a `.rb` file with a header comment and `run` it with `--args`, or send it with `eval --file`.
- Return a value JSON can carry; the reply is the last expression (see `bridge.md`). Write large results to a file with `Kit.write_json` and return counts.
- Lengths are inches inside the API. Write `1500.mm`; convert results with `value.to_mm`, or with the kit.
- Wrap every model change in one operation, so one undo reverts it and an error rolls it back. Scene and camera changes are undoable since SketchUp 2026, and outside an operation each one lands on the undo stack:

```ruby
load '{baseDir}/scripts/ruby/kit.rb'   # the kit's absolute path, with forward slashes
kit = SUBridge::Kit
kit.expect_model('expect_model' => 'house.skp')
kit.operation('Hide loose furniture in the plan scene') do |model|
  page = model.pages.find { |candidate| candidate.name == 'Plan 04 Electrical' }
  page.set_visibility(model.layers['Loose furniture'], false)
  page.name
end
```

- Operations do not nest: starting one commits the one already open. Never start one inside `Kit.operation` or `Kit.with_file`.
- Check the open model first with `Kit.expect_model`: another project may be open in the user's SketchUp.
- A read changes nothing, not even to see through something: a survey that hid and unhid objects so a ray could pass marked the model modified and left undo entries. Use `rays` with `skip_tags`.
- Never open a dialog (`UI.messagebox`, `UI.inputbox`, file panels): the call then waits for a click at the machine.
- Never call `Sketchup.send_action`, deprecated in SketchUp 2026.2 as asynchronous and fragile: build a `Sketchup::Camera` and assign `view.camera`. Never call `Model#save`, `Model#close` or `exit` unless the user asked for exactly that; saving goes through the `save` routine.
- Never call the API from a Ruby `Thread`; the bridge already runs each call on SketchUp's main thread.
- `model.path` uses backslashes on Windows: `Dir.glob(File.join(File.dirname(model.path), '*'))` found nothing until the path was turned to forward slashes.
- Shipped Ruby keeps to syntax Ruby 2.6 parses; SketchUp 2026 itself runs Ruby 3.2.2.

## The kit

`scripts/ruby/kit.rb` defines `SUBridge::Kit`. A routine of this skill loads it with `load File.join(File.dirname(__FILE__), 'kit.rb')`; a routine of `use-layout` or `use-enscape` with `load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')`; an `eval` with the kit's absolute path.

| Function | Does |
|---|---|
| `inches(mm)`, `millimetres(length)`, `point_mm(point)`, `box_mm(box)`, `point3d([x, y, z])` | converts between millimetres and the API's inches; `box_mm` gives `{ min:, max: }` or `nil` for an empty box |
| `fetch(args, key)` | the argument, or `ArgumentError` naming it |
| `model`, `saved_model_path` | the open model; its path when it is saved and unmodified |
| `operation(name) { \|model\| }` | one undoable operation, aborted on any error |
| `expect_model(args)` | raises unless the open model's path ends with `args['expect_model']` at a folder boundary, case and slashes ignored |
| `new_file(path)`, `new_folder(path)`, `write_json(path, value)` | create missing folders; refuse to replace a file or fill a folder that holds one |
| `entity(id)` | the entity with that persistent id at any depth |
| `display_name(entity)`, `decode_name(text)` | the instance name, else the definition's, decoded |
| `world_transformation(entity)`, `world_scale(transformation)` | from the entity's coordinates to the model's; the scale along each axis |
| `select_page(page)` | selects a scene with no animated transition |
| `with_file(path) { \|definition\| }` | loads another `.skp` as a definition inside an operation that is always aborted |

`frame` and `frame_mm` serve LayOut and are described in `use-layout`.

## Model side

| Need | Call |
|---|---|
| Add a scene | `model.pages.add(name, flags)`; flags such as `PAGE_USE_CAMERA \| PAGE_USE_LAYER_VISIBILITY \| PAGE_USE_SECTION_PLANES \| PAGE_USE_RENDERING_OPTIONS`. `Pages#add` makes a duplicate name unique only since 2026.0: check names first |
| Update a scene from the current view | `page.update(flags)` |
| Tag visibility in one scene | `page.set_visibility(tag_or_folder, true_or_false)`; the scene must save tag visibility |
| Bind a style to a scene | `page.use_style = model.styles['Drawing lines']` |
| Parallel camera | `Sketchup::Camera.new(eye, target, up, false)`; `camera.height = ...` is the parallel zoom |
| Perspective camera | `Sketchup::Camera.new(eye, target, up, true, fov)` |
| Section plane | `model.entities.add_section_plane(point, vector)`, then `plane.activate`; `model.entities.active_section_plane = nil` clears it |
| Planes a scene remembers | `page.active_section_planes` (SketchUp 2026) |
| Tags and folders | `model.layers.add(name)`, `model.layers.add_folder(name)`, `folder.add_layer(tag)` |
| Stable reference to an object | `entity.persistent_id`; `model.find_entity_by_persistent_id(id)` |
| Image of the view | `view.write_image(filename:, width:, height:, antialias: true)`, at most 16000 px a side |
| Copy of the model | `model.save_copy(path)`; the open document keeps its own path |

## Reading

**Names.** Unnamed groups report an empty `name`: use the definition's, as `Kit.display_name` does; a script that looked up `g.name` failed on `Group#302`, which was the definition's name. Downloaded components arrive MIME encoded (`=_UTF-8_Q_..._=`, `=C3=A7` bytes, `_` for spaces) or with `+` for spaces, and IFC imports end in `.IFC`; regular expressions on names must allow `+`, or match the decoded name. Many objects are only `Group#12` or `Component#3`, and some components hold the product in `definition.description` instead of the name. Tag names can carry trailing spaces and typos: copy them from `model_info`, never retype them.

**Materials.** Read both sides of a face: wall finishes often sit on the back face, and a per-room face tally misses walls that cross rooms. A ray from inside the room returns the face actually seen, with its `material` and `back_material`. A group's or component's material shows only on faces left with the default material; when a front's faces carry one material and its group another, the face material is what the model shows.

**Areas and boxes.** `face.area(transformation)` is in square inches (times 0.0254² for m²); pass the transformation from the face's coordinates to the model's. `edge.length` is a `Length` in inches. `entity.bounds` is in its parent's coordinates: a world box comes from the eight corners of `definition.bounds` transformed by the world transformation, as `find` does. `Transformation#xaxis` is always a unit vector, so `t.xaxis.length` is 1 even in a scaled group, and an area or a scale computed from it is wrong under scaling: `Kit.world_scale` transforms a 100 mm vector instead. Not verified: while the user has a group or component open for editing (`model.active_path` is not `nil`), SketchUp is known to report some positions relative to that open context, so boxes and ray points may shift; check `model.active_path` before trusting them.

**Rays.** `model.raytest([point, vector], true)` returns `[hit_point, path]` or `nil`; the path lists the groups and components from the top and ends with the face. To pass a hit, cast again from `hit.offset(vector, 0.05.mm)`. A ray down from high up meets the roof first. A face's normal turned into world coordinates needs the inverse transpose of the path's transformation under uneven scale; `rays` does this.

**Scenes.** `page.layers` lists the tags a scene hides and `page.layer_folders` the folders. When `page.use_hidden_layers?` is true, a tag shows in that scene unless the scene hides it or its folder; otherwise its global `tag.visible?` rules. A scene's camera is `page.camera`, readable without selecting the scene. `plane.get_plane` returns `[a, b, c, d]` with `d` in inches: the plane's point is `-d * [a, b, c]`, and `[a, b, c]` points to the side that stays.

**Styles.** A style's settings are read through `model.rendering_options` (`RenderMode`, `Texture`, `EdgeDisplayMode`, `DrawSilhouettes`, `SilhouetteWidth`, `DisplaySectionCuts`, `SectionCutFilled`, `SectionCutWidth`, `DrawBackEdges`, `SectionDefaultFillColor`, `BackgroundColor`, `HideConstructionGeometry`), which belong to the selected style only. Reading another style means selecting it, which changes the model: look at a scene that uses it through `screenshot` instead, or ask first. `model.styles.add_style(path, false)` loads a `.style` file, a change to the model.

**Textures.** `texture.width` and `height` are the repeat size in inches. Textures can be stretched: one floor read 69 x 70 cm per tile against a 72 x 72 cm product, so a tile size never comes from a texture. The repeat on a face comes from UV probes 1000 mm apart:

```ruby
writer = Sketchup.create_texture_writer
helper = face.get_UVHelper(true, false, writer)
uvq = helper.get_front_UVQ(point)
u = uvq.x / uvq.z
v = uvq.y / uvq.z
```

`material.texture.write(path)` exports a material's image (4096 px seen).

**Other files and data.** `Kit.with_file` reads another saved `.skp` without opening it; loading the open model's own file raises "You cannot insert a component or model into itself". A loaded definition carries the file's section planes. `Sketchup.extensions` lists each extension's `name`, `version` and `loaded?`. `require 'rexml/document'` works in SketchUp 2026. `AttributeDictionary#each_pair` needs a block: inside `map` it raised `LocalJumpError: no block given`; use `dictionary.keys.map { |key| [key, dictionary[key]] }`. `Klass.instance_methods(false)` and `Klass.constants` show what a class offers when the documentation is thin.

**The modified flag.** A model freshly opened reads `modified: true` before anything writes to it (2026.1): do not take it for someone's unsaved edit.

## Changing

**A scene's camera** can be set without selecting the scene, inside an operation and with no `page.update`: `page.camera.set(eye, target, up)`, then `page.camera.perspective = true` and `page.camera.fov = 35`.

**Tags.** Before hiding tags, make Untagged active (`model.active_layer = model.layers[0]`): hiding the active tag makes another one active, and hiding a folder that holds the active tag fails without a word. `tag.folder = folder` (check `respond_to?(:folder=)`) moves a tag into a folder. To show a tag in some scenes only, `page.set_visibility(tag, visible)` on every scene that saves tag visibility, as the `tags` routine does.

**Placing.** `entities.add_instance(definition, transformation)`. `Geom::Transformation.axes(origin, xaxis, yaxis, zaxis)` places a component whose own axes are known, for example x along a wall and y out of it: `Geom::Transformation.axes(point, Y_AXIS, X_AXIS.reverse, Z_AXIS)`. A copy that keeps a sample's pose relative to its host: `host.transformation * (sample_host.transformation.inverse * sample.transformation)`.

**Swapping a product.** `instance.definition = other` keeps the instance's name, tag and transformation. The old definition stays in the model with no instances, so the swap reverts in one line.

**Recolouring.** Walk the definition and change `material` and `back_material` only where they equal the old material; raise when a nested definition has `count_instances > 1`, since the change would reach its other copies.

**Erasing.** Look each object up by persistent id, check that the count found equals the count expected, then `entities.erase_entities(list)` inside one operation.

**A manufacturer's `.skp`.** Downloaded product files are often showcases, not blocks: colour variants, beam cones, a ceiling sample, labels, and families exported from other software as nested children. Load it with `model.definitions.load(path)`, copy the wanted instances into a new definition, re-origin it with `entities.transform_entities`, then remove only the definitions the load brought that have no instances; never `definitions.purge_unused`, which also removes the user's own unused definitions. 3D Warehouse downloads need the user's signed-in session: a script gets 401.

**A material from an image.** `material = model.materials.add(name)`, `material.texture = path`, `material.texture.size = [45.mm, 45.mm]`, then set it as both `material` and `back_material` on the faces.

**A revolve.** `face.followme(circle_edges)` with the circle centred on the axis and wider than the profile, so it touches no profile edge; then erase the leftover path edges.

## Geometry inside groups

Measured on SketchUp 2026.1 for Windows, cutting round holes for recessed luminaires in ceiling groups:

- Geometry added to `group.entities` lives in the group's coordinates. Ceiling groups carried an uneven scale (1.64 x 1.69, 0.91 x 0.65), so circles drawn there with `add_circle` came out as ellipses up to 305 x 314 mm for a 186 mm hole.
- Build the shape in world coordinates and map each point into the group with the inverse of its world transformation. For a hole: 48 points on the world circle, `entities.add_curve(ring + [ring.first])`, the disc face bounded only by those edges, `pushpull` by the slab's thickness in local units, then mark the wall's vertical edges soft and smooth. An `ArcCurve` cannot stay round under uneven scale.
- Copies of a group share one definition until edited, so a hole in one appears in the other. Call `make_unique` first when `definition.count_instances > 1`. The same holds for any edit inside a group or component: it changes the definition.
- To close a wrong hole, erase its wall faces together with all their edges; both slab faces heal. A face's hole count is `face.loops.size - 1`.
- Check the result in world coordinates: map the inner loop's vertices out, compare their extents with the target, and cast a ray up the centre to see it pass.

## Saving and switching models

- Save through the `save` routine, only when asked. `model.save` writes the file and keeps one `.skb` beside it, the version before the last save. When the user has saved since the state wanted, that `.skb` is the only older copy: copy it out at once.
- `model.save(new_path)` is a Save As: the open document switches to the new path, and a 0-byte `.skb` appeared beside it (2026.1). `model.save_copy(path)` writes a copy and keeps the open document's path; it raises on a model never saved.
- LayOut and Enscape read the saved file: a change exists for them only after a save.
- To open another model, refuse when the open one is modified, then let the reply leave before SketchUp switches: `UI.start_timer(0.5, false) { Sketchup.open_file(path, with_status: true) }`. Then `wait --model` for the new path.
