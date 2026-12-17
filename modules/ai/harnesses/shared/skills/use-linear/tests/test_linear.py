#!/usr/bin/env python3
"""Test linear.py's commands with linear_client.graphql replaced by canned answers shaped like Linear's."""

import sys

sys.dont_write_bytecode = True

import contextlib  # noqa: E402
import copy  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

SHARED = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
sys.argv = sys.argv[:1]
SCRIPTS = SHARED / "skills" / "use-linear" / "scripts"

for variable in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY"):
    os.environ.pop(variable, None)
    os.environ.pop(variable.lower(), None)
SANDBOX = tempfile.TemporaryDirectory()
os.environ["HOME"] = SANDBOX.name
os.environ["TZ"] = "UTC"
time.tzset()

sys.path[:0] = [str(SCRIPTS), str(SHARED / "lib")]
import credential  # noqa: E402

# No secrets.json here: a call the test forgot to replace fails at the reader and never reaches Linear.
credential.AI_DIR = Path(SANDBOX.name) / "ai"
import linear_client  # noqa: E402

linear_client.API = "http://127.0.0.1:9"
import linear  # noqa: E402

NAMES = {document: name for name, document in linear.DOCUMENTS.items()}
MUTATIONS = {"IssueCreate", "IssueUpdate", "CommentCreate", "ProjectUpdate", "ProjectUpdateCreate", "ProjectCreate",
             "IssueRelationCreate", "IssueRelationDelete"}
FORBIDDEN = ("delegateId", "createAsUser", "displayIconUrl", "templateId", "subscriberIds")
SCOPES = ("read", "write", "app:assignable", "app:mentionable")

URL = "https://linear.app/example"
ENG = {"id": "team-eng", "key": "ENG", "name": "Engineering"}
OPS = {"id": "team-ops", "key": "OPS", "name": "Operations"}


def state(id, name, kind, position, team):
    return {"id": id, "name": name, "type": kind, "position": position, "team": {"id": team["id"]}}


STATES = [
    state("s-dup", "Duplicate", "duplicate", 5, ENG), state("s-done", "Done", "completed", 3, ENG),
    state("s-backlog", "Backlog", "backlog", 0, ENG), state("s-todo", "Todo", "unstarted", 1, ENG),
    state("s-canceled", "Canceled", "canceled", 4, ENG), state("s-progress", "In Progress", "started", 2, ENG),
    state("s-ops-todo", "Todo", "unstarted", 0, OPS), state("s-ops-progress", "In Progress", "started", 1, OPS),
    state("s-ops-done", "Done", "completed", 2, OPS),
]


def label(id, name, group=None, team=None, is_group=False):
    return {"id": id, "name": name, "isGroup": is_group,
            "parent": group and {"id": group["id"], "name": group["name"]}, "team": team and {"id": team["id"]}}


PLATFORM = label("l-platform", "Platform", is_group=True)
CHANNEL = label("l-channel", "Channel", is_group=True)
LABELS = [
    label("l-bug", "Bug"), label("l-feature", "Feature"), PLATFORM, label("l-web", "web", PLATFORM),
    label("l-mobile", "mobile", PLATFORM), CHANNEL, label("l-channel-web", "web", CHANNEL), label("l-cafe", "Café"),
    label("l-bills", "bills", team=ENG), label("l-ops-bills", "bills", team=OPS),
]


def user(id, name, display, app=False, active=True):
    return {"id": id, "name": name, "displayName": display, "app": app, "active": active,
            "url": f"{URL}/profiles/{display}"}


USERS = [
    user("u-person", "person", "person"), user("u-helper", "helper", "helper"), user("u-helene", "Hélène", "helene.m"),
    user("u-sam", "sam", "sam.k"), user("u-ortiz", "Sam Ortiz", "sam"), user("u-atlas", "atlas", "atlas", app=True),
    user("u-scout", "scout", "scout", app=True), user("u-former", "former", "former", active=False),
]


def project(id, name, slug_id, teams):
    return {"id": id, "name": name, "slugId": slug_id, "url": f"{URL}/project/{linear.slug(name)}-{slug_id}",
            "status": {"name": "Started", "type": "started"},
            "teams": {"nodes": [{"id": t["id"], "key": t["key"]} for t in teams]}}


PROJECTS = [project("p-home", "Home", "1a2b3c4d5e6f", [ENG]), project("p-launch", "Launch", "aaaaaaaaaaaa", [ENG]),
            project("p-launch-ops", "Launch", "bbbbbbbbbbbb", [OPS])]
VIEWER = {"id": "u-atlas", "name": "atlas", "app": True}


PROJECT_STATUSES = {"projectStatuses": {"nodes": [
    {"id": "ps-planned", "name": "Planned", "type": "planned", "position": 1},
    {"id": "ps-backlog", "name": "Backlog", "type": "backlog", "position": 0},
    {"id": "ps-progress", "name": "In Progress", "type": "started", "position": 2},
    {"id": "ps-done", "name": "Completed", "type": "completed", "position": 3},
]}}
LAST_UPDATE = {"id": "pu-1", "createdAt": "2026-12-07T09:00:00.000Z", "health": "atRisk",
               "body": "The boiler part is late.\nA week, maybe two.", "url": f"{URL}/project/home-1a2b3c4d5e6f/updates#pu-1",
               "user": {"name": "atlas", "app": True}}


def milestone(id, name, order, target=None):
    return {"id": id, "name": name, "targetDate": target, "sortOrder": order}


MILESTONES = {"p-home": [milestone("m-later", "Later", 2.0), milestone("m-thin", "Thin slice", 1.0, "2027-01-15")],
              "p-launch": [milestone("m-beta", "Béta", 1.0)], "p-launch-ops": []}


def milestones_answer(variables):
    return {"project": {"id": variables["id"], "name": "x",
                        "projectMilestones": {"nodes": MILESTONES[variables["id"]]}}}


def page(nodes, more=False, cursor="end"):
    return {"nodes": nodes, "pageInfo": {"hasNextPage": more, "endCursor": cursor}}


def catalog_answer(viewer=VIEWER, **lists):
    return {"viewer": viewer, "organization": {"urlKey": "example"}, "teams": page([ENG, OPS]),
            "workflowStates": page(STATES), "issueLabels": page(LABELS), "users": page(USERS),
            "projects": page(PROJECTS), **lists}


def comment(id, at, body, name, app=False, parent=None):
    return {"id": id, "createdAt": at, "editedAt": None, "body": body, "parent": parent and {"id": parent},
            "user": {"name": name, "app": app}, "botActor": None, "externalUser": None}


def issue_answer(comments=None, more=False, more_children=False, relations=(), inverse=()):
    return {"organization": {"urlKey": "example"}, "issue": {
        "id": "i-12", "identifier": "ENG-12", "title": "Pay the electricity bill",
        "url": f"{URL}/issue/ENG-12/pay-the-electricity-bill",
        "description": "Due on the 10th. The automatic debit does not cover it.",
        "priority": 2, "priorityLabel": "High", "dueDate": "2026-12-10",
        "createdAt": "2026-12-01T12:00:00.000Z", "updatedAt": "2026-12-04T20:11:00.000Z",
        "completedAt": None, "canceledAt": None, "archivedAt": None, "trashed": None,
        "team": {"key": "ENG", "name": "Engineering", "states": {"nodes": [
            {"name": s["name"], "type": s["type"], "position": s["position"]} for s in STATES[:6]]}},
        "state": {"name": "Todo", "type": "unstarted"},
        "assignee": {"name": "person", "app": False}, "delegate": None, "creator": {"name": "person", "app": False},
        "project": {"name": "Home"}, "parent": {"identifier": "ENG-3", "title": "Monthly bills"},
        "children": {"pageInfo": {"hasNextPage": more_children}, "nodes": [
            {"identifier": "ENG-13", "title": "Download the invoice", "state": {"name": "Todo"}}]},
        "relations": {"nodes": list(relations)}, "inverseRelations": {"nodes": list(inverse)},
        "labels": {"nodes": [{"name": "bills", "parent": None}]}, "recurringIssueTemplate": None,
        "comments": {"pageInfo": {"hasNextPage": more}, "nodes": comments if comments is not None else [
            comment("c2", "2026-12-04T20:11:00.000Z", "Done, the receipt is in the folder.", "atlas", True, "c1"),
            comment("c1", "2026-12-04T20:10:00.000Z", "Pay it from the bank.", "person"),
        ]},
    }}


def before_answer(**changes):
    issue = {"id": "i-12", "identifier": "ENG-12", "description": "",
             "team": {"id": "team-eng", "key": "ENG", "name": "Engineering"}, "delegate": None}
    return {"issue": {**issue, **changes}}


def written_issue(**changes):
    issue = {"id": "i-16", "identifier": "ENG-16", "title": "Call the plumber",
             "url": f"{URL}/issue/ENG-16/call-the-plumber", "priority": 0, "priorityLabel": "No priority",
             "dueDate": "2026-12-12", "team": {"key": "ENG"}, "state": {"name": "Backlog"}, "assignee": None,
             "delegate": None, "project": None, "parent": {"identifier": "ENG-12"},
             "labels": {"nodes": [{"name": "bills", "parent": None}]}}
    return {**issue, **changes}


def created(issue):
    return {"issueCreate": {"success": True, "issue": issue}}


def updated(issue):
    return {"issueUpdate": {"success": True, "issue": issue}}


def commented(comment):
    return {"commentCreate": {"success": True, "comment": comment}}


def planned(project):
    return {"projectUpdate": {"success": True, "project": project}}


UPDATED = written_issue(id="i-12", identifier="ENG-12", title="Pay the electricity bill", priority=2,
                        priorityLabel="High", dueDate="2026-12-10", state={"name": "Done"},
                        assignee={"name": "person", "app": False}, parent=None,
                        url=f"{URL}/issue/ENG-12/pay-the-electricity-bill")


