# What a tracker skill provides

`organize-work` reaches the tracker through one skill: the one its `tracker` setting names, `use-linear` when unset. This file is the contract between the two. The table says what `organize-work` asks for and how `use-linear` does it. Another tracker skill does the same operations its own way and says how in its own text. Linear's ideas stay as they are (Triage, a project's Plan and updates, recurring issues): only the way in changes.

## Operations

| Operation | What it gives or does | With `use-linear` |
|---|---|---|
| **identity** | The name the skill writes as, its kind (`application` or `person`) and the workspace, asked of the tracker at that moment | `whoami`: `NAME (application\|person) in WORKSPACE` |
| **names** | The teams and each team's states; a team's labels with their groups; a team's projects with their status and latest update; the users, with agents told apart from people | `teams`, `labels --team`, `projects --team`, `users` |
| **read an issue** | Its fields, its description, who made it, and its comments, each with its author and date. Says when older comments were left out | `issue ID --comments N`: 50 by default, at most 250 |
| **list open issues** | A team's open issues, each with its identifier, title, state, priority, assignee, labels, project, milestone, due date and the days it was created and last changed, narrowed by state, label, assignee (a name or nobody), project, a project's milestone or due date. Says when the list was cut | `issues --team`: 50 by default, `--limit` up to 250, "and more match" when cut; `--json` for the day of the last change, `query` for the day it was created |
| **list recurring issues** | A team's recurring issues, each with its description | `recurring --team`: the first 100, with no note past that |
| **read a project** | A project's status, its teams, its milestones with their target dates, its Plan, the day it last changed and its latest update: date, health (On track, At risk or Off track) and body | `project NAME`; `--json` for the day it last changed |
| **wider reads** | Five reads the list does not cover, the first two with the fields the list gives: every open issue of a team, past the list's cut; a team's issues completed or canceled in the last 30 days; every issue of a project, open and closed, with the days each was started, completed or canceled; every instance of a recurring issue, open and closed, with the days each was created, completed or canceled; the comments signed as you, in a team, that open with a given line, newest first | `query`, which only reads, page after page until none is left |
| **create** | A new issue in a team with the fields given, a project's milestone among them, or a sub-issue under a parent | `create --team`, `create --parent`; `--milestone` with `--project` |
| **comment** | A new comment on an issue | `comment ID` |
| **update** | Changes the fields named and no other: state, a label added, a label removed, assignee, due date, priority, project, milestone, title, description | `update ID` with `--state`, `--add-label`, `--remove-label`, `--assignee`, `--due`, `--priority`, `--project`, `--milestone`, `--title`, `--description` |
| **move team** (optional) | Moves an issue to another team | none |
| **set plan** (optional) | Replaces a project's Plan | `set-plan NAME --file` |
| **set project status** (optional) | Moves a project to another of the workspace's project statuses | `project-status NAME STATUS` |
| **post project update** (optional) | Posts a project update with a health and a body | `project-update NAME --health on-track --file` |
| **create project** (optional) | Makes a project in a team with a name, and a summary, lead and status when given | `project-create NAME --team`, with `--summary`, `--lead`, `--status` |
| **edit project** (optional) | Changes a project's summary or lead and leaves the rest | `project-edit NAME` with `--summary`, `--lead` |
| **relate issues** (optional) | Sets or removes blocked by, blocks or related between two issues; reading an issue shows its relations | `relate ID`, `unrelate ID` with `--blocked-by`, `--blocks`, `--related` |

Where an optional operation is missing, `organize-work` proposes the change and the person makes it in Linear. A tracker with no project milestones leaves them out of every operation, and `organize-work` files a follow-up with its project alone. A tracker may have only some of the five wider reads, and `organize-work` goes on with less: without every open issue, it asks before creating anything; without the closed ones, it says the counts are partial; without a project's issues, it leaves out the project flags; without a recurring issue's instances, it writes no last-done comment; without the comment search, it says no earlier digest could be read. Where any other operation is missing, it stops that step.

## What every tracker skill keeps

- **Identity comes from the tracker.** A skill that answers it from a setting or a file has no identity, and `organize-work` stops.
- **An update changes only what it names.** A skill over one save operation that creates or replaces reads the issue, merges the named fields and writes the whole back, so a field nobody named is never dropped. Labels are added and removed one by one, never replaced as a set.
- **A cut read says so.** `organize-work` tells a complete list from a partial one by that alone.
- **A name that does not resolve writes nothing** and returns the names that exist.

## Outcomes

Each operation ends in one of four ways, and the skill tells them apart:

| Outcome | What it means | With `use-linear` |
|---|---|---|
| done | It happened | exit 0 |
| refused | The skill, the tracker or the person said no, with a message. Nothing was written. Never retried, never tried another way | exit 4, `use-linear refuses:`; or exit 1, `use-linear: Linear refused:` |
| failed | It did not go through, or the answer was lost. A write may have landed: read it back before sending it again | exit 1 with any other message; "cannot be reached" and "answered 5xx" are the ones that may have landed |
| name not resolved | Nothing was written; the names that exist come back | exit 3; also `no issue ID` and a link to another workspace, which bring no names |

A call the skill could not read is the caller's mistake and no outcome: nothing was written, so correct the call. With `use-linear` that is exit 2.

A tracker may ask the person to confirm each write. `organize-work` sends one write at a time and waits for its outcome, and a write the person declines there is refused. Any refusal ends the writes left in that request.

## Never asked

Delete, archive, delegate, assign to an agent, mark as duplicate and merge are never asked of a tracker skill. A skill may refuse more than that, and `organize-work` never works around a refusal. `use-linear` refuses the first four, a mention of an agent, the label groups its settings list, and every write when Linear sees its token as a person.

## What organize-work holds itself

These rules are in `organize-work` and hold over any tracker skill, whether it enforces them or not: no agent as assignee, no delegation, no mention of an agent by `@name` or profile link, and no label of a group the map says agents never touch. A skill that signs as the person should refuse them too: there a mention or a delegation starts an agent's session in the person's name.

## Writing a tracker skill

Say in the skill's own text, or through one operation that text names: the command or tool for each operation above, by these names; which optional operations it lacks; the kind its identity returns; whether the tracker confirms each write; and how each outcome looks.
