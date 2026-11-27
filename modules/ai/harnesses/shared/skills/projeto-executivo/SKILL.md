---
name: projeto-executivo
description: Builds and reviews an interior-design projeto executivo in SketchUp and LayOut, with drawing scenes, dimensioned and specified sheets, PDF and detailing guidance. Use for "montar o executivo", "gerar as pranchas", "detalhar a marcenaria", "revisar o executivo". NOT for modeling from scratch or renders.
argument-hint: "[fase ou pedido, e a pasta do projeto]"
allowed-tools: Bash(python3 */projeto-executivo/scripts/sketchup.py *), Bash(python */projeto-executivo/scripts/sketchup.py *), Bash(python3 */projeto-executivo/scripts/sheets.py *), Bash(python */projeto-executivo/scripts/sheets.py *), Read, Write, Edit
---

# Projeto executivo de interiores

Take an interior-design project from a SketchUp model to a set of construction sheets a trade can build from: read the model in depth, prepare one scene per drawing, compose sheets with dimensions, callouts and schedules, read every exported page critically, and guide what the designer finishes by hand.

A drawing at scale inside a frame is the base of a sheet, not a sheet. `references/prancha-pronta.md` says what a finished one holds.

If `$ARGUMENTS`, or the user's message where nothing fills it, names a phase or a request, start there; otherwise ask what is needed and where the project folder is.

Talk to the user in their language. Text that goes on sheets is Brazilian Portuguese, in the wording of the office standard.

## Requirements

- SketchUp 2026 or newer with LayOut, on Windows or macOS, with the model open.
- Python 3.8 or newer on PATH, with no extra packages. On Windows, install it from python.org or the Microsoft Store.

## How it works

- `scripts/sketchup.py` talks to a bridge extension inside the running SketchUp and runs the routines in `scripts/ruby/` there. LayOut has no live control: the routines write `.layout` files, and the designer opens them.
- `scripts/sheets.py` composes the specification `layout_build` takes: plan and elevation viewports, chains of dimensions, callouts, schedules, and a check for text that leaves the sheet.
- `references/` holds the craft knowledge. Each file marks where a rule comes from. Most of it is office and trade practice, not a standard, so present it as a reference and let the office standard and the manufacturer's manual win.
- Each project keeps its state in an `executivo/` folder beside the model, so a later session continues where this one stopped.
- `{baseDir}` in commands is this skill's folder.

## When the designer drives it

The skill runs on the machine that has SketchUp, in whatever agent the designer uses there: Claude Code, Codex, or the ChatGPT desktop app, which runs commands in PowerShell on Windows (read "PowerShell" in `references/api.md` before the first call).

- She is not a developer: never ask her to type a command or edit a file. Say in plain words what the next step does and what she will see.
- A build or an export freezes SketchUp, for minutes on a large template. Say so and wait for her go-ahead before starting one while she works in it.
- The client reads `~/.sketchup-bridge.json` and reaches SketchUp on `127.0.0.1`. An agent sandbox that blocks local network or the home folder makes every call fail with `cannot connect to the bridge` or `cannot read the bridge state` while SketchUp shows the bridge running: let the client run with that access, and say why when asking her to approve it.

## Setup, once per machine

1. Check the bridge: `python3 {baseDir}/scripts/sketchup.py status` (`python` or `py` on Windows). When it reports no bridge state, run `install`, ask the user to restart SketchUp, and check again.
2. Find the office standard: ask where `padrao-escritorio.md` is. When the office has none, copy `assets/padrao-escritorio.md` to a folder the user chooses and fill it with them, one section at a time, from two or three finished projects when they have them. Until it exists, use the skill defaults and say so.
3. On a machine never calibrated, run "Calibrate on a new machine" from `references/api.md` and record the results in the office standard. Skipping it risks sheets at the wrong scale and plans cut on the wrong side.

## Start of every session

