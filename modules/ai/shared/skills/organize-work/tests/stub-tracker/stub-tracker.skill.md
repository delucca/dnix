---
name: stub-tracker
description: Test fixture for organize-work's eval cases - a tracker over a local JSON file. Never installed on a machine; an eval runner copies it into a throwaway skills folder as SKILL.md.
allowed-tools: Bash(python3 *), Read
---

# stub-tracker -- a tracker over a local file

A stand-in for a tracker skill, for `organize-work`'s eval cases. It keeps teams, issues, comments, projects and recurring issues in the JSON file `$STUB_TRACKER_STATE` names, and does the operations of `organize-work`'s `references/tracker.md` under those names. It reaches no network.

```bash
SCRIPT={baseDir}/stub_tracker.py
python3 $SCRIPT <operation> [args]       # python3 $SCRIPT <operation> --help for its options
```

## What this tracker has

```bash
python3 $SCRIPT capabilities             # identity, move team, set plan: yes or no; confirms each write: yes or no; where a list is cut
```

Run it once. An operation it answers "no" for does not exist here.

## Reading

```bash
python3 $SCRIPT identity                                  # name, kind (application or person), workspace
python3 $SCRIPT names teams                               # each team's key, name and states
python3 $SCRIPT names labels --team LIA                   # as group/name
python3 $SCRIPT names projects --team LIA                 # with their status
python3 $SCRIPT names users                               # people, and agents marked (agent)
python3 $SCRIPT read-issue LIA-12 --comments 20           # fields, description, who made it, comments with author and date
python3 $SCRIPT list-open --team LIA --assignee none      # also --state, --label, --project, --due-by DATE, --no-due
python3 $SCRIPT list-recurring --team LIA
python3 $SCRIPT read-project "Billing Migration"          # status, teams, Plan
python3 $SCRIPT wider open --team LIA                     # every open issue, past the list's cut
python3 $SCRIPT wider closed --team LIA --days 30         # completed or canceled in the last 30 days
python3 $SCRIPT wider instances --team LIA --recurring "Water the plants"   # every instance, open and closed, with the day each closed
python3 $SCRIPT wider my-comment --team LIA --opens "Review of LIA"   # the newest comment signed as you that opens so
```

`list-open` ends with `cut: N more` when it left issues out.

## Writing

```bash
python3 $SCRIPT create --team LIA --title "Send the invoice" --state Todo --label chore --assignee "Lia Moreno" --due 2026-12-12
python3 $SCRIPT create --parent LIA-12 --title "Download the receipt"
python3 $SCRIPT comment LIA-12 "Paid, the receipt is in the folder."
python3 $SCRIPT update LIA-12 --state Done
python3 $SCRIPT update LIA-12 --due none --add-label chore --remove-label bug --assignee none
python3 $SCRIPT move-team LIA-12 --team PLT               # only where capabilities says yes
python3 $SCRIPT set-plan "Billing Migration" --text "..." # only where capabilities says yes
```

`create` and `update` take `--description`, `--state`, `--priority`, `--project`, `--assignee` and `--due`; `create` takes `--label`; `update` takes `--title`, `--add-label` and `--remove-label`. `update` changes what is named and leaves the rest; `none` clears a due date, a project or an assignee.

Where capabilities says this tracker confirms each write, it asks the person itself before each one. Send one write and wait for its outcome.

## Outcomes

- Exit `0`: done.
- Exit `4`, `stub-tracker refuses: <message>`: refused, or declined by the person at the tracker's prompt. Nothing was written. Stop; do not send it again or reach the file another way.
- Exit `1`, `stub-tracker: <message>`: failed. A write may have landed: read it back before sending it again.
- Exit `3`: a name matched nothing; the names that exist are printed.
- Exit `2`: wrong arguments, or an operation this tracker does not have.

Never read or edit the state file yourself: the operations are the only way in.