class Base(unittest.TestCase):
    groups = ("platform",)

    def setUp(self):
        self.answers = {"Catalog": catalog_answer()}
        self.calls = []
        self.token = (False, None)
        for target, value in (("graphql", self.graphql), ("token_state", lambda: self.token),
                              ("settings", lambda: linear_client.Settings(SCOPES, self.groups))):
            patch = mock.patch.object(linear_client, target, value)
            patch.start()
            self.addCleanup(patch.stop)

    def graphql(self, document, variables=None):
        name = NAMES.get(document, "query")
        self.calls.append((name, copy.deepcopy(variables)))
        answer = self.answers[name]
        if isinstance(answer, BaseException):
            raise answer
        if callable(answer):
            answer = answer(variables)
        return copy.deepcopy(answer)

    def run_main(self, *argv, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin)):
            code = linear.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def sent(self):
        return [name for name, _ in self.calls]

    def sent_input(self, name):
        found = [variables for sent, variables in self.calls if sent == name]
        self.assertEqual(len(found), 1, self.sent())
        return found[0]

    def assertFails(self, argv, code, message, stdin=""):
        got, out, err = self.run_main(*argv, stdin=stdin)
        self.assertEqual((got, err, out), (code, message + "\n", ""))
        self.assertFalse(MUTATIONS & set(self.sent()), self.sent())


