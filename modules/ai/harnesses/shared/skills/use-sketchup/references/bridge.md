# The bridge and the client

Read before the first call on a machine, and when a call fails. Facts marked with a version were seen on SketchUp 2026.1 (26.1.252, Ruby 3.2.2) for Windows; nothing here was run on SketchUp for macOS.

## Contents

- How the pieces fit
- Calling it
- Replies and failures
- The state file
- PowerShell
- Installing, loading and sandboxes
- Time and memory
- Calibrate on a throwaway model

## How the pieces fit

- SketchUp has no outside API. The bridge is a small extension inside SketchUp that listens on `127.0.0.1` (port 9877, or one the system picks when that is busy), takes one JSON line per connection and runs it on SketchUp's main thread. A request without the token is refused before anything runs.
- Its methods are `status`, `eval` (Ruby source) and `run` (a `.rb` file with a JSON object of arguments, which the file reads as `@args`). The client, `scripts/sketchup.py`, is the only program that speaks to it.
- A call blocks SketchUp's interface until it returns, and the bridge serves one call at a time: a second call waits for the first. Something else running inside SketchUp, such as a LayOut build from `use-layout`, holds it the same way.
- Routines and `kit.rb` are loaded on each call, so an edit takes effect on the next call with no restart. A change to the bridge itself needs `install` and a SketchUp restart; `status` shows which bridge version is running.
- After each reply the bridge runs Ruby's garbage collector. What a call leaves behind can be a LayOut document of hundreds of megabytes behind a small wrapper, which gives the collector no reason to run on its own; uncollected, such documents pile up until SketchUp dies.
- The extension menu is Extensions > Automation Bridge, with Start, Stop and Status. Start also sets the bridge to start with SketchUp; Stop clears that.

## Calling it

```bash
python3 {baseDir}/scripts/sketchup.py status
python3 {baseDir}/scripts/sketchup.py wait --seconds 300 --model house.skp
python3 {baseDir}/scripts/sketchup.py routines
python3 {baseDir}/scripts/sketchup.py run find --args '{"name": "sink", "depth": 3}'
python3 {baseDir}/scripts/sketchup.py run scenes --args - < scenes.json
python3 {baseDir}/scripts/sketchup.py --timeout 900 --out survey.json run model_survey --args-file survey-args.json
python3 {baseDir}/scripts/sketchup.py eval 'Sketchup.active_model.title'
python3 {baseDir}/scripts/sketchup.py eval --file read.rb
python3 {baseDir}/scripts/sketchup.py run C:/Projects/house/scripts/one-off.rb --args '{}'
```

- `{baseDir}` is the skill's folder. On Windows the interpreter is `python` or `py`.
- `status` replies with the bridge, SketchUp and Ruby versions, the process id, and the open model's title, path, `modified` flag and scene count.
- `wait` polls `status` every 5 s until it answers, and with `--model TEXT` until the open model's path holds TEXT; it gives up after `--seconds` (default 300) with the last reason. Poll `status`, never the state file: after a restart a stale file looked ready while nothing listened.
- `routines` lists `name`, `skill` and `summary` for the routines of `use-sketchup`, `use-layout` and `use-enscape`; `run NAME` finds a routine in any of the three, and `run PATH` runs any `.rb` file. Each routine's header comment lists every argument, with an example; a call that lacks a required one fails naming it, and changes nothing.
- Arguments go as `--args JSON`, `--args -` (standard input) or `--args-file FILE`; Ruby as `eval CODE`, `eval -` or `eval --file FILE`. The files are read as UTF-8, with or without a byte order mark, which avoids shell quoting. Give absolute paths with forward slashes.
- `--timeout SECONDS` (default 600), `--out FILE` and `--state FILE` go before the command.

## Replies and failures

- A reply is the Ruby value itself as JSON: hashes, arrays, strings, numbers, `true`, `false`, `null`. `eval` returns the value of the last expression, unwrapped: a script ending in `puts x` returns `null`, so end it with `x`. Other objects come back as their `to_s`; `Float::INFINITY` and NaN fail the reply.
- The client refuses a reply larger than 32 MiB: an `eval` returning 1.7 million faces failed with "the reply exceeds 32 MiB" (2026.1). Pass `out` to `model_survey`, `find` or `rays`; in hand-written Ruby, write the result with `Kit.write_json` and return only counts.
- Results print on stdout; errors go to stderr with exit code 1, and argument mistakes exit 2.

| Message contains | Meaning | Next step |
|---|---|---|
| `nothing was sent` | SketchUp closed, the bridge stopped or not installed, or a local mistake | fix it and call again |
| an exception class, such as `ArgumentError: ...` | the Ruby ran and raised; a routine's operation was rolled back | read the message and the trace, correct the arguments |
| `may have run` | the reply was lost or timed out after the request was sent | look at the model or the output before any retry |

## The state file

The bridge writes its port, token, process id and versions to `~/.sketchup-bridge.json` (`%USERPROFILE%\.sketchup-bridge.json` on Windows), readable by the user only. The client reads it on each call. Never print the token.