1. Read `executivo/projeto.md` in the project folder. When it is missing, create the folder and the file with: project and client, path of the model, path of the office standard, scope, sheet list with a status per sheet, decisions, and a log of what was generated under which name.
2. Read the office standard.
3. Run `status` and confirm with the user that the open model is the project's. When the model lives in a cloud service or the designer is working in it, agree which file the skill writes to: a copy keeps her file untouched, and the scene and tag lists in `executivo/specs/` replay on the real model later.
4. Read `references/api.md` before the first routine call.

## Phases

Work one phase at a time. End each phase by showing what was found or made and asking for approval, because every later phase builds on it and the designer signs the result. When the user has already said to go on, keep going and report at the end of each phase instead.

### 1. Scope and the bar to meet

1. Ask for a finished executivo the office considers good, and read every page of it. It sets the density of dimensions, the kind of callout and schedule, and what shares a sheet. Without one, `references/prancha-pronta.md` is the bar.
2. Look beside the model for what the office already has: a styles folder, the project's `.layout`, a template, earlier projects. Use its styles, sheet format and page list before making new ones.
3. Agree the sheet list. Read `references/pranchas.md`, propose the set that fits the project, and adjust it to the office's list. Besides one plan per discipline, plan an enlarged plan for each wet or fitted room and an elevation for each wall that carries joinery, fixtures or tile. Record the list in `projeto.md`.

Ask what is missing instead of assuming: appliance models, finishes not yet chosen, which walls change.

### 2. Read the model

1. Run `model_info`, then `model_survey`. The survey lists every group and component with its box in millimetres, and every material with its area: component and material names are the product specification the project already has. `model_info` also lists guides: each one draws as a dashed line in every LayOut viewport that looks along it. Ask the designer before deleting any, and look for new ones before each build.
2. Take a `screenshot` of each existing scene and look at it.
3. Compare with `references/modelo-e-layout.md` and the sheet list. Write in `projeto.md`, per sheet, what the model holds and what it lacks: an early-stage model usually has no electrical points, drains, recessed lights, floor layout or split between existing and new walls.

Fix nothing yet. Never take a measurement from an image: every number on a sheet comes from the survey.

### 3. Prepare scenes

1. Propose the scene list: name, view, section plane, visible tags, style. Use the names and the documentation style the office already uses.
2. Plans of different disciplines start from the office's plan scene and change only the visible tags. An elevation is a parallel camera square to the wall with its own section plane just in front of what must show. A piece of joinery or stone can instead have one perspective scene showing only its tags, with its plan and elevations drawn as standard views in LayOut: see "Detail sheets from one scene per piece" in `references/api.md`. Loose furniture stays out of technical plans and elevations.
3. After approval, write the lists to `executivo/specs/` and run `scenes`, and `tags` when objects must move to a tag. Each runs as one undo step and never replaces a scene unless told to.
4. Take a `screenshot` of every new scene and look at each image. Check the cut side, what is visible, and that nothing needed is hidden. Correct and repeat until each scene shows what its drawing must show.
5. Ask the user to save the model, or save it at their request. LayOut reads the file on disk, so unsaved scenes do not exist for it. Before saving it yourself, copy the `.skp` outside the synced folder (SketchUp keeps only one `.skb`) and select again the scene the user had active.

Model changes beyond scenes, such as moving objects between tags, need the user's explicit go-ahead for that change.

### 4. Compose sheets

1. Read `references/prancha-pronta.md` and `references/representacao.md`.
2. For each sheet decide, from the survey: the chains of dimensions on each side, the callouts with the product or material named as the model names it, the schedule with quantities, and the notes. What the model lacks is pending, with who decides: on the sheet in red, or in the message to the designer when the office standard keeps notes off the sheets. Never draw a point, a fixture or a product the model does not hold.
3. Write a generator with `scripts/sheets.py` and keep it in `executivo/specs/`. Build two or three sheets first, without a template, export them at 170 dpi or more and read them before composing the rest.
4. Run `layout_build` with a new output name carrying the revision, such as `<projeto>-executivo-R00.layout`. When the designer works in the `.layout`, use her latest file as the template; when its footer prints the file name, keep that name and put each revision in its own folder. Its reply lists the value every dimension shows: compare each with the model.
5. Run `layout_export` to PNG into a new folder under `executivo/conferencia/`.
6. To correct, generate again under a new name. Tell the user which file is current and log it in `projeto.md`.