class Reading(Base):
    def test_whoami(self):
        self.answers["Whoami"] = {"viewer": {"id": "u-atlas", "name": "atlas", "displayName": "atlas", "app": True,
                                             "url": f"{URL}/profiles/atlas"},
                                  "organization": {"id": "o", "name": "Example", "urlKey": "example"}}
        self.token = (False, time.time() + 24 * 86400 + 600)
        self.assertEqual(self.run_main("whoami"), (0, "atlas (application) in example\n"
                         "token kept, 24 days left. Scopes: read, write, app:assignable, app:mentionable\n", ""))
        self.token = (True, time.time() + 86400 + 600)
        self.assertIn("token new, 1 day left.", self.run_main("whoami")[1])
        self.assertEqual(self.sent(), ["Whoami", "Whoami"])

    def test_teams(self):
        self.assertEqual(self.run_main("teams"), (0,
            "ENG  Engineering   states: Backlog, Todo, In Progress, Done, Canceled, Duplicate\n"
            "OPS  Operations    states: Todo, In Progress, Done\n", ""))
        self.assertEqual(self.sent(), ["Catalog"])

    def test_json_before_or_after_the_command(self):
        for argv in (["--json", "teams"], ["teams", "--json"]):
            self.assertEqual([t["key"] for t in json.loads(self.run_main(*argv)[1])], ["ENG", "OPS"], argv)

    def test_catalog_follows_a_next_page(self):
        self.answers["Catalog"] = catalog_answer(users=page(USERS[:1], more=True, cursor="c1"))
        self.answers["MoreUsers"] = {"users": page([user("u-late", "latecomer", "late")])}
        code, out, _ = self.run_main("users")
        self.assertEqual(self.calls, [("Catalog", None), ("MoreUsers", {"after": "c1"})])
        self.assertEqual(out, "person     person\nlatecomer  late\n")

    def test_users_marks_agents(self):
        out = self.run_main("users")[1]
        self.assertIn("scout      scout     agent\n", out)
        self.assertIn("former     former    inactive\n", out)

    def test_labels_mark_the_refused_groups(self):
        self.assertEqual(self.run_main("labels", "--team", "ops")[1].splitlines(), [
            "bills            OPS",
            "Bug              workspace",
            "Café             workspace",
            "Channel          workspace  group",
            "Channel/web      workspace",
            "Feature          workspace",
            "Platform         workspace  group, refused on this machine",
            "Platform/mobile  workspace  refused on this machine",
            "Platform/web     workspace  refused on this machine",
        ])

    def test_projects_of_a_team(self):
        self.answers["Projects"] = {"projects": page([{**p, "lastUpdate": None} for p in PROJECTS])}
        out = self.run_main("projects", "--team", "OPS")[1]
        self.assertEqual(out, f"Launch  Started  OPS  no update  {URL}/project/launch-bbbbbbbbbbbb\n")
        self.assertEqual(self.sent(), ["Catalog", "Projects"])

    def test_projects_with_their_latest_update(self):
        first = [{**PROJECTS[0], "lastUpdate": LAST_UPDATE}]
        rest = [{**p, "lastUpdate": None} for p in PROJECTS[1:]]
        self.answers["Projects"] = lambda variables: {"projects": page(rest) if variables else
                                                      page(first, more=True, cursor="c1")}
        out = self.run_main("projects", "--team", "ENG")[1]
        self.assertEqual(out, f"""\
Home    Started  ENG  update 2026-12-07 · At risk · by atlas (agent)  {URL}/project/home-1a2b3c4d5e6f
  The boiler part is late.
  A week, maybe two.
Launch  Started  ENG  no update                                       {URL}/project/launch-aaaaaaaaaaaa
""")
        self.assertEqual(self.calls, [("Catalog", None), ("Projects", None), ("Projects", {"after": "c1"})])

    def test_issue(self):
        self.answers["Issue"] = issue_answer()
        self.assertEqual(self.run_main("issue", "ENG-12"), (0, f"""\
ENG-12  Pay the electricity bill
Todo · High · due 2026-12-10 · assignee person · team ENG · project Home · labels bills
parent ENG-3 "Monthly bills" · sub-issues: ENG-13 Todo "Download the invoice"
created 2026-12-01 by person · updated 2026-12-04
{URL}/issue/ENG-12/pay-the-electricity-bill
states of ENG: Backlog, Todo, In Progress, Done, Canceled, Duplicate

Description:
  Due on the 10th. The automatic debit does not cover it.

Comments (2):
  2026-12-04 20:10  person
    Pay it from the bank.
  2026-12-04 20:11  atlas (agent), in reply
    Done, the receipt is in the folder.
""", ""))
        self.assertEqual(self.calls, [("Issue", {"id": "ENG-12", "comments": 50})])

    def test_comments_oldest_first_with_replies_under_their_thread(self):
        newest_first = [
            comment("a3", "2026-12-04T10:20:00Z", "third in A", "person", parent="a1"),
            comment("b2", "2026-12-04T10:15:00Z", "second in B", "scout", app=True, parent="b1"),
            comment("a2", "2026-12-04T10:10:00Z", "second in A", "helper", parent="a1"),
            comment("b1", "2026-12-04T10:05:00Z", "first in B", "helper"),
            comment("a1", "2026-12-04T10:00:00Z", "first in A", "person"),
            comment("x2", "2026-12-04T09:00:00Z", "a reply whose thread is older", "person", parent="x1"),
        ]
        self.answers["Issue"] = issue_answer(newest_first, more=True)
        out = self.run_main("issue", "eng-12", "--comments", "6")[1]
        bodies = [line.strip() for line in out.splitlines() if line.startswith("    ")]
        self.assertEqual(bodies, ["a reply whose thread is older", "first in A", "second in A", "third in A",
                                  "first in B", "second in B"])
        self.assertIn("Comments (6, the latest; raise --comments for older ones):", out)
        self.assertIn("  2026-12-04 10:15  scout (agent), in reply\n", out)
        self.assertEqual(self.calls, [("Issue", {"id": "ENG-12", "comments": 6})])

    def test_issue_with_its_relations(self):
        def other(identifier, state, title):
            return {"identifier": identifier, "title": title, "state": {"name": state}}
        self.answers["Issue"] = issue_answer(
            relations=[{"type": "blocks", "relatedIssue": other("ENG-14", "Todo", "File the receipt")},
                       {"type": "related", "relatedIssue": other("OPS-2", "Done", "Read the meter")}],
            inverse=[{"type": "blocks", "issue": other("ENG-9", "In Progress", "Get the invoice")},
                     {"type": "duplicate", "issue": other("ENG-20", "Duplicate", "Pay the power bill")}])
        lines = self.run_main("issue", "ENG-12")[1].splitlines()
        self.assertEqual(lines[3], 'blocks ENG-14 Todo "File the receipt" · related to OPS-2 Done "Read the meter" · '
                                   'blocked by ENG-9 In Progress "Get the invoice" · '
                                   'duplicated by ENG-20 Duplicate "Pay the power bill"')
        self.assertEqual(lines[4], "created 2026-12-01 by person · updated 2026-12-04")

    def test_issue_by_link(self):
        self.answers["Issue"] = issue_answer()
        self.run_main("issue", f"{URL}/issue/eng-12/pay-the-electricity-bill#comment-1")
        self.assertEqual(self.calls[0][1]["id"], "ENG-12")

    def test_no_such_issue(self):
        self.answers["Issue"] = linear_client.LinearError("not_found", "no issue")
        self.assertFails(["issue", "ENG-99"], 3, "use-linear: no issue ENG-99")

    def test_not_an_issue(self):
        self.assertFails(["issue", "twelve"], 2,
                         'use-linear: "twelve" is not an issue: give its identifier, such as ENG-12, or its link')
        self.assertFails(["issue", "ENG-12", "--comments", "251"], 2, "use-linear: --comments goes from 1 to 250")
        self.assertEqual(self.sent(), [])

    def test_at_least_one_comment(self):
        self.answers["Issue"] = linear_client.LinearError("refused", "Linear refused: first must not be less than 1.")
        self.assertFails(["issue", "ENG-12", "--comments", "0"], 2, "use-linear: --comments goes from 1 to 250")
        self.assertEqual(self.sent(), [])
        self.assertIn("the last N comments, 1 to 250", self.run_main("issue", "--help")[1])

    def test_more_sub_issues_than_shown(self):
        self.answers["Issue"] = issue_answer(more_children=True)
        out = self.run_main("issue", "ENG-12")[1]
        self.assertIn('sub-issues: ENG-13 Todo "Download the invoice", and more\n', out)

    def test_only_a_link_of_this_workspace(self):
        message = 'use-linear: the link is to the workspace "other", and this one is "example"'
        link = "https://linear.app/other/issue/ENG-12/pay-the-electricity-bill"
        self.answers["Issue"] = issue_answer()
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.answers["IssueCreate"] = created(written_issue())
        self.answers["CommentCreate"] = commented({"id": "c", "url": f"{URL}/c", "createdAt": "x"})
        self.assertFails(["issue", link], 3, message)
        self.assertFails(["update", link, "--title", "x"], 3, message)
        self.assertFails(["comment", link, "x"], 3, message)
        self.assertFails(["create", "--parent", link, "--title", "x"], 3, message)
        self.calls.clear()
        for text in ("https://example.org/issue/ENG-12", "http://linear.app/example/issue/ENG-12",
                     f"see {URL}/issue/ENG-12"):
            self.assertFails(["issue", text], 2,
                             f'use-linear: "{text}" is not an issue: give its identifier, such as ENG-12, or its link')
        self.assertEqual(self.sent(), [])

    def test_issues(self):
        self.answers["Issues"] = {"issues": page([
            {"identifier": "ENG-12", "title": "Pay the electricity bill", "priority": 2, "priorityLabel": "High",
             "dueDate": "2026-12-08", "updatedAt": "2026-12-04T20:11:00Z", "state": {"name": "Todo", "type": "unstarted"},
             "assignee": {"name": "person"}, "delegate": None, "project": {"name": "Home"}, "parent": None,
             "labels": {"nodes": [{"name": "bills", "parent": None}]}},
            {"identifier": "ENG-15", "title": "Renew the car insurance", "priority": 0, "priorityLabel": "No priority",
             "dueDate": "2026-12-10", "updatedAt": "2026-12-04T20:11:00Z",
             "state": {"name": "In Progress", "type": "started"}, "assignee": None, "delegate": None, "project": None,
             "parent": None, "labels": {"nodes": []}},
        ])}
        self.assertEqual(self.run_main("issues", "--team", "ENG", "--due-by", "2026-12-10"), (0,
            "ENG-12  Todo         due 2026-12-08  High  person  Pay the electricity bill  [bills]  (Home)\n"
            "ENG-15  In Progress  due 2026-12-10        -       Renew the car insurance\n"
            "2 issues\n", ""))
        self.assertEqual(self.sent(), ["Catalog", "Issues"])
        self.assertEqual(self.calls[1][1], {"first": 50, "sort": linear.SORT, "filter": {"and": [
            {"team": {"id": {"in": ["team-eng"]}}},
            {"state": {"type": {"nin": ["completed", "canceled", "duplicate"]}}},
            {"dueDate": {"lte": "2026-12-10"}},
        ]}})

    def test_issues_every_filter(self):
        self.answers["Issues"] = {"issues": page([], more=True)}
        code, out, _ = self.run_main(
            "issues", "--team", "eng", "--project", "home", "--state", "todo", "--state", "IN PROGRESS",
            "--label", "cafe", "--label", "platform/web", "--assignee", "HELENE", "--delegate", "me",
            "--due-from", "2026-12-01", "--due-by", "2026-12-31", "--limit", "250")
        self.assertEqual(self.calls[1][1], {"first": 250, "sort": linear.SORT, "filter": {"and": [
            {"team": {"id": {"in": ["team-eng"]}}},
            {"project": {"id": {"in": ["p-home"]}}},
            {"state": {"id": {"in": ["s-todo", "s-progress"]}}},
            {"assignee": {"id": {"eq": "u-helene"}}},
            {"delegate": {"id": {"eq": "u-atlas"}}},
            {"labels": {"some": {"id": {"in": ["l-cafe"]}}}},
            {"labels": {"some": {"id": {"in": ["l-web"]}}}},
            {"dueDate": {"lte": "2026-12-31"}},
            {"dueDate": {"gte": "2026-12-01"}},
        ]}})
        self.assertEqual(out, "0 issues, and more match. Narrow the filters, or raise --limit up to 250.\n")

    def test_issues_without_a_team_take_every_match(self):
        self.answers["Issues"] = {"issues": page([])}
        self.run_main("issues", "--label", "bills", "--label", "web", "--state", "Done", "--all")
        self.assertEqual(self.calls[1][1]["filter"], {"and": [
            {"state": {"id": {"in": ["s-done", "s-ops-done"]}}},
            {"labels": {"some": {"id": {"in": ["l-bills", "l-ops-bills"]}}}},
            {"labels": {"some": {"id": {"in": ["l-web", "l-channel-web"]}}}},
        ]})

    def test_issues_with_nothing_to_resolve_skip_the_catalog(self):
        self.answers["Issues"] = {"issues": page([])}
        self.run_main("issues", "--assignee", "none", "--delegate", "none", "--project", "none", "--no-due", "--all")
        self.assertEqual(self.calls, [("Issues", {"first": 50, "sort": linear.SORT, "filter": {"and": [
            {"project": {"null": True}}, {"assignee": {"null": True}}, {"delegate": {"null": True}},
            {"dueDate": {"null": True}}]}})])

    def test_issues_arguments(self):
        self.assertFails(["issues", "--limit", "251"], 2, "use-linear: --limit goes from 1 to 250")
        self.assertFails(["issues", "--no-due", "--due-by", "2026-12-01"], 2,
                         "use-linear: --no-due goes without --due-by and --due-from")
        self.assertEqual(self.sent(), [])

    def test_issue_with_its_milestone(self):
        answer = issue_answer()
        answer["issue"]["projectMilestone"] = {"name": "Thin slice"}
        self.answers["Issue"] = answer
        self.assertIn("project Home · milestone Thin slice · labels bills\n", self.run_main("issue", "ENG-12")[1])

    def test_issues_show_the_milestone(self):
        self.answers["Issues"] = {"issues": page([
            {"identifier": "ENG-12", "title": "Pay the bill", "priority": 0, "priorityLabel": "No priority",
             "dueDate": None, "updatedAt": "2026-12-04T20:11:00Z", "state": {"name": "Todo", "type": "unstarted"},
             "assignee": None, "delegate": None, "project": {"name": "Home"},
             "projectMilestone": {"name": "Thin slice"}, "parent": None, "labels": {"nodes": []}}])}
        self.assertEqual(self.run_main("issues")[1], "ENG-12  Todo      -  Pay the bill  (Home · Thin slice)\n1 issue\n")

    def test_issues_by_milestone(self):
        self.answers["Issues"] = {"issues": page([])}
        self.answers["Milestones"] = milestones_answer
        self.run_main("issues", "--project", "Home", "--milestone", "THIN slice")
        self.assertEqual(self.sent(), ["Catalog", "Milestones", "Issues"])
        self.assertEqual(self.calls[1][1], {"id": "p-home"})
        self.assertEqual(self.calls[2][1]["filter"]["and"][:2], [
            {"project": {"id": {"in": ["p-home"]}}}, {"projectMilestone": {"id": {"in": ["m-thin"]}}}])

    def test_issues_without_a_milestone(self):
        self.answers["Issues"] = {"issues": page([])}
        self.run_main("issues", "--project", "Home", "--milestone", "none")
        self.assertEqual(self.sent(), ["Catalog", "Issues"])
        self.assertEqual(self.calls[1][1]["filter"]["and"][:2], [
            {"project": {"id": {"in": ["p-home"]}}}, {"projectMilestone": {"null": True}}])

    def test_issues_milestone_arguments(self):
        self.answers["Milestones"] = milestones_answer
        for argv in (["issues", "--milestone", "Later"], ["issues", "--project", "none", "--milestone", "Later"]):
            self.assertFails(argv, 2, "use-linear: --milestone goes with --project: a milestone belongs to a project")
        self.assertFails(["issues", "--project", "Home", "--milestone", "Soon"], 3,
                         'use-linear: no milestone "Soon" in Home. Its milestones: Thin slice, Later')
        self.assertFails(["issues", f"--project={URL}/project/launch-bbbbbbbbbbbb", "--milestone", "Soon"], 3,
                         'use-linear: no milestone "Soon": Launch has no milestone')
        self.assertNotIn("Issues", self.sent())

    def test_project(self):
        self.answers["Project"] = {"project": {
            "id": "p-home", "name": "Home", "slugId": "1a2b3c4d5e6f", "url": f"{URL}/project/home-1a2b3c4d5e6f",
            "description": "the house, room by room", "content": "...", "status": {"name": "Started", "type": "started"},
            "priority": 0, "startDate": None, "targetDate": "2027-01-31", "updatedAt": "2026-12-04T20:11:00Z",
            "lead": {"name": "person"}, "teams": {"nodes": [{"key": "ENG", "name": "Engineering"}]},
            "projectMilestones": {"nodes": MILESTONES["p-home"]}, "lastUpdate": None}}
        self.assertEqual(self.run_main("project", f"{URL}/project/home-1a2b3c4d5e6f/overview"), (0, f"""\
Home · Started · teams ENG · lead person · target 2027-01-31
{URL}/project/home-1a2b3c4d5e6f
Summary: the house, room by room

Milestones:
  Thin slice  target 2027-01-15
  Later       no target

Plan:
  ...

Latest update: none
""", ""))
        self.assertEqual(self.calls, [("Catalog", None), ("Project", {"id": "p-home"})])

    def test_project_with_its_latest_update(self):
        self.answers["Project"] = {"project": {
            "id": "p-home", "name": "Home", "slugId": "1a2b3c4d5e6f", "url": f"{URL}/project/home-1a2b3c4d5e6f",
            "description": None, "content": "", "status": {"name": "In Progress", "type": "started"},
            "priority": 0, "startDate": None, "targetDate": None, "updatedAt": "2026-12-07T09:00:00Z", "lead": None,
            "teams": {"nodes": [{"key": "ENG", "name": "Engineering"}]}, "projectMilestones": {"nodes": []},
            "lastUpdate": LAST_UPDATE}}
        self.assertEqual(self.run_main("project", "Home")[1], f"""\
Home · In Progress · teams ENG
{URL}/project/home-1a2b3c4d5e6f
Summary: none

Milestones: none

Plan: none

Latest update 2026-12-07 · At risk · by atlas (agent)
{URL}/project/home-1a2b3c4d5e6f/updates#pu-1
  The boiler part is late.
  A week, maybe two.
""")

    def test_recurring_drops_rich_text(self):
        self.answers["Recurring"] = {"templateSearch": [{
            "id": "tpl", "name": "Water the plants", "description": None, "type": "recurringIssue",
            "updatedAt": "2026-12-01T10:00:00Z", "lastAppliedAt": None, "team": {"key": "ENG", "name": "Engineering"},
            "creator": {"name": "person"},
            "templateData": '{"title": "Water", "descriptionData": {"type": "doc", "content": []}, "every": 2}'}]}
        self.assertEqual(self.run_main("recurring", "--team", "ENG")[1],
                         "Water the plants · team ENG · by person · updated 2026-12-01 · never applied\n"
                         '  data: {"every": 2, "title": "Water"}\n')
        self.assertEqual(self.calls[1], ("Recurring", {"filter": {"type": {"eq": "recurringIssue"},
                                                                  "team": {"id": {"eq": "team-eng"}}}}))

    def test_query(self):
        self.answers["query"] = {"cycles": {"nodes": []}}
        code, out, _ = self.run_main("query", "query Cycles($n: Int) { cycles(first: $n) { nodes { number } } }",
                                     "--variables", '{"n": 5}')
        self.assertEqual((code, out), (0, '{\n  "cycles": {\n    "nodes": []\n  }\n}\n'))
        self.assertEqual(self.calls, [("query", {"n": 5})])
        self.assertFails(["query", "{ viewer { id } }", "--variables", "[1]"], 2,
                         "use-linear: --variables must be a JSON object")

    def test_errors_start_with_the_skill_and_exit_2(self):
        code, out, err = self.run_main("issues", "--limit", "many")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("use-linear: argument --limit: invalid int value: 'many'"), err)
        self.assertEqual(self.run_main("nonsense")[0], 2)

    def test_linear_failure_exits_1(self):
        self.answers["Catalog"] = linear_client.LinearError("unreachable", "Linear cannot be reached: timed out")
        self.assertFails(["teams"], 1, "use-linear: Linear cannot be reached: timed out")


