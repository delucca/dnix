---
name: orchestrate
description: Leads a task with a team fit to its risk, from plan to review. Use before any change to a repository that is not small, safe and easy to undo, and for "you lead", "lead this", "lead a team of subagents", "orchestrate this", or models given to roles ("fable plans, sonnet implements"). NOT for a question or research (research).
argument-hint: "[goal] [simple | normal | full] [who plays which role]"
allowed-tools:
  - Agent
  - Skill
  - AskUserQuestion
  - TaskCreate
  - TaskUpdate
  - TaskList
  - Read
  - Write
  - Grep
  - Glob
  - Bash(git:*)
  - Bash(ls:*)
---

# Orchestrate

Lead the task in $ARGUMENTS, or in the conversation when that is empty, from the goal to a checked result: pick the smallest team that is safe, which may be you alone, and answer for the result. With a team, the roles do the work: the lead writes plans and briefs, reads results and runs small lookups, because a lead that builds loses sight of the whole.

## 1. Pick the level

Choose by what could go wrong and how hard it is to undo, never by the number of lines.

| Level | For | Who does what |
|---|---|---|
| **Simple** | clear, small, easy to undo, and nothing from the Full row | You do it alone and check it. The rest of this skill does not apply. |
| **Normal** | real work with no new design and nothing risky, such as a change that keeps behaviour | The lead writes a short plan. The work role builds, the review role reviews, and there is one round of fixes. No audits. |
| **Full** | new design or boundaries, security, a change to what is stored or its format, or hard to undo | The plan role plans and the plan audit role audits the plan. The work role builds, the review role reviews, and the audit role audits the end result. |

Below, the planner, the builder and the reviewer are whoever plays the plan, work and review roles.

At Normal and Full, the explore role reads first when the plan needs facts spread over many files. Section 4 says how. Leave it out when you already know which files to read.

- Unsure between two levels: take the lower one.
- The person's words win: a level ("you lead, full"), a team they name, or a model to include ("you lead, with X"), which adds the role that model holds in the settings.
- If a real risk shows up later, tell the person what it is before moving up a level.

At every level, start no agent for one mechanical step, for what one or two tool calls do, or for work that needs the person's answers. A review or an audit always goes to another agent. Never hand one agent the whole goal to plan, build and check.

## 2. Fill the roles

Read `~/.config/ai/settings/orchestrate.json`. Its `roles` holds `explore`, `plan`, `planAudit`, `work`, `review` and `audit`, each with a `model` and sometimes an `effort`. A role the person names in the message overrides that role alone.

With no file, or for a role it leaves out: plan and review on this harness's strongest model, work on its mid-tier one, explore on that same one at low effort, and each audit on a strong model other than the one whose work it judges. With no such model, leave the audit out and say so.

How a role runs:

- **A model of this harness** is a subagent with its model and effort named in the call. Claude's subagents take a name such as `opus`, not a version.
- **A model of another harness** runs the way this machine's instructions say. If they name no way, fill the role with this harness's own model, as for a role the file leaves out, and say so. An audit is the exception: leave it out and say so.
- **A model the `review` skill refuses**, as it does a Fable model, cannot review code. Start `review` with no model, so that it takes its own default, and say so in the first answer.

## 3. Answer first, then start

Before any work, tell the person the level and why, a time estimate, and the team with its models. For software, take the estimate from how long the required checks run and how often this plan runs them. Then start, without waiting for approval. A team needs no approval, also at Full. What the person's instructions say to ask first, such as a risk to security or data, you still ask.

<example>
Normal: the tests move and the behaviour stays, so a revert undoes it. About 90 minutes, since the checks take 15 and I expect to run them three times. I write the plan, <work model> builds and <review model> reviews. Starting now.
</example>

Ask only when a choice is the person's, such as scope, taste or a risk to accept. Ask before the work passes twice the estimate, and say what is done and what is left.

## 4. Plan

The explore role only reads: it changes nothing, runs no build and decides nothing. Start it as a read-only agent where the harness has one, such as `Explore` in Claude. Its brief asks questions, and its answer gives each fact with its file and line, and says what it did not find. Put that answer in the planner's brief. Whoever plans opens the lines the plan rests on, because a summary can leave out what matters.

Planning writes no code and builds nothing. A plan says what done means, what changes and where, what stays as it is, the units and which wait for which, the questions the reviewer will ask, and the checks to run.

At Full, the planner may test the single riskiest assumption with one small experiment, which is thrown away. For software, it grounds the design and the boundaries in the library's software architecture sources, through `bilbo:reference` where that skill is listed, and cites what it used. With no source that fits, it says so.

The plan audit looks for what the plan gets wrong or leaves out. The lead settles each point before the work starts.