| Situation | What happens | What to do |
|---|---|---|
| SketchUp quits | the bridge deletes the file, if it is its own | `no bridge state`: open SketchUp |
| SketchUp crashes | the file stays and names a dead process | `cannot connect ... process N, which does not answer`: check the process list, then open SketchUp |
| two SketchUp instances | the last one started owns the file; the client cannot reach the other | close one; since bridge 0.1.2, when the newer quits, the older writes the file again within 5 s |
| the file vanishes while SketchUp runs | seen three times on 2026.1, cause unknown; before 0.1.2 only Stop then Start wrote it again | bridge 0.1.2 writes it again within 5 s, and Extensions > Automation Bridge > Start writes it at once |
| SketchUp at its welcome screen | no bridge until a model is open | open a model; passing the `.skp` when starting SketchUp skips the welcome screen |
| SketchUp at its sign-in screen | the bridge never starts until the user signs in; once it came up 450 s after the user did (2026.1) | only the user can sign in |

The menu's message box says "Automation Bridge is running. Nothing else to do." on success.

## PowerShell

Agents on Windows, such as the ChatGPT desktop app, run commands in Windows PowerShell 5.1. Pass arguments and Ruby in UTF-8 files, never inline or through a pipe:

```powershell
python {baseDir}/scripts/sketchup.py run scenes --args-file C:/Projects/house/scenes.json
python {baseDir}/scripts/sketchup.py eval --file C:/Projects/house/read.rb
python {baseDir}/scripts/sketchup.py --out C:/Projects/house/survey.json run model_survey --args-file C:/Projects/house/survey-args.json
```

- There is no `<` in PowerShell, and Windows PowerShell 5.1 pipes text to a program in ASCII: accents turn into `?` before the client reads them.
- It strips the inner double quotes of an argument passed to a program, so `--args '{"depth": 4}'` arrives broken.
- It decodes a program's output in the console code page, and `>` writes UTF-16. Save replies with `--out`, which writes UTF-8, and read them from that file when accents look garbled on screen.
- It reads a `.ps1` without a byte order mark as cp1252: accented text such a script appends to a file comes out double-encoded ("Ã§" for "ç"), and the console hides it. Save a `.ps1` that holds accents as UTF-8 with a byte order mark, or write the text from Python.

## Installing, loading and sandboxes

- `install` copies the bridge into the newest `SketchUp 20xx` user folder's `Plugins` (on Windows `%APPDATA%\SketchUp\SketchUp 2026\SketchUp\Plugins`); `--year` or `--plugins FOLDER` chooses another. It copies file contents only, so it works from a read-only copy of the skill. The bridge loads at the next SketchUp start.
- The extension is not signed. SketchUp loads it only when Extension Manager's loading policy allows unsigned extensions; when the Automation Bridge menu is missing after a restart, check the policy there.
- An agent sandbox must let the client connect to `127.0.0.1` and read the state file in the home folder. A sandbox that blocks either makes every call fail with `cannot connect` or `cannot read the bridge state` while SketchUp shows the bridge running. Whether the ChatGPT desktop app's sandbox on Windows allows loopback is not verified.
- On a fresh Windows, `python` is the Microsoft Store stub: it exits with code 9009 and runs nothing. Install Python 3.8 or newer from python.org or with `winget`, then `python` and `py` both work.
- SketchUp 2026 runs Ruby 3.2.2. The bridge and the routines keep to syntax Ruby 2.6 parses.

## Time and memory

Measured on a 570 MB model, SketchUp 2026.1 for Windows:

| Step | Measured |
|---|---|
| bridge answering after SketchUp started | 20 to 30 s |
| opening the model | the SketchUp process grew to 7.1 GB |
| `model_survey` of every face | 100 s |
| saving | 13 s |

Quote a duration from this table and the file size, and say the call holds SketchUp for that long. A request announced as 30 to 40 minutes once held the user's SketchUp for about 2 hours.

## Calibrate on a throwaway model

Run once on a new machine, or after a SketchUp upgrade, in a new folder outside any synced folder: a copy of a SketchUp template opened with nothing else running. Compare each result with the one given here and report any difference; nothing needs recording. The results of steps 1 to 3 were seen on SketchUp 2026.1 for Windows, partly through hand-written Ruby; the rest describe what the routines are built to return and are not verified until a first run.

1. `status` answers; `eval '1 + 1'` returns 2.
2. Through `eval --file`, inside one operation: a 1000 x 1000 x 1000 mm box at the origin, in a group, its top face pushed up from z 0, and a 200 x 200 x 1000 mm group named `marker` beside the corner at x 1000.
3. `scenes`: a scene with view `top` and a new section at `[0, 0, 500]` with normal `[0, 0, -1]`, then `screenshot` with `"scene"` naming that new scene and `"view": "iso"`: a view given with a scene keeps that scene's tags, style and plane, and `scenes` has returned to the scene selected before it. Expected: the lower half of the box remains with the cut face on top, since the normal points to the side that stays. `model_info` reads the plane back with its point at z 500.
4. `scenes` with the plane by `use_id`; a second plane with the same name; `use` by that name is refused.
5. `rays` from `[500, 500, 2000]` down, with the section set to `"none"` first. Expected: the first hit at z 1000, distance 1000, normal `[0, 0, 1]`.
6. `find` with `"name": "marker"`: one object, size 200 x 200 x 1000, world scale `[1, 1, 1]`.
7. `tags` moving `marker` to a new tag with `visible_in` naming one scene: `scenes_changed` lists the others.
8. `screenshot` with a `folder`, `"scenes": "all"`, and once with a `camera`: the reply's `scene` is the one active before.
9. `save` with a `backup_folder`: the backup exists with the model's size.
10. `model_survey` with `file` on a second saved `.skp`: the definition count and `modified` are the same before and after.
11. Delete the state file while SketchUp runs: `status` answers again within 10 s.
