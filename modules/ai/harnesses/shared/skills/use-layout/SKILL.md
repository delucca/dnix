---
name: use-layout
description: Builds, reads, edits and exports LayOut documents from a SketchUp model, with scaled viewports, dimensions, callouts, tables and PDF. Use for "gerar as pranchas", "adicionar cotas", "export the PDF", "what changed in my .layout". NOT for the model or its scenes (use-sketchup).
argument-hint: "[what to build, read, edit or export, and the .layout file or project folder]"
allowed-tools: Bash(python3 */use-sketchup/scripts/sketchup.py *), Bash(python */use-sketchup/scripts/sketchup.py *), Bash(python3 */use-layout/scripts/sheets.py *), Bash(python */use-layout/scripts/sheets.py *), Bash(python3 */use-layout/scripts/layout_file.py *), Bash(python */use-layout/scripts/layout_file.py *), Bash(uv run */use-layout/scripts/page_images.py *), Read, Write, Edit
---

# Use LayOut

Write LayOut documents from a SketchUp model and change existing ones into new files, then read every page made.

`$ARGUMENTS`, or the user's message when it is empty, says what to build, read, edit or export, and in which file or folder; ask for what is missing. Talk to the user in their language.

## Requirements

- The `use-sketchup` skill installed beside this one, its bridge running in a SketchUp 2026 or newer with any model open. For work on documents alone, a small model saves memory.
- The model a document shows must be saved: LayOut reads the file on disk.
- Python 3.8 or newer, no packages, for everything but `page_images.py`. That one needs `uv`, which installs the Pillow release pinned in the script, and runs where the exported pages are.

## How it works

- LayOut has no live control. The LayOut Ruby API runs inside SketchUp, through `use-sketchup`'s bridge and client, and reads and writes `.layout` files. Nothing reaches a document open in the LayOut app.
- Every output is a new file. No routine replaces a file or writes into the one it reads.
- A `.layout` is also a zip: `layout_file.py` reads it with neither program running.
- Each routine call holds SketchUp until it returns, for minutes on a large document.
- `{baseDir}` is this skill's folder; the client is `{baseDir}/../use-sketchup/scripts/sketchup.py`.

## Commands

```bash
python3 {baseDir}/../use-sketchup/scripts/sketchup.py status
python3 {baseDir}/../use-sketchup/scripts/sketchup.py --timeout 1800 run layout_build --args-file build.json
python3 {baseDir}/../use-sketchup/scripts/sketchup.py --out inspect.json run layout_inspect --args-file inspect-args.json
python3 {baseDir}/../use-sketchup/scripts/sketchup.py --timeout 1800 run layout_edit --args-file edit.json
python3 {baseDir}/../use-sketchup/scripts/sketchup.py --timeout 1800 run layout_export --args-file export.json
python3 {baseDir}/scripts/sheets.py lint build.json
python3 {baseDir}/scripts/layout_file.py pages house.layout
python3 {baseDir}/scripts/layout_file.py entities house.layout --page 15 --out page15.json
python3 {baseDir}/scripts/layout_file.py diff "Backup of house.layout" house.layout
uv run {baseDir}/scripts/page_images.py sheet check/R05 sheet.png
```

- On Windows the interpreter is `python` or `py`. In PowerShell pass arguments as UTF-8 files and read replies with `--out`, as `use-sketchup`'s `references/bridge.md` says.
- Each routine's header comment is its argument reference: read it before the first call.

## Routines and scripts

| Name | Does | Writes |
|---|---|---|
| `layout_build` | a new document from a page list: viewports by scene and scale, turned or mirrored, anchored and clipped; dimensions, callouts, tables, shapes, texts, images; edits to template pages, `remove` with an exact count; `export` in the same call | a new `.layout`, and its exports |
| `layout_inspect` | pages, layers, and each entity with its address `i`; `detail` for fonts, dimension points and lengths, table geometry, strokes, viewport turns; `points` for where model points land | nothing, unless `out` |
| `layout_edit` | a copy changed by address or by match with a count: `remove`, `move`, `text`, `dimension`, `table`, `style`, and `add`; checks everything before the first change | a new `.layout` |
| `layout_export` | PDF and one PNG per page, the paper colour printed | new files; creates the PNG folder |
| `sheets.py` | composes the `layout_build` argument from Python; `lint` estimates text that leaves the frame | the spec file |
| `layout_file.py` | `pages`, `refs`, `entities`, `diff` from the zip, without SketchUp | nothing, unless `--out` |
| `page_images.py` | `sheet`, `crop` and `diff` of exported pages, in paper millimetres | an image |

## Building sheets

