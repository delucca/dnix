---
name: use-enscape
description: Reads, copies and tags Enscape lights in a SketchUp model, checks Enscape material data and finds why Enscape will not start. Use for "iluminar no Enscape", "copy this light to the other spots", "Enscape não abre". NOT for modelling the luminaire (use-sketchup).
argument-hint: "[what to light or check, or the Enscape error]"
allowed-tools: Bash(python3 */use-sketchup/scripts/sketchup.py *), Bash(python */use-sketchup/scripts/sketchup.py *), Bash(python3 */use-enscape/scripts/enscape_logs.py *), Bash(python */use-enscape/scripts/enscape_logs.py *), Read, Write
---

# Use Enscape

Prepare a SketchUp model for Enscape: read and copy its lights, check its material data, and find why Enscape will not start.

`$ARGUMENTS`, or the user's message when it is empty, says what to light or check, or quotes Enscape's error: follow the matching section below. Talk to the user in their language. End every report with the file to open, what was not checked, and what only the user can do.

## Requirements

- The `use-sketchup` skill beside this one, its bridge running in SketchUp with the model open. Every routine runs through its client; start with its `status`.
- Enscape for SketchUp, loaded. Everything here was seen on Enscape 4.21 with SketchUp 2026.1 for Windows; macOS was never tried.
- Python 3.8 or newer, no packages, on the machine that runs Enscape. From another machine, `use-sketchup`'s `references/remote.md` says how to run both scripts there.
- `{baseDir}` is this skill's folder.

## What a script can and cannot do

Enscape gives Ruby no call to create a light, change its settings or start a render: its Ruby module holds observers. It keeps its data in the model instead, and that data can be read, copied and repaired. So:

- A light of a type exists only after the user places one in Enscape. Copies of it can then go anywhere.
- Brightness, radius and self-illumination are set by the user in Enscape. Nothing here writes a light's data.
- Only the user starts Enscape and sees a render.

## Commands and routines

```bash
python3 {baseDir}/../use-sketchup/scripts/sketchup.py status
python3 {baseDir}/../use-sketchup/scripts/sketchup.py run enscape_info --args '{"materials": "full"}'
python3 {baseDir}/../use-sketchup/scripts/sketchup.py run enscape_copy_light --args-file copy.json
python3 {baseDir}/scripts/enscape_logs.py --last 5
```

The client's options, and how to call it on Windows, are in `use-sketchup`. Each routine's header comment, in `{baseDir}/scripts/ruby/`, is its argument reference: read it before the first call. `enscape_info` walks every instance in the model and holds SketchUp meanwhile: on a large model, tell the user first.

| Name | Does | Changes |
|---|---|---|
| `enscape_info` | the extension's version; each light definition with its type, settings and proxy size; every place a light shows, with id, tag, world origin, axes and what holds it; per tag on a light's path, the scenes that show it; materials whose Enscape data does not parse | nothing |
| `enscape_copy_light` | copies the user's sample light into other fixtures, in its pose relative to its own fixture, or to points | the model, one undo step |
| `enscape_material_write` | writes one material's Enscape data after backing up the original to a new file | one material, one undo step |
| `enscape_logs.py` | per renderer log, newest first: whether Enscape started, each `FATAL` line and the line after it | nothing |

## Lighting fixtures from a sample

1. Ask the user to place one Enscape light of each type they want, in one fixture of each kind, and to set its brightness.
2. `enscape_info`: note the sample's id, origin and tag. Find the fixture it sits in and the fixtures still to light with `use-sketchup`'s `find`, by name or by a `region_mm` around the sample's origin.
3. `enscape_copy_light` with `source`, `relative_to` the sample's fixture, `hosts` the fixtures still to light, and `expect_model`; leave `skip_lit` on. Where there is no fixture, use `at`. A linear light runs along its own y axis: give `axes` for an upright one.
4. Put the lights on their own tag, shown only in the scenes meant for rendering, with `use-sketchup`'s `tags` and `visible_in`. Run `enscape_info` again and read `tags` to confirm which scenes show them.
5. Tell the user that the copies share the sample's settings, so a change to one changes all, and that Make Unique on one in SketchUp sets it apart. Save only when asked, with `use-sketchup`'s `save`.
6. The user renders and says what they see. For a light they do not see, use the troubleshooting table.

## Enscape will not start

1. `enscape_logs.py`: in the newest log with a `FATAL` line, read the line after it. An XML error there, such as `'<', hexadecimal value 0x3C, is an invalid attribute character`, means a material's Enscape data is broken, and one broken material stops Enscape from starting at all. Graphics hardware is not the first suspect.
2. `enscape_info` with `"lights": false`: `materials.not_parsing` names each broken material and shows the start of its text.
3. Read the repair in `references/enscape.md`. Build the new text from what survives and from a sound material written by the same source.
4. With the user's go-ahead, run `enscape_material_write` with a new `backup` file and `expect_model`. Its `still_failing` must come back empty.
5. The model is saved (by the user, or with `use-sketchup`'s `save` when asked) and the user starts Enscape. Read the next log: `Enscape started` with no `FATAL` confirms the repair.

## When fixtures move

Move each light with its fixture, keeping its pose relative to it: apply the fixture's move to its light in the same undoable step, through `use-sketchup`. When the fixture has already moved, erase its stray light and run `enscape_copy_light` again from a fixture whose light is still in place.

## Reference

Read `references/enscape.md` before the first change: how Enscape stores lights and materials, what was seen and what was not, placing copies, and the start failure with its repair.

## Troubleshooting

| Symptom | Next step |
|---|---|
| Enscape says it cannot be started | the section "Enscape will not start" |
| a light does not show in the render | `enscape_info`: is it `hidden`, or is its tag or a tag above it hidden in that scene? That Enscape skips such a light is not verified. A light inside a closed shade may need a translucent shade (not verified). Then ask the user to check its settings in Enscape |
| a light's proxy sticks out of a small shade | the proxy's size is Enscape's: do not scale the light to hide it. Whether the proxy shows in a render is not verified: ask the user |
| every copy changes together | they share one definition: Make Unique on the one to set apart, then the user sets it in Enscape |
| a fixture does not glow | self-illumination is a material setting the user turns on in Enscape; writing it from a script was never tried |
| `not an Enscape light` | `source` is the light's id from `enscape_info`, not its fixture's |
| `no single place` | the object sits inside a component with several copies: name a top-level object instead |
| `already exists` | backups and `out` files are never replaced: choose a new name |

## Hard prohibitions

- Never write `LightData`: its format is known from two light types only. Copy the user's light instead.
- Never write `MaterialData` without the user's go-ahead and a new backup of the original: one bad text stops Enscape from starting.
- Never say what a render shows, or that a light works, before the user has looked: only they can see a render.
- Never save the model unless the user asks: the file on disk is theirs, and a save cannot be undone.