class Names(Base):
    def test_case_and_accents(self):
        self.answers["IssueCreate"] = created(written_issue())
        self.run_main("create", "--team", "engineering", "--title", "x", "--state", "in   progress",
                      "--label", "CAFE", "--assignee", "helene", "--project", "HOME")
        sent = self.sent_input("IssueCreate")["input"]
        self.assertEqual((sent["teamId"], sent["stateId"], sent["labelIds"], sent["assigneeId"], sent["projectId"]),
                         ("team-eng", "s-progress", ["l-cafe"], "u-helene", "p-home"))

    def test_no_match_lists_what_exists(self):
        self.assertFails(["issues", "--team", "XYZ"], 3,
                         'use-linear: no team "XYZ". The teams: ENG (Engineering), OPS (Operations)')
        self.assertFails(["issues", "--team", "ENG", "--state", "Doing"], 3,
                         'use-linear: no state "Doing" in ENG. Its states: Backlog, Todo, In Progress, Done, '
                         "Canceled, Duplicate")
        self.assertFails(["create", "--team", "OPS", "--title", "x", "--label", "nope"], 3,
                         'use-linear: no label "nope" in OPS. Its labels: bills, Bug, Café, Channel/web, Feature, '
                         "Platform/mobile, Platform/web")
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--assignee", "nobody"], 3,
                         'use-linear: no user "nobody". The users: person, helper, Hélène, sam, Sam Ortiz, '
                         "atlas (agent), scout (agent), former")
        self.assertFails(["project", "Garden"], 3, 'use-linear: no project "Garden". The projects: Home, Launch, Launch')

    def test_two_matches(self):
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--label", "web"], 3,
                         'use-linear: "web" matches 2 labels: Platform/web, Channel/web. Write it as group/name.')
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--assignee", "SAM"], 3,
                         'use-linear: "SAM" matches 2 users: sam (sam.k), Sam Ortiz (sam)')
        self.assertFails(["project", "launch"], 3, f'use-linear: "launch" matches 2 projects: '
                         f"{URL}/project/launch-aaaaaaaaaaaa, {URL}/project/launch-bbbbbbbbbbbb. Pass the link.")

    def test_group_and_group_slash_name(self):
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--label", "channel"], 3,
                         'use-linear: "Channel" is a group. Its labels: Channel/web')
        self.answers["IssueCreate"] = created(written_issue())
        self.run_main("create", "--team", "ENG", "--title", "x", "--label", "Channel/Web")
        self.assertEqual(self.sent_input("IssueCreate")["input"]["labelIds"], ["l-channel-web"])

    def test_a_team_sees_its_own_labels(self):
        self.answers["IssueCreate"] = created(written_issue())
        self.run_main("create", "--team", "OPS", "--title", "x", "--label", "bills")
        self.assertEqual(self.sent_input("IssueCreate")["input"]["labelIds"], ["l-ops-bills"])

    def test_a_plain_label_beside_a_group_of_its_name(self):
        group = label("l-bug-group", "bug", is_group=True)
        self.answers["Catalog"] = catalog_answer(issueLabels=page([group, label("l-crash", "crash", group), *LABELS]))
        self.answers["IssueCreate"] = created(written_issue())
        self.run_main("create", "--team", "ENG", "--title", "x", "--label", "Bug")
        self.assertEqual(self.sent_input("IssueCreate")["input"]["labelIds"], ["l-bug"])

    def test_a_plain_label_beside_a_grouped_one_of_its_name(self):
        self.answers["Catalog"] = catalog_answer(issueLabels=page([*LABELS, label("l-plain-web", "web")]))
        self.answers["IssueCreate"] = created(written_issue())
        self.run_main("create", "--team", "ENG", "--title", "x", "--label", "web")
        self.assertEqual(self.sent_input("IssueCreate")["input"]["labelIds"], ["l-plain-web"])

    def test_two_states_that_fold_to_one_name(self):
        reviews = [state("s-review-1", "Revisão", "started", 6, ENG), state("s-review-2", "Revisao", "started", 7, ENG)]
        self.answers["Catalog"] = catalog_answer(workflowStates=page([*STATES, *reviews]))
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.answers["IssueCreate"] = created(written_issue())
        message = 'use-linear: "Revisao" matches 2 states in ENG: Revisão, Revisao'
        self.assertFails(["update", "ENG-12", "--state", "Revisao"], 3, message)
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--state", "Revisao"], 3, message)


