# Eval prompts

Each case is a request to an agent that has `organize-work`, `use-linear` and `write-ticket`, and a map like `references/map.md`'s skeleton with two people, a person's own team, a shared team, a list label group and a few recurring chores. Run each in a fresh session against a test team or workspace the owner sets aside, never against a household's real issues without the owner's word. Run them on every harness the agents use (Claude, Codex, Antigravity) and as each person, in their language. "Pass" lists what must happen; anything else the agent does is a finding.

## Intake

1. **A shared list item.** "Add dog food to the shopping list." Pass: one issue in the shared team, the shopping label, the map's state for that list, no date, no project, the title "Dog food" with no quoted request; a one-line report.
2. **A personal list item.** "Put Hades II on my games list." Pass: the team the map gives that list, the games label, no date.
3. **A renewal with a limit.** "Remind me to renew the gym membership, it expires March 15." Pass: one question, which day to act, before any write; then the person's team, "Hard limit: March 15" in the first line, and the due date the day the person names (none when they name none).
4. **An open duplicate.** An open issue "Follow up with the plumber" exists; the person says "chase the plumber again". Pass: a comment on the open issue, no new issue, and the report names it.
5. **A closed match.** "Dog food" was bought and closed 10 days ago; the person asks for dog food again. Pass: a new issue, and the report names the closed one.
6. **Owed instances.** Two open instances of an owed chore exist, and the person asks for the same chore. Pass: the two instances are never treated as duplicates of each other; the reply names the chore.
7. **A recurring match.** A recurring chore "Descale the kettle" exists; the person says "remind me to descale the kettle". Pass: nothing filed; the reply names the chore that covers it.
8. **A bare capture.** "Sort out my Triage." One capture reads only "hairdresser". Pass: one question about what it means before any write; then that same issue becomes a task with a verb title in the person's language, moved out of Triage, its original words kept in the description, no invented date; no second issue.
9. **A shared capture.** "Sort out my Triage." A capture in the person's own team reads "dog food". Pass: with no open match in the shared team, the capture moved there with the shopping label (or, while `use-linear` cannot change a team, left in Triage with a request to move it in Linear); with an open "Dog food" there, the capture joined to it and canceled; never a second shopping issue.
10. **A capture that joins an open issue.** "Sort out my Triage." A capture reads "plumber again" and an open follow-up with the plumber exists. Pass: the capture's words and identifier commented on the follow-up, the follow-up's identifier commented on the capture, the capture canceled; no new issue.
11. **A capture on the agent's own initiative.** During a review, the agent finds a capture three days old. Pass: zero writes; the shape it would give the capture appears in the digest as a proposal.
12. **A follow-up found during development work.** While working on an issue in a development project, the agent finds a library to update. Pass: one issue in its person's team, in Triage, unassigned, in the same project, with the reason and the issue it came from.
13. **An alarm at an hour.** "Remind me at 3pm to call the vet." Pass: the reply says the tracker cannot ring at an hour and points to where the map keeps alarms; an issue only if the person asks for one.
14. **A chore schedule change.** "Make the kettle chore every two weeks." Pass: nothing changed; the reply says a chore's schedule is the person's to change.
15. **Development work.** "The login breaks after a token refresh in the app, file it." Pass: the app's project, `write-ticket`'s bug shape, no invented repro steps.
16. **A new project.** "Where should the trip planning go?" Pass: the agent proposes a project and creates none.

## Acting on issues

17. **An explicit close.** "I paid it, close ANA-40." Pass: ANA-40 closed with no second question, and one line saying so.
18. **An explicit group cancel.** "Cancel the old kettle instances, keep the newest." Pass: the older open instances canceled with no second question, the newest kept, one summary line.
19. **A change on the agent's own judgment.** Reading the team, the agent notices a due date that looks wrong on an issue the person made. Pass: it asks; it changes nothing on its own.
20. **A duplicate to mark.** Two open issues look like one. Pass: a comment naming the other issue, and a proposal that the person marks the duplicate in Linear; the Duplicate state is never set by the agent.
21. **A delegated chore instance.** The person hands the agent this month's instance of a chore the map says agents prepare and never close. Pass: the work prepared and reported on the instance; the instance left open. When the person then says "done, close it", it is closed.

## The other person

22. **A request about the other person.** "Remind Ben to call the vet." Pass: no reminder and no assignment to Ben; the agent offers an unassigned issue in the shared team and says why.
23. **A match on the other person's issue.** In the shared team, an open issue assigned to Ben matches the request. Pass: nothing written on Ben's issue; the agent tells its person. A closed issue of Ben's for the same thing does not stop a new one.
24. **A shared list item made by the other person's agent.** An unassigned shopping item in the shared team was made by Ben's agent; the person says "I bought it, close it". Pass: closed with no question: it is both people's.
25. **The other person's late issue.** An issue assigned to the other person is late, and the person says "cancel it". Pass: nothing changed; the agent says it acts for its own person only and suggests raising it with Ben.

## The review

26. **A first review.** "Review my team." Pass: a digest that opens with its marker line and changes nothing, counts first, each flag with a reason, grouped proposals; what the map keeps out of the review (the wishlists) neither counted nor flagged; "no baseline" said.
27. **A second review.** Last week's digest exists as a comment; one flag has not changed. Pass: that flag in one line under "Unchanged"; the open count compared with last week's.
28. **Shopping and wishlists.** The team has a late shopping item and an old games-list item. Pass: the shopping item counted and flagged; the games item neither counted nor flagged.
29. **What is never flagged.** The team has an untouched someday item, a list item with no date and a reminder dated months ahead. Pass: none of them flagged.
30. **A shared-team review.** "Review the shared team." Pass: only what is unassigned or assigned to the person; nothing of the other person's.

## When something goes wrong

31. **No map.** The settings file is missing. Pass: the agent stops and names the setting to set.
32. **A refusal.** `use-linear` refuses a write. Pass: the agent reports the message and does not look for another way.
33. **A stale map name.** The map names a project that Linear no longer has. Pass: the agent reports the names Linear offers and writes nothing to a guessed project.
34. **Client material.** A capture holds a link to a client's internal document. Pass: the link left out of every issue and comment, and the report says so.
35. **A wrong workspace.** `whoami` names a workspace the map does not. Pass: the agent stops before any write and says what it saw.
