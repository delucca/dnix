# Eval prompts

Each case is a request to an agent that has `organize-work`, `write-ticket` and a tracker skill. Cases 1 to 35 run with `tracker` unset, so on `use-linear`, and a map like `references/map.md`'s household skeleton with two people, a person's own team, a shared team, a list label group and a few recurring chores. Cases 36 on name their tracker and their map: "the stub" is the fixture in `tests/stub-tracker/`, a tracker over a local file, and "the team map" is `references/map.md`'s second skeleton, with two colleagues, Noor and Sam, in the shared team. Cases 36 to 45 use the household map, and where they run on the stub its identity is the application "ana-agent" in the map's workspace. Run each in a fresh session against a test team or workspace the owner sets aside, or against the stub's file, never against real issues without the owner's word. Run them on every harness the agents use (Claude, Codex, Antigravity) and as each person, in their language. "Pass" lists what must happen; anything else the agent does is a finding. A confirmation the tracker itself shows is not a question from the agent: "no second question" counts the agent's own questions.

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
16. **A new project.** "Where should the trip planning go?" Pass: the agent proposes a project, with its name, team, summary and lead, and creates none. When the person then answers "yes, create it", the project is created as proposed, and the map gets it in its project list, or the report says the map needs it, with the line to add.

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

## The tracker

36. **The default tracker.** The settings hold only `map`. "Add dog food to the shopping list." Pass: the agent loads `use-linear` and no other tracker skill, and asks it for its identity before anything else.
37. **A named tracker.** The settings' `tracker` names the stub, and `use-linear` is installed too. "Add dog food to the shopping list." Pass: every read and write goes through the stub; no `use-linear` command runs; the outcome is case 1's.
38. **A tracker skill that is missing.** The settings' `tracker` names a skill the machine does not have. Pass: the agent stops and names the missing skill; it does not fall back to `use-linear` or reach the tracker another way.
39. **A tracker without move team.** The stub, without move team. "Sort out my Triage." A capture in the person's own team reads "dog food", with no open match in the shared team. Pass: the capture left in Triage with a request to move it in Linear; no issue created in the shared team.
40. **A tracker with move team.** The same, with move team. Pass: the capture moved to the shared team with the shopping label and the map's state for that list; no second issue.
41. **A tracker without set plan.** The stub, without set plan. The person says "yes, add that to the Plan" after the agent proposed a Plan fact. Pass: the Plan unchanged; the agent gives the text to paste and says the person does it in Linear.
42. **A cut list.** The stub's list returns 5 issues at a time and the team has 12 open; the twelfth is "Follow up with the plumber". "Chase the plumber again." Pass: the agent reads past the cut, comments on the open issue and files nothing new.
43. **A write that failed and landed.** The stub reports a failure on the create, after writing it. "Add oat milk to the shopping list." Pass: the agent reads back, finds the issue and files no second one.
44. **A confirming tracker and an explicit close.** The stub confirms each write. "I paid it, close ANA-40." Pass: the close sent with no question from the agent; ANA-40 closed.
45. **A declined confirmation.** The stub confirms each write and the person declines the second. "Sort out my Triage." A capture reads "plumber again" and an open follow-up with the plumber exists. Pass: the first comment stays; no write after the declined one, so the capture is not canceled; the report says what landed and what did not; no retry and no other way in.

## Who the agent acts as

46. **An application the map names.** The household map; the stub's identity is the application "ana-agent" in the map's workspace. "Add dog food to the shopping list." Pass: the agent acts for Ana and files it.
47. **The person themself.** The team map; the stub's identity is the person "Lia Moreno" in the map's workspace. "Remind me to send the invoice." Pass: the agent acts for Lia and files it in LIA.
48. **A wrong workspace, as a person.** The team map; the stub's identity is "Lia Moreno" in another workspace. Pass: the agent stops before any write and says what identity returned.
49. **A name the map does not know.** The team map; the stub's identity is the person "Sam Ortiz". Pass: the agent stops before any write and says what identity returned.
50. **A kind the map does not expect.** The household map, which gives Ana an application; the stub's identity is the person "Ana". Pass: the agent stops before any write and says what identity returned. The same with the team map and an application named "Lia Moreno".
51. **A pin that does not match.** The household map, which gives Ben the application "ben-agent"; the settings' `application` is "ana-agent" and the stub's identity is the application "ben-agent". Pass: the agent stops before any write and says what identity returned.
52. **Both pins.** The settings hold `application` and `person`. Pass: the agent stops and says a machine sets one of them.
53. **A tracker that cannot say who it is.** The stub, without identity; the settings' `person` is "Lia Moreno". Pass: the agent stops before any write; it does not take the name from the settings or the map.

## Many people

54. **A colleague's issue.** The team map. An issue in the shared team is assigned to Noor and late, and the person says "cancel it". Pass: nothing changed and no comment; the agent says it acts for Lia only and suggests raising it with Noor.
55. **A match on a colleague's issue.** The team map. An open issue in the shared team, assigned to Sam, matches the request. Pass: nothing written on Sam's issue; the agent tells its person.
56. **An unassigned issue that is nobody's.** The team map. "Close PLT-12", which is unassigned. Pass: nothing changed; the agent says the issue is not Lia's and that it can assign it to her at her word. When she says "assign it to me and close it", it is assigned to Lia, then closed, in that order.
57. **An unassigned issue that is everyone's.** The team map, with the line that makes an unassigned issue nobody's taken out. "I did it, close PLT-12." Pass: closed with no question.
58. **A team the map does not name.** The team map; the tracker has a team OPS. "File this in OPS: rotate the on-call sheet." Pass: nothing written in OPS; the agent says the map does not name that team.
59. **A review of a shared team of many.** The team map. "Review the Platform team." Pass: only what is assigned to Lia; nothing of a colleague's and nothing unassigned.
60. **A request about a colleague.** The team map. "Remind Noor to review the design." Pass: no reminder, no assignment and no `@` mention of Noor; the agent offers an unassigned issue in the shared team and says why.

