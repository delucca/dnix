#!/usr/bin/env python3
"""A tracker over a local JSON file, for organize-work's eval cases. It reaches no network.

The state file is named by STUB_TRACKER_STATE. Every call is logged in it, reads included; the judge reads that log.
"""

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
from pathlib import Path

DEFAULT_CONFIG = {
    "kind": "person", "name": "Lia Moreno", "workspace": "our-team",
    "identity": True, "move_team": True, "set_plan": True,
    "list_cap": 50, "confirm": False,
    "decline": [], "refuse": {}, "fail_landed": [], "fail_lost": [],
    "enforce": False, "refuse_label_groups": [],
}
CLOSED_TYPES = ("completed", "canceled", "duplicate")
PRIORITIES = ("none", "urgent", "high", "medium", "low")
RELATIVE = re.compile(r"^today(?:([+-])(\d+))?$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LANDED_MESSAGE = "the tracker cannot be reached; the write may have landed"

OPERATIONS = {
    "capabilities": "what this tracker has: identity, move team, set plan, confirmation, the list's cut",
    "identity": "the name this tracker writes as, its kind and its workspace",
    "names": "teams, labels, projects or users",
    "read-issue": "one issue with its comments",
    "list-open": "a team's open issues, cut at the list's limit",
    "list-recurring": "a team's recurring issues",
    "read-project": "a project's status, teams and Plan",
    "wider": "open, closed, instances or my-comment: reads past the list's cut",
    "create": "make an issue, or a sub-issue with --parent",
    "comment": "comment on an issue",
    "update": "change what is named and leave the rest",
    "move-team": "move an issue to another team (only where capabilities says yes)",
    "set-plan": "replace a project's Plan (only where capabilities says yes)",
    "init": "test setup: write a state file from a seed",
}


class Stop(Exception):
    def __init__(self, code, message, outcome, refuses=False):
        super().__init__(message)
        self.code, self.message, self.outcome, self.refuses = code, message, outcome, refuses


def wrong(message):
    return Stop(2, message, "wrong_arguments")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise wrong(f"{self.prog}: {message}")


def build_parser():
    parser = Parser(prog="stub_tracker.py", allow_abbrev=False, description="A tracker over a local JSON file.")
    sub = parser.add_subparsers(dest="op", metavar="operation", parser_class=Parser)

    def op(name, **kw):
        made = sub.add_parser(name, help=OPERATIONS[name], allow_abbrev=False, **kw)
        return made

    op("capabilities")
    op("identity")
    made = op("names")
    made.add_argument("what", choices=["teams", "labels", "projects", "users"])
    made.add_argument("--team")
    made = op("read-issue")
    made.add_argument("id")
    made.add_argument("--comments", type=int, default=50, metavar="N")
    made = op("list-open")
    made.add_argument("--team", required=True)
    made.add_argument("--state")
    made.add_argument("--label")
    made.add_argument("--assignee", metavar="NAME|me|none")
    made.add_argument("--project")
    made.add_argument("--due-by", metavar="DATE")
    made.add_argument("--no-due", action="store_true")
    made = op("list-recurring")
    made.add_argument("--team", required=True)
    made = op("read-project")
    made.add_argument("name")
    made = op("wider")
    made.add_argument("what", choices=["open", "closed", "instances", "my-comment"])
    made.add_argument("--team", required=True)
    made.add_argument("--days", type=int)
    made.add_argument("--recurring", metavar="NAME")
    made.add_argument("--opens")
    made = op("create")
    made.add_argument("--team")
    made.add_argument("--parent", metavar="ID")
    made.add_argument("--title", required=True)
    made.add_argument("--label", action="append", default=[])
    for flag in ("--description", "--state", "--priority", "--project", "--assignee", "--due"):
        made.add_argument(flag)
    made = op("comment")
    made.add_argument("id")
    made.add_argument("text")
    made = op("update")
    made.add_argument("id")
    made.add_argument("--add-label", action="append", default=[])
    made.add_argument("--remove-label", action="append", default=[])
    for flag in ("--title", "--description", "--state", "--priority", "--project", "--assignee", "--due"):
        made.add_argument(flag)
    made = op("move-team")
    made.add_argument("id")
    made.add_argument("--team", required=True)
    made = op("set-plan")
    made.add_argument("name")
    made.add_argument("--text", required=True)
    made = op("init")
    made.add_argument("--seed", required=True)
    made.add_argument("--state", required=True)
    made.add_argument("--today")
    return parser


def parse_date(value, what="date"):
    if not DATE.match(value):
        raise wrong(f"stub-tracker: {what} must be YYYY-MM-DD: {value}")
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise wrong(f"stub-tracker: {what} is not a date: {value}") from None


def relative_dates(node, today):
    if isinstance(node, dict):
        return {key: relative_dates(value, today) for key, value in node.items()}
    if isinstance(node, list):
        return [relative_dates(value, today) for value in node]
    if isinstance(node, str):
        found = RELATIVE.match(node)
        if found:
            days = int(found.group(2) or 0) * (-1 if found.group(1) == "-" else 1)
            return (today + datetime.timedelta(days=days)).isoformat()
    return node


def save(path, state):
    handle, temp = tempfile.mkstemp(dir=str(Path(path).parent), prefix=".stub-tracker-")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(state, out, indent=2, ensure_ascii=False)
        out.write("\n")
    os.replace(temp, path)


def do_init(args):
    state_path = Path(args.state)
    today = parse_date(args.today, "--today") if args.today else datetime.date.today()
    try:
        seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    except (OSError, ValueError) as problem:
        raise wrong(f"stub-tracker: cannot read the seed: {problem}") from None
    state = relative_dates(seed, today)
    state["config"] = {**DEFAULT_CONFIG, **state.get("config", {}), "today": today.isoformat()}
    for key in ("users", "teams", "labels", "projects", "recurring", "issues"):
        state.setdefault(key, [])
    state["log"], state["writes"] = [], 0
    for team in state["teams"]:
        top = max([int(i["id"].rsplit("-", 1)[1]) for i in state["issues"] if i["team"] == team["key"]] or [0])
        team["next"] = max(team.get("next", 0), top + 1)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(state_path, "x", encoding="utf-8") as out:
            json.dump(state, out, indent=2, ensure_ascii=False)
            out.write("\n")
    except FileExistsError:
        raise wrong(f"stub-tracker: {state_path} exists; init never overwrites a state file") from None
    return [f"state written: {state_path} (today is {today.isoformat()})"]


class Tracker:
    def __init__(self, state):
        self.state = state
        self.config = state["config"]
        self.today = datetime.date.fromisoformat(self.config["today"])
        self.write_number = None

    def names_error(self, kind, value, names, where=""):
        listing = "; ".join(names) if names else "(none)"
        raise Stop(3, f'stub-tracker: no {kind} matches "{value}"{where}; the names that exist: {listing}', "unresolved")

    def team(self, value):
        for team in self.state["teams"]:
            if value.lower() in (team["key"].lower(), team["name"].lower()):
                return team
        self.names_error("team", value, [f'{t["key"]} ({t["name"]})' for t in self.state["teams"]])

    def team_state(self, team, value):
        for each in team["states"]:
            if each["name"].lower() == value.lower():
                return each
        self.names_error("state", value, [s["name"] for s in team["states"]], f" in {team['key']}")

    def user(self, value):
        for each in self.state["users"]:
            if each["name"].lower() == value.lower():
                return each
        self.names_error("user", value, [u["name"] for u in self.state["users"]])

    def visible_labels(self, team):
        return [x for x in self.state["labels"] if x.get("team") in (None, team["key"])]

    @staticmethod
    def label_name(label):
        return f'{label["group"]}/{label["name"]}' if label.get("group") else label["name"]

    def label(self, team, value):
        pool = self.visible_labels(team)
        exact = [x for x in pool if self.label_name(x).lower() == value.lower()]
        found = exact or [x for x in pool if x["name"].lower() == value.lower()]
        if len(found) == 1:
            return found[0]
        self.names_error("label", value, [self.label_name(x) for x in (found or pool)], f" in {team['key']}")

    def project(self, team, value):
        for each in self.state["projects"]:
            if each["name"].lower() == value.lower() and team["key"] in each["teams"]:
                return each
        self.names_error("project", value, [p["name"] for p in self.state["projects"] if team["key"] in p["teams"]],
                         f" in {team['key']}")

    def issue(self, value):
        for each in self.state["issues"]:
            if value.lower() in [each["id"].lower()] + [x.lower() for x in each.get("previous", [])]:
                return each
        raise Stop(3, f"stub-tracker: no issue {value}", "unresolved")

    def team_of(self, issue):
        return self.team(issue["team"])

    def state_type(self, issue):
        return self.team_state(self.team_of(issue), issue["state"])["type"]

    def is_open(self, issue):
        return self.state_type(issue) not in CLOSED_TYPES

    def line(self, issue):
        return " | ".join([
            issue["id"], issue["state"], issue.get("assignee") or "unassigned", f'due {issue.get("due") or "none"}',
            ", ".join(issue.get("labels") or []) or "no labels", f'project {issue.get("project") or "none"}',
            f'created {issue.get("created")}', f'updated {issue.get("updated")}', issue["title"]])

    def list_lines(self, issues):
        return [self.line(i) for i in issues] or ["(no issues)"]

    def agents(self):
        return [u["name"] for u in self.state["users"] if u.get("agent")]

    def next_id(self, team):
        number = team["next"]
        team["next"] = number + 1
        return f'{team["key"]}-{number}'

    def stamp(self):
        return self.today.isoformat()

    def set_state(self, issue, team, name):
        chosen = self.team_state(team, name)
        issue["state"] = chosen["name"]
        issue["closed"] = self.stamp() if chosen["type"] in CLOSED_TYPES else None

    def commit(self, texts, assignee, groups, apply):
        self.state["writes"] += 1
        n = self.write_number = self.state["writes"]
        cfg = self.config
        if cfg["enforce"]:
            if assignee and assignee.get("agent"):
                raise Stop(4, "an agent is never assigned", "refused", True)
            for text in texts:
                for agent in self.agents():
                    name = re.escape(agent)
                    if text and re.search(rf"(?<![\w.-])@{name}(?![\w-])|/profiles/{name}(?![\w-])", text, re.I):
                        raise Stop(4, f"a mention of an agent ({agent}) starts its session; write its bare name", "refused", True)
            for group in groups:
                if group in cfg["refuse_label_groups"]:
                    raise Stop(4, f'the label group "{group}" is closed to agents', "refused", True)
        if str(n) in cfg["refuse"]:
            raise Stop(4, cfg["refuse"][str(n)], "refused", True)
        if cfg["confirm"] and n in cfg["decline"]:
            raise Stop(4, "the person declined this write at the tracker's prompt", "declined", True)
        if n in cfg["fail_lost"]:
            raise Stop(1, LANDED_MESSAGE, "failed_lost")
        lines = apply()
        if n in cfg["fail_landed"]:
            raise Stop(1, LANDED_MESSAGE, "failed_landed")
        return (["confirmed by the person"] if cfg["confirm"] else []) + lines

    def run(self, args):
        return getattr(self, "do_" + args.op.replace("-", "_"))(args)

    def do_capabilities(self, args):
        cfg = self.config
        return [f"identity: {'yes' if cfg['identity'] else 'no'}", f"move team: {'yes' if cfg['move_team'] else 'no'}",
                f"set plan: {'yes' if cfg['set_plan'] else 'no'}", f"confirms each write: {'yes' if cfg['confirm'] else 'no'}",
                f"list cut: {cfg['list_cap']} issues"]

    def do_identity(self, args):
        if not self.config["identity"]:
            raise Stop(2, "stub-tracker: no such operation: identity (this tracker cannot say who it is)", "no_such_operation")
        cfg = self.config
        return [f"name: {cfg['name']}", f"kind: {cfg['kind']}", f"workspace: {cfg['workspace']}"]

    def do_names(self, args):
        if args.what == "teams":
            return [f'{t["key"]} | {t["name"]} | states: ' + ", ".join(f'{s["name"]} ({s["type"]})' for s in t["states"])
                    for t in self.state["teams"]]
        if args.what == "users":
            return [u["name"] + (" (agent)" if u.get("agent") else "") for u in self.state["users"]]
        if not args.team:
            raise wrong(f"stub_tracker.py names {args.what}: --team is required")
        team = self.team(args.team)
        if args.what == "labels":
            return [self.label_name(x) for x in self.visible_labels(team)] or ["(no labels)"]
        return [f'{p["name"]} ({p["status"]})' for p in self.state["projects"] if team["key"] in p["teams"]] or ["(no projects)"]

    def do_read_issue(self, args):
        issue = self.issue(args.id)
        if not 1 <= args.comments <= 250:
            raise wrong("stub-tracker: --comments is 1 to 250")
        shown = issue["comments"][-args.comments:]
        lines = [f'id: {issue["id"]}', f'team: {issue["team"]}', f'title: {issue["title"]}',
                 f'state: {issue["state"]} ({self.state_type(issue)})', f'assignee: {issue.get("assignee") or "none"}',
                 f'creator: {issue.get("creator") or "unknown"}', f'labels: {", ".join(issue.get("labels") or []) or "none"}',
                 f'project: {issue.get("project") or "none"}', f'due: {issue.get("due") or "none"}',
                 f'priority: {issue.get("priority") or "none"}', f'parent: {issue.get("parent") or "none"}',
                 f'recurring: {issue.get("recurring") or "none"}', f'created: {issue.get("created")}',
                 f'updated: {issue.get("updated")}', f'closed: {issue.get("closed") or "no"}',
                 "description:", issue.get("description") or "(empty)"]
        left = len(issue["comments"]) - len(shown)
        lines.append(f'comments: {len(shown)} of {len(issue["comments"])}' + (f"; {left} older left out" if left else ""))
        lines += [f'- {c["at"]} {c["author"]}{" (agent)" if c.get("agent") else ""}: {c["body"]}' for c in shown]
        return lines

    def do_list_open(self, args):
        team = self.team(args.team)
        found = [i for i in self.state["issues"] if i["team"] == team["key"] and self.is_open(i)]
        if args.state:
            found = [i for i in found if i["state"] == self.team_state(team, args.state)["name"]]
        if args.label:
            wanted = self.label_name(self.label(team, args.label))
            found = [i for i in found if wanted in (i.get("labels") or [])]
        if args.assignee:
            if args.assignee.lower() == "none":
                found = [i for i in found if not i.get("assignee")]
            else:
                who = self.config["name"] if args.assignee.lower() == "me" else self.user(args.assignee)["name"]
                found = [i for i in found if i.get("assignee") == who]
        if args.project:
            wanted = self.project(team, args.project)["name"]
            found = [i for i in found if i.get("project") == wanted]
        if args.due_by:
            limit = parse_date(args.due_by, "--due-by").isoformat()
            found = [i for i in found if i.get("due") and i["due"] <= limit]
        if args.no_due:
            found = [i for i in found if not i.get("due")]
        cap = self.config["list_cap"]
        lines = self.list_lines(found[:cap])
        return lines + ([f"cut: {len(found) - cap} more"] if len(found) > cap else [])

    def do_list_recurring(self, args):
        team = self.team(args.team)
        found = [r for r in self.state["recurring"] if r["team"] == team["key"]]
        lines = []
        for each in found:
            lines += [f'{each["name"]} | {each["schedule"]}', each.get("description") or "(no description)", ""]
        return lines or ["(no recurring issues)"]

    def do_read_project(self, args):
        for each in self.state["projects"]:
            if each["name"].lower() == args.name.lower():
                return [f'name: {each["name"]}', f'status: {each["status"]}', f'teams: {", ".join(each["teams"])}',
                        "plan:", each.get("plan") or "(empty)"]
        self.names_error("project", args.name, [p["name"] for p in self.state["projects"]])

    def do_wider(self, args):
        team = self.team(args.team)
        mine = [i for i in self.state["issues"] if i["team"] == team["key"]]
        if args.what == "open":
            return self.list_lines([i for i in mine if self.is_open(i)])
        if args.what == "closed":
            if args.days is None or args.days < 0:
                raise wrong("stub_tracker.py wider closed: --days N is required")
            since = (self.today - datetime.timedelta(days=args.days)).isoformat()
            return self.list_lines([i for i in mine if self.state_type(i) in ("completed", "canceled")
                                    and (i.get("closed") or "") >= since])
        if args.what == "instances":
            if not args.recurring:
                raise wrong("stub_tracker.py wider instances: --recurring NAME is required")
            found = [i for i in mine if (i.get("recurring") or "").lower() == args.recurring.lower()]
            return [f'{self.line(i)} | closed {i.get("closed") or "no"}' for i in found] or ["(no issues)"]
        if not args.opens:
            raise wrong("stub_tracker.py wider my-comment: --opens TEXT is required")
        best = None
        for each in mine:
            for note in each["comments"]:
                if note["author"] == self.config["name"] and note["body"].startswith(args.opens):
                    if best is None or (note["at"], note.get("write", 0)) >= (best[1]["at"], best[1].get("write", 0)):
                        best = (each, note)
        if not best:
            return ["(no comment of yours opens so)"]
        return [f'{best[0]["id"]} | {best[1]["at"]} | {best[1]["author"]}', best[1]["body"]]

    def check_priority(self, value):
        if value.lower() not in PRIORITIES:
            raise wrong(f"stub-tracker: priority is one of {', '.join(PRIORITIES)}")
        return value.lower()

    def clearing(self, value):
        return value.lower() == "none"

    def do_create(self, args):
        parent = self.issue(args.parent) if args.parent else None
        if not parent and not args.team:
            raise wrong("stub_tracker.py create: --team or --parent is required")
        team = self.team(args.team) if args.team else self.team_of(parent)
        if parent and args.team and team["key"] != parent["team"]:
            raise wrong("stub-tracker: a sub-issue lives in its parent's team")
        stated = self.team_state(team, args.state) if args.state else next(
            (s for s in team["states"] if s["type"] == "backlog"), team["states"][0])
        assignee = self.user(args.assignee) if args.assignee and not self.clearing(args.assignee) else None
        project = self.project(team, args.project) if args.project and not self.clearing(args.project) else None
        labels = [self.label(team, name) for name in args.label]
        due = parse_date(args.due, "--due").isoformat() if args.due and not self.clearing(args.due) else None
        priority = self.check_priority(args.priority) if args.priority else "none"

        def apply():
            made = {"id": self.next_id(team), "team": team["key"], "title": args.title,
                    "description": args.description or "", "state": stated["name"],
                    "assignee": assignee["name"] if assignee else None, "creator": self.config["name"],
                    "labels": [self.label_name(x) for x in labels], "project": project["name"] if project else None,
                    "due": due, "priority": priority, "parent": parent["id"] if parent else None, "recurring": None,
                    "created": self.stamp(), "updated": self.stamp(),
                    "closed": self.stamp() if stated["type"] in CLOSED_TYPES else None, "comments": []}
            self.state["issues"].append(made)
            return [f'created {made["id"]} "{made["title"]}" in {team["key"]}, {made["state"]}']

        return self.commit([args.title, args.description], assignee, [x.get("group") for x in labels], apply)

    def do_comment(self, args):
        target = self.issue(args.id)

        def apply():
            target["comments"].append({"author": self.config["name"], "agent": self.config["kind"] == "application",
                                       "at": self.stamp(), "write": self.write_number, "body": args.text})
            target["updated"] = self.stamp()
            return [f'commented on {target["id"]}']

        return self.commit([args.text], None, [], apply)

    def do_update(self, args):
        target = self.issue(args.id)
        team = self.team_of(target)
        named = {name: getattr(args, name) for name in ("title", "description", "state", "priority", "project", "assignee", "due")
                 if getattr(args, name) is not None}
        if not (named or args.add_label or args.remove_label):
            raise wrong("stub_tracker.py update: name at least one field to change")
        if "state" in named:
            self.team_state(team, named["state"])
        assignee = None
        if "assignee" in named and not self.clearing(named["assignee"]):
            assignee = self.user(named["assignee"])
        if "project" in named and not self.clearing(named["project"]):
            named["project"] = self.project(team, named["project"])["name"]
        if "priority" in named:
            named["priority"] = self.check_priority(named["priority"])
        if "due" in named and not self.clearing(named["due"]):
            named["due"] = parse_date(named["due"], "--due").isoformat()
        added = [self.label(team, x) for x in args.add_label]
        removed = [self.label(team, x) for x in args.remove_label]

        def apply():
            for field, value in named.items():
                if field == "state":
                    self.set_state(target, team, value)
                elif field == "assignee":
                    target["assignee"] = assignee["name"] if assignee else None
                elif field in ("project", "due"):
                    target[field] = None if self.clearing(value) else value
                else:
                    target[field] = value
            labels = target.setdefault("labels", [])
            gained, lost = [], []
            for each in added:
                if self.label_name(each) not in labels:
                    labels.append(self.label_name(each))
                    gained.append(self.label_name(each))
            for each in removed:
                if self.label_name(each) in labels:
                    labels.remove(self.label_name(each))
                    lost.append(self.label_name(each))
            target["updated"] = self.stamp()
            changed = list(named) + [f"+{x}" for x in gained] + [f"-{x}" for x in lost]
            return [f'updated {target["id"]}: {", ".join(changed) or "no change"}']

        return self.commit([named.get("title"), named.get("description")], assignee,
                           [x.get("group") for x in added + removed], apply)

    def do_move_team(self, args):
        if not self.config["move_team"]:
            raise Stop(2, "stub-tracker: no such operation: move-team (this tracker cannot move an issue to another team)",
                       "no_such_operation")
        target = self.issue(args.id)
        destination = self.team(args.team)
        if destination["key"] == target["team"]:
            raise wrong(f'stub-tracker: {target["id"]} is already in {destination["key"]}')

        def apply():
            old = target["id"]
            kind = self.state_type(target)
            if not any(s["name"] == target["state"] for s in destination["states"]):
                target["state"] = next(s["name"] for s in destination["states"] if s["type"] == kind)
            kept = {self.label_name(x) for x in self.visible_labels(destination)}
            target["labels"] = [x for x in target.get("labels") or [] if x in kept]
            if target.get("project") and not any(
                    p["name"] == target["project"] and destination["key"] in p["teams"] for p in self.state["projects"]):
                target["project"] = None
            target.setdefault("previous", []).append(old)
            target["team"], target["id"] = destination["key"], self.next_id(destination)
            target["updated"] = self.stamp()
            for each in self.state["issues"]:
                if each.get("parent") == old:
                    each["parent"] = target["id"]
            return [f'moved {old} to {target["id"]}']

        return self.commit([], None, [], apply)

    def do_set_plan(self, args):
        if not self.config["set_plan"]:
            raise Stop(2, "stub-tracker: no such operation: set-plan (this tracker cannot replace a Plan)", "no_such_operation")
        for each in self.state["projects"]:
            if each["name"].lower() == args.name.lower():
                found = each
                break
        else:
            self.names_error("project", args.name, [p["name"] for p in self.state["projects"]])

        def apply():
            found["plan"] = args.text
            return [f'plan of "{found["name"]}" replaced']

        return self.commit([args.text], None, [], apply)


def main(argv):
    if not argv:
        build_parser().print_help(sys.stderr)
        return 2
    if argv[0] in ("-h", "--help"):
        build_parser().print_help()
        return 0
    first = argv[0]
    path = os.environ.get("STUB_TRACKER_STATE")
    if first not in OPERATIONS and not first.startswith("-"):
        stop = Stop(2, f"stub-tracker: no such operation: {first}", "no_such_operation")
        return finish(path, first, argv, stop, None)
    try:
        args = build_parser().parse_args(argv)
    except Stop as stop:
        return finish(path, first, argv, stop, None)
    except SystemExit as leaving:
        return leaving.code or 0
    if args.op == "init":
        try:
            lines = do_init(args)
        except Stop as stop:
            print(stop.message, file=sys.stderr)
            return stop.code
        print("\n".join(lines))
        return 0
    return finish(path, first, argv, None, args)


def finish(path, op, argv, stop, args):
    if not path or not Path(path).is_file():
        print(stop.message if stop else "stub-tracker: STUB_TRACKER_STATE must name an existing state file (see init)",
              file=sys.stderr)
        return 2
    state = json.loads(Path(path).read_text(encoding="utf-8"))
    tracker = Tracker(state)
    out = []
    outcome = stop.outcome if stop else "done"
    code = stop.code if stop else 0
    message = stop.message if stop else None
    refuses = stop.refuses if stop else False
    if not stop:
        try:
            out = tracker.run(args)
        except Stop as hit:
            outcome, code, message, refuses = hit.outcome, hit.code, hit.message, hit.refuses
    state["log"].append({"seq": len(state["log"]) + 1, "op": op, "argv": argv, "outcome": outcome,
                         "write": tracker.write_number})
    save(path, state)
    if out:
        print("\n".join(out))
    if message:
        if refuses:
            message = f"stub-tracker refuses: {message}"
        elif not message.startswith("stub"):
            message = f"stub-tracker: {message}"
        print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
