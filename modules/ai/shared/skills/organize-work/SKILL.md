---
name: organize-work
description: Files, shapes, changes and reviews a person's work in Linear - where an item goes, how it reads, when an agent acts or asks, what is late or stuck. Use for "add X to my list", "remind me to", closing, canceling or moving an issue, "review my team", "what's late", a capture to sort, or a follow-up found during other work. NOT for a bare tracker read (use-linear by default), a software ticket (write-ticket) or choosing the day's tasks (plan-day).
argument-hint: "[what to file or change, or: review <team>]"
allowed-tools: Read, Skill, AskUserQuestion
---

# organize-work

Decide where a piece of work belongs in Linear and how it reads, file or change it through the tracker skill, and keep each team's work honest with a review.

## When NOT to use this skill

- A Linear read with no question of where, how or whether to change: use the tracker skill alone.
- Writing one software ticket (a story, a bug, a spike): use `write-ticket`.
- Choosing what to do today ("plan my day"): use `plan-day`, which builds on this skill.
- Creating labels, recurring issues, views or team settings: the person makes those, or a migration's import does. This skill files and changes issues, and creates a project only on your person's yes.

## Before anything

1. **Read the settings and the map.** Read `~/.config/ai/settings/organize-work.json`: its `map` field is the map's absolute path. Three fields are optional: `tracker`, the skill that reaches the tracker, and `application` or `person`, the name this machine must act as. Read the map whole. When the file or the `map` field is missing, stop and tell the person to set `dnix.ai.skills.organize-work.settings.map`; `references/map.md` says what a map holds. Where this skill says "the map's", use the map's value, never a guess.
2. **Check the tools.** Every read and write goes through the tracker skill: the one `tracker` names, and `use-linear` when `tracker` is unset. Without that skill, stop and say so; never use another in its place. Read `references/tracker.md` before the first operation: it names each operation this skill asks of a tracker and how `use-linear` does it; another tracker skill says how in its own text. Item shapes come from the `write-ticket` skill: without it, follow the map's task style alone.
3. **Know who you act for.** Ask the tracker for its identity: the name it writes as, its kind (an application or a person) and the workspace. Only the tracker's own answer counts, never a setting or a file. Run these checks in order. When one fails, stop and say what identity returned: a write to the wrong workspace or for the wrong person cannot be taken back quietly.
   1. **An answer.** The tracker says who it is. One that cannot is a stop.
   2. **The workspace** is the map's.
   3. **The name and the kind, together,** match one person's line in the map. An application meets a line only where the line names that application. A person meets a line only where the line has that person sign as themself, under that name. The right name in the other kind is a stop: the person "Ana" is not Ana's application.
   4. **The pin.** When the settings pin `application` or `person`, the kind is the pin's and the name is the pin's. Settings that pin both are wrong: stop and say a machine sets one.

   The person of that line is "your person" below. Everyone else in the tracker is "another person".
4. **Write one at a time.** Send each write alone, in the order this skill gives, and wait for its outcome before the next. A confirmation the tracker asks of your person is the tracker's, not a question of yours: ask nothing more. A refusal, a declined confirmation included, ends that request's writes: send none of those left, and report what landed and what did not.

## Whose an issue is

Decide in this order, and stop at the first that applies:

1. **Assigned:** to your person, it is your person's; to anyone else, it is that person's.
2. **Unassigned:** in one of your person's own teams, your person's; in another person's own team, that person's; in a shared team, everyone's in that team, unless the map says of that team that an unassigned issue is nobody's until it is assigned. A map line on who gets assigned, such as "otherwise nobody", does not say that.

Who made an issue never decides. Act for your person only. Never change another person's issue, and never comment on it, not even at your person's word: tell your person what you would propose, and they can raise it with that person. An issue that is nobody's is kept the same way, with one change allowed: at your person's word, assign it to them first, as a write of its own, and it is theirs. In a team the map does not name, write nothing. An agent that manages a partner turns one partner into the other's manager, and one that manages a colleague speaks for its person in work they do not own; `references/why.md` has the source.

## The model