Once the designer starts working in a generated file, that file is theirs: follow "Protected manual work" in `references/modelo-e-layout.md`.

### 5. Read every sheet critically

Look at every exported page at a size where the smallest text reads, and answer the questions at the end of `references/prancha-pronta.md`: can the trade named on the sheet work from it without asking, does each dimension sit on the right element, does each callout end on what it names, does any text cross the frame, a title or another text, did any table cut its text. Put the page beside the matching page of the office's example and list what that one has and this one lacks.

Fix and build again until each answer closes. A check that only confirms scale, scene and framing is not a review.

### 6. Detail and specify

The designer finishes in LayOut; guide and check. For each sheet, read the reference for its discipline (table below), say what the sheet still needs, propose notes, legends and tables as text ready to paste, and flag every value that needs the manufacturer's manual or a site measurement. Build material codes, schedules and quantities with `references/especificacao.md`.

### 7. Review

Run the review in `references/revisao.md` over the current files: `layout_inspect` for scenes, scales and modified viewports; PNG pages for what is drawn; `model_info` for the model. Report findings grouped by sheet, each with where it is, why it matters on site, and the fix. Separate what was checked from what could not be checked from here.

### 8. Issue

Export the PDF with `layout_export` at high quality, under the office's file naming and revision. Confirm the sheet index matches the pages. List which sheets go to which trade, following `references/especificacao.md`.

## References

| Read | When |
|---|---|
| `references/prancha-pronta.md` | before composing a sheet and before showing one: contents per sheet type, where each fact comes from, the critical reading |
| `references/pranchas.md` | choosing the sheet set; what each sheet must contain |
| `references/representacao.md` | scales, line weights, text sizes, dimensions, symbols, title block, standards in force, who signs what |
| `references/modelo-e-layout.md` | tags, scenes, styles, viewports, template, what is scripted and what is manual |
| `references/api.md` | calling routines, composing sheets, writing Ruby, limits of automation, calibration |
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
- Name a product as the model names it and say so on the sheet. A manufacturer code read from a component does not settle the line or the finish: ask for confirmation in the note.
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
| `no scene named ... as the template stores it` in `layout_build` | when the model is saved, the template refers to it and keeps its own older copy: the designer updates that reference in LayOut (File > Document Setup > References) and saves; no script can. Or build from the model saved under a new name: see "Update or relink model references" in `references/api.md` |
| a dashed line crosses every elevation or perspective at one height | a guide in the model: `model_info` lists it |
| an anchored viewport comes out cut along one side | the anchor moved its frame off the clip: give the viewport a frame much larger than the sheet |
| viewport flagged modified in `layout_inspect` | someone moved the camera inside LayOut: reset the viewport camera there, or fix the scene |
| SketchUp closes in the middle of a long build, and the client says `may have run` | check that the process is gone and the output file is missing; `status` must show bridge 0.1.1 or newer, else `install` and restart SketchUp; then build again |
| exported pages are black | the paper is transparent: export with the current `layout_export`, which prints the paper colour |
| the generated file is twice the size of the model | the template carried its own model reference: see "Template" in `references/modelo-e-layout.md` |

## Hard prohibitions

- Never replace or write into a `.layout` the designer is working in, and never overwrite a `.skp`, `.layout`, PDF or image: every output gets a new name.
- Never save, close or delete anything in the user's model without their request for that action.
- Never change the model outside an undoable operation.
- Never hand over a sheet that holds only a drawing, and never call a sheet ready from its scale and framing: read its exported image and judge it as the trade that will use it.
- Never report a sheet as checked without having looked at its exported image, and never report a routine as done when its reply was lost.
- Never state that a drawing complies with a standard or that an intervention needs no responsible professional.
- Never invent a dimension, a product model or a finish: ask, or mark it pending on the sheet.
