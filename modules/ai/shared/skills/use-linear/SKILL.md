---
name: use-linear
description: Reads and changes Linear issues, comments, relations and projects, with their plans, statuses and updates, as the agent's own application. Use for a Linear issue or link, or a team's tasks. NOT for GitHub issues, or where an item goes (organize-work).
allowed-tools: Bash(uv run *), Read
argument-hint: "[whoami|teams|issue|issues|create|update|comment|relate|unrelate|project|project-create|project-edit|set-plan|project-status|project-update|recurring|query] [args]"
---

# use-linear -- Linear as this machine's own application

**Who it writes as.** The skill holds a Linear application's client id and secret, never a person's key. Every issue, comment, relation, project, Plan, status and project update it writes is signed by that application, which Linear shows as an agent. It never signs with another name, though Linear lets an application do so. Before every write it checks that Linear sees the token as an application, and refuses otherwise. `whoami` says who that is.

**Where an item goes** (team, project, state, labels), how it reads, and whether to change an issue at all are `organize-work`'s to decide, where it is installed; it calls this skill for every action unless its `tracker` setting names another.

## Setup

- **`settings.scopes`** is required: the scopes every process of this application asks for, such as `[ "read" "write" "app:assignable" "app:mentionable" ]`. **The trap:** Linear keeps one scope set per application. A token asked with another set voids every earlier token of that application within seconds, including another program's. Use the same set as every other process of the application. The order does not matter.
- **`settings.refuse.labelGroups`**, empty by default: label groups that agents never add or remove on this machine.
- **`settings.secrets.clientId` and `clientSecret`** are references to the application's credentials, by default the item `Linear` of the vault. The reader runs only when a token is asked.
- **The token** is kept in `~/.local/state/use-linear/token.json` (`0600`) for its 30 days and renewed when fewer than 5 are left. Every session of the machine shares it. Where that folder does not outlive a session, each session asks for a new one.

## Usage

```bash
SCRIPT={baseDir}/scripts/linear.py
uv run $SCRIPT <command> [args]          # uv run $SCRIPT <command> --help for its options
```

## Names

- Teams, states, labels, projects, milestones and people go by name, with case and accents ignored. A name matches whole: no prefix, no guess.
- On no match or two, the script prints the names that exist and exits 3. Pick one and run again. A label in a group can be written `group/name`, and a project can be given by its link.
- An issue goes by its identifier, `ENG-12`, or its `https://linear.app/...` link in this workspace.

## Reading

```bash
uv run $SCRIPT whoami                                  # the application, the workspace, the token's days left
uv run $SCRIPT teams                                   # each team's key, name and states
uv run $SCRIPT labels --team ENG                       # as group/name; marks the refused groups
uv run $SCRIPT users                                   # people and agents
uv run $SCRIPT projects --team ENG                     # each with its status and latest update
uv run $SCRIPT issue ENG-12 --comments 20              # its relations, then oldest comment first, replies under their thread
uv run $SCRIPT issues --team ENG --assignee person --due-by 2026-12-10
uv run $SCRIPT project "Website"                       # the status, milestones, Plan, summary and latest update
uv run $SCRIPT recurring --team ENG                    # recurring issues and their template data
uv run $SCRIPT query '{ cycles(first: 5) { nodes { number startsAt } } }'
uv run $SCRIPT download https://uploads.linear.app/...   # an image or file in a description or comment
```

`issues` lists open issues unless `--all`, sorted by due date. Its filters mix freely: `--team`, `--project`, `--state` and `--label` may repeat; `--milestone` takes a milestone of the `--project` given, or `none`; `--assignee` and `--delegate` take a name, `me` or `none`; `--due-by DATE` (that day or before), `--due-from DATE`, `--no-due`, `--limit N` (50, at most 250).

`issue` and `issues` show an issue's milestone beside its project. `project` lists the project's milestones in Linear's order, each with its target date.

A project's latest update shows its date, health (On track, At risk or Off track), author and body: under each project in `projects`, at the end of `project`. `--json` gives them as `lastUpdate`.

`download` saves a file linked from `uploads.linear.app` to `--out FILE`, or to a private cache file, and prints its path: read an image there. Never read the kept token to fetch a file yourself: a token Linear dropped is renewed only through the script.

`query` sends a GraphQL query and prints the JSON, for a read no command covers. It reads only, with `--variables JSON` if needed.

## Writing

```bash
uv run $SCRIPT create --team ENG --title "Renew the domain" --due 2026-12-12 --label billing --assignee helper
uv run $SCRIPT create --parent ENG-12 --title "Download the invoice"     # a sub-issue, in its parent's team
uv run $SCRIPT update ENG-12 --state Done
uv run $SCRIPT update ENG-12 --due none --add-label urgent --remove-label billing --assignee none
uv run $SCRIPT update ENG-12 --milestone "Thin slice"        # a milestone of the issue's project; none clears it
uv run $SCRIPT comment ENG-12 "Paid, the receipt is in the folder."
uv run $SCRIPT comment ENG-12 --file notes.md
uv run $SCRIPT set-plan "Website" --file plan.md
uv run $SCRIPT project-status "Website" "In Progress"
uv run $SCRIPT project-update "Website" --health on-track --file update.md
uv run $SCRIPT project-create "Website" --team ENG --summary "The new public site" --lead person --status Planned
uv run $SCRIPT project-edit "Website" --summary "The public site, rebuilt" --lead none
uv run $SCRIPT relate ENG-12 --blocked-by ENG-9           # also --blocks and --related
uv run $SCRIPT unrelate ENG-12 --blocked-by ENG-9
```

