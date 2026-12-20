---
name: use-sketchup
description: Reads and changes the model open in SketchUp through a local bridge. Use for "look at my SketchUp model", "create a scene", "coloca numa tag", "tira um print da cena", "put this in the model", "save the model". NOT for LayOut sheets (use-layout) or Enscape lights (use-enscape).
argument-hint: "[what to read or change in the open model | status | install | routines]"
allowed-tools: Bash(python3 */use-sketchup/scripts/sketchup.py *), Bash(python */use-sketchup/scripts/sketchup.py *), Read, Write, Edit
---

# Use SketchUp

Read and change the model open in SketchUp, one undoable step at a time, and show the result as an image.

When `$ARGUMENTS` is `status`, `install` or `routines`, run that command. Otherwise it, or the user's message when it is empty, says what to read or change: follow the workflow below. Talk to the user in their language.

## Requirements

- SketchUp 2026 or newer on Windows or macOS, with a model open and the user signed in. The welcome and sign-in screens start no bridge.
- Python 3.8 or newer, no packages.
- The client runs on the machine that has SketchUp. From another machine, read `references/remote.md` first.

## How it works

- A bridge extension inside SketchUp listens on `127.0.0.1` behind a token. It writes the port and token to `~/.sketchup-bridge.json`, the state file.
- `scripts/sketchup.py` is the client: it reads the state file and sends one request per call. Routines in `scripts/ruby/` load fresh on each call, so an edit to one needs no restart; a change to the bridge needs `install` and a SketchUp restart.
- One call blocks SketchUp until it returns: the user cannot work in it meanwhile, and a second call waits for the first.
- `{baseDir}` is this skill's folder.

## Commands

```bash
python3 {baseDir}/scripts/sketchup.py status
python3 {baseDir}/scripts/sketchup.py wait --seconds 300 --model house.skp
python3 {baseDir}/scripts/sketchup.py routines
python3 {baseDir}/scripts/sketchup.py run NAME --args '{"limit": 50}'
python3 {baseDir}/scripts/sketchup.py run NAME --args-file args.json
python3 {baseDir}/scripts/sketchup.py eval --file code.rb
python3 {baseDir}/scripts/sketchup.py --out result.json run NAME --args-file args.json
python3 {baseDir}/scripts/sketchup.py install
```

- On Windows the interpreter is `python` or `py`. In Windows PowerShell or `cmd.exe` (where Windows OpenSSH runs commands), pass arguments and Ruby as UTF-8 files (`--args-file`, `eval --file`) and read results with `--out`: inline JSON loses its quotes there, and PowerShell's pipes and console mangle accents.
- `--timeout SECONDS` (default 600) and `--out FILE` go before the command. `wait` polls `status` every 5 s until it answers, and with `--model` until the open model's path holds that text.
- `run` takes a routine name or the path of a `.rb` file; `eval` returns the value of the last expression as JSON.
- `install` copies the bridge into SketchUp's Plugins folder (`--year 2026` or `--plugins FOLDER` to choose); it loads at the next SketchUp start.

## Routines

`routines` lists these with the ones `use-layout` and `use-enscape` ship. Each routine's header comment is its argument reference: read it before the first call.

| Routine | Does | Changes |
|---|---|---|
| `model_info` | tags, scenes with their camera, plane, style and hidden tags, styles, section planes by id, guides, top-level objects, extensions | nothing |
| `model_survey` | every group and component to a depth with world boxes, every material with its area; `file` reads another `.skp`, `out` writes to a file | nothing |
| `find` | objects by name, definition, tag, material or region, with path, world box, scale and flags | nothing |
| `rays` | what a point sees along a direction: hits, distances, tag paths, normals, materials | nothing |
| `screenshot` | PNG of a scene, a list of scenes or a free camera, with hashes; puts back the scene, camera, tags and plane it found | the active scene, only with `stay` |
| `scenes` | creates or replaces drawing scenes: view, camera, section plane, tags, style | the model, one undo step |
| `tags` | moves objects at any depth to tags; shows tags only in chosen scenes | the model, one undo step |
| `save` | copies the file on disk to a backup folder, then saves or saves as | the file on disk |

## Workflow

1. Run `status`. Confirm with the user that the open model is the one meant, and keep its path for `expect_model`.
2. Read before changing: `model_info`, `find`, `rays`, `model_survey`. Take every number from these, never from an image.
3. Change in one undoable step: `scenes`, `tags`, or Ruby through `eval --file` inside `Kit.operation`, after reading `references/ruby.md`. Pass `expect_model` so a call against another model does nothing.
4. Look: `screenshot` every scene the change touches, or the view from a camera, and read each image as the person who will use it. A set before and a set after shows which scenes changed.
5. Save only when asked, with `save` and a backup folder outside any synced folder. LayOut and Enscape read the saved file.
6. Report what changed, the one path to open, what was not seen, and what the user must do themselves.

## When the user is at the machine

The user may not be a developer: never give them a command to type. Before a step, say what it does and how long it holds SketchUp, and wait for a go-ahead before a long one.

Do the step when a command can. Ask only for consent to freeze, save or close their work, and for what only they can do: sign in, click in a dialog, start SketchUp when no remote route exists.

An agent sandbox must let the client reach `127.0.0.1` and read the state file in the home folder. Otherwise every call fails while SketchUp shows the bridge running: ask for that access and say why.

## References

| Read | When |
|---|---|
| `references/bridge.md` | before the first call on a machine, and when a call fails |
| `references/ruby.md` | before writing Ruby for `eval` |
| `references/model.md` | before creating scenes for drawings |
| `references/remote.md` | when SketchUp runs on another machine |

## Troubleshooting

| Symptom | Next step |
|---|---|
| `no bridge state` | SketchUp is closed, at its welcome or sign-in screen, or the bridge is not installed: `install`, then restart SketchUp. With SketchUp open, Extensions > Automation Bridge > Start writes the state again |
| `cannot connect` | Extensions > Automation Bridge > Start. A missing menu means the extension did not load: check Extension Manager and its loading policy. A sandbox that blocks loopback gives the same error |
| `cannot connect ... process N, which does not answer` | the state names a SketchUp that quit or is still starting: `wait`, then ask the user to look |
| a call seems stuck | SketchUp is busy or a dialog is open on its screen: ask the user to look, and send nothing else meanwhile |
| `may have run` | the request reached SketchUp and the reply was lost: look at the model or the output before running anything again |
| `already exists` | nothing replaces a file: choose a new name or folder |
| `the reply exceeds 32 MiB` | pass `out` to the routine so the result goes to a file, or narrow the query |
| `python` exits 9009 on Windows | it is the Microsoft Store stub: use `py`, or install Python from python.org |
| a section plane name is ambiguous | `model_info` lists each plane's id: pass the plane by id |
| a scene shows an object it should hide | a tag made after the scene, an untagged object, or a tag from another room: read `references/model.md` |

## Hard prohibitions

- Never save, close or switch the user's model without their request for that action, and never save without a backup.
- Never change the model outside one undoable operation, and never hide or unhide anything to read it.
- Never open a dialog from Ruby: it freezes SketchUp until someone at the machine closes it.
- Never retry after `may have run` before looking at what the first call did.
- Never report a change before seeing it in an image, and never take a measurement from an image.
- Never print the bridge token.