1. A scene per drawing, made and saved with `use-sketchup`. Name that file as `model` in every build: without it the open model is used, and another project open in SketchUp builds the wrong drawings.
2. Every number from the model, through `use-sketchup`'s `find`, `rays`, `model_survey` and `model_info`, or from the user.
3. Compose the argument, with `sheets.py` when it fits. Run `lint` and read what it says; decide, do not chain the build to its exit code.
   When the document already has pages, match their fonts, sizes, colours and title placement: read one with `layout_inspect` and `detail` first.
4. Build two or three pages on blank paper first, with `export`, and read them. Then build on the template.
5. A new name for every output.
6. Compare each dimension value the build returns with the model.

`references/build.md` has the keys of a page, matching the pages already there, anchoring and clipping, detail sheets, elevations, perspectives and the times to quote.

## Changing a document someone works in

1. Find the current file: the user's, its `Backup of`, the last delivery. Note its size and time, and whether LayOut has it open.
2. Copy it, and read the copy: `layout_file.py`, then `layout_inspect` with `detail`.
3. Change it with `layout_edit`; use `layout_build` with the copy as template only to rebuild whole pages. Write to a new folder under the same file name when the sheets print the file name. Read the reply's `dimensions_moved` and `unasked_dimensions_changed` before going on.
4. Show that the pages nobody asked about are unchanged with `layout_file.py diff`.
5. Export the changed pages and read them.
6. Check the user's file's size and time again before saying which file is current and how to adopt it.

`references/edit.md` has the file's structure, an edit written out, and how the user adopts a new file.

## Finding what the user changed

`layout_file.py diff` against LayOut's own `Backup of <name>.layout`, or against the last delivery, lists pages and entities added, removed or changed, and what changed in each. The user's edits are theirs: a rebuild from an older copy loses them.

## Reading a page

Export at 170 dpi or more, look at a contact sheet of the set, then crop each region until its smallest text reads. On each page: each dimension on the right element with the model's value, each callout ending on what it names, no text over the frame, a title, another text or a drawing, no table cutting a line, each title's scale equal to its viewport's. `references/check.md` has the whole list.

## References

| Read | When |
|---|---|
| `references/build.md` | before composing a `layout_build` argument |
| `references/edit.md` | before touching a `.layout` the user has worked in |
| `references/api.md` | before writing Ruby against a document, when a routine raises, and before saying a script cannot do something |
| `references/check.md` | before calling any page done |

## Troubleshooting

| Symptom | Next step |
|---|---|
| `already exists` | nothing is replaced: choose a new name or folder |
| `nothing was built` or `nothing was saved`, with a list | a `remove`, `match`, `seen` or argument did not match: read each line, inspect the document again, correct the argument |
| `no scene named` | the model was not saved after its scenes were made: save it with `use-sketchup` |
| `no scene named ... as the template stores it` | the template keeps an older copy of the model: the user updates that reference in LayOut (File > Document Setup > References) and saves, or the model is saved under a new path; `references/api.md` |
| an anchored drawing comes out cut along one side | leave out `frame_mm` when giving `anchor`, `clip_mm` and `scale`: the routine sizes the frame |
| a dashed line crosses every elevation at one height | a guide in the model: `use-sketchup`'s `model_info` lists it |
| exported pages are black | the paper is transparent: export with the routines, which print the paper colour |
| a file twice the model's size | the template carried its own copy of the model: `references/api.md` |
| a viewport flagged modified | it was changed in LayOut: reset it there, or change its scene |
| a dimension with no number | its text landed on a drawing: move its line |
| a table's second line is cut | the row is too short for the font and padding: `references/check.md` |
| a title's scale is not the viewport's | read `scale` with `layout_inspect`; to change it, replace the view (`references/api.md`) |
| SketchUp is gone in a long build and the client says `may have run` | check that the process is gone and the output missing; `status` must show bridge 0.1.1 or newer; then build again. Never close or force-close a SketchUp that seems stuck |
| `unasked_dimensions_changed` is not empty, or a `dimensions_moved` entry says `wrong` | do not hand the file over: read which dimension, correct the op, build under a new name |
| `layout_file: ... is not a zip` | not a `.layout`, or a copy still being written |

## Hard prohibitions

- Never write into a `.layout` someone works in, and never replace a `.skp`, `.layout`, PDF or image: their work would be lost without a way back.
- Never build from a copy without checking the original's size and time just before: a newer save of theirs would be lost.
- Never start a build or export that holds SketchUp for minutes while someone works in it, without their go-ahead.
- Never call a page checked from its scale and framing: read its exported image.
- Never put a number on a sheet that did not come from the model or the user.
- Never report a file as written when the reply was lost: look for it first.
