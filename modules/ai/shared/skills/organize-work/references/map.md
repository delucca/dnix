# What a map holds

A map is one Markdown file its people own, outside the skill. The skill's settings point at it: `map` (required), the map's absolute path. Three more are optional: `tracker`, the skill that reaches the tracker (`use-linear` when unset; `tracker.md` says what it must provide), `application`, the application this machine acts as, and `person`, the person this machine signs as. The skill checks those two against the tracker's identity, and a machine sets at most one of them. `organize-work` reads the map whole before every step and never writes it; its people edit it. Each section below is one the skill relies on. A section the map leaves out makes the skill ask the person instead.

## People and agents

Name the workspace as the tracker's identity gives it: the skill checks it. Then each person the map serves and how an agent signs for them, in one of two modes:

- **An application:** the application that acts for them, as the tracker's identity names it, and where it runs. One application acts for one person.
- **The person themself:** the name the tracker's identity gives when the agent is signed in as that person, and on which machines.

A person may have both, on different machines. The skill does not check the machine: where a person has both, pin `application` or `person` in each machine's settings. A line that names an application and no mode is the first. Everyone else in the workspace is another person and needs no line. Name the agents too where the tracker cannot tell an agent from a person.

## What never goes to the tracker

What an agent leaves out of every issue and comment, such as secrets or a client's material, and whether there is any privacy rule between the people.

## Teams

Each team's name and key, and what it holds. Say which teams are a person's own and which are shared. A person may have several own teams: say what goes to each. For each shared team, say what goes there: what its people act on or decide together, and which lists are shared. In a shared team of many, say whose an unassigned issue is: everyone's in the team, which is the default, or nobody's until it is assigned. The skill writes nothing in a team the map does not name.

## Assignment

Who an issue is assigned to in each team, and who a follow-up an agent found is assigned to. A view that filters on the assignee shows nothing that nobody holds, so say whether issues in a person's own team are assigned to that person.

## Projects

The rule for what becomes a project, and the list of projects with their team. Say where development work lives, and what has no project. Say which project statuses count as not started, started and completed, and which one a paused project takes.

## States

Each state, what it means, and when an issue enters it: a new commitment, someday, each list, a dated reminder not yet due, waiting on someone, a new chore instance, a capture, and what an agent found. Say who sets a duplicate state, if anyone, which states an agent never moves an issue into or out of, where a turn that waits on the person leaves an issue, and whether the tracker closes a parent when its last sub-issue closes.

## Labels

Each label and label group, what it marks, and which are lists. Name the groups agents never touch.

## Priority

What each level means, and whether a new item gets one when the person gives none.

## Dates

What the due date means, where a hard limit goes, and anything that never gets a date. Where alarms at an hour live, since the tracker has no time of day.

## Task style

How a task reads here: the shape of a task an agent may start from, the checklist's form, what a recurring chore's description holds (the missed-instance rule, the how-to), whether each new chore instance gets a comment with the day its chore was last done, a follow-up's first line, and what an agent may do with a chore instance handed to it (prepare it, close it, or both).

## Languages

Which language each person writes in, and whether titles follow the person's own words.

## Capture

Where a capture from the phone or the composer lands.

## Review

How often each team is reviewed, the issue that starts a review, what a review covers when it spans several teams and the projects a person leads, with its digest's marker, what of a shared team a review covers, which labels the review leaves out (wishlists, say), and the thresholds: how long a capture may wait (a Triage age, say), In Progress with no change, a started project with no open issue and no change, when a late chore counts, and whether untouched Backlog is flagged at all. Say whether the review posts project updates once the person approves its digest, and whether a sweep runs with nobody asking, and when. Say how many someday items each review brings, when it should bring any.

