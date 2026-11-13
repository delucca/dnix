---
name: projeto-executivo
description: Builds and reviews an interior-design projeto executivo in SketchUp and LayOut, with drawing scenes, scaled sheets, PDF and detailing guidance. Use for "montar o executivo", "gerar as pranchas", "detalhar a marcenaria", "revisar o executivo". NOT for modeling from scratch or renders.
argument-hint: "[fase ou pedido, e a pasta do projeto]"
allowed-tools: Bash(python3 */projeto-executivo/scripts/sketchup.py *), Bash(python */projeto-executivo/scripts/sketchup.py *), Read, Write, Edit
---

# Projeto executivo de interiores

Take an interior-design project from a SketchUp model to a reviewed set of construction sheets: read the model, prepare one scene per drawing, generate the LayOut document, export it, check it against the craft references, and guide the detailing the designer finishes by hand.

If `$ARGUMENTS` names a phase or a request, start there; otherwise ask what is needed and where the project folder is.

Talk to the user in their language. Text that goes on sheets is Brazilian Portuguese, in the wording of the office standard.

## Requirements

- SketchUp 2026 or newer with LayOut, on Windows or macOS, with the model open.
- Python 3.8 or newer on PATH, with no extra packages. On Windows, install it from python.org or the Microsoft Store.

## How it works

- `scripts/sketchup.py` talks to a bridge extension inside the running SketchUp and runs the routines in `scripts/ruby/` there. LayOut has no live control: the routines write `.layout` files, and the designer opens them.
- `references/` holds the craft knowledge. Each file marks where a rule comes from. Most of it is office and trade practice, not a standard, so present it as a reference and let the office standard and the manufacturer's manual win.
- Each project keeps its state in an `executivo/` folder beside the model, so a later session continues where this one stopped.

## Setup, once per machine

1. Check the bridge: `python3 {baseDir}/scripts/sketchup.py status` (`python` or `py` on Windows). When it reports no bridge state, run `install`, ask the user to restart SketchUp, and check again.
2. Find the office standard: ask where `padrao-escritorio.md` is. When the office has none, copy `assets/padrao-escritorio.md` to a folder the user chooses and fill it with them, one section at a time, from two or three finished projects when they have them. Until it exists, use the skill defaults and say so.
3. On a machine never calibrated, run "Calibrate on a new machine" from `references/api.md` and record the results in the office standard. Skipping it risks sheets at the wrong scale and plans cut on the wrong side.

## Start of every session

1. Read `executivo/projeto.md` in the project folder. When it is missing, create the folder and the file with: project and client, path of the model, path of the office standard, scope, sheet list with a status per sheet, decisions, and a log of what was generated under which name.
2. Read the office standard.
3. Run `status` and confirm with the user that the open model is the project's.
4. Read `references/api.md` before the first routine call.

## Phases

Work one phase at a time. End each phase by showing what was found or made and asking for approval, because every later phase builds on it and the designer signs the result.

### 1. Scope

Agree the sheet list before touching the model. Read `references/pranchas.md`, propose the set that fits the kind of project, and adjust it to the office's list. Record the agreed list in `projeto.md`. Ask what is missing instead of assuming: appliance models, finishes not yet chosen, which walls change.

### 2. Read the model

Run `model_info` and take a `screenshot`. Compare with `references/modelo-e-layout.md` and with the sheet list: tags and what they hold, existing scenes and what each saves, styles, section planes, loose geometry, unsaved changes. Report what each sheet still needs in the model. Fix nothing yet.

### 3. Prepare scenes

1. Propose the scene list: name, view, section plane, visible tags, style. Use the names the office already uses.
2. After approval, write the list to `executivo/specs/` and run `scenes`. It runs as one undo step and never replaces a scene unless told to.
3. Take a `screenshot` of every new scene and look at each image. Check the cut side, what is visible, and that nothing needed is hidden. Correct and repeat until each scene shows what its drawing must show.
4. Ask the user to save the model. LayOut reads the file on disk, so unsaved scenes do not exist for it.

Model changes beyond scenes, such as moving objects between tags, need the user's explicit go-ahead for that change.

### 4. Generate sheets