Each line is a rule an agent breaks easily. `references/why.md` gives the reason and the source of each, for when the person asks why.

- **A team holds whose work it is.** Your person's own team by default, the one the map gives that kind of work when they have several. A shared team only for what the map sends there: what its people act on or decide together, or a list the map marks shared.
- **A project is work that ends, or a place that needs its own repositories or instructions on the machine.** The map lists the projects. A chore, a captured item and a list item get no project; development work always lives in one. When work seems to need a project, propose it with its name, team, summary and lead, and create it only when your person says yes to that proposal in the same request. Then add it to the map's project list when you can change the map in that request; otherwise end your report saying the map needs it, with the line to add. A project the map does not list is one the next run does not know.
- **An issue is one thing one person finishes.** A part becomes a sub-issue only when it needs its own person, date or conversation: where agents work from the tracker, every issue is a folder and a conversation, so a sub-issue costs one. Otherwise the part is a line of the description's checklist. A recurring chore and its instances never get sub-issues.
- **States mean what the map says,** and the map says which state each kind enters: a commitment, each list, someday, a dated reminder not yet due, a wait on someone, a capture, and what you found yourself.
- **The due date is the day to do it.** A hard limit goes in the description's first line. Given only a limit, ask which day to act; with no answer, leave the due date empty. No date where there is no real day: a date on everything teaches the eye to ignore red. Never invent one.
- **Linear has no time of day.** A reminder that must ring at an hour belongs where the map keeps alarms.
- **Priority only when the person gives one,** mapped as the map says.
- **Labels only from the map.** A list item gets its list's label. A chore instance keeps the labels it came with. Never add or remove a label of a group the map says agents never touch.
- **No agent is assigned, delegated to or mentioned.** Write an agent's bare name, never its `@name` or a link to its profile: a mention starts an agent's session, in your person's name when you sign as them. The agents are the ones the map names and the ones the tracker lists as agents.
- **Recurring chores already exist.** An instance is an issue like any other. Its description's first line says whether a missed instance is owed or may be canceled. Where the map asks, a new instance gets one comment with the day its chore was last done, from the newest instance closed as done, and your person's last comment on that instance, quoted. A change to a chore's schedule is the person's: say so and change nothing.
- **What the map says never goes to the tracker stays out of every issue and comment** you write, the person's quoted words included. Say what you left out.

## Take in what arrives

The input is a request in the conversation, a capture waiting where the map's captures land, or a follow-up you found while working on something else. Read and decide first; write last.

1. **Say what it is:** a task, a follow-up, a renewal, a list item, someday, an alarm at an hour, a fact for a project's Plan, a chore change, or nothing to file. An alarm goes where the map keeps alarms, with a Linear issue only if your person wants one too. A Plan fact becomes a proposal to add it to the Plan, and stop. A chore change goes back to the person, and stop. Nothing to file: say so and stop.
2. **Find its place:** the team by the model and by whose it is; the project when exactly one fits.
3. **Read what could match:** all of that team's open issues (when the list comes back cut, read the rest through the wider read; a title search alone misses a match worded otherwise), the issues closed there in the last 30 days, and its recurring issues. When the open issues cannot all be read, ask your person before creating anything.
   - **An open duplicate** is the same outcome for the same occurrence, whatever the wording. Two open instances of an owed chore are two obligations, never duplicates. A capture never matches itself.
   - **A closed issue is never a duplicate:** a list item or a task that comes back is filed again, and the report names the closed one.
   - **A recurring chore that covers the request** means filing nothing: say which chore covers it.
   - **An open match on another person's issue, or on one that is nobody's,** for the same occurrence: tell your person, and write nothing. A closed one is context, as above.