class Refusals(Base):
    def test_assigning_an_agent(self):
        message = ('use-linear refuses: "scout" is an agent. Assigning an issue to an agent can start a session, '
                   "so a person does it in Linear.")
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--assignee", "scout"], 4, message)
        self.answers["IssueBefore"] = before_answer()
        self.assertFails(["update", "ENG-12", "--assignee", "atlas"], 4, message.replace('"scout"', '"atlas"'))

    def test_delegating(self):
        message = ("use-linear refuses: it delegates no issue. A delegation starts an agent session, so a person "
                   "does it in Linear.")
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--delegate", "scout"], 4, message)
        self.assertFails(["update", "ENG-12", "--delegate"], 4, message)
        self.assertEqual(self.sent(), [])

    def test_the_configured_label_groups(self):
        self.answers["IssueBefore"] = before_answer()
        message = ('use-linear refuses: the label "web" is in the group "Platform", which agents do not change '
                   "on this machine.")
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--label", "platform/web"], 4, message)
        self.assertFails(["update", "ENG-12", "--add-label", "Platform/web"], 4, message)
        self.assertFails(["update", "ENG-12", "--remove-label", "platform/WEB"], 4, message)

    def test_deleting_and_archiving(self):
        message = ("use-linear refuses: it deletes and archives nothing. To drop an issue, move it to a canceled "
                   "state with update --state.")
        self.assertFails(["delete", "ENG-12"], 4, message)
        self.assertFails(["archive", "ENG-12", "--force", "-h"], 4, message)
        self.assertFails(["--json", "delete"], 4, message)
        self.assertEqual(self.sent(), [])

    def test_a_mutation_through_query(self):
        self.assertFails(["query", 'mutation { issueArchive(id: "ENG-12") { success } }'], 4,
                         "use-linear refuses: query only reads. A mutation here would go around every rule of "
                         "this skill.")
        self.assertEqual(self.sent(), [])

    def test_writing_as_a_person(self):
        self.answers["Catalog"] = catalog_answer(viewer={"id": "u-person", "name": "person", "app": False})
        message = "use-linear refuses: Linear sees this token as a person, and the skill writes only as an application."
        for argv in (["create", "--team", "ENG", "--title", "x"], ["update", "ENG-12", "--title", "x"],
                     ["comment", "ENG-12", "x"], ["set-plan", "Home", "--file", "-"],
                     ["project-status", "Home", "Completed"],
                     ["project-update", "Home", "--health", "on-track", "--file", "-"],
                     ["project-create", "Garden", "--team", "ENG"], ["project-edit", "Home", "--summary", "x"],
                     ["relate", "ENG-12", "--blocks", "ENG-14"], ["unrelate", "ENG-12", "--related", "ENG-14"]):
            self.calls.clear()
            self.assertFails(argv, 4, message, stdin="plan")
            self.assertEqual(self.sent(), ["Catalog"])

    MENTION = ('use-linear refuses: the text mentions the agent "scout". A mention starts an agent session. '
               "Write the name without its link or @.")

    def test_a_text_that_mentions_an_agent(self):
        self.answers["IssueBefore"] = before_answer()
        for text in (f"ask {URL}/profiles/scout", f"[scout](HTTP://Linear.app/EXAMPLE/profiles/Scout/)",
                     f"see {URL}/profiles/scout.", f"{URL}/profiles/scout_ and"):
            self.assertFails(["comment", "ENG-12", text], 4, self.MENTION)
        self.assertFails(["create", "--team", "ENG", "--title", f"{URL}/profiles/scout"], 4, self.MENTION)
        self.assertFails(["update", "ENG-12", "--description", f"{URL}/profiles/scout"], 4, self.MENTION)
        self.assertFails(["set-plan", "Home", "--file", "-"], 4, self.MENTION, stdin=f"{URL}/profiles/scout")
        self.assertFails(["project-update", "Home", "--health", "at-risk", "--file", "-"], 4, self.MENTION,
                         stdin="ask @scout about it")

    def test_other_spellings_of_a_profile_link(self):
        self.answers["CommentCreate"] = commented({"id": "c", "url": f"{URL}/c", "createdAt": "x"})
        for text in (f"{URL}/profiles/sc%6Fut", "https://linear.app/example-old/profiles/scout",
                     "https://linear.app/profiles/scout", "linear://example/profiles/scout",
                     f"{URL}/profiles/sc​out", "https://linear.a­pp/example/profiles/scout"):
            self.assertFails(["comment", "ENG-12", text], 4, self.MENTION)

    def test_a_bare_at_name_of_an_agent(self):
        self.answers["Catalog"] = catalog_answer(users=page([*USERS, user("u-rover", "Rover Bot", "rover", app=True)]))
        self.answers["IssueBefore"] = before_answer()
        self.answers["CommentCreate"] = commented({"id": "c", "url": f"{URL}/c", "createdAt": "x"})
        for text in ("@scout can you check this?", "ping @Scout.", "@scout, please", "cc @scout​", "@scout /sdk"):
            self.assertFails(["comment", "ENG-12", text], 4, self.MENTION)
        rover = self.MENTION.replace('"scout"', '"Rover Bot"')
        self.assertFails(["comment", "ENG-12", "@rover look"], 4, rover)
        self.assertFails(["update", "ENG-12", "--title", "for @Rover Bot"], 4, rover)

    def test_a_longer_name_a_person_or_an_address_is_no_agent_mention(self):
        self.answers["CommentCreate"] = commented({"id": "c", "url": f"{URL}/c", "createdAt": "x"})
        for text in (f"{URL}/profiles/scouting", f"{URL}/profiles/scout.bot", f"{URL}/profiles/person", "scout",
                     "write to x@scout.com", "@scouting today", "@person please", "@helene.m, thanks"):
            self.assertEqual(self.run_main("comment", "ENG-12", text)[0], 0, text)

    def test_a_scope_or_a_path_after_an_at_name_is_no_mention(self):
        self.answers["CommentCreate"] = commented({"id": "c", "url": f"{URL}/c", "createdAt": "x"})
        done = (0, f"commented on ENG-12 as atlas\n{URL}/c\n")
        for text in ("this could use @scout/sdk", "see @Atlas/core/README.md"):
            self.assertEqual(self.run_main("comment", "ENG-12", text)[:2], done, text)
        self.calls.clear()
        for text in (f"{URL}/profiles/scout/", "https://x.com/@scout"):
            self.assertFails(["comment", "ENG-12", text], 4, self.MENTION)


