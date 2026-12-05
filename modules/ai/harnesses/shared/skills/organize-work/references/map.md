# What a map holds

A map is one Markdown file the household owns, outside the skill. The skill's settings point at it: `map` (required), the map's absolute path, and `application` (optional), the Linear application this machine acts as, which the skill checks against `use-linear whoami`. `organize-work` reads it whole before every step and never writes it; the household edits it. Each section below is one the skill relies on. A section the map leaves out makes the skill ask the person instead.

## People and agents

Each person, the Linear application that acts for them (as `use-linear whoami` names it), and where that application runs. One application acts for one person. Name the workspace too: the skill checks it.

## What never goes to the tracker

What an agent leaves out of every issue and comment, such as secrets or a client's material, and whether there is any privacy rule between the people.

## Teams

Each team's name and key, and what it holds. Say which team is a person's own and which is shared, and what goes to the shared team: what both act on or decide, and which lists are shared.

## Assignment

Who an issue is assigned to in each team, and who a follow-up an agent found is assigned to. A view that filters on the assignee shows nothing that nobody holds, so say whether issues in a person's own team are assigned to that person.

## Projects

The rule for what becomes a project, and the list of projects with their team. Say where development work lives, and what has no project.

## States

Each state, what it means, and when an issue enters it: a new commitment, someday, each list, a dated reminder not yet due, waiting on someone, a new chore instance, a capture. Say who sets a duplicate state, if anyone.

## Labels

Each label and label group, what it marks, and which are lists. Name the groups agents never touch.

## Priority

What each level means, and whether a new item gets one when the person gives none.

## Dates

What the due date means, where a hard limit goes, and anything that never gets a date. Where alarms at an hour live, since the tracker has no time of day.

## Task style

How a task reads in this household: the shape of a task an agent may start from, the checklist's form, what a recurring chore's description holds (the missed-instance rule, the how-to), a follow-up's first line, and what an agent may do with a chore instance handed to it (prepare it, close it, or both).

## Languages

Which language each person writes in, and whether titles follow the person's own words.

## Capture

Where a capture from the phone or the composer lands.

## Review

How often each team is reviewed, the issue that starts a review, what of a shared team a review covers, which labels the review leaves out (wishlists, say), and the thresholds: Triage age, In Progress with no change, when a late chore counts, and whether untouched Backlog is flagged at all.

## Example skeleton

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
- Todo: committed. In Progress: started. Waiting: waits on someone.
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
```
