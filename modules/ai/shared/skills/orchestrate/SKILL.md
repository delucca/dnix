---
name: orchestrate
description: Leads a task the person hands over, with a team fit to its risk, from plan to review. Use for "you lead", "lead this", "lead a team of subagents", "orchestrate this", or models given to roles ("fable plans, sonnet implements"). NOT for a question or research (research).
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

Lead the task in $ARGUMENTS, or in the conversation when that is empty, from the goal to a checked result: pick the smallest team that is safe, brief it, check what comes back and answer for it. The roles do the work. The lead writes plans and briefs, reads results and runs small lookups, because a lead that builds loses sight of the whole.

## 1. Pick the level

Choose by what could go wrong and how hard it is to undo, never by the number of lines.

| Level | For | Who does what |
|---|---|---|
| **Simple** | clear, small, easy to undo | The work role does it. The lead checks it. |
| **Normal** | real work with no new design and nothing risky, such as a change that keeps behaviour | The lead writes a short plan. The work role builds, the review role reviews, and there is one round of fixes. No audits. |
| **Full** | new design or boundaries, security, a change to what is stored or its format, or hard to undo | The plan role plans and the plan audit role audits the plan. The work role builds, the review role reviews, and the audit role audits the end result. |

Below, the planner, the builder and the reviewer are whoever plays the plan, work and review roles.

- Unsure between two levels: take the lower one.
- The person's words win: a level ("you lead, full"), a team they name, or a model to include ("you lead, with X"), which adds the role that model holds in the settings.
- If a real risk shows up later, tell the person what it is before moving up a level.

## 2. Fill the roles

Read `~/.config/ai/settings/orchestrate.json`. Its `roles` holds `plan`, `planAudit`, `work`, `review` and `audit`, each with a `model` and sometimes an `effort`. A role the person names in the message overrides that role alone.

With no file, or for a role it leaves out: plan and review on this harness's strongest model, work on its mid-tier one, and each audit on a strong model other than the one whose work it judges. With no such model, leave the audit out and say so.

How a role runs:

- **A model of this harness** is a subagent with its model and effort named in the call. Claude's subagents take a name such as `opus`, not a version.
- **A model of another harness** runs the way this machine's instructions say. If they name no way, tell the person and leave the role out. Do not put another model in its place without saying so.
- **A model the `review` skill refuses**, as it does a Fable model, cannot review code. Start `review` with no model, so that it takes its own default, and say so in the first answer.

## 3. Answer first, then start

Before any work, tell the person the level and why, a time estimate, and the team with its models. For software, take the estimate from how long the required checks run and how often this plan runs them. Then start, without waiting for approval.

<example>
Normal: the tests move and the behaviour stays, so a revert undoes it. About 90 minutes, since the checks take 15 and I expect to run them three times. I write the plan, <work model> builds and <review model> reviews. Starting now.
</example>

Ask only when a choice is the person's, such as scope, taste or a risk to accept. Ask before the work passes twice the estimate, and say what is done and what is left.

## 4. Plan

Planning writes no code and builds nothing. A plan says what done means, what changes and where, what stays as it is, the units and which wait for which, the questions the reviewer will ask, and the checks to run.

At Full, the planner may test the single riskiest assumption with one small experiment, which is thrown away. For software, it grounds the design and the boundaries in the library's software architecture sources, through `bilbo:reference` where that skill is listed, and cites what it used. With no source that fits, it says so.

The plan audit looks for what the plan gets wrong or leaves out. The lead settles each point before the work starts.

## 5. Brief every agent

An agent knows only its brief. Give it:

- the goal and how to tell that it is met
- the paths to read, and what is already decided or ruled out
- what is out of scope, and what other agents are changing
- the reviewer's questions, for the one who builds
- the rules of section 6 that touch it, and where this machine runs builds and tests
- what to return: a short summary with evidence, not logs

Where an installed skill does a unit whole, such as `research`, name it in the brief. Units that do not depend on each other run side by side, each in its own worktree when they change one repository. Keep a task list when there is more than one unit.

## 6. Tests: once, and in order

1. **The builder answers the reviewer's questions while building.** For a moved or rewritten test, that is: which fault did each old test catch, and does the new one catch it? A gap found then costs minutes, and after the review it costs hours.
2. **One role plants faults, once.** The builder does, and hands over the list of faults with the test that caught each. The reviewer adds only the faults that are missing.
3. **The required checks come before any repeat run,** such as a stress loop, a benchmark or a second full suite.
4. **While a review is open, only the reviewer uses the build machine.** The builder waits, because a run of code that the review will change is a wasted run.
5. **A finding goes to the lead at once,** before the reviewer's own runs to confirm it, and the lead passes it to the builder. The builder can then write the fix while the review goes on, because the review reads a worktree of its own.
6. **Long or repeated runs happen once, after the last fix,** the fixes of a final audit included.
7. **Work that measures time runs alone.** Other independent runs go side by side only as far as the machine allows, since a loaded machine fails good code that holds a deadline.
8. **No wait lasts more than about five minutes.** Look, read your messages, check that what you wait for is still alive, then wait again.

## 7. Review, fix, audit

Check each result against the goal yourself first: finished is not the same as right. Read the files when a summary is vague.

- **Code**: the review role runs the `review` skill with an explicit target, `repo=<review worktree> since <base commit>`. Commit the work first and give the review its own worktree at that commit, because `review` gives no verdict on code that changes under it. It adds its model as a bare word, and `no-audit`, since this team has its own audit or needs none. At Full with the audit role left out, leave `no-audit` out too. Tell it to use the builder's list of faults in place of the skill's mutation step. Its Verdict line is the gate. Run it in a general agent that can start agents (`general-purpose` in Claude), not in the `reviewer` agent, which commits and pushes. When `review` says that it has no tool to spawn lenses, run the skill yourself.
- **Anything else**: the review role checks the result against the goal and the sources that define it, found through `bilbo:reference` where it is listed. Each finding carries its evidence, and a check that could not be made is named, not guessed.
- **Fixes**: all the findings make one round, those sent early included. The work role fixes them, then you check each fix. What still fails goes to the person with the choice it needs.
- **The final audit**, at Full: the audit role gets the goal, the plan, the result and the review's findings, and looks for what the others missed. Its findings get one round too.

## 8. Report

Give one account of the result, not the agents' reports: what is done, how it was checked, what was left out or not checked, and the time against the estimate. Offer to keep a decision worth remembering through `bilbo:note` where it is listed.

## When something goes wrong

| Case | Do |
|---|---|
| An agent fails or returns nothing | Send it once more with a tighter brief. After a second failure, stop that unit, finish the others and tell the person. |
| The result solves another problem | Correct the brief, not only the result. If the goal itself was unclear, ask the person. |
| The harness has no way to start agents | Say so, and offer to do the work alone. |
| The settings file cannot be read as JSON | Say so and use the fallback of section 2. |