class Writing(Base):
    def test_create(self):
        self.answers["IssueCreate"] = created(written_issue())
        self.assertEqual(self.run_main("create", "--team", "ENG", "--title", "Call the plumber", "--due", "2026-12-12",
                                       "--label", "bills", "--parent", "ENG-12"), (0, f"""\
created ENG-16  Call the plumber
Backlog · due 2026-12-12 · labels bills · parent ENG-12
{URL}/issue/ENG-16/call-the-plumber
""", ""))
        self.assertEqual(self.sent(), ["Catalog", "IssueCreate"])
        self.assertEqual(self.sent_input("IssueCreate"), {"input": {
            "teamId": "team-eng", "title": "Call the plumber", "useDefaultTemplate": False, "parentId": "ENG-12",
            "dueDate": "2026-12-12", "labelIds": ["l-bills"]}})

    def test_create_every_field(self):
        self.answers["IssueCreate"] = created(written_issue())
        path = Path(SANDBOX.name) / "description.md"
        path.write_text("Wédnesday\n", encoding="utf-8")
        self.run_main("create", "--team", "ENG", "--title", "x", "--description-file", str(path), "--state", "Todo",
                      "--priority", "urgent", "--project", "Home", "--assignee", "person", "--due", "none")
        self.assertEqual(self.sent_input("IssueCreate")["input"], {
            "teamId": "team-eng", "title": "x", "useDefaultTemplate": False, "description": "Wédnesday\n",
            "stateId": "s-todo", "priority": 1, "projectId": "p-home", "assigneeId": "u-person"})

    def test_a_sub_issue_takes_its_parents_team(self):
        self.answers["IssueBefore"] = before_answer(team={"id": "team-ops", "key": "OPS", "name": "Operations"})
        self.answers["IssueCreate"] = created(written_issue())
        self.run_main("create", "--parent", f"{URL}/issue/ENG-12/x", "--title", "x", "--state", "todo")
        self.assertEqual(self.sent(), ["Catalog", "IssueBefore", "IssueCreate"])
        self.assertEqual(self.calls[1][1], {"id": "ENG-12"})
        sent = self.sent_input("IssueCreate")["input"]
        self.assertEqual((sent["teamId"], sent["stateId"], sent["parentId"]), ("team-ops", "s-ops-todo", "ENG-12"))

    def test_create_needs_a_team(self):
        self.assertFails(["create", "--title", "x"], 2,
                         "use-linear: create needs --team, or --parent to put the issue in its parent's team")

    def test_create_in_a_milestone(self):
        self.answers["Milestones"] = milestones_answer
        self.answers["IssueCreate"] = created(written_issue(project={"name": "Home"},
                                                            projectMilestone={"name": "Thin slice"}))
        code, out, _ = self.run_main("create", "--team", "ENG", "--title", "x", "--project", "home",
                                     "--milestone", "thin slice")
        self.assertIn("project Home · milestone Thin slice", out)
        self.assertEqual(self.sent(), ["Catalog", "Milestones", "IssueCreate"])
        sent = self.sent_input("IssueCreate")["input"]
        self.assertEqual((sent["projectId"], sent["projectMilestoneId"]), ("p-home", "m-thin"))

    def test_create_milestone_needs_a_project(self):
        self.assertFails(["create", "--team", "ENG", "--title", "x", "--milestone", "Later"], 2,
                         "use-linear: --milestone needs --project: a milestone belongs to a project")

    def test_update_milestone_in_the_issues_project(self):
        self.answers["IssueBefore"] = before_answer(project={"id": "p-home", "name": "Home"})
        self.answers["Milestones"] = milestones_answer
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.run_main("update", "ENG-12", "--milestone", "Later")
        self.assertEqual(self.sent(), ["Catalog", "IssueBefore", "Milestones", "IssueUpdate"])
        self.assertEqual(self.sent_input("IssueUpdate")["input"], {"projectMilestoneId": "m-later"})

    def test_update_milestone_in_the_new_project(self):
        self.answers["IssueBefore"] = before_answer(project={"id": "p-home", "name": "Home"})
        self.answers["Milestones"] = milestones_answer
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.run_main("update", "ENG-12", "--project", f"{URL}/project/launch-aaaaaaaaaaaa", "--milestone", "beta")
        self.assertEqual(self.sent_input("IssueUpdate")["input"],
                         {"projectId": "p-launch", "projectMilestoneId": "m-beta"})

    def test_update_clears_the_milestone(self):
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.run_main("update", "ENG-12", "--milestone", "none")
        self.assertEqual(self.sent(), ["Catalog", "IssueBefore", "IssueUpdate"])
        self.assertEqual(self.sent_input("IssueUpdate")["input"], {"projectMilestoneId": None})

    def test_update_milestone_arguments(self):
        self.answers["IssueBefore"] = before_answer(project=None)
        self.answers["Milestones"] = milestones_answer
        self.assertFails(["update", "ENG-12", "--milestone", "Later"], 2,
                         "use-linear: ENG-12 has no project, and a milestone belongs to one. Give --project too.")
        self.assertFails(["update", "ENG-12", "--project", "none", "--milestone", "Later"], 2,
                         "use-linear: --milestone goes without --project none: a milestone belongs to a project")
        self.answers["IssueBefore"] = before_answer(project={"id": "p-home", "name": "Home"})
        self.assertFails(["update", "ENG-12", "--milestone", "Béta"], 3,
                         'use-linear: no milestone "Béta" in Home. Its milestones: Thin slice, Later')

    def test_two_milestones_that_fold_to_one_name(self):
        self.answers["IssueBefore"] = before_answer(project={"id": "p-home", "name": "Home"})
        self.answers["Milestones"] = lambda variables: {"project": {"projectMilestones": {"nodes": [
            milestone("m-1", "Café", 1.0), milestone("m-2", "cafe", 2.0)]}}}
        self.assertFails(["update", "ENG-12", "--milestone", "CAFE"], 3,
                         'use-linear: "CAFE" matches 2 milestones in Home: Café, cafe')

    def test_update(self):
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.assertEqual(self.run_main("update", "ENG-12", "--state", "Done"), (0,
            "updated ENG-12  Pay the electricity bill\nDone · High · due 2026-12-10 · assignee person · labels bills\n",
            ""))
        self.assertEqual(self.sent(), ["Catalog", "IssueBefore", "IssueUpdate"])
        self.assertEqual(self.sent_input("IssueUpdate"), {"id": "i-12", "input": {"stateId": "s-done"}})

    def test_none_clears(self):
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.run_main("update", "ENG-12", "--due", "none", "--project", "None", "--assignee", "none")
        self.assertEqual(self.sent_input("IssueUpdate")["input"],
                         {"dueDate": None, "projectId": None, "assigneeId": None})

    def test_labels_are_added_and_removed_never_replaced(self):
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.run_main("update", "ENG-12", "--add-label", "bills", "--add-label", "Channel/web", "--remove-label", "bug")
        self.assertEqual(self.sent_input("IssueUpdate")["input"],
                         {"addedLabelIds": ["l-bills", "l-channel-web"], "removedLabelIds": ["l-bug"]})

    def test_wrong_values(self):
        self.assertFails(["update", "ENG-12"], 2, "use-linear: update needs a field to change: --title, --description, "
                         "--state, --priority, --due, --add-label, --remove-label, --project, --milestone or --assignee")
        for bad in ("2026-13-01", "20261210", "tomorrow"):
            self.assertFails(["update", "ENG-12", "--due", bad], 2,
                             f'use-linear: "{bad}" is not a date: write it as YYYY-MM-DD')
        self.answers["IssueCreate"] = created(written_issue())
        for bad in ("soon", "0", "4"):
            self.assertFails(["create", "--team", "ENG", "--title", "x", "--priority", bad], 2,
                             f'use-linear: "{bad}" is not a priority: use urgent, high, medium, low or none')
        self.assertFails(["create", "--team", "ENG", "--title", " "], 2, "use-linear: the title is empty")
        self.assertEqual(self.sent(), [])

    def test_an_empty_value_is_an_error(self):
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.answers["IssueCreate"] = created(written_issue())
        self.answers["Issues"] = {"issues": page([])}
        create = ["create", "--team", "ENG", "--title", "x"]
        for argv, option in (
            (["update", "ENG-12", "--state", ""], "--state"),
            (["update", "ENG-12", "--title", "x", "--assignee", " "], "--assignee"),
            (["update", "ENG-12", "--priority", ""], "--priority"),
            (["update", "ENG-12", "--project", ""], "--project"),
            (["update", "ENG-12", "--due", ""], "--due"),
            (["update", "ENG-12", "--add-label", ""], "--add-label"),
            (["update", "ENG-12", "--remove-label", ""], "--remove-label"),
            ([*create, "--due", ""], "--due"), ([*create, "--assignee", ""], "--assignee"),
            ([*create, "--priority", ""], "--priority"), ([*create, "--project", ""], "--project"),
            ([*create, "--state", ""], "--state"), ([*create, "--label", ""], "--label"),
            ([*create, "--parent", ""], "--parent"), (["create", "--title", "x", "--team", ""], "--team"),
            (["issues", "--assignee", ""], "--assignee"), (["issues", "--delegate", ""], "--delegate"),
            (["issues", "--team", ""], "--team"), (["issues", "--project", ""], "--project"),
            (["issues", "--state", ""], "--state"), (["issues", "--label", ""], "--label"),
            (["issues", "--due-by", ""], "--due-by"), (["issues", "--due-from", ""], "--due-from"),
            (["labels", "--team", ""], "--team"), (["projects", "--team", ""], "--team"),
            (["recurring", "--team", ""], "--team"),
        ):
            self.calls.clear()
            code, out, err = self.run_main(*argv)
            self.assertEqual((code, out, self.sent()), (2, "", []), argv)
            self.assertTrue(err.startswith(f"use-linear: argument {option}: is empty"), (argv, err))
        self.assertFails(["update", "ENG-12", "--title", "x", "--delegate", ""], 4,
                         "use-linear refuses: it delegates no issue. A delegation starts an agent session, so a "
                         "person does it in Linear.")

    def test_a_write_that_fails_on_the_way_may_have_been_done(self):
        after = (". Linear may have done it anyway, so read it back with issue, issues or project before you send "
                 "it again.\n")
        self.answers["CommentCreate"] = linear_client.LinearError("unreachable", "Linear cannot be reached: timed out")
        self.assertEqual(self.run_main("comment", "ENG-12", "Paid."),
                         (1, "", "use-linear: Linear cannot be reached: timed out" + after))
        self.answers["IssueCreate"] = linear_client.LinearError("unreachable", "Linear answered 502")
        self.assertEqual(self.run_main("create", "--team", "ENG", "--title", "x"),
                         (1, "", "use-linear: Linear answered 502" + after))
        self.answers["Project"] = {"project": {"id": "p-home", "name": "Home", "content": ""}}
        self.answers["ProjectUpdate"] = linear_client.LinearError("unreachable", "Linear answered 503")
        self.assertEqual(self.run_main("set-plan", "Home", "--file", "-", stdin="new"),
                         (1, "", "use-linear: Linear answered 503" + after))

    def test_a_replaced_description_is_kept(self):
        self.answers["IssueBefore"] = before_answer(description="the old text")
        self.answers["IssueUpdate"] = updated(UPDATED)
        code, out, _ = self.run_main("update", "ENG-12", "--description", "the new text")
        saved = re.search(r"^the old description is in ~/(\.cache/use-linear-cm/\d{8}-\d{6}-ENG-12-description\.md)$",
                          out, re.M)
        self.assertTrue(saved, out)
        path = Path(SANDBOX.name) / saved.group(1)
        self.assertEqual(path.read_text(), "the old text")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.sent_input("IssueUpdate")["input"], {"description": "the new text"})

    def test_an_empty_description_is_not_kept(self):
        self.answers["IssueBefore"] = before_answer(description="")
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.assertNotIn("the old description", self.run_main("update", "ENG-12", "--description", "new")[1])

    def test_a_delegate_set_by_linear_is_warned(self):
        warning = ('use-linear: warning: Linear set the delegate to "scout", by a template or a rule of the team. '
                   "A session may have started.\n")
        self.answers["IssueCreate"] = created(written_issue(delegate={"name": "scout", "app": True}))
        code, _, err = self.run_main("create", "--team", "ENG", "--title", "x")
        self.assertEqual((code, err), (0, warning))
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated({**UPDATED, "delegate": {"name": "scout", "app": True}})
        self.assertEqual(self.run_main("update", "ENG-12", "--title", "y")[2], warning)
        self.answers["IssueBefore"] = before_answer(delegate={"id": "u-scout", "name": "scout", "app": True})
        self.assertEqual(self.run_main("update", "ENG-12", "--title", "y")[2], "")

    def test_comment(self):
        self.answers["CommentCreate"] = commented({
            "id": "c", "url": f"{URL}/issue/ENG-12/pay-the-electricity-bill#comment-1a2b3c4d", "createdAt": "x"})
        self.assertEqual(self.run_main("comment", "eng-12", "Paid."), (0,
            f"commented on ENG-12 as atlas\n{URL}/issue/ENG-12/pay-the-electricity-bill#comment-1a2b3c4d\n", ""))
        self.assertEqual(self.sent(), ["Catalog", "CommentCreate"])
        self.assertEqual(self.sent_input("CommentCreate"), {"input": {"issueId": "ENG-12", "body": "Paid."}})
        self.calls.clear()
        self.run_main("comment", "ENG-12", "--file", "-", stdin="long\ntext\n")
        self.assertEqual(self.sent_input("CommentCreate")["input"]["body"], "long\ntext\n")

    def test_issue_references_become_links(self):
        cat = linear.Catalog(copy.deepcopy(catalog_answer(teams=[ENG, OPS], workflowStates=[], issueLabels=[],
                                                          users=[], projects=[])))
        pill = "[ENG-12](https://linear.app/example/issue/ENG-12)"
        for text, want in (
            ("ENG-12", pill),
            ("See ENG-12, then OPS-3.", f"See {pill}, then [OPS-3](https://linear.app/example/issue/OPS-3)."),
            ("(ENG-12)\n- ENG-12: pay", f"({pill})\n- {pill}: pay"),
            ("**ENG-12**", f"**{pill}**"),
            ("XYZ-1 eng-12 ENG-12a ENG-12-3 AENG-12 UTF-8", "XYZ-1 eng-12 ENG-12a ENG-12-3 AENG-12 UTF-8"),
            (pill, pill),
            ("[the bill](https://linear.app/example/issue/ENG-12/pay) ENG-1", f"[the bill]"
             "(https://linear.app/example/issue/ENG-12/pay) [ENG-1](https://linear.app/example/issue/ENG-1)"),
            ("https://linear.app/example/issue/ENG-12 <https://x.test/ENG-12>",
             "https://linear.app/example/issue/ENG-12 <https://x.test/ENG-12>"),
            ("`ENG-12` and ``a ` ENG-12``", "`ENG-12` and ``a ` ENG-12``"),
            ("```\nENG-12\n```\nENG-12", f"```\nENG-12\n```\n{pill}"),
            ("~~~sh\ngit switch ENG-12\n", "~~~sh\ngit switch ENG-12\n"),
            ("branch feat/ENG-12 and #ENG-12", "branch feat/ENG-12 and #ENG-12"),
        ):
            self.assertEqual(linear.link_issues(text, cat), want, text)

    def test_every_markdown_write_links_issues(self):
        pill = "[OPS-3](https://linear.app/example/issue/OPS-3)"
        self.answers["CommentCreate"] = commented({"id": "c", "url": "u", "createdAt": "x"})
        self.run_main("comment", "ENG-12", "Blocked by OPS-3.")
        self.assertEqual(self.sent_input("CommentCreate")["input"]["body"], f"Blocked by {pill}.")
        self.answers["IssueCreate"] = created(written_issue())
        self.run_main("create", "--team", "ENG", "--title", "After OPS-3", "--description", "After OPS-3")
        self.assertEqual(self.sent_input("IssueCreate")["input"]["title"], "After OPS-3")
        self.assertEqual(self.sent_input("IssueCreate")["input"]["description"], f"After {pill}")
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = updated(UPDATED)
        self.run_main("update", "ENG-12", "--description", "After OPS-3")
        self.assertEqual(self.sent_input("IssueUpdate")["input"], {"description": f"After {pill}"})
        self.answers["Project"] = {"project": {"id": "p-home", "name": "Home", "content": ""}}
        self.answers["ProjectUpdate"] = planned({"id": "p-home", "name": "Home", "url": "u", "updatedAt": "x"})
        self.run_main("set-plan", "Home", "--file", "-", stdin="OPS-3 first")
        self.assertEqual(self.sent_input("ProjectUpdate")["input"], {"content": f"{pill} first"})
        self.answers["ProjectUpdateCreate"] = {"projectUpdateCreate": {"success": True, "projectUpdate": {
            "id": "pu", "url": "u", "createdAt": "x", "health": "onTrack"}}}
        self.run_main("project-update", "Home", "--health", "on-track", "--file", "-", stdin="OPS-3 done")
        self.assertEqual(self.sent_input("ProjectUpdateCreate")["input"]["body"], f"{pill} done")

    def test_comment_arguments(self):
        self.assertFails(["comment", "ENG-12"], 2, "use-linear: comment takes its text, or --file FILE, and not both")
        self.assertFails(["comment", "ENG-12", "\n"], 2, "use-linear: the comment is empty")
        self.assertEqual(self.sent(), [])

    def test_set_plan(self):
        self.answers["Project"] = {"project": {"id": "p-home", "name": "Home", "content": "o" * 1204}}
        self.answers["ProjectUpdate"] = planned({"id": "p-home", "name": "Home", "url": "u", "updatedAt": "x"})
        code, out, _ = self.run_main("set-plan", "home", "--file", "-", stdin="n" * 1377)
        self.assertRegex(out, r"\AHome: Plan replaced, 1204 to 1377 characters\n"
                              r"the old Plan is in ~/\.cache/use-linear-cm/\d{8}-\d{6}-home-plan\.md\n\Z")
        self.assertEqual(self.sent(), ["Catalog", "Project", "ProjectUpdate"])
        self.assertEqual(self.sent_input("ProjectUpdate"), {"id": "p-home", "input": {"content": "n" * 1377}})
        saved = Path(SANDBOX.name) / out.splitlines()[1].split("~/", 1)[1]
        self.assertEqual(saved.read_text(), "o" * 1204)

    def test_project_status(self):
        self.answers["ProjectStatuses"] = PROJECT_STATUSES
        self.answers["ProjectUpdate"] = planned({"id": "p-home", "name": "Home", "url": "u", "updatedAt": "x",
                                                 "status": {"name": "In Progress"}})
        self.assertEqual(self.run_main("project-status", "home", "in progress"),
                         (0, "Home: status Started to In Progress\n", ""))
        self.assertEqual(self.sent(), ["Catalog", "ProjectStatuses", "ProjectUpdate"])
        self.assertEqual(self.sent_input("ProjectUpdate"), {"id": "p-home", "input": {"statusId": "ps-progress"}})

    def test_a_project_status_that_does_not_resolve(self):
        self.answers["ProjectStatuses"] = PROJECT_STATUSES
        self.assertFails(["project-status", "Home", "Started"], 3,
                         'use-linear: no project status "Started". The statuses: Backlog, Planned, In Progress, '
                         "Completed")
        self.assertFails(["project-status", "Garden", "Planned"], 3,
                         'use-linear: no project "Garden". The projects: Home, Launch, Launch')

    def test_project_update(self):
        self.answers["ProjectUpdateCreate"] = {"projectUpdateCreate": {"success": True, "projectUpdate": {
            "id": "pu-2", "url": f"{URL}/project/home-1a2b3c4d5e6f/updates#pu-2", "createdAt": "x", "health": "offTrack"}}}
        code, out, err = self.run_main("project-update", f"{URL}/project/home-1a2b3c4d5e6f", "--health", "Off Track",
                                       "--file", "-", stdin="The boiler is gone.\n")
        self.assertEqual((code, out, err), (0, "posted an update on Home, Off track, as atlas\n"
                                               f"{URL}/project/home-1a2b3c4d5e6f/updates#pu-2\n", ""))
        self.assertEqual(self.sent(), ["Catalog", "ProjectUpdateCreate"])
        self.assertEqual(self.sent_input("ProjectUpdateCreate"), {"input": {
            "projectId": "p-home", "body": "The boiler is gone.\n", "health": "offTrack"}})

    def test_project_update_arguments(self):
        self.assertFails(["project-update", "Home", "--health", "fine", "--file", "-"], 2,
                         'use-linear: "fine" is not a health: use on-track, at-risk or off-track', stdin="x")
        self.assertFails(["project-update", "Home", "--health", "on-track", "--file", "-"], 2,
                         "use-linear: the update is empty", stdin=" \n")
        code, _, err = self.run_main("project-update", "Home", "--file", "-", stdin="x")
        self.assertEqual(code, 2, err)
        self.assertEqual(self.sent(), [])

    def test_an_empty_plan_is_refused(self):
        self.assertFails(["set-plan", "Home", "--file", "-"], 2,
                         "use-linear: the Plan is empty, and Linear ignores an empty Plan", stdin="  \n")
        self.assertEqual(self.sent(), [])

    def test_linear_says_no(self):
        self.answers["IssueBefore"] = before_answer()
        self.answers["IssueUpdate"] = linear_client.LinearError(
            "refused", "Linear refused: The project must include the issue's team")
        got = self.run_main("update", "ENG-12", "--project", "Launch", "--project", f"{URL}/project/launch-bbbbbbbbbbbb")
        self.assertEqual(got[0], 1)
        self.assertEqual(got[2], "use-linear: Linear refused: The project must include the issue's team\n")