- `create` and `update` take `--description TEXT` or `--description-file FILE`, `--state`, `--priority` (`urgent`, `high`, `medium`, `low`, `none`), `--project`, `--milestone`, `--assignee` and `--due YYYY-MM-DD`. `create` takes `--label` and `--parent`; `update` takes `--title`, `--add-label` and `--remove-label`. A file of `-` is stdin.
- `project-status` takes one of the workspace's project statuses, read from Linear each time. A name that matches none lists them and exits 3.
- `project-create` takes the name and `--team`, which may repeat; `--summary`, `--lead` and `--status` are optional. A name another project already has stops with exit 3 and that project's link, so every project keeps a name the other commands resolve. It applies no project template.
- `project-edit` changes `--summary`, `--lead` or both, and leaves the rest. `--lead none` clears the lead.
- `relate A --blocks B` means B waits on A; `--blocked-by B` means A waits on B; `--related B` links them both ways. A relation already there is reported and not sent again. `unrelate` takes the same options and removes that relation, or says there is none. `issue` shows every relation: blocks, blocked by, related to, and duplicate of or duplicated by. Marking a duplicate has no command: a person does it in Linear.
- `project-update` posts a new update; it never edits or removes one. `--health` is `on-track`, `at-risk` or `off-track`, and both it and `--file` are required.
- A bare identifier such as `ENG-12` in a description, comment, Plan or project update is sent as a link to the issue, which Linear shows as a pill with its title. Write issues by identifier; code, links and URLs are left as written. Titles stay plain text.
- A milestone belongs to a project and is resolved by name inside it: on `create`, the `--project` given; on `update`, the `--project` given or else the issue's own. An issue with no project takes no milestone, and exits 2.
- `update` changes what is named and leaves the rest. `none` clears a due date, a project, a milestone or an assignee.
- A new description or Plan replaces the old one whole. The old text is saved first, and its path printed: `the old description is in ~/.cache/use-linear-cm/<stamp>-ENG-12-description.md`. Those files go after 7 days.
- When Linear itself says no, the script prints Linear's sentence and exits 1: `use-linear: Linear refused: <sentence>`.

## What it refuses

Each refusal exits 4, starts with `use-linear refuses:` and writes nothing to Linear.

- **Assigning an issue to an agent,** any application user, itself included. It can start an agent session. A project's lead is a person too.
- **Delegating.** `--delegate` on `create` and `update` exists only to refuse. A delegation starts an agent session.
- **The label groups in `settings.refuse.labelGroups`,** to add or to remove.
- **Deleting or archiving.** `delete` and `archive` exist only to refuse. To drop an issue, move it to a canceled state with `update --state`. `unrelate` removes a link between two issues, never an issue.
- **A mutation through `query`.**
- **Writing when Linear sees the token as a person.**
- **A title, description, comment, Plan, project name, summary or project update that mentions an agent,** by a link to its profile or `@name`. A mention starts an agent session. Write the name without its link or @.
- **Everything else has no command:** the workspace's settings, teams, labels, templates, webhooks, a project's other fields, and editing a comment.

**When it refuses, stop.** Tell the person what was refused and why, and leave that step to them in Linear. Do not reach Linear another way, by HTTP, the vault, another tool or `query`. The refusals are not a lock, and that is why they must not be walked around.

A team's own rules still run: a template or a triage rule can delegate an issue the skill creates. The script then warns on stderr that a session may have started.

## Output and exit codes

- Text by default; `--json`, before or after the command, prints the data instead.
- Output over 4 KB goes to `~/.cache/use-linear-cm/<timestamp>-<label>.json`, with its path and the first 1500 characters printed. Read the file for the rest.
- Exit codes: `0` done, `1` Linear or the vault failed, `2` wrong arguments, `3` a name matched nothing or two things, `4` refused. Every error starts with `use-linear` and goes to stderr.
- After a write, exit 1 with "cannot be reached" or "answered 5xx" does not mean the write was not done. Read it back with `issue`, `issues` or `project` before sending it again. `relate` and `unrelate` read first, so sending one again is safe.

## Common mistakes

1. **The Plan is not the summary, nor an update.** `set-plan` writes what Linear's project page shows as the description, `content` in the API. The one-line summary under the title is the API's `description`, written by `--summary`. A project update is a dated post with a health, kept in the project's history.
2. **A state belongs to a team.** `Done` in ENG is another state than `Done` in OPS. A state name is resolved in the issue's own team.
3. **An agent is a delegate, not an assignee.** `--assignee` takes people only. To see what an agent works on, use `issues --delegate NAME`.
4. **A description is replaced whole.** Read the exact text with `issue ENG-12 --json`, or `project NAME --json` for a Plan, since the text view indents it. Change it, and send the whole text back.
5. **Labels are added and removed.** `update` has no option that replaces every label.
6. **A refused write is not a failure to retry.** See "When it refuses, stop".