1. Read `references/representacao.md` for scales and the office standard for the drawable area of the sheet.
2. Write the `layout_build` arguments to `executivo/specs/`, following `assets/layout-spec-exemplo.json`: one page per sheet, viewports by scene with frame and scale, titles, title-block values.
3. Run `layout_build` with a new output name carrying the revision, such as `<projeto>-executivo-R00.layout`.
4. Run `layout_export` to PNG into a new folder under `executivo/conferencia/` and look at every page. Check framing, scale against title, clipped drawings, overlaps with the title block, legibility.
5. To correct, generate again under a new name. Tell the user which file is current and log it in `projeto.md`.

Once the designer starts working in a generated file, that file is theirs: follow "Protected manual work" in `references/modelo-e-layout.md`.

### 5. Detail and specify

The designer annotates in LayOut; guide and check. For each sheet, read the reference for its discipline (table below), say what the sheet must contain, propose dimensions strings, notes, legends and tables as text ready to paste, and flag every value that needs the manufacturer's manual or a site measurement. Build material codes, schedules and quantities with `references/especificacao.md`.

### 6. Review

Run the review in `references/revisao.md` over the current files: `layout_inspect` for scenes, scales and modified viewports; PNG pages for what is drawn; `model_info` for the model. Report findings grouped by sheet, each with where it is, why it matters on site, and the fix. Separate what was checked from what could not be checked from here, such as dimensions typed in LayOut.

### 7. Issue

Export the PDF with `layout_export` at high quality, under the office's file naming and revision. Confirm the sheet index matches the pages. List which sheets go to which trade, following `references/especificacao.md`.

## References

| Read | When |
|---|---|
| `references/pranchas.md` | choosing the sheet set; what each sheet must contain |
| `references/representacao.md` | scales, line weights, text sizes, dimensions, symbols, title block, standards in force, who signs what |
| `references/modelo-e-layout.md` | tags, scenes, styles, viewports, template, what is scripted and what is manual |
| `references/api.md` | calling routines, writing Ruby, limits of automation, calibration |
| `references/marcenaria.md` | drawing and dimensioning custom furniture, appliance niches |
| `references/marcenaria-materiais.md` | boards, edge banding, hinges, slides, sliding doors |
| `references/pedras-vidros.md` | countertops, shower enclosures, mirrors, metalwork |
| `references/acabamentos.md` | ceilings, floor and wall layout, baseboards, paint |
| `references/instalacoes.md` | electrical points, lighting, plumbing points, air conditioning |
| `references/medidas.md` | clearances and reference dimensions per room, heights of points |
| `references/especificacao.md` | material codes, schedules, memorial, quantities, general notes, delivery |
| `references/revisao.md` | survey, tolerances, clashes between disciplines, pre-issue checklist, site sequence |

Load only the files the current step needs.

## Craft rules

- The office standard wins over any default in the references. A blank field in it means the default applies.
- Say where a number comes from. A value marked as practice is a reference, never "conforme a norma".
- Appliance niches, sanitary ware points and hardware clearances come from the manual of the chosen model. Without the model, mark the dimension as pending instead of using a typical value.
- Dimensions for fabrication are project dimensions: stone, glass and furniture are measured on site before cutting. Keep that note on those sheets.
- Structure, electrical loads, plumbing, gas and anything the building rules restrict belong to a qualified professional. Position and coordinate; state on the sheet who sizes and signs.

## Troubleshooting

| Symptom | Next step |
|---|---|
| `no bridge state` | SketchUp is closed or the bridge is not installed: run `install`, restart SketchUp |
| `cannot connect` | in SketchUp, Extensions > Automation Bridge > Start; if the menu is missing, the extension did not load: check Extension Manager and its loading policy |
| a call seems stuck | SketchUp is busy rendering or a dialog is open on its screen: ask the user to look before doing anything else |
| `may have run` | inspect the model or the output folder first; the action may have completed |
| `already exists` | outputs are never replaced: choose the next revision name |
| `no scene named` in `layout_build` | the model was not saved after creating scenes |
| viewport flagged modified in `layout_inspect` | someone moved the camera inside LayOut: reset the viewport camera there, or fix the scene |

## Hard prohibitions

- Never replace or write into a `.layout` the designer is working in, and never overwrite a `.skp`, `.layout`, PDF or image: every output gets a new name.
- Never save, close or delete anything in the user's model without their request for that action.
- Never change the model outside an undoable operation.
- Never report a sheet as checked without having looked at its exported image, and never report a routine as done when its reply was lost.
- Never state that a drawing complies with a standard or that an intervention needs no responsible professional.
- Never invent a dimension, a product model or a finish: ask, or mark it pending.