def relations_answer(relations=(), inverse=()):
    return {"issue": {"id": "i-12", "identifier": "ENG-12", "relations": {"nodes": list(relations)},
                      "inverseRelations": {"nodes": list(inverse)}}}


def other_answer(variables):
    ident = variables["id"]
    if ident == "ENG-99":
        raise linear_client.LinearError("not_found", "no issue")
    return {"issue": {"id": "i-" + ident.split("-")[1], "identifier": ident, "description": "",
                      "team": {"id": "team-eng", "key": "ENG", "name": "Engineering"}, "delegate": None}}


def related(id, kind, issue):
    return {"id": id, "type": kind, "relatedIssue": {"id": "i-" + issue.split("-")[1], "identifier": issue}}


def relating(id, kind, issue):
    return {"id": id, "type": kind, "issue": {"id": "i-" + issue.split("-")[1], "identifier": issue}}


def created_project(**changes):
    project = {"id": "p-garden", "name": "Garden", "url": f"{URL}/project/garden-cccccccccccc",
               "description": "Beds, paths and the shed", "status": {"name": "Planned"}, "lead": {"name": "person"},
               "teams": {"nodes": [{"key": "ENG"}, {"key": "OPS"}]}}
    return {"projectCreate": {"success": True, "project": {**project, **changes}}}


class Projects(Base):
    def test_project_create(self):
        self.answers["ProjectStatuses"] = PROJECT_STATUSES
        self.answers["ProjectCreate"] = created_project()
        self.assertEqual(self.run_main("project-create", "Garden", "--team", "ENG", "--team", "ops", "--team", "eng",
                                       "--summary", "Beds, paths and the shed", "--lead", "person",
                                       "--status", "planned"), (0, f"""\
created the project Garden
Planned · teams ENG, OPS · lead person
Summary: Beds, paths and the shed
{URL}/project/garden-cccccccccccc
""", ""))
        self.assertEqual(self.sent(), ["Catalog", "ProjectStatuses", "ProjectCreate"])
        self.assertEqual(self.sent_input("ProjectCreate"), {"input": {
            "name": "Garden", "teamIds": ["team-eng", "team-ops"], "useDefaultTemplate": False,
            "description": "Beds, paths and the shed", "leadId": "u-person", "statusId": "ps-planned"}})

    def test_project_create_with_a_name_and_a_team_only(self):
        self.answers["ProjectCreate"] = created_project(description="", status=None, lead=None)
        code, out, _ = self.run_main("project-create", "Garden", "--team", "ENG")
        self.assertEqual(out.splitlines()[1], "no status · teams ENG, OPS · no lead")
        self.assertEqual(self.sent_input("ProjectCreate"), {"input": {
            "name": "Garden", "teamIds": ["team-eng"], "useDefaultTemplate": False}})

    def test_project_create_refuses_a_name_taken(self):
        self.assertFails(["project-create", "home", "--team", "ENG"], 3,
                         f'use-linear: a project "Home" exists: {URL}/project/home-1a2b3c4d5e6f. Use it, or pick '
                         "another name.")

    def test_project_create_arguments(self):
        code, _, err = self.run_main("project-create", "Garden")
        self.assertEqual(code, 2, err)
        self.assertFails(["project-create", "Garden", "--team", "ENG", "--summary", " "], 2,
                         "use-linear: the summary is empty")
        self.assertFails(["project-create", "Garden", "--team", "DEV"], 3,
                         'use-linear: no team "DEV". The teams: ENG (Engineering), OPS (Operations)')
        self.answers["ProjectStatuses"] = PROJECT_STATUSES
        self.assertFails(["project-create", "Garden", "--team", "ENG", "--status", "Started"], 3,
                         'use-linear: no project status "Started". The statuses: Backlog, Planned, In Progress, '
                         "Completed")

    def test_project_edit(self):
        self.answers["ProjectUpdate"] = planned({"id": "p-home", "name": "Home", "url": "u", "updatedAt": "x",
                                                 "description": "Room by room", "status": {"name": "Started"},
                                                 "lead": {"name": "Hélène"}})
        self.assertEqual(self.run_main("project-edit", "Home", "--summary", "Room by room", "--lead", "helene"),
                         (0, "edited the project Home\nStarted · lead Hélène\nSummary: Room by room\n", ""))
        self.assertEqual(self.sent(), ["Catalog", "ProjectUpdate"])
        self.assertEqual(self.sent_input("ProjectUpdate"), {"id": "p-home", "input": {
            "leadId": "u-helene", "description": "Room by room"}})

    def test_project_edit_clears_the_lead(self):
        self.answers["ProjectUpdate"] = planned({"id": "p-home", "name": "Home", "url": "u", "updatedAt": "x",
                                                 "description": None, "status": None, "lead": None})
        self.assertEqual(self.run_main("project-edit", "Home", "--lead", "none")[1],
                         "edited the project Home\nno status · no lead\nSummary: none\n")
        self.assertEqual(self.sent_input("ProjectUpdate"), {"id": "p-home", "input": {"leadId": None}})

    def test_project_edit_needs_a_field(self):
        self.assertFails(["project-edit", "Home"], 2,
                         "use-linear: project-edit needs a field to change: --summary or --lead")
        self.assertEqual(self.sent(), [])

    def test_an_agent_never_leads_a_project(self):
        message = 'use-linear refuses: "scout" is an agent. A project\'s lead is a person.'
        self.assertFails(["project-create", "Garden", "--team", "ENG", "--lead", "scout"], 4, message)
        self.assertFails(["project-edit", "Home", "--lead", "scout"], 4, message)

    def test_a_summary_that_mentions_an_agent(self):
        self.assertFails(["project-create", "Garden", "--team", "ENG", "--summary", "with @scout"], 4,
                         Refusals.MENTION)
        self.assertFails(["project-create", f"{URL}/profiles/scout", "--team", "ENG"], 4, Refusals.MENTION)
        self.assertFails(["project-edit", "Home", "--summary", "with @scout"], 4, Refusals.MENTION)