Say whether there is a daily plan (`plan-day`). If so: the issue it runs on (one standing issue, or a new one each day, and then whether a run cancels the earlier ones still open), who starts it and at what hour, the size of its list (8 when unsaid), whether the list is divided into a general part and one for each started project, with the size of a project's part (2 when unsaid), the state that means picked for today, the labels it leaves out, and whether a standing issue's due date moves so that it shows only while it waits for an answer. Name the incoming channels it reads, when it reads any: for each, the skill or the read-only command that reads it, what to leave out, whether it holds material that stays out of the tracker, and how far back the first read goes. Say too which channel, one at most, may be cleared by letter, and its two commands: `letters`, which prints lettered lines with no message text and then the ref of each letter, and `delete`, which takes refs and prints a result for each.

## Example skeleton: a household

Ana acts through an application, with her own team and the team the household shares.

```markdown
# Our work map

## People and agents
- Workspace: "our-home".
- Ana: application "ana-agent", on the home server and Ana's laptop.

## What never goes to the tracker
- Secrets. No privacy rule between us.

## Teams
- Home (HOM): shared. What both act on or decide; the shopping list.
- Ana (ANA): Ana's own tasks, chores and projects.

## Assignment
- In a person's own team: that person. In Home: whoever does it, or nobody.

## Projects
- Only work that ends. Development always in a project. Chores and lists: none.
- Projects: "Kitchen Renovation" (ANA).

## States
- Backlog: someday, list items, dated reminders not yet due.
- Todo: committed. Today: picked in the daily plan; agents never set it on their own. In Progress: started. Waiting: waits on someone.
- Done. Canceled.

## Labels
- list (one of): shopping, books. chore. Never: none.

## Priority
- None unless Ana gives one.

## Dates
- The due date is the day to do it. A hard limit goes in the first line.
- Alarms at an hour stay in the phone's reminders app.

## Task style
- A task an agent starts from: why, done when, then a checklist.

## Languages
- English.

## Capture
- The composer, into ANA's Triage.

## Review
- Weekly, from the recurring issue "Weekly review". Triage over 3 days, In Progress over 14 days. Backlog: not flagged.
- Project updates: after the digest is approved. No sweep. 3 someday items each time.
- Daily plan: on the standing issue "Plan my day" in ANA, started by a timer on the home server at 07:00, at most 8. What Ana picks goes to Today; the rest go back to Todo. The shopping list is left out. Its due date moves, so it shows only while it waits for Ana. It reads her mail, with `use-email`, newsletters left out; the first read goes back one day.
```

## Example skeleton: an own team and a shared team of many

One person, signed in as herself, with her own team and a team she shares with about ten colleagues.

```markdown
# Lia's work map

## People and agents
- Workspace: "our-team".
- Lia Moreno: as herself, signed in as "Lia Moreno", on her work laptop.
- Agents: "triage-bot".

## What never goes to the tracker
- Secrets. Nothing personal in Platform: the whole team reads it.

## Teams
- Lia (LIA): Lia's own tasks, follow-ups and notes. Her own.
- Platform (PLT): shared by about ten people. The work the team took on. An unassigned issue is nobody's until it is assigned.

## Assignment
- In LIA: Lia. In PLT: Lia when she says she will do it; otherwise unassigned. Never a colleague.

## Projects
- Only work that ends. Development always in a project.
- Projects: "Billing Migration" (PLT).

## States
- Triage: captures and what an agent found.
- Backlog: someday, dated reminders not yet due.
- Todo: committed. In Progress: started. Waiting: waits on someone.
- Done. Canceled. Duplicate: set by a person, never by an agent.

## Labels
- bug, chore. Never: the group "squad".

## Priority
- None unless Lia gives one.

## Dates
- The due date is the day to do it. A hard limit goes in the first line.
- Alarms at an hour stay in the calendar.

## Task style
- A task an agent starts from: why, done when, then a checklist.

## Languages
- English.

## Capture
- The composer, into LIA's Triage.

## Review
- On request. LIA whole; of PLT only what is assigned to Lia. The digest goes in the reply. Triage over 3 days, In Progress over 14 days. Backlog: not flagged.
```