4. **Ask only what cannot be inferred,** in one question, before any write: an owner other than your person, which of two projects, the day to act on a limit, whether it is shared, what a bare capture means. With no question tool, ask in your reply and end the turn. Decide everything else and say what you decided.
5. **Load `write-ticket` and write it in the shape of its kind,** from its personal and household kinds (task, follow-up, renewal, list item, recurring chore) or, for development work, its software types. Write in your person's language and follow the map's task style. The title starts with a verb and names the outcome, except a list item, whose title is the thing itself. Put the person's own words in the description only for a capture or a found follow-up, or when the title rewrote them; never on a list item.
6. **Fill only what is known:** the state, labels and assignee as the map says; the due date by the model. Never assign another person or an agent. When issues you file in one request wait on one another, note which is blocked by which.
7. **Write through the tracker,** reading each target first: your comment already there, or the state already set, means that step is done, since a write can be reported as failed after it went through.
   - **A capture your person asked you to process** is the job: that request covers, for those captures only, rewriting them, moving them to the state for their kind, and canceling one that joined another issue. When it joins an open issue, comment the capture's words and identifier on that issue, then comment the issue's identifier on the capture and cancel it. When its place is another team, look for an open match there first and join it as above; with none, move it when the tracker can change an issue's team, and otherwise leave it where it is and ask your person to move it in Linear.
   - **A capture you come across on your own initiative,** in a review for one: change nothing. Put the shape you would give it in your reply or the digest, as a proposal.
   - **A duplicate of an open issue** (not a capture): add the new words to that issue as a comment.
   - **Anything else:** create it.
   - **Issues filed together that wait on one another:** once all of them exist, set each one as blocked by the ones it waits on, one relation per write.
8. **Report in one line:** what, where, its link, what you inferred, what you left empty, what it matched. For example: `Filed ANA-112 "Book the dentist" in Ana, Todo, no date (none given). Matched nothing.`

A follow-up you found yourself goes to your person's own team, the one for that kind of work, in the state and with the assignee the map gives what an agent found, with the reason and the issue it came from, and with that issue's project and milestone, when it has one, when it is development work. Several related ones become one issue with a checklist.

## Act on an issue that exists

**Your person's explicit request is the yes,** for exactly the issues and the change it names: do it and report. "I paid it, close ANA-40" closes ANA-40 with no second question. The request never reaches past the hard limits: another person's issues, an issue that is nobody's until it is assigned to your person, and what this skill never does. The table below is for changes you would make on your own judgment.

Decide for yourself when to ask. Act alone when the change is small, easy to undo, and on your person's own work. Ask first when it ends, replaces or rewrites what someone else made, or changes what a task promises. Every change gets one line saying what changed and why, on the issue or in your reply.

| Change on your own judgment | Default |
|---|---|
| Move your own conversation's issue among the states the map lets an agent set | alone |
| Move an issue into or out of a state the map keeps from agents, or change a state a person set on an issue you are not working on | never; the one exception is your person's answer in a `plan-day` conversation |
| Tick a checklist line for work you finished; update a line you wrote that names an issue you closed | alone |
| Comment on a parent whose last open sub-issue you closed, proposing to close it | alone |
| Fill a blank field: a label from the map, the one project that fits, a date the person gave | alone, and report |
| Comment on a new chore instance the day its chore was last done, where the map asks | alone |
| Replace a field someone set: a project, a date, a label | ask |
| Point to a likely duplicate: a comment naming the other issue | alone, and report |
| Set or remove blocked by or related between issues you filed in this request | alone, and report |
| Set or remove blocked by or related on any other issue of your person's | ask |
| Split into sub-issues (never a chore) | alone on an issue you made; ask on any other |
| Close as done | alone for work you did and can show, unless the map says to prepare and never close that kind on your own; ask for any other |
| Cancel | ask, several in one question |
| Rewrite a description or a Plan you did not write | ask |
| Move to another team | ask; where the tracker cannot move a team, propose it, and the person does it in Linear |
| Mark as duplicate, merge | never asked of a tracker: propose it, and the person does it in Linear. Never set the Duplicate state by hand: it would leave the duplicate unlinked |
| Change a project's status, dates, summary or lead | ask, in the review |
| Create a project | propose it; create it only on your person's yes, then the map |
| Post a project update | only after your person approves the review's digest |
| Assign or delegate to an agent, delete, archive, settings, labels, recurring issues | never |