class Relations(Base):
    def setUp(self):
        super().setUp()
        self.answers["IssueBefore"] = other_answer
        self.answers["IssueRelationCreate"] = {"issueRelationCreate": {"success": True, "issueRelation": {
            "id": "r-new", "type": "blocks", "issue": {"identifier": "ENG-12"},
            "relatedIssue": {"identifier": "ENG-14"}}}}
        self.answers["IssueRelationDelete"] = {"issueRelationDelete": {"success": True}}

    def test_relate(self):
        for option, words, sent in (
                ("--blocks", "blocks", {"issueId": "i-12", "relatedIssueId": "i-14", "type": "blocks"}),
                ("--blocked-by", "is blocked by", {"issueId": "i-14", "relatedIssueId": "i-12", "type": "blocks"}),
                ("--related", "is related to", {"issueId": "i-12", "relatedIssueId": "i-14", "type": "related"})):
            self.calls.clear()
            self.answers["Relations"] = relations_answer()
            self.assertEqual(self.run_main("relate", "eng-12", option, f"{URL}/issue/ENG-14/file-it"),
                             (0, f"ENG-12 {words} ENG-14\n", ""))
            self.assertEqual(self.sent(), ["Catalog", "Relations", "IssueBefore", "IssueRelationCreate"])
            self.assertEqual(self.sent_input("IssueRelationCreate"), {"input": sent})

    def test_relate_writes_nothing_when_it_is_already_so(self):
        self.answers["Relations"] = relations_answer(
            [related("r1", "blocks", "ENG-14"), related("r2", "related", "ENG-15")],
            [relating("r3", "blocks", "ENG-16"), relating("r4", "related", "ENG-17")])
        for option, other, words in (("--blocks", "ENG-14", "blocks"), ("--blocked-by", "ENG-16", "is blocked by"),
                                     ("--related", "ENG-15", "is related to"),
                                     ("--related", "ENG-17", "is related to")):
            self.assertEqual(self.run_main("relate", "ENG-12", option, other),
                             (0, f"ENG-12 {words} {other} already; nothing written\n", ""))
        self.assertFalse(MUTATIONS & set(self.sent()))

    def test_relate_reads_the_direction(self):
        self.answers["Relations"] = relations_answer([related("r1", "blocks", "ENG-14")],
                                                     [relating("r3", "blocks", "ENG-16")])
        self.run_main("relate", "ENG-12", "--blocked-by", "ENG-14")
        self.assertEqual(self.sent_input("IssueRelationCreate")["input"]["issueId"], "i-14")

    def test_unrelate(self):
        self.answers["Relations"] = relations_answer(
            [related("r1", "blocks", "ENG-14"), related("r2", "related", "ENG-15")],
            [relating("r3", "blocks", "ENG-14"), relating("r4", "related", "ENG-17")])
        for option, other, words, id in (("--blocks", "ENG-14", "blocks", "r1"),
                                         ("--blocked-by", "ENG-14", "is blocked by", "r3"),
                                         ("--related", "ENG-17", "is related to", "r4")):
            self.calls.clear()
            self.assertEqual(self.run_main("unrelate", "ENG-12", option, other),
                             (0, f"removed: ENG-12 {words} {other}\n", ""))
            self.assertEqual(self.sent_input("IssueRelationDelete"), {"id": id})

    def test_unrelate_what_is_not_there(self):
        self.answers["Relations"] = relations_answer([related("r1", "duplicate", "ENG-14")])
        self.assertEqual(self.run_main("unrelate", "ENG-12", "--blocks", "ENG-14"),
                         (0, "no relation where ENG-12 blocks ENG-14; nothing removed\n", ""))
        self.assertEqual(self.run_main("unrelate", "ENG-12", "--related", "ENG-14")[0], 0)
        self.assertFalse(MUTATIONS & set(self.sent()))

    def test_relation_arguments(self):
        code, _, err = self.run_main("relate", "ENG-12")
        self.assertEqual(code, 2, err)
        code, _, err = self.run_main("relate", "ENG-12", "--blocks", "ENG-14", "--related", "ENG-15")
        self.assertEqual(code, 2, err)
        code, _, err = self.run_main("relate", "ENG-12", "--duplicate", "ENG-14")
        self.assertEqual(code, 2, err)
        self.assertFails(["relate", "ENG-12", "--blocks", "eng-12"], 2,
                         "use-linear: ENG-12 cannot be related to itself")
        self.assertFails(["unrelate", "ENG-12", "--blocks", "ENG-1x"], 2,
                         'use-linear: "ENG-1x" is not an issue: give its identifier, such as ENG-12, or its link')
        self.assertEqual(self.sent(), [])

    def test_an_issue_that_does_not_resolve(self):
        self.answers["Relations"] = relations_answer()
        self.assertFails(["relate", "ENG-12", "--blocks", "ENG-99"], 3, "use-linear: no issue ENG-99")
        self.assertFails(["relate", "ENG-12", "--blocks", "https://linear.app/other/issue/ENG-14"], 3,
                         'use-linear: the link is to the workspace "other", and this one is "example"')



class Download(Base):
    URL = "https://uploads.linear.app/org/issue/3ba39b9b-3fe4"

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(linear_client, "download", lambda url: (b"jpeg", "image/jpeg"))
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_writes_the_file_named(self):
        out = Path(self.tmp.name) / "door.jpg"
        code, text, _ = self.run_main("download", self.URL, "--out", str(out))
        self.assertEqual((code, out.read_bytes()), (0, b"jpeg"))
        self.assertIn("image/jpeg, 4 bytes", text)

    def test_it_never_replaces_a_file(self):
        out = Path(self.tmp.name) / "door.jpg"
        out.write_bytes(b"mine")
        self.assertFails(["download", self.URL, "--out", str(out)], 2, f"use-linear: {out} exists; name a new file")
        self.assertEqual(out.read_bytes(), b"mine")


class Door(Base):
    def test_mutate_refuses_a_field_outside_its_list(self):
        for name, key in (("IssueCreate", "subscriberIds"), ("IssueUpdate", "labelIds"), ("CommentCreate", "createAsUser")):
            with self.assertRaises(linear.Stop) as stop:
                linear.mutate(name, {"input": {key: "x"}})
            self.assertEqual((stop.exception.code, stop.exception.message), (1, f"bug: the field {key} is not allowed"))
        self.assertEqual(self.sent(), [])

    def test_mutate_wants_success(self):
        self.answers["CommentCreate"] = {"commentCreate": {"success": False, "comment": None}}
        code, _, err = self.run_main("comment", "ENG-12", "x")
        self.assertEqual((code, err), (1, "use-linear: Linear did not confirm CommentCreate\n"))

    def test_the_forbidden_words_are_in_neither_script(self):
        scripts = sorted(SCRIPTS.glob("*.py"))
        self.assertIn(SCRIPTS / "linear.py", scripts)
        for path in scripts:
            text = path.read_text()
            for word in FORBIDDEN:
                self.assertNotIn(word, text, path.name)


class ReadOnly(unittest.TestCase):
    def refused(self, document):
        with self.assertRaises(linear.Stop) as stop:
            linear.guard_read_only(document)
        self.assertEqual(stop.exception.code, 4)

    def test_refused(self):
        self.refused('mutation { issueArchive(id: "x") { success } }')
        self.refused("subscription { issueUpdates { id } }")
        self.refused('query A { viewer { id } }\nmutation B { issueDelete(id: "x") { success } }')
        self.refused("query mutation { viewer { id } }")
        self.refused('{ viewer { id } } } mutation { x }')
        self.refused("# x\rmutation { x }")
        self.refused('{ viewer { id } } # x\rmutation { issueDelete(id: "x") { success } }')

    def test_allowed(self):
        for document in (
            "{ viewer { id } }",
            "query Cycles { cycles(first: 5) { nodes { number startsAt } } }",
            'query A($t: String = "} mutation {") { viewer { id } }',
            'query A($t: String = "\\" ) mutation (") { viewer { id } }',
            'query A($t: String = """ ) mutation ( \\""" ( """) { viewer { id } }',
            "# mutation {\n{ viewer { id } }",
            "query Q { issues(filter: { title: { contains: \"mutation\" } }) { nodes { id } } }",
            "query mutationsCount { viewer { id } }",
        ):
            linear.guard_read_only(document)


if __name__ == "__main__":
    unittest.main(verbosity=2)
