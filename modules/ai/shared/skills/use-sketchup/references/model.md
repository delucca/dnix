# Scenes, tags and styles for drawings

Read before creating scenes that a LayOut sheet will show. Sources: **[O]** SketchUp's help or release notes, **[A]** the API documentation, **[U]** practice reported by experienced users; a fact with a version was seen on SketchUp 2026.1 for Windows.

The user's or office's names for tags, scenes and styles win. Use the ones the model already has, and never rename a tag, scene or style without asking.

## Contents

- What a drawing scene needs
- Tags
- Plans
- Elevations and sections
- Keeping objects out of a drawing
- Styles and guides

## What a drawing scene needs

- SketchUp decides what a drawing shows (tags), how (style), from where (camera) and where it cuts (section plane), and saves all four in a scene. LayOut decides scale, place on the sheet, dimensions, text and the title block [O].
- One scene per drawing [O]. LayOut's API cannot override a viewport's tags, style or camera [A], so everything a sheet shows is settled in its scene. The `use-layout` skill builds the sheet from the scene.
- A technical drawing needs a parallel camera: LayOut scales only orthographic views [O]. `scenes` makes parallel cameras unless an entry asks for `perspective`.
- A scene's description can feed the drawing's title in LayOut through auto-text [O].
- Look at every new scene with `screenshot` before a sheet uses it, and again after a model change. Two scenes whose images come out identical are not two drawings: `screenshot` lists them under `identical`.

## Tags

- Loose edges and faces stay untagged inside groups and components; the tag goes on the outer group or component [U]. One object, one tag [U].
- Tag names are unique across the model, folders included [U].
- A component suits what repeats, and what needs a name and attributes that LayOut can show; a group suits a single piece [U].
- Keep the model light: purge unused items and check downloaded components before they come in [O].
- A tag created after a scene was saved is visible in that scene. Scenes saved before a new tag show its objects until each scene hides it: `tags` with `visible_in` sets it on every scene that saves tag visibility.
- An object on a tag from another room or floor stays visible when that room's tags are hidden. A mixer on an upstairs tag showed in a ground-floor drawing (2026.1): `find` with `region_mm` around the drawing lists every object there with its tag.

## Plans

- Plans of different disciplines share one camera and one section plane and differ only in visible tags: build each from the plan scene with `base` and `tags_off`, so they line up on the sheets.
- A plan's section plane sits below the ceiling and above counters and sills, commonly 1.5 m above the floor. A plan cut above the ceiling shows the ceiling or the roof (2026.1: a plan re-cut at 2.89 m had to go back to 2 m).
- An enlarged plan of one room needs its own scene: LayOut puts the scene camera's target at the centre of the viewport, so a room away from the plan's target cannot be centred from the plan scene. Copy the plan scene with `base` and give it a camera straight above the room, with `up` `[0, 1, 0]` and a `height_mm` that holds the room.
- A ceiling plan has no native command [U]. One method: a camera looking up (`view` `bottom`) and a section plane just below the ceiling whose normal points up, so the ceiling stays. LayOut then mirrors the viewport so it reads in the plan's orientation, and its text and dimensions go in LayOut, since text in the model would read mirrored. Ask whether the office has its own method.
- A top view of something under a stair or a wall cabinet shows only the top. Make a second scene without the covering tag for that plan.

## Elevations and sections

- An elevation is a parallel camera square to the wall, with its own section plane just in front of what must show and its normal pointing at the wall, the side that stays. Name each plane uniquely: when several planes share a name, `scenes` can pick one only by `use_id`. One model had four planes all named `Section 1` (2026.1).
- Make every section plane before saving the first scene that should not show it: a plane created later appears in older scenes [O].
- Cameras that framed wall elevations well (2026.1): the eye 40 m back on the side the plane removes, looking along the plane's normal; the target 1 m past the plane; `height_mm` = max(height range, width range / 1.55) x 1.12, where 1.55 was the width-to-height ratio of the view.
- A section is a vertical plane with a camera square to it.

## Keeping objects out of a drawing

- `tags_only` hides every other tag, but untagged top-level objects stay visible whatever the tags say (doors, a shower box, loose faces in 2026.1). Cut them away with a section plane, in a style that displays section cuts (`DisplaySectionCuts`): a style with section cuts off ignores the active plane.
- A parallel camera placed inside a room does not help: SketchUp still draws what is behind its eye.
- A standard view in LayOut draws everything the scene leaves visible along the line of sight, so a door in another room can stand in front of the cabinets. Isolate the piece in its scene with tags and a section plane.

## Styles and guides

- Section fill per material is not reliably native [U]. The options are one fill colour in the style, a section extension the office already uses, or a fill drawn in LayOut, which does not follow the model.
- Guides draw as dashed lines in LayOut viewports when the style shows construction geometry (`HideConstructionGeometry` false). An infinite guide along one axis crosses every elevation and perspective that looks along it, on every sheet that uses those scenes: one guide at 1.10 m above a floor crossed a whole sheet set (2026.1). `model_info` lists guides and whether the current style shows them; ask before deleting one.