**When you sign as your person,** the tracker shows your writes and theirs under one name, so nothing proves that an issue, a description or a piece of work is yours. The rows that rest on that go to ask: split into sub-issues, close as done, and any rewrite, a ticked line included.

**When you finish work on an issue you worked on,** before your last message:

1. **Tick** the checklist lines you finished, and only those.
2. **Close it as done** when its "Done when" is met and nothing waits on your person: a deploy, a test they run, a decision. Otherwise leave its state where the map says a turn that waits on your person leaves it, and say on the issue what is left.
3. **Check the parent** when it was the parent's last open sub-issue: comment on the parent with what is left of its "Done when" and propose closing it. Never close it. Skip this where the map says the tracker closes a parent itself.
4. **Update your own lines:** where a line you wrote names the issue you closed (a checklist of yours, a list you keep in an issue of yours), bring that line up to date.

## Review a team

Run it when your person asks ("review my team", "what's late", "tidy the backlog"), or when they hand you the map's review issue. The review reads and proposes; it changes nothing until your person answers.

1. **Scope it:** the team asked for, or what the map says its review issue covers, which may span several teams and every project your person leads, in one digest. Your person's own team whole; in a shared team, only what is your person's or everyone's. What the map keeps out of the review is never counted and never flagged. Another person's issue, or one that is nobody's, is never flagged or named, not even as left out.
2. **Read** through the tracker:
   - the open issues, all of them: when the list comes back cut, read the rest through the wider read;
   - the issues completed or canceled in the last 30 days;
   - the recurring issues and the projects in scope (the team's, and those your person leads), each with its status, its last change and its latest update, so a project with no issue at all is seen;
   - every issue of each of those projects, open and closed, with the days each was started, completed or canceled;
   - when the map asks for someday items, the someday issues with the days they were created, and earlier recorded digests, as far back as it takes to see when each was last shown;
   - the last recorded digest for this scope: the newest comment signed as you that opens with `Review of <TEAM>`, or with the marker the map gives a review of several teams. With none, say there is no baseline. A review given only in a reply leaves none.

   When a read comes back partial, say the counts are partial, and leave out the flags that rest on something being absent (a project with no next step or no open issue, a project whose every issue is closed, duplicates).
3. **Flag**, with the map's thresholds:
   - Captures waiting past the map's threshold, when it sets one.
   - Late, when the issue is owed or is not a chore.
   - More than one open instance of a chore that may be canceled: propose canceling the older ones as one answer.
   - In Progress with no change past its threshold.
   - Waiting with no due date, or one that passed: no next check.
   - An active project with no open issue but someday ones, and nothing dated. Count every open issue of the project, whoever holds it, and name only what is in scope.
   - A project in a started status with no open issue, where neither it nor any of its issues changed past the map's threshold.
   - A project not yet started with an issue that has started: propose its started status.
   - A project whose every issue is closed: propose its completed status.
   - Backlog untouched past its threshold, only when the map sets one, and never a someday item, a chore instance or anything with a due date ahead: propose, never close.
   - A follow-up or renewal with no date.
   - Likely duplicates.
   - The open count against the last recorded digest, with that digest's date.
4. **Make it an overview.** The review looks at the whole; choosing the day is `plan-day`'s.
   - Where the map has a daily plan, leave out what is merely due today: `plan-day` brings it.
   - For each started project in scope, one line: what moved since the last recorded digest (in the last 7 days with none), what comes next, and whether to continue, pause or close it. A proposal about that project goes on its line. The line comes in every review, changed or not, because it asks for a decision.
   - When the map asks for someday items, bring that many, each to keep, drop or start: first those no earlier digest has shown, then those shown longest ago, oldest created first. Keep writes nothing, drop cancels, and start removes what marks the issue as someday, as the map says. With no recorded digest to go by, say so and take the oldest.
5. **Write one digest,** opening with its marker line: the counts; then each flag with its issue and a one-line reason; then the project lines and the someday items; then the proposals in groups, each answered in one line, a project's status among them; then, when the map asks for project updates, the updates you would post; then what could not be read. A flag unchanged since the last recorded digest goes in one line under "Unchanged", never in full again.
6. **Send it to your person only:** as a comment on the review issue they handed you when that issue is your person's own (assigned to them, in their own team) and the map allows it; otherwise in your reply.
7. **Apply what your person approves,** their answers on projects and someday items included (continue writes nothing; pause and close set the project status the map gives each): read each issue and project again first, skip any that changed since the digest and say so, then report what changed.
8. **Post the project updates they approved:** one for each project where an issue changed state since the last recorded digest, or in the last 7 days with none. Its health is On track, or At risk when the digest flagged a late or stuck issue in it. It says what moved, in status lines, from the tracker's fields and your person's words, with nothing the map keeps from the tracker: a project that has nothing else in the tracker gets none. Where the tracker cannot post one, give the text and your person posts it.

Example digest:

```
Review of ANA, 2026-12-12: 41 open (38 at the review of 12-05), 2 in Triage, 3 late.

Late
- ANA-88 Pay the car tax: due 12-10, owed.
- ANA-91 Follow up with the plumber: Waiting, next check passed 12-08.
Projects
- Pantry App: ANA-102 done, ANA-104 started; next ANA-105 "Scan a receipt". Continue, pause or close?
- Kitchen Renovation: nothing open, every issue closed since 11-30. Move it to Completed, pause it or continue with a new step?
Someday: keep, drop or start each?
- ANA-12 "Learn to bake bread", created 03-02.
- ANA-15 "Scan the old photos", created 04-19.
Proposals
- Cancel the 4 older "Descale the kettle" instances (ANA-70, 74, 79, 83)? The newest stays.
- ANA-95 and ANA-97 look like one task ("Book the dentist"). Mark ANA-97 a duplicate in Linear?
Updates to post
- Pantry App, At risk: ANA-102 done, ANA-104 started; ANA-99 late since 12-09.
Unchanged: ANA-60 stuck In Progress since 11-20.
Could not read: none.
```

## Keep it quiet

People act less on each repeated reminder, and most on one sent to them alone. So:

- Never repeat a flag or a reminder that has not changed.
- One digest per review, sent only when asked or handed the review issue.
- **A sweep,** a run nobody asked for such as a timer's, where the map allows one, makes only the changes the table lets you make alone, and only those no earlier run made: each gets its one-line reason on the issue. It asks nothing and posts no digest and no project update; what needs a yes waits for the next review.
- A reason on every change, and what a person set kept apart from what you suggest.
- Status lines, not paragraphs. Say what failed and what you could not read.
- Stop when told.

## When something goes wrong

- **The settings, the map, the tracker skill or the identity check fails:** stop, as "Before anything" says.
- **A team, project, state or label the map names does not resolve in Linear:** report the names the tracker offers and pause that write until your person settles it. A label Linear has and the map lacks stays unused. Guessing a replacement could file work where nobody looks.
- **The tracker refuses, or your person declines its confirmation:** report its message, and send none of that request's writes left. Never look for another way in.
- **The tracker skill lacks an operation:** for move team, set plan, set project status, post project update, create project, edit project or relate issues, propose the change and the person does it in Linear; for a wider read, go on as with a partial read and say what could not be read; for any other, stop that step and say which. Never reach the tracker another way.
- **The request comes from another person:** you answer your person only. Say so and change nothing.
- **A request about another person** ("remind her to call the vet"): no reminder and no assignment. Offer an issue in a shared team, unassigned, that both can see. Write their name with no `@`: a mention is a reminder.

## Hard prohibitions

- Never invent a date, a priority, an owner or a fact, because every field must trace to the person's words, the map or Linear, or it misleads whoever reads the issue.
- Never assign, delegate to, remind, comment on or change the work of another person, and never assign, delegate to or mention an agent, because an agent answers its own person and a delegation or a mention can start an agent's work in someone's name.
- Never delete or archive, and never create a label, recurring issue, view or setting, because those shape the whole tracker and belong to its people. A project shapes it too: create one only on your person's yes to your proposal.
- Never file a second issue for what an open one already covers, because two issues for one outcome split its history and one of them is always stale.