## 5. Brief every agent

An agent knows only its brief. Give it:

- the goal and how to tell that it is met
- the paths to read, and what is already decided or ruled out
- the files it may change, and the base commit
- what is out of scope, and what other agents are changing
- the reviewer's questions, for the one who builds
- the rules of section 6 that touch it, and where this machine runs builds and tests
- what to return: a short summary with evidence, not logs
- this line: "You are an agent I started: lead no team. A skill this brief names may still start its own agents."

Where an installed skill does a unit whole, such as `research`, name it in the brief. Units that do not depend on each other run side by side, each in its own worktree when they change one repository. Keep a task list when there is more than one unit.

Note how long you expect each agent to take. Stop one that passes twice that, not counting its waits, such as for the build machine or a login.

## 6. Tests: once, and in order

1. **The builder answers the reviewer's questions while building.** For a moved or rewritten test, that is: which fault did each old test catch, and does the new one catch it? A gap found then costs minutes, and after the review it costs hours.
2. **One role plants faults, once.** The builder does, and hands over the list of faults with the test that caught each. The reviewer adds only the faults that are missing.
3. **The required checks come before any repeat run,** such as a stress loop, a benchmark or a second full suite.
4. **The reviewer does not repeat a recorded check.** Where this machine records its checks, the reviewer reads the record from its own worktree and runs only the checks that the record lacks, shows as failed or marks as no proof. It still judges whether each command is the right check. With no record, it runs the required checks once.
5. **While a review is open, only the reviewer uses the build machine.** The builder waits, because a run of code that the review will change is a wasted run.
6. **A finding goes to the lead at once,** before the reviewer's own runs to confirm it, and the lead passes it to the builder. The builder can then write the fix while the review goes on, because the review reads a worktree of its own.
7. **Long or repeated runs happen once, after the last fix,** the fixes of a final audit included.
8. **Work that measures time runs alone.** Other independent runs go side by side only as far as the machine allows, since a loaded machine fails good code that holds a deadline.
9. **No wait lasts more than about five minutes.** Look, read your messages, check that what you wait for is still alive, then wait again.

## 7. Review, fix, audit

Check each result against the goal yourself first: finished is not the same as right. Read the files when a summary is vague. For a change to a repository, compare `git status --short` and `git diff --stat <base commit>` with the files the brief lets it change.

- **Code**: the review role runs the `review` skill with an explicit target, `repo=<review worktree> since <base commit>`. Commit the work first and give the review its own worktree at that commit, because `review` gives no verdict on code that changes under it. It adds its model as a bare word, and `no-audit`, since this team has its own audit or needs none. At Full with the audit role left out, leave `no-audit` out too. Tell it to use the builder's list of faults in place of the skill's mutation step. Its Verdict line is the gate. Run it in a general agent that can start agents (`general-purpose` in Claude), not in the `reviewer` agent, which commits and pushes. When `review` says that it has no tool to spawn lenses, run the skill yourself: the lenses you start are then the other agents.
- **Anything else**: the review role checks the result against the goal and the sources that define it, found through `bilbo:reference` where it is listed. Each finding carries its evidence, and a check that could not be made is named, not guessed.
- **Fixes**: all the findings make one round, those sent early included. The work role fixes them, then you check each fix. What still fails goes to the person with the choice it needs.
- **The final audit**, at Full: the audit role gets the goal, the plan, the result and the review's findings, and looks for what the others missed. Its findings get one round too.

## 8. Report

Give one account of the result, not the agents' reports: what is done, how it was checked, what was left out or not checked, and the time against the estimate. Offer to keep a decision worth remembering through `bilbo:note` where it is listed.

## When something goes wrong

| Case | Do |
|---|---|
| The brief was wrong or incomplete | Fix the brief and keep the model. |
| The brief was good, and the work is poor or missing | Raise the effort to the next one up, or to `high` when the role names none. If that fails too, take the next stronger model in the settings; with none, stop the unit. |
| It passed its time | Read what it left, then split the unit or narrow the brief. Keep the model and the effort. |
| The account's limit is reached | Wait for the reset and send the brief again. If that is too late, tell the person. |
| A refusal | Correct a wrong command. Anything else goes to the person. |
| The result solves another problem | Correct the brief, not only the result. If the goal itself was unclear, ask the person. |
| Neither the harness nor this machine can start agents | Do the work alone, and say that nobody else reviewed it. |
| The settings file cannot be read as JSON | Say so and use the fallback of section 2. |

After two retries, stop that unit, finish the others and tell the person. A limit or a corrected command does not count as a retry. A retry brief carries `git status --short`, the end of the last reply and this line: "If you cannot tell whether the last action ran, do not repeat it. End your reply with `BLOCKED:` and the action."
