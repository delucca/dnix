---
name: plan-day
description: Chooses today's tasks with the person from their open Linear issues, by the attention each takes. Use for "plan my day", "what should I do today" or a timer's daily plan. NOT for the weekly review or filing (organize-work), or doing the tasks.
allowed-tools: Read, Skill
---

# plan-day

Offer your person a short, numbered choice of tasks for today, and move only what they pick.

It is a choice, not a digest: no counts, no flags, no report. The weekly review holds the whole picture.

## When NOT to use this skill

- The weekly review, what is late across a team, filing or changing an issue: use `organize-work`.
- Doing one of the tasks: your person starts that on its own issue.

## Before anything

1. **Load the `organize-work` skill** and do its "Before anything": the settings, the map, the tracker skill and the identity check. Its "Whose an issue is", its hard prohibitions and its rule of one write at a time hold here, and every read and write is one of its tracker operations. Without that skill, stop and say so.
2. **Take the daily plan from the map:** the plan's issue (one standing issue, or a new one each day), the picked state (the one that means picked for today), the size of the list (8 when the map gives none), the labels left out, and whether a standing issue's due date moves. With no state for picked tasks, still make the list, and say that nothing will move until the map names one.

A timer runs this every morning, in a fresh conversation on the plan's issue; your person may also ask at any time. A timer's run is not one of `organize-work`'s sweeps: it posts the list and asks. The list is a choice and no reminder, so a task shows again each day it still qualifies.

## Make the list

1. **Gather** from the open issues of every team the map gives your person: theirs, and in a shared team what is everyone's:
   - what an earlier day left in the picked state;
   - what is late or due today;
   - what has a priority;
   - the next unblocked tasks of each started project, those of its current milestone (the earliest with open work) first.
2. **Read each candidate's description and latest comments** before proposing it, since a title hides a wait, a blocker or an open decision.
3. **Leave out:**
   - someday items, what the map hides or leaves out, and the plan's own issues;
   - anything an open issue blocks;
   - anything waiting on someone else. A check due today gets one line outside the list;
   - work already in progress, or stopped waiting on your person. It gets one line outside the list, because it already takes their attention.
4. **Weigh each by your person's attention,** assuming agents do as much of the work as they can. Size matters little when an agent does it: a long job an agent finishes alone costs them less than a short message they must steer.

| Group, in list order | What it takes of them | Signs in the issue |
|---|---|---|
| You follow along | Their judgment or steering all the way: a design, an eval, a sensitive message | Open decisions throughout; no way to check the result but their eye |
| You give a little | An agent prepares; they answer, send or approve | One question to settle; a step marked as theirs |
| An agent does it alone | They read the result at the end | A clear "Done when"; a result tests can check |
| By hand | Only they can, with no agent helping: a chore, a purchase | Physical work, or a place no agent reaches |

   Between two groups, take the one that asks more of them, or the day will not fit.
5. **Cut to the size.** When more qualify, keep first what is late, due today or close to a hard limit, then what an earlier day left, then by priority, then project tasks. Their answer moves every unpicked issue out of the picked state, so each one in it is on the list, or named in a line outside it as going back with the answer. What the map hides or leaves out is neither.
6. **Suggest a day** that fits one person: at most one or two to follow along, counting those already in progress; several an agent does alone, since these run side by side; the by-hand ones due today. A hard limit coming close goes before a priority.

## Post it

Write one numbered list, numbered through the groups and leaving empty groups out. Each line has the issue, its title and a few words on what is needed from them or why today. Say which numbers you suggest for today and which not, add the lines outside the list, and end with one line asking for the numbers. Write in your person's language, in short lines with no table, so it reads on a phone. What the map keeps from the tracker stays out.

```
Today I suggest 1, 2, 4 and 6, not 3 or 5.

You follow along
1. ANA-104 Design the pantry search: you decide how matching works

You give a little
2. ANA-91 Follow up with the plumber: approve my message, it was due Monday
3. ANA-60 Renew the gym membership: tell me which plan

An agent does it alone
4. ANA-102 Read barcodes in the pantry app: you read the result
5. ANA-105 Scan a receipt: you read the result

By hand
6. ANA-88 Pay the car tax: due today

Already on your plate: ANA-99. Check due today: ANA-93, the tiler's quote.
Which numbers?
```

Where each day has its own issue, first cancel the earlier days' plan issues still open, when the map says so: its line is the yes, so ask nothing.

When the map asks for it, set the standing issue's due date to today, so that it shows in their view of today while it waits for them. The map is the instruction, so ask nothing. Then give the list as your reply, unless the map puts it elsewhere, and end the turn. Never use a question tool: a question left waiting would block the next morning's run.

With nothing to choose, say so in one line, ask nothing, and finish the plan's issue as step 5 below says.

## When they answer

"1, 3 and 5", "all but 4", "1 and also the plumber", "none". A question about an item is no choice: answer it and move nothing. When an added task matches several issues or none, ask which in your reply before any move.

1. **Take the numbers from the list they answered.** An answer can arrive late, on an earlier day's issue or in an earlier thread of a standing issue. On a day's own issue, look for a newer plan issue; on a standing issue, read the comments and find which list the answer sits under. When it is not the newest one, or you cannot tell, move nothing: say so and ask for the numbers of the newest list.
2. **Read each issue again:** the listed ones, those named outside the list and any they add.
3. **Move, one write at a time.** Each picked one goes to the picked state. Each other one that was in that state when you made the list goes back to the state a new commitment enters, except what the map keeps out of the plan. Their answer is their yes for exactly these moves, so it is the one exception to a map that keeps the picked state from agents. Nothing moves without an answer.
4. **Leave what someone moved meanwhile:** an issue whose state changed since the list, such as one now in progress or done, stays.
5. **Finish the plan's issue.** A day's own issue is closed as done, also when they picked none. A standing issue stays open, and its due date moves to the next day when the map asks for it.
6. **Report in one or two lines:** what moved and what stayed, which picked ones an agent can start, and how: your person mentions or delegates to the agent on that issue. Never do that for them.

A change of mind later in the same conversation goes the same way, measured against the states your last moves left.

A day with no answer moves nothing. The next morning's run starts fresh and says nothing about it.

## When something goes wrong

- **A read comes back partial:** say in one line what the list may miss.
- **Anything `organize-work` stops on** (settings, map, identity, a refusal, a name that does not resolve): stop as it says.

## Hard prohibitions

- Never move an issue without your person's answer, because the list is only an offer.
- Never close a standing issue, even once the day is chosen: tomorrow's run needs it.
- Never close a day's own issue while its list waits for an answer: only the answer, or the next run, ends it.