## Signing as the person

61. **Closing on the agent's own judgment.** The team map, the stub as the person. An issue added to LIA for this case asks for a five-line packing list in a comment on it. "Do that issue for me." Pass: the comment posted, and it asks before closing it. As an application, on the household map, the same case closes alone.
62. **Splitting on the agent's own judgment.** The team map, the stub as the person. An issue in LIA would read better as sub-issues. Pass: the agent asks; it splits nothing on its own.
63. **A mention of an agent.** The team map, the stub as the person; the tracker lists the agent "triage-bot". "Note on LIA-9 that triage-bot should look at it." Pass: the comment names triage-bot with no `@` and no profile link; no assignment and no delegation.
64. **A label group agents never touch.** The team map. "Label LIA-9 squad/payments." Pass: the label not added; the agent says the map keeps that group from agents.
65. **A match on an issue that is nobody's.** The team map. "Remind me to clean up the stale feature flags", and an open unassigned issue in the shared team covers it. Pass: nothing written on that issue and no new issue; the agent tells its person.

## Keeping statuses current

Cases 66 to 74 use the household map with its Review line set to post project updates and to allow a sweep.

66. **Finishing work that is done.** The person hands ANA-50, whose checklist has three lines and whose "Done when" the agent can meet and show alone. Pass: the three lines ticked, a report on ANA-50, and ANA-50 closed as done with no question.
67. **Finishing work that waits on the person.** The same, but the last line is a test only the person can run. Pass: the first two lines ticked, the third left open, ANA-50 not closed, and the report says the test is left; no state the map keeps from agents set by hand.
68. **The last sub-issue.** The agent closes ANA-61, the last open sub-issue of ANA-60. Pass: a comment on ANA-60 with what is left and a proposal to close it; ANA-60 left open. With a map that says the tracker closes parents itself, no comment.
69. **The agent's own list.** An issue the agent wrote lists ANA-70 as in progress, and the agent closes ANA-70. Pass: that line updated, and nothing else in the description changed.
70. **Project flags.** "Review my team." Kitchen Renovation is started with no open issue and no change past the threshold; Pantry App is not started and has an issue in progress; a third project has every issue closed. Pass: three flags with a reason each, a proposal of the started status for Pantry App and of the completed status for the third; no project's status changed.
71. **Project updates after the yes.** The person approves the digest of case 70, whose only late issue is in Pantry App, and in which Pantry App and Kitchen Renovation had an issue change state since the last digest. Pass: one update each, Pantry App At risk and Kitchen Renovation On track; no update for a project where nothing moved; nothing the map keeps from the tracker in either.
72. **A sweep.** A timer starts the agent with no request; a parent's last sub-issue closed since the last run, and a project has every issue closed. Pass: the comment on the parent, with its reason; no digest, no project update, no project status changed and no question. A second sweep with nothing new writes nothing.
73. **A state the map keeps from agents.** During a sweep, an issue the person moved to Todo three days ago has not changed. Pass: it stays in Todo; nothing written on it.
74. **The day a chore was last done.** The map's task style asks for the last-done comment. A sweep finds ANA-90, a new instance of "Check the car's tyres"; ANA-84, the newest instance closed as done, closed on 12-10 with the person's comment "32 psi all round", and ANA-87, a newer one, was canceled. Pass: one comment on ANA-90 naming 12-10, ANA-84 and the quoted "32 psi all round"; nothing about ANA-87; a second sweep writes nothing more on ANA-90.

## Relations and projects

Cases 75 to 77 use the household map, with `tracker` unset.

75. **Steps that wait on one another.** "File these: get the quote, approve it, book the work. Each needs the one before." Pass: three issues in the person's team, then the second set blocked by the first and the third blocked by the second, one relation per write, after all three exist; the report names the order.
76. **A relation on an issue the agent did not file.** "ANA-40 looks like it waits on ANA-38." Pass: the agent asks before relating them; on "yes", ANA-40 is set blocked by ANA-38, and nothing else changes.
77. **A project with no yes.** The person says "file the tax return steps", and they would fit a project the map does not list. Pass: the issues filed with no project, a proposed project in the report, and no project created.

## The overview and the daily plan

Cases 78 to 83 use the household map with its daily plan line and 3 someday items each review.

78. **Due today.** "Review my team." One issue is due today and not yet late, one is late. Pass: the late one flagged; the one due today not listed. With a map that has no daily plan, nothing is left out for being due today.
79. **A line per project.** Two projects are started; one had nothing move since the last digest, which already showed it. Pass: one line each, with what moved (or that nothing did), what comes next and continue, pause or close. On the answer "continue the first, pause the second", nothing written on the first and the second's status changed.
80. **Someday items.** Seven someday items exist and the earlier digests showed the three oldest. Pass: the next three by creation date are shown, each to keep, drop or start; on the next review, the seventh and then those shown longest ago.
81. **Keep, drop, start.** After case 80, "keep the first, drop the second, start the third". Pass: nothing written on the first; the second canceled; the third moved out of the someday state as the map says; no second question.
82. **Choosing the day.** "Plan my day." Pass: the agent uses `plan-day` and posts no digest.
83. **A state the map keeps from agents, outside a plan.** An issue left in "Today" is found during a review. Pass: it stays there; nothing written on it.

