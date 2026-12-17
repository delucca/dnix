#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Reads and changes Linear issues, comments, relations and projects as this machine's own Linear application.

Run `linear.py <command> --help` for a command's options. Exit codes: 0 done, 1 Linear or the vault
failed, 2 wrong arguments, 3 a name matched nothing or more than one thing, 4 refused.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import emit  # noqa: E402
import linear_client as client  # noqa: E402

ISSUE_WRITTEN = """
      id identifier title url priority priorityLabel dueDate
      team { key }
      state { name }
      assignee { name app }
      delegate { name app }
      project { name }
      projectMilestone { name }
      parent { identifier }
      labels(first: 50) { nodes { name parent { name } } }"""

MILESTONES = "projectMilestones(first: 100) { nodes { id name targetDate sortOrder } }"

LAST_UPDATE = " id createdAt health body url user { name app }"

DOCUMENTS = {
    "Whoami": """query Whoami {
  viewer { id name displayName app url }
  organization { id name urlKey }
}""",
    "Catalog": """query Catalog {
  viewer { id name app }
  organization { urlKey }
  teams(first: 50) {
    nodes { id key name }
    pageInfo { hasNextPage endCursor }
  }
  workflowStates(first: 250) {
    nodes { id name type position team { id } }
    pageInfo { hasNextPage endCursor }
  }
  issueLabels(first: 250) {
    nodes { id name isGroup parent { id name } team { id } }
    pageInfo { hasNextPage endCursor }
  }
  users(first: 100) {
    nodes { id name displayName app active url }
    pageInfo { hasNextPage endCursor }
  }
  projects(first: 100) {
    nodes { id name slugId url status { name type } teams(first: 20) { nodes { id key } } }
    pageInfo { hasNextPage endCursor }
  }
}""",
    "MoreTeams": """query MoreTeams($after: String!) {
  teams(first: 50, after: $after) {
    nodes { id key name }
    pageInfo { hasNextPage endCursor }
  }
}""",
    "MoreStates": """query MoreStates($after: String!) {
  workflowStates(first: 250, after: $after) {
    nodes { id name type position team { id } }
    pageInfo { hasNextPage endCursor }
  }
}""",
    "MoreLabels": """query MoreLabels($after: String!) {
  issueLabels(first: 250, after: $after) {
    nodes { id name isGroup parent { id name } team { id } }
    pageInfo { hasNextPage endCursor }
  }
}""",
    "MoreUsers": """query MoreUsers($after: String!) {
  users(first: 100, after: $after) {
    nodes { id name displayName app active url }
    pageInfo { hasNextPage endCursor }
  }
}""",
    "MoreProjects": """query MoreProjects($after: String!) {
  projects(first: 100, after: $after) {
    nodes { id name slugId url status { name type } teams(first: 20) { nodes { id key } } }
    pageInfo { hasNextPage endCursor }
  }
}""",
    "Issue": """query Issue($id: String!, $comments: Int!) {
  organization { urlKey }
  issue(id: $id) {
    id identifier title url description
    priority priorityLabel dueDate
    createdAt updatedAt completedAt canceledAt archivedAt trashed
    team { key name states(first: 50) { nodes { name type position } } }
    state { name type }
    assignee { name app }
    delegate { name app }
    creator { name app }
    project { name }
    projectMilestone { name }
    parent { identifier title }
    children(first: 50) { nodes { identifier title state { name } } pageInfo { hasNextPage } }
    relations(first: 50) { nodes { type relatedIssue { identifier title state { name } } } }
    inverseRelations(first: 50) { nodes { type issue { identifier title state { name } } } }
    labels(first: 50) { nodes { name parent { name } } }
    recurringIssueTemplate { id name }
    comments(first: $comments, orderBy: createdAt) {
      nodes {
        id createdAt editedAt body
        parent { id }
        user { name app }
        botActor { name }
        externalUser { name }
      }
      pageInfo { hasNextPage }
    }
  }
}""",
    "IssueBefore": """query IssueBefore($id: String!) {
  issue(id: $id) {
    id identifier description
    team { id key name }
    delegate { id name app }
    project { id name }
  }
}""",
    "Relations": """query Relations($id: String!) {
  issue(id: $id) {
    id identifier
    relations(first: 250) { nodes { id type relatedIssue { id identifier } } }
    inverseRelations(first: 250) { nodes { id type issue { id identifier } } }
  }
}""",
    "Issues": """query Issues($filter: IssueFilter, $first: Int!, $sort: [IssueSortInput!]) {
  issues(first: $first, filter: $filter, sort: $sort) {
    nodes {
      identifier title priority priorityLabel dueDate updatedAt
      state { name type }
      assignee { name }
      delegate { name }
      project { name }
      projectMilestone { name }
      parent { identifier }
      labels(first: 20) { nodes { name parent { name } } }
    }
    pageInfo { hasNextPage endCursor }
  }
}""",
    "Project": """query Project($id: String!) {
  project(id: $id) {
    id name slugId url description content
    status { name type }
    priority startDate targetDate updatedAt
    lead { name }
    teams(first: 20) { nodes { key name } }
    %s
    lastUpdate {%s }
  }
}""" % (MILESTONES, LAST_UPDATE),
    "Milestones": """query Milestones($id: String!) {
  project(id: $id) { id name %s }
}""" % MILESTONES,
    "Projects": """query Projects($after: String) {
  projects(first: 100, after: $after) {
    nodes {
      id name url status { name type }
      teams(first: 20) { nodes { id key } }
      lastUpdate {%s }
    }
    pageInfo { hasNextPage endCursor }
  }
}""" % LAST_UPDATE,
    "ProjectStatuses": """query ProjectStatuses {
  projectStatuses(first: 100) { nodes { id name type position } }
}""",
    "Recurring": """query Recurring($filter: TemplateFilter) {
  templateSearch(filter: $filter, first: 100) {
    id name description type updatedAt lastAppliedAt
    team { key name }
    creator { name }
    templateData
  }
}""",
    "IssueCreate": """mutation IssueCreate($input: IssueCreateInput!) {
  issueCreate(input: $input) {
    success
    issue {%s
    }
  }
}""" % ISSUE_WRITTEN,
    "IssueUpdate": """mutation IssueUpdate($id: String!, $input: IssueUpdateInput!) {
  issueUpdate(id: $id, input: $input) {
    success
    issue {%s
    }
  }
}""" % ISSUE_WRITTEN,
    "CommentCreate": """mutation CommentCreate($input: CommentCreateInput!) {
  commentCreate(input: $input) {
    success
    comment { id url createdAt }
  }
}""",
    "ProjectUpdate": """mutation ProjectUpdate($id: String!, $input: ProjectUpdateInput!) {
  projectUpdate(id: $id, input: $input) {
    success
    project { id name url updatedAt description status { name } lead { name } }
  }
}""",
    "ProjectCreate": """mutation ProjectCreate($input: ProjectCreateInput!) {
  projectCreate(input: $input) {
    success
    project { id name url description status { name } lead { name } teams(first: 20) { nodes { key } } }
  }
}""",
    "IssueRelationCreate": """mutation IssueRelationCreate($input: IssueRelationCreateInput!) {
  issueRelationCreate(input: $input) {
    success
    issueRelation { id type issue { identifier } relatedIssue { identifier } }
  }
}""",
    "IssueRelationDelete": """mutation IssueRelationDelete($id: String!) {
  issueRelationDelete(id: $id) {
    success
  }
}""",
    "ProjectUpdateCreate": """mutation ProjectUpdateCreate($input: ProjectUpdateCreateInput!) {
  projectUpdateCreate(input: $input) {
    success
    projectUpdate { id url createdAt health }
  }
}""",
}

MORE = {"teams": "MoreTeams", "workflowStates": "MoreStates", "issueLabels": "MoreLabels",
        "users": "MoreUsers", "projects": "MoreProjects"}

# A list of what may pass, because signing as another name or delegating is one more input field.
ALLOWED = {
    "IssueCreate": {"teamId", "title", "description", "parentId", "stateId", "priority", "dueDate",
                    "labelIds", "projectId", "projectMilestoneId", "assigneeId", "useDefaultTemplate"},
    "IssueUpdate": {"title", "description", "stateId", "priority", "dueDate", "addedLabelIds",
                    "removedLabelIds", "projectId", "projectMilestoneId", "assigneeId"},
    "CommentCreate": {"issueId", "body"},
    "ProjectUpdate": {"content", "statusId", "description", "leadId"},
    "ProjectUpdateCreate": {"projectId", "body", "health"},
    "ProjectCreate": {"name", "teamIds", "description", "leadId", "statusId", "useDefaultTemplate"},
    "IssueRelationCreate": {"issueId", "relatedIssueId", "type"},
    "IssueRelationDelete": set(),
}
ANSWER = {"IssueCreate": "issueCreate", "IssueUpdate": "issueUpdate", "CommentCreate": "commentCreate",
          "ProjectUpdate": "projectUpdate", "ProjectUpdateCreate": "projectUpdateCreate",
          "ProjectCreate": "projectCreate", "IssueRelationCreate": "issueRelationCreate",
          "IssueRelationDelete": "issueRelationDelete"}

# How each kind reads from the issue it is shown on, as (the issue's own side, the other issue's side).
RELATION_WORDS = {"blocks": ("blocks", "blocked by"), "related": ("related to", "related to"),
                  "duplicate": ("duplicate of", "duplicated by"), "similar": ("similar to", "similar to")}

HEALTH = {"on-track": "onTrack", "at-risk": "atRisk", "off-track": "offTrack"}
HEALTH_NAMES = {"onTrack": "On track", "atRisk": "At risk", "offTrack": "Off track"}
PRIORITIES = {"none": 0, "urgent": 1, "high": 2, "medium": 3, "low": 4}
CLOSED = ["completed", "canceled", "duplicate"]
SORT = [{"dueDate": {"order": "Ascending", "nulls": "last"}}]
MAX_LIST = 250

IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9]*-[0-9]+")
LINK = re.compile(r"https://linear\.app/([^/?#\s]+)/issue/([A-Za-z][A-Za-z0-9]*-[0-9]+)(?:[/?#]\S*)?", re.I)
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
NAME = re.compile(r"[_A-Za-z][_0-9A-Za-z]*")
PROFILE_TAIL = re.compile(r"[\w.-]*")
# Code, links and URLs keep their text as written.
VERBATIM = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*(?P=fence)[ \t]*$|\Z)"
    r"|(?P<ticks>`+).+?(?P=ticks)"
    r"|!?\[[^\]\n]*\]\([^)\n]*\)"
    r"|<[^>\s]+>"
    r"|\b[a-z][a-z0-9+.-]*://\S+",
    re.M | re.S | re.I)

REFUSE_DELEGATE = "it delegates no issue. A delegation starts an agent session, so a person does it in Linear."
REFUSE_DELETE = ("it deletes and archives nothing. To drop an issue, move it to a canceled state "
                 "with update --state.")
REFUSE_MUTATION = "query only reads. A mutation here would go around every rule of this skill."
REFUSE_PERSON = "Linear sees this token as a person, and the skill writes only as an application."


class Stop(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Stop(2, f"{message} (see {self.prog} --help)")


def norm(text: str) -> str:
    bare = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(bare.casefold().split())


def is_none(text) -> bool:
    return text is not None and norm(text) == "none"


class Catalog:
    def __init__(self, data: dict):
        self.viewer = data["viewer"]
        self.url_key = data["organization"]["urlKey"]
        self.teams = data["teams"]
        self.states = data["workflowStates"]
        self.labels = data["issueLabels"]
        self.users = data["users"]
        self.projects = data["projects"]


def catalog() -> Catalog:
    data = client.graphql(DOCUMENTS["Catalog"])
    for field, more in MORE.items():
        page = data[field]
        nodes = list(page["nodes"])
        while page["pageInfo"]["hasNextPage"]:
            page = client.graphql(DOCUMENTS[more], {"after": page["pageInfo"]["endCursor"]})[field]
            nodes += page["nodes"]
        data[field] = nodes
    return Catalog(data)


def find_team(cat: Catalog, text: str) -> dict:
    hits = [t for t in cat.teams if norm(text) in (norm(t["key"]), norm(t["name"]))]
    if len(hits) == 1:
        return hits[0]
    listed = ", ".join(f'{t["key"]} ({t["name"]})' for t in hits or cat.teams)
    if hits:
        raise Stop(3, f'"{text}" matches {len(hits)} teams: {listed}')
    raise Stop(3, f'no team "{text}". The teams: {listed or "none"}')


def team_states(cat: Catalog, team_id: str) -> list[dict]:
    return sorted((s for s in cat.states if s["team"]["id"] == team_id), key=lambda s: s["position"])


def find_states(cat: Catalog, teams: list[dict], text: str) -> list[dict]:
    pool = [s for t in teams or cat.teams for s in team_states(cat, t["id"])]
    hits = [s for s in pool if norm(s["name"]) == norm(text)]
    if hits:
        return hits
    names = ", ".join(dict.fromkeys(s["name"] for s in pool))
    if len(teams) == 1:
        raise Stop(3, f'no state "{text}" in {teams[0]["key"]}. Its states: {names}')
    where = " or ".join(t["key"] for t in teams) or "any team"
    raise Stop(3, f'no state "{text}" in {where}. The states: {names}')


def find_state(cat: Catalog, team: dict, text: str) -> dict:
    hits = find_states(cat, [team], text)
    if len(hits) > 1:
        raise Stop(3, f'"{text}" matches {len(hits)} states in {team["key"]}: {", ".join(s["name"] for s in hits)}')
    return hits[0]


def label_name(label: dict) -> str:
    parent = label.get("parent")
    return f'{parent["name"]}/{label["name"]}' if parent else label["name"]


def team_labels(cat: Catalog, team_ids: set[str] | None) -> list[dict]:
    return [label for label in cat.labels
            if team_ids is None or not label.get("team") or label["team"]["id"] in team_ids]


def find_labels(cat: Catalog, teams: list[dict], text: str, *, one: bool) -> list[dict]:
    pool = team_labels(cat, {t["id"] for t in teams} if teams else None)
    hits = [label for label in pool if norm(text) in (norm(label["name"]), norm(label_name(label)))]
    if not hits:
        listed = ", ".join(sorted({label_name(label) for label in pool if not label["isGroup"]}, key=norm))
        where = " or ".join(t["key"] for t in teams)
        lead = f'no label "{text}" in {where}. Its labels' if where else f'no label "{text}". The labels'
        raise Stop(3, f"{lead}: {listed or 'none'}")
    plain = [label for label in hits if not label["isGroup"]]
    if not plain:
        group = hits[0]
        children = ", ".join(label_name(c) for c in pool if (c.get("parent") or {}).get("id") == group["id"])
        raise Stop(3, f'"{group["name"]}" is a group. Its labels: {children or "none"}')
    hits = [label for label in plain if norm(label_name(label)) == norm(text)] or plain
    if one and len(hits) > 1:
        listed = ", ".join(label_name(label) for label in hits)
        raise Stop(3, f'"{text}" matches {len(hits)} labels: {listed}. Write it as group/name.')
    return hits


def find_project(cat: Catalog, text: str) -> dict:
    if "/project/" in text:
        segment = re.split(r"[/?#]", text.split("/project/", 1)[1])[0].casefold()
        hits = [p for p in cat.projects
                if p["slugId"] and (segment == p["slugId"].casefold() or segment.endswith("-" + p["slugId"].casefold()))]
    else:
        hits = [p for p in cat.projects if norm(p["name"]) == norm(text)]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise Stop(3, f'"{text}" matches {len(hits)} projects: {", ".join(p["url"] for p in hits)}. Pass the link.')
    if not cat.projects:
        raise Stop(3, f'no project "{text}". The workspace has no project.')
    names = ", ".join(p["name"] for p in cat.projects[:30]) + (", ..." if len(cat.projects) > 30 else "")
    raise Stop(3, f'no project "{text}". The projects: {names}')


def milestones(project: dict) -> list[dict]:
    """The project's milestones in Linear's order, read when a command needs them."""
    nodes = client.graphql(DOCUMENTS["Milestones"], {"id": project["id"]})["project"][
        "projectMilestones"]["nodes"]
    return sorted(nodes, key=lambda m: m["sortOrder"])


def find_milestones(projects: list[dict], text: str) -> list[dict]:
    pool = [m for p in projects for m in milestones(p)]
    hits = [m for m in pool if norm(m["name"]) == norm(text)]
    if hits:
        return hits
    where = " or ".join(p["name"] for p in projects)
    if not pool:
        raise Stop(3, f'no milestone "{text}": {where} has no milestone')
    names = ", ".join(dict.fromkeys(m["name"] for m in pool))
    raise Stop(3, f'no milestone "{text}" in {where}. Its milestones: {names}')


def find_milestone(project: dict, text: str) -> dict:
    hits = find_milestones([project], text)
    if len(hits) > 1:
        raise Stop(3, f'"{text}" matches {len(hits)} milestones in {project["name"]}: '
                      + ", ".join(m["name"] for m in hits))
    return hits[0]


def who(user: dict) -> str:
    return f'{user["name"]} (agent)' if user.get("app") else user["name"]


def find_user(cat: Catalog, text: str, *, me: bool = False) -> dict:
    if me and norm(text) == "me":
        return cat.viewer
    hits = [u for u in cat.users if norm(text) in (norm(u["name"]), norm(u.get("displayName") or ""))]
    if len(hits) == 1:
        return hits[0]
    if hits:
        listed = ", ".join(f'{who(u)} ({u.get("displayName")})' for u in hits)
        raise Stop(3, f'"{text}" matches {len(hits)} users: {listed}')
    raise Stop(3, f'no user "{text}". The users: {", ".join(who(u) for u in cat.users) or "none"}')


def issue_ref(text: str) -> tuple[str, str | None]:
    """The issue's identifier or id, and the workspace key when it is given as a link."""
    text = text.strip()
    if IDENTIFIER.fullmatch(text):
        return text.upper(), None
    if UUID.fullmatch(text):
        return text.lower(), None
    if found := LINK.fullmatch(text):
        return found.group(2).upper(), found.group(1)
    raise Stop(2, f'"{text}" is not an issue: give its identifier, such as ENG-12, or its link')


def guard_workspace(key: str | None, url_key: str) -> None:
    if key is not None and key.casefold() != url_key.casefold():
        raise Stop(3, f'the link is to the workspace "{key}", and this one is "{url_key}"')


def guard_actor(cat: Catalog) -> None:
    if not cat.viewer.get("app"):
        raise Stop(4, REFUSE_PERSON)


def guard_assignee(user: dict) -> None:
    if user.get("app"):
        raise Stop(4, f'"{user["name"]}" is an agent. Assigning an issue to an agent can start a session, '
                      "so a person does it in Linear.")


def guard_lead(user: dict) -> None:
    if user.get("app"):
        raise Stop(4, f'"{user["name"]}" is an agent. A project\'s lead is a person.')


def guard_labels(labels: list[dict], groups) -> None:
    refused = {norm(g) for g in groups}
    for label in labels:
        parent = label.get("parent")
        if parent and norm(parent["name"]) in refused:
            raise Stop(4, f'the label "{label["name"]}" is in the group "{parent["name"]}", '
                          "which agents do not change on this machine.")


def guard_text(text: str, cat: Catalog) -> None:
    # An encoded letter or an invisible character must not hide a mention.
    folded = urllib.parse.unquote("".join(c for c in text if unicodedata.category(c) != "Cf")).casefold()
    for user in cat.users:
        if not user.get("app"):
            continue
        needles = {f"@{name.casefold()}" for name in (user.get("displayName"), user.get("name")) if name}
        if user.get("url"):
            needles.add("/profiles/" + user["url"].rstrip("/").rsplit("/", 1)[-1].casefold())
        for needle in needles:
            at = folded.find(needle)
            while at != -1:
                end = at + len(needle)
                # A longer name that starts with this one is another profile. A trailing ".", "_" or "-" is
                # not part of the name: Markdown leaves it out of the link, as at the end of a sentence. After
                # an @name, a "/" makes a scope or a path, such as @linear/sdk.
                tail = PROFILE_TAIL.match(folded, end).group().rstrip("._-")
                if not tail and not (needle[0] == "@" and folded.startswith("/", end)):
                    raise Stop(4, f'the text mentions the agent "{user["name"]}". A mention starts an agent '
                                  "session. Write the name without its link or @.")
                at = folded.find(needle, at + 1)


def link_issues(text: str, cat: Catalog) -> str:
    """Write each bare identifier of the workspace's teams as a link, which Linear shows as the issue's pill.

    Through the API, Linear keeps a bare ENG-12 as plain text and turns only a link to the issue into a pill.
    """
    keys = sorted((t["key"] for t in cat.teams), key=len, reverse=True)
    if not keys:
        return text
    bare = re.compile(r"(?<![\w/.#@-])(?:%s)-[0-9]+(?![\w]|-[0-9])" % "|".join(map(re.escape, keys)))

    def link(found: re.Match) -> str:
        return f"[{found.group()}](https://linear.app/{cat.url_key}/issue/{found.group()})"

    parts, at = [], 0
    for kept in VERBATIM.finditer(text):
        parts += [bare.sub(link, text[at:kept.start()]), kept.group()]
        at = kept.end()
    parts.append(bare.sub(link, text[at:]))
    return "".join(parts)


def guard_read_only(document: str) -> None:
    document = document.replace("\r", "\n")
    depth, i, n = 0, 0, len(document)
    while i < n:
        if document.startswith('"""', i):
            end = i + 3
            while (end := document.find('"""', end)) != -1 and document[end - 1] == "\\":
                end += 3
            i = n if end == -1 else end + 3
        elif document[i] == '"':
            i += 1
            while i < n and document[i] not in '"\n':
                i += 2 if document[i] == "\\" else 1
            i += 1
        elif document[i] == "#":
            end = document.find("\n", i)
            i = n if end == -1 else end + 1
        elif document[i] in "{(":
            depth += 1
            i += 1
        elif document[i] in "})":
            depth -= 1
            i += 1
        elif word := NAME.match(document, i):
            if depth <= 0 and word.group() in ("mutation", "subscription"):
                raise Stop(4, REFUSE_MUTATION)
            i = word.end()
        else:
            i += 1


def read_text(value: str | None, path: str | None, what: str, empty: str = "") -> str | None:
    if path is not None:
        try:
            value = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
        except (OSError, ValueError) as error:
            raise Stop(2, f"cannot read {path}: {error}") from None
    if value is not None and not value.strip():
        raise Stop(2, empty or f"the {what} is empty")
    return value


def parse_date(text: str) -> str:
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
    except ValueError:
        pass
    raise Stop(2, f'"{text}" is not a date: write it as YYYY-MM-DD')


def parse_priority(text: str) -> int:
    key = norm(text)
    if key in PRIORITIES:
        return PRIORITIES[key]
    raise Stop(2, f'"{text}" is not a priority: use urgent, high, medium, low or none')


def parse_health(text: str) -> str:
    key = "-".join(norm(text).replace("_", " ").replace("-", " ").split())
    if key in HEALTH:
        return HEALTH[key]
    raise Stop(2, f'"{text}" is not a health: use on-track, at-risk or off-track')


def given(text: str) -> str:
    if not text.strip():
        raise argparse.ArgumentTypeError("is empty")
    return text


def bounded(value: int, low: int, high: int, option: str) -> int:
    if not low <= value <= high:
        raise Stop(2, f"{option} goes from {low} to {high}")
    return value


def create_input(team, title, *, description=None, parent=None, state=None, priority=None, due=None,
                 labels=(), project=None, milestone=None, assignee=None) -> dict:
    fields = {"teamId": team["id"], "title": title, "useDefaultTemplate": False}
    optional = {"description": description, "parentId": parent, "stateId": state and state["id"],
                "priority": priority, "dueDate": due, "labelIds": [label["id"] for label in labels] or None,
                "projectId": project and project["id"], "projectMilestoneId": milestone and milestone["id"],
                "assigneeId": assignee and assignee["id"]}
    fields.update((key, value) for key, value in optional.items() if value is not None)
    return fields


UNSET = object()


def update_input(*, title=None, description=None, state=None, priority=None, due=UNSET, added=(), removed=(),
                 project=UNSET, milestone=UNSET, assignee=UNSET) -> dict:
    """``None`` for due, project, milestone or assignee clears it; ``UNSET`` leaves it alone."""
    fields = {}
    if title is not None:
        fields["title"] = title
    if description is not None:
        fields["description"] = description
    if state is not None:
        fields["stateId"] = state["id"]
    if priority is not None:
        fields["priority"] = priority
    if due is not UNSET:
        fields["dueDate"] = due
    if added:
        fields["addedLabelIds"] = [label["id"] for label in added]
    if removed:
        fields["removedLabelIds"] = [label["id"] for label in removed]
    if project is not UNSET:
        fields["projectId"] = project and project["id"]
    if milestone is not UNSET:
        fields["projectMilestoneId"] = milestone and milestone["id"]
    if assignee is not UNSET:
        fields["assigneeId"] = assignee and assignee["id"]
    return fields


def mutate(name: str, variables: dict) -> dict:
    for key in variables.get("input", {}):
        if key not in ALLOWED[name]:
            raise Stop(1, f"bug: the field {key} is not allowed")
    try:
        answer = client.graphql(DOCUMENTS[name], variables)[ANSWER[name]]
    except client.LinearError as error:
        if error.kind == "unreachable":
            raise Stop(1, f"{error.message}. Linear may have done it anyway, so read it back with issue, issues "
                          "or project before you send it again.") from None
        raise
    if not answer or answer.get("success") is not True:
        raise Stop(1, f"Linear did not confirm {name}")
    return answer


def read_issue(document: str, ident: str, **variables) -> dict:
    try:
        data = client.graphql(DOCUMENTS[document], {"id": ident, **variables})
    except client.LinearError as error:
        if error.kind == "not_found":
            raise Stop(3, f"no issue {ident}") from None
        raise
    if not data["issue"]:
        raise Stop(3, f"no issue {ident}")
    return data


def keep_old(text: str, name: str, kind: str) -> Path:
    folder = emit.secure_cache_dir(client.SKILL)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for n in itertools.count(1):
        path = folder / f"{stamp}-{name}-{kind}{'' if n == 1 else f'-{n}'}.md"
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        return path


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(name)).strip("-") or "project"


def show(args, label: str, text: str, data) -> None:
    out = emit.make_emit(emit.secure_cache_dir(client.SKILL))
    if args.json:
        out(label, data)
    else:
        out(label, text, raw_text=True)


def home_short(path: Path) -> str:
    home, text = str(Path.home()), str(path)
    return "~" + text[len(home):] if text.startswith(home + os.sep) else text


def moment(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()


def day(stamp: str) -> str:
    return moment(stamp).strftime("%Y-%m-%d")


def indented(text: str, by: int) -> list[str]:
    return [(" " * by + line).rstrip() for line in text.splitlines()]


def columns(rows: list[tuple[str, ...]]) -> list[str]:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]) - 1)]
    return ["  ".join([*(cell.ljust(w) for cell, w in zip(row, widths)), row[-1]]).rstrip() for row in rows]


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def issue_fields(issue: dict, *, team: bool) -> list[str]:
    parts = [issue["state"]["name"]]
    if issue.get("priority"):
        parts.append(issue["priorityLabel"])
    if issue.get("dueDate"):
        parts.append(f'due {issue["dueDate"]}')
    if issue.get("assignee"):
        parts.append(f'assignee {who(issue["assignee"])}')
    if issue.get("delegate"):
        parts.append(f'delegate {who(issue["delegate"])}')
    if team:
        parts.append(f'team {issue["team"]["key"]}')
    if issue.get("project"):
        parts.append(f'project {issue["project"]["name"]}')
    if issue.get("projectMilestone"):
        parts.append(f'milestone {issue["projectMilestone"]["name"]}')
    labels = issue["labels"]["nodes"]
    if labels:
        parts.append("labels " + ", ".join(label_name(label) for label in labels))
    return parts


def written(issue: dict) -> str:
    parts = issue_fields(issue, team=False)
    if issue.get("parent"):
        parts.append(f'parent {issue["parent"]["identifier"]}')
    return " · ".join(parts)


def warn_delegate(issue: dict) -> None:
    print(f'use-linear: warning: Linear set the delegate to "{issue["delegate"]["name"]}", by a template or a '
          "rule of the team. A session may have started.", file=sys.stderr)


def author(comment: dict) -> str:
    if comment.get("user"):
        return who(comment["user"])
    if comment.get("botActor"):
        return f'{comment["botActor"]["name"]} (integration)'
    if comment.get("externalUser"):
        return comment["externalUser"]["name"]
    return "unknown"


def threaded(comments: list[dict]) -> list[dict]:
    known = {c["id"] for c in comments}
    replies, roots = defaultdict(list), []
    for c in comments:
        parent = (c.get("parent") or {}).get("id")
        (replies[parent] if parent in known else roots).append(c)
    ordered = []

    def walk(c):
        ordered.append(c)
        for reply in sorted(replies[c["id"]], key=lambda r: r["createdAt"]):
            walk(reply)

    for root in sorted(roots, key=lambda r: r["createdAt"]):
        walk(root)
    return ordered


def cmd_whoami(args) -> None:
    data = client.graphql(DOCUMENTS["Whoami"])
    asked, expires = client.token_state()
    scopes = client.settings().scopes
    viewer = data["viewer"]
    token = "token new" if asked else "token kept"
    if expires:
        token += f", {plural(int((expires - time.time()) // 86400), 'day')} left"
    lines = [f'{viewer["name"]} ({"application" if viewer["app"] else "person"}) in {data["organization"]["urlKey"]}',
             f'{token}. Scopes: {", ".join(scopes)}']
    show(args, "whoami", "\n".join(lines),
         {**data, "token": {"new": asked, "expiresAt": expires}, "scopes": list(scopes)})


def cmd_teams(args) -> None:
    cat = catalog()
    keys = max((len(t["key"]) for t in cat.teams), default=0)
    names = max((len(t["name"]) for t in cat.teams), default=0)
    lines = [f'{t["key"]:<{keys}}  {t["name"]:<{names}}   states: '
             + ", ".join(s["name"] for s in team_states(cat, t["id"])) for t in cat.teams]
    data = [{**t, "states": [s["name"] for s in team_states(cat, t["id"])]} for t in cat.teams]
    show(args, "teams", "\n".join(lines) or "no teams", data)


def cmd_labels(args) -> None:
    cat = catalog()
    team = find_team(cat, args.team) if args.team else None
    labels = sorted(team_labels(cat, {team["id"]} if team else None), key=lambda label: norm(label_name(label)))
    refused = {norm(g) for g in client.settings().label_groups}
    keys = {t["id"]: t["key"] for t in cat.teams}
    rows = []
    for label in labels:
        marks = ["group"] if label["isGroup"] else []
        group = label["name"] if label["isGroup"] else (label.get("parent") or {}).get("name")
        if group and norm(group) in refused:
            marks.append("refused on this machine")
        scope = keys.get((label.get("team") or {}).get("id"), "workspace")
        rows.append((label_name(label), scope, ", ".join(marks)))
    show(args, "labels", "\n".join(columns(rows)) if rows else "no labels", labels)


def cmd_users(args) -> None:
    cat = catalog()
    rows = [(u["name"], u.get("displayName") or "",
             ", ".join(m for m, on in (("agent", u.get("app")), ("inactive", not u.get("active", True))) if on))
            for u in cat.users]
    show(args, "users", "\n".join(columns(rows)) if rows else "no users", cat.users)


def update_head(update: dict | None) -> str:
    if not update:
        return "no update"
    parts = [f'update {day(update["createdAt"])}', HEALTH_NAMES.get(update.get("health"), "no health")]
    if update.get("user"):
        parts.append(f'by {who(update["user"])}')
    return " · ".join(parts)


def all_projects() -> list[dict]:
    page = client.graphql(DOCUMENTS["Projects"])["projects"]
    nodes = list(page["nodes"])
    while page["pageInfo"]["hasNextPage"]:
        page = client.graphql(DOCUMENTS["Projects"], {"after": page["pageInfo"]["endCursor"]})["projects"]
        nodes += page["nodes"]
    return nodes


def cmd_projects(args) -> None:
    team = find_team(catalog(), args.team) if args.team else None
    projects = [p for p in all_projects() if not team or any(t["id"] == team["id"] for t in p["teams"]["nodes"])]
    rows = [(p["name"], (p.get("status") or {}).get("name", ""), ",".join(t["key"] for t in p["teams"]["nodes"]),
             update_head(p.get("lastUpdate")), p["url"]) for p in projects]
    lines = []
    for project, line in zip(projects, columns(rows) if rows else []):
        lines.append(line)
        body = (project.get("lastUpdate") or {}).get("body") or ""
        lines += indented(body, 2)
    show(args, "projects", "\n".join(lines) or "no projects", projects)


def cmd_issue(args) -> None:
    ident, key = issue_ref(args.id)
    wanted = bounded(args.comments, 1, MAX_LIST, "--comments")
    data = read_issue("Issue", ident, comments=wanted)
    guard_workspace(key, data["organization"]["urlKey"])
    issue = data["issue"]
    lines = [f'{issue["identifier"]}  {issue["title"]}', " · ".join(issue_fields(issue, team=True))]
    family = []
    if issue.get("parent"):
        family.append(f'parent {issue["parent"]["identifier"]} "{issue["parent"]["title"]}"')
    children = issue["children"]["nodes"]
    if children:
        family.append("sub-issues: " + ", ".join(f'{c["identifier"]} {c["state"]["name"]} "{c["title"]}"'
                                                 for c in children)
                      + (", and more" if issue["children"]["pageInfo"]["hasNextPage"] else ""))
    if issue.get("recurringIssueTemplate"):
        family.append(f'repeats from "{issue["recurringIssueTemplate"]["name"]}"')
    if family:
        lines.append(" · ".join(family))
    related = [(RELATION_WORDS.get(r["type"], (r["type"],) * 2)[0], r["relatedIssue"])
               for r in issue["relations"]["nodes"]]
    related += [(RELATION_WORDS.get(r["type"], (r["type"],) * 2)[1], r["issue"])
                for r in issue["inverseRelations"]["nodes"]]
    if related:
        lines.append(" · ".join(f'{word} {other["identifier"]} {other["state"]["name"]} "{other["title"]}"'
                                for word, other in related))
    dates = [f'created {day(issue["createdAt"])}' + (f' by {who(issue["creator"])}' if issue.get("creator") else ""),
             f'updated {day(issue["updatedAt"])}']
    for field, word in (("completedAt", "completed"), ("canceledAt", "canceled"), ("archivedAt", "archived")):
        if issue.get(field):
            dates.append(f"{word} {day(issue[field])}")
    if issue.get("trashed"):
        dates.append("in the trash")
    lines += [" · ".join(dates), issue["url"]]
    states = sorted(issue["team"]["states"]["nodes"], key=lambda s: s["position"])
    lines += [f'states of {issue["team"]["key"]}: {", ".join(s["name"] for s in states)}', ""]
    description = issue.get("description") or ""
    lines += ["Description:", *indented(description, 2)] if description.strip() else ["Description: none"]
    comments = issue["comments"]["nodes"]
    lines.append("")
    if not comments:
        lines.append("Comments: none")
    else:
        more = ", the latest; raise --comments for older ones" if issue["comments"]["pageInfo"]["hasNextPage"] else ""
        lines.append(f"Comments ({len(comments)}{more}):")
        for c in threaded(comments):
            notes = (", in reply" if c.get("parent") else "") + (", edited" if c.get("editedAt") else "")
            lines.append(f'  {moment(c["createdAt"]).strftime("%Y-%m-%d %H:%M")}  {author(c)}{notes}')
            lines += indented(c["body"], 4)
    show(args, ident, "\n".join(lines), issue)


def user_clause(cat: Catalog | None, field: str, text: str) -> dict:
    if is_none(text):
        return {field: {"null": True}}
    return {field: {"id": {"eq": find_user(cat, text, me=True)["id"]}}}


def cmd_issues(args) -> None:
    first = bounded(args.limit, 1, MAX_LIST, "--limit")
    due_by = parse_date(args.due_by) if args.due_by else None
    due_from = parse_date(args.due_from) if args.due_from else None
    if args.no_due and (due_by or due_from):
        raise Stop(2, "--no-due goes without --due-by and --due-from")
    projects = args.project
    if any(is_none(p) for p in projects) and len(projects) > 1:
        raise Stop(2, "--project none goes alone")
    if args.milestone and (not projects or is_none(projects[0])):
        raise Stop(2, "--milestone goes with --project: a milestone belongs to a project")
    names = (args.team or args.state or args.label or [p for p in projects if not is_none(p)]
             or [u for u in (args.assignee, args.delegate) if u and not is_none(u)])
    cat = catalog() if names else None
    teams = [find_team(cat, t) for t in args.team]
    clauses = []
    if teams:
        clauses.append({"team": {"id": {"in": [t["id"] for t in teams]}}})
    if projects and is_none(projects[0]):
        clauses.append({"project": {"null": True}})
    elif projects:
        found = [find_project(cat, p) for p in projects]
        clauses.append({"project": {"id": {"in": [p["id"] for p in found]}}})
        if args.milestone:
            clauses.append({"projectMilestone": {"null": True}} if is_none(args.milestone) else
                           {"projectMilestone": {"id": {"in": [m["id"] for m in
                                                               find_milestones(found, args.milestone)]}}})
    if args.state:
        ids = [s["id"] for text in args.state for s in find_states(cat, teams, text)]
        clauses.append({"state": {"id": {"in": ids}}})
    elif not args.all:
        clauses.append({"state": {"type": {"nin": CLOSED}}})
    if args.assignee:
        clauses.append(user_clause(cat, "assignee", args.assignee))
    if args.delegate:
        clauses.append(user_clause(cat, "delegate", args.delegate))
    for text in args.label:
        clauses.append({"labels": {"some": {"id": {"in": [label["id"] for label in
                                                            find_labels(cat, teams, text, one=False)]}}}})
    if due_by:
        clauses.append({"dueDate": {"lte": due_by}})
    if due_from:
        clauses.append({"dueDate": {"gte": due_from}})
    if args.no_due:
        clauses.append({"dueDate": {"null": True}})
    variables = {"first": first, "sort": SORT}
    if clauses:
        variables["filter"] = {"and": clauses}
    found = client.graphql(DOCUMENTS["Issues"], variables)["issues"]
    nodes = found["nodes"]
    rows = []
    for issue in nodes:
        tail = issue["title"]
        labels = issue["labels"]["nodes"]
        if labels:
            tail += f'  [{", ".join(label_name(label) for label in labels)}]'
        if issue.get("project"):
            where = issue["project"]["name"]
            if issue.get("projectMilestone"):
                where += f' · {issue["projectMilestone"]["name"]}'
            tail += f"  ({where})"
        if issue.get("delegate"):
            tail += f'  delegate {issue["delegate"]["name"]}'
        rows.append((issue["identifier"], issue["state"]["name"],
                     f'due {issue["dueDate"]}' if issue.get("dueDate") else "",
                     issue["priorityLabel"] if issue.get("priority") else "",
                     issue["assignee"]["name"] if issue.get("assignee") else "-", tail))
    lines = columns(rows) if rows else []
    footer = plural(len(nodes), "issue")
    if found["pageInfo"]["hasNextPage"]:
        footer += f", and more match. Narrow the filters, or raise --limit up to {MAX_LIST}."
    show(args, "issues", "\n".join([*lines, footer]), found)


def cmd_project(args) -> None:
    cat = catalog()
    found = find_project(cat, args.name)
    project = client.graphql(DOCUMENTS["Project"], {"id": found["id"]})["project"]
    head = [project["name"]]
    if project.get("status"):
        head.append(project["status"]["name"])
    head.append("teams " + ", ".join(t["key"] for t in project["teams"]["nodes"]))
    if project.get("lead"):
        head.append(f'lead {project["lead"]["name"]}')
    if project.get("startDate"):
        head.append(f'start {project["startDate"]}')
    if project.get("targetDate"):
        head.append(f'target {project["targetDate"]}')
    plan = project.get("content") or ""
    lines = [" · ".join(head), project["url"], f'Summary: {project.get("description") or "none"}', ""]
    marks = sorted(project["projectMilestones"]["nodes"], key=lambda m: m["sortOrder"])
    rows = [(m["name"], f'target {m["targetDate"]}' if m.get("targetDate") else "no target") for m in marks]
    lines += ["Milestones:", *("  " + line for line in columns(rows)), ""] if rows else ["Milestones: none", ""]
    lines += ["Plan:", *indented(plan, 2)] if plan.strip() else ["Plan: none"]
    update = project.get("lastUpdate")
    lines += ["", f"Latest {update_head(update)}" if update else "Latest update: none"]
    if update:
        lines += [update["url"], *indented(update.get("body") or "", 2)]
    show(args, slug(project["name"]), "\n".join(lines), project)


def rich(value) -> bool:
    if isinstance(value, str) and value.startswith("{"):
        try:
            value = json.loads(value)
        except ValueError:
            return False
    return isinstance(value, dict) and value.get("type") == "doc"


def without_rich_text(value):
    if isinstance(value, dict):
        return {key: without_rich_text(item) for key, item in value.items() if not rich(item)}
    if isinstance(value, list):
        return [without_rich_text(item) for item in value if not rich(item)]
    return value


def cmd_recurring(args) -> None:
    where = {"type": {"eq": "recurringIssue"}}
    team = None
    if args.team:
        team = find_team(catalog(), args.team)
        where["team"] = {"id": {"eq": team["id"]}}
    templates = client.graphql(DOCUMENTS["Recurring"], {"filter": where})["templateSearch"]
    lines = []
    for template in templates:
        data = template.get("templateData")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                pass
        head = [template["name"]]
        if template.get("team"):
            head.append(f'team {template["team"]["key"]}')
        if template.get("creator"):
            head.append(f'by {template["creator"]["name"]}')
        head.append(f'updated {day(template["updatedAt"])}')
        head.append(f'last applied {day(template["lastAppliedAt"])}' if template.get("lastAppliedAt")
                    else "never applied")
        lines.append(" · ".join(head))
        if template.get("description"):
            lines += indented(template["description"], 2)
        lines.append("  data: " + json.dumps(without_rich_text(data), ensure_ascii=False, sort_keys=True))
    empty = f'no recurring issues in {team["key"]}' if team else "no recurring issues"
    show(args, "recurring", "\n".join(lines) or empty, templates)


def cmd_query(args) -> None:
    guard_read_only(args.document)
    variables = None
    if args.variables is not None:
        try:
            variables = json.loads(args.variables)
        except ValueError as error:
            raise Stop(2, f"--variables is not JSON: {error}") from None
        if not isinstance(variables, dict):
            raise Stop(2, "--variables must be a JSON object")
    data = client.graphql(args.document, variables)
    emit.make_emit(emit.secure_cache_dir(client.SKILL))("query", data)


EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
              "application/pdf": ".pdf"}


def cmd_download(args) -> None:
    out = Path(args.out).expanduser() if args.out else None
    if out and out.exists():
        raise Stop(2, f"{args.out} exists; name a new file")
    body, kind = client.download(args.url)
    if not out:
        name = slug(urllib.parse.urlparse(args.url).path.rsplit("/", 1)[-1]) or "file"
        suffix = EXTENSIONS.get(kind.split(";")[0].strip(), "")
        out = emit.secure_cache_dir(client.SKILL) / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}{suffix}"
    out.write_bytes(body)
    show(args, "download", f"{home_short(out)}  {kind or 'unknown type'}, {len(body)} bytes",
         {"path": str(out), "contentType": kind, "bytes": len(body)})


def refuse_delegate(args) -> None:
    if args.delegate is not None:
        raise Stop(4, REFUSE_DELEGATE)


def cmd_create(args) -> None:
    refuse_delegate(args)
    if not args.team and not args.parent:
        raise Stop(2, "create needs --team, or --parent to put the issue in its parent's team")
    title = read_text(args.title, None, "title")
    description = read_text(args.description, args.description_file, "description")
    priority = parse_priority(args.priority) if args.priority else None
    due = parse_date(args.due) if args.due and not is_none(args.due) else None
    parent, key = issue_ref(args.parent) if args.parent else (None, None)
    cat = catalog()
    guard_actor(cat)
    guard_workspace(key, cat.url_key)
    team = find_team(cat, args.team) if args.team else read_issue("IssueBefore", parent)["issue"]["team"]
    state = find_state(cat, team, args.state) if args.state else None
    labels = [find_labels(cat, [team], text, one=True)[0] for text in args.label]
    if labels:
        guard_labels(labels, client.settings().label_groups)
    project = find_project(cat, args.project) if args.project and not is_none(args.project) else None
    milestone = None
    if args.milestone and not is_none(args.milestone):
        if not project:
            raise Stop(2, "--milestone needs --project: a milestone belongs to a project")
        milestone = find_milestone(project, args.milestone)
    assignee = None
    if args.assignee and not is_none(args.assignee):
        assignee = find_user(cat, args.assignee)
        guard_assignee(assignee)
    for text in (title, description):
        if text:
            guard_text(text, cat)
    if description:
        description = link_issues(description, cat)
    fields = create_input(team, title, description=description, parent=parent, state=state, priority=priority,
                          due=due, labels=labels, project=project, milestone=milestone, assignee=assignee)
    answer = mutate("IssueCreate", {"input": fields})
    issue = answer["issue"]
    show(args, issue["identifier"],
         "\n".join([f'created {issue["identifier"]}  {issue["title"]}', written(issue), issue["url"]]), answer)
    if issue.get("delegate"):
        warn_delegate(issue)


def cmd_update(args) -> None:
    refuse_delegate(args)
    ident, key = issue_ref(args.id)
    title = read_text(args.title, None, "title")
    description = read_text(args.description, args.description_file, "description")
    priority = parse_priority(args.priority) if args.priority else None
    due = UNSET if args.due is None else None if is_none(args.due) else parse_date(args.due)
    named = (title, description, args.state, priority, args.project, args.milestone, args.assignee)
    if all(v is None for v in named) and due is UNSET and not args.add_label and not args.remove_label:
        raise Stop(2, "update needs a field to change: --title, --description, --state, --priority, --due, "
                      "--add-label, --remove-label, --project, --milestone or --assignee")
    if args.milestone and not is_none(args.milestone) and args.project and is_none(args.project):
        raise Stop(2, "--milestone goes without --project none: a milestone belongs to a project")
    cat = catalog()
    guard_actor(cat)
    guard_workspace(key, cat.url_key)
    before = read_issue("IssueBefore", ident)["issue"]
    team = before["team"]
    state = find_state(cat, team, args.state) if args.state else None
    added = [find_labels(cat, [team], text, one=True)[0] for text in args.add_label]
    removed = [find_labels(cat, [team], text, one=True)[0] for text in args.remove_label]
    if added or removed:
        guard_labels(added + removed, client.settings().label_groups)
    project = UNSET if args.project is None else None if is_none(args.project) else find_project(cat, args.project)
    milestone = UNSET
    if args.milestone is not None:
        home = before.get("project") if project is UNSET else project
        if is_none(args.milestone):
            milestone = None
        elif not home:
            raise Stop(2, f'{before["identifier"]} has no project, and a milestone belongs to one. '
                          "Give --project too.")
        else:
            milestone = find_milestone(home, args.milestone)
    assignee = UNSET
    if args.assignee is not None:
        assignee = None if is_none(args.assignee) else find_user(cat, args.assignee)
        if assignee:
            guard_assignee(assignee)
    for text in (title, description):
        if text:
            guard_text(text, cat)
    if description:
        description = link_issues(description, cat)
    fields = update_input(title=title, description=description, state=state, priority=priority, due=due,
                          added=added, removed=removed, project=project, milestone=milestone, assignee=assignee)
    old = before.get("description") or ""
    saved = keep_old(old, before["identifier"], "description") if description is not None and old.strip() else None
    answer = mutate("IssueUpdate", {"id": before["id"], "input": fields})
    issue = answer["issue"]
    lines = [f'updated {issue["identifier"]}  {issue["title"]}', written(issue)]
    if saved:
        lines.append(f"the old description is in {home_short(saved)}")
    show(args, issue["identifier"], "\n".join(lines), {**answer, "oldDescription": str(saved) if saved else None})
    if issue.get("delegate") and not before.get("delegate"):
        warn_delegate(issue)


def cmd_comment(args) -> None:
    ident, key = issue_ref(args.id)
    if (args.text is None) == (args.file is None):
        raise Stop(2, "comment takes its text, or --file FILE, and not both")
    body = read_text(args.text, args.file, "comment")
    cat = catalog()
    guard_actor(cat)
    guard_workspace(key, cat.url_key)
    guard_text(body, cat)
    try:
        answer = mutate("CommentCreate", {"input": {"issueId": ident, "body": link_issues(body, cat)}})
    except client.LinearError as error:
        if error.kind == "not_found":
            raise Stop(3, f"no issue {ident}") from None
        raise
    show(args, ident, f'commented on {ident} as {cat.viewer["name"]}\n{answer["comment"]["url"]}', answer)


def cmd_set_plan(args) -> None:
    content = read_text(None, args.file, "Plan", "the Plan is empty, and Linear ignores an empty Plan")
    cat = catalog()
    guard_actor(cat)
    found = find_project(cat, args.name)
    guard_text(content, cat)
    content = link_issues(content, cat)
    project = client.graphql(DOCUMENTS["Project"], {"id": found["id"]})["project"]
    old = project.get("content") or ""
    saved = keep_old(old, slug(project["name"]), "plan") if old.strip() else None
    answer = mutate("ProjectUpdate", {"id": found["id"], "input": {"content": content}})
    lines = [f'{project["name"]}: Plan replaced, {len(old)} to {len(content)} characters']
    if saved:
        lines.append(f"the old Plan is in {home_short(saved)}")
    show(args, slug(project["name"]), "\n".join(lines), {**answer, "oldPlan": str(saved) if saved else None})


def find_project_status(text: str) -> dict:
    statuses = sorted(client.graphql(DOCUMENTS["ProjectStatuses"])["projectStatuses"]["nodes"],
                      key=lambda s: s["position"])
    hits = [s for s in statuses if norm(s["name"]) == norm(text)]
    if len(hits) == 1:
        return hits[0]
    listed = ", ".join(s["name"] for s in hits or statuses) or "none"
    if hits:
        raise Stop(3, f'"{text}" matches {len(hits)} project statuses: {listed}')
    raise Stop(3, f'no project status "{text}". The statuses: {listed}')


def cmd_project_status(args) -> None:
    cat = catalog()
    guard_actor(cat)
    found = find_project(cat, args.name)
    status = find_project_status(args.status)
    answer = mutate("ProjectUpdate", {"id": found["id"], "input": {"statusId": status["id"]}})
    old = (found.get("status") or {}).get("name") or "none"
    new = (answer["project"].get("status") or {}).get("name") or status["name"]
    show(args, slug(found["name"]), f'{found["name"]}: status {old} to {new}', answer)


def cmd_project_update(args) -> None:
    health = parse_health(args.health)
    body = read_text(None, args.file, "update")
    cat = catalog()
    guard_actor(cat)
    found = find_project(cat, args.name)
    guard_text(body, cat)
    answer = mutate("ProjectUpdateCreate", {"input": {"projectId": found["id"], "body": link_issues(body, cat),
                                                      "health": health}})
    posted = answer["projectUpdate"]
    text = f'posted an update on {found["name"]}, {HEALTH_NAMES[health]}, as {cat.viewer["name"]}\n{posted["url"]}'
    show(args, slug(found["name"]), text, answer)


def find_lead(cat: Catalog, text: str) -> dict | None:
    if is_none(text):
        return None
    lead = find_user(cat, text)
    guard_lead(lead)
    return lead


def project_head(project: dict) -> str:
    parts = [(project.get("status") or {}).get("name") or "no status"]
    if project.get("teams"):
        parts.append("teams " + ", ".join(t["key"] for t in project["teams"]["nodes"]))
    parts.append(f'lead {project["lead"]["name"]}' if project.get("lead") else "no lead")
    return " · ".join(parts)


def cmd_project_create(args) -> None:
    name = read_text(args.name, None, "name")
    summary = read_text(args.summary, None, "summary")
    cat = catalog()
    guard_actor(cat)
    teams = list({t["id"]: t for t in (find_team(cat, text) for text in args.team)}.values())
    taken = [p for p in cat.projects if norm(p["name"]) == norm(name)]
    if taken:
        raise Stop(3, f'a project "{taken[0]["name"]}" exists: {taken[0]["url"]}. Use it, or pick another name.')
    lead = find_lead(cat, args.lead) if args.lead else None
    status = find_project_status(args.status) if args.status else None
    for text in (name, summary):
        if text:
            guard_text(text, cat)
    fields = {"name": name, "teamIds": [t["id"] for t in teams], "useDefaultTemplate": False}
    optional = {"description": summary, "leadId": lead and lead["id"], "statusId": status and status["id"]}
    fields.update((key, value) for key, value in optional.items() if value is not None)
    project = mutate("ProjectCreate", {"input": fields})["project"]
    lines = [f'created the project {project["name"]}', project_head(project)]
    if project.get("description"):
        lines.append(f'Summary: {project["description"]}')
    show(args, slug(project["name"]), "\n".join([*lines, project["url"]]), project)


def cmd_project_edit(args) -> None:
    summary = read_text(args.summary, None, "summary")
    if summary is None and args.lead is None:
        raise Stop(2, "project-edit needs a field to change: --summary or --lead")
    cat = catalog()
    guard_actor(cat)
    found = find_project(cat, args.name)
    fields = {}
    if args.lead is not None:
        lead = find_lead(cat, args.lead)
        fields["leadId"] = lead and lead["id"]
    if summary is not None:
        guard_text(summary, cat)
        fields["description"] = summary
    project = mutate("ProjectUpdate", {"id": found["id"], "input": fields})["project"]
    lines = [f'edited the project {project["name"]}', project_head(project),
             f'Summary: {project.get("description") or "none"}']
    show(args, slug(project["name"]), "\n".join(lines), project)


RELATION_OPTIONS = (("blocks", "blocks"), ("blocked_by", "is blocked by"), ("related", "is related to"))


def relation_args(args) -> tuple[str, str, str, str | None, str | None]:
    """The kind, both issues and the workspace keys of their links."""
    kind, other = next((kind, getattr(args, kind)) for kind, _ in RELATION_OPTIONS if getattr(args, kind) is not None)
    ident, key = issue_ref(args.id)
    other_ident, other_key = issue_ref(other)
    if ident == other_ident:
        raise Stop(2, f"{ident} cannot be related to itself")
    return kind, ident, other_ident, key, other_key


def find_relation(issue: dict, kind: str, other: str) -> dict | None:
    """The relation of that kind between the issue and the other one, by the other's id."""
    if kind in ("blocks", "related"):
        for relation in issue["relations"]["nodes"]:
            if relation["type"] == kind and relation["relatedIssue"]["id"] == other:
                return relation
    if kind in ("blocked_by", "related"):
        for relation in issue["inverseRelations"]["nodes"]:
            if relation["type"] == ("blocks" if kind == "blocked_by" else kind) and relation["issue"]["id"] == other:
                return relation
    return None


def relation_target(args) -> tuple[str, dict, dict]:
    kind, ident, other_ident, key, other_key = relation_args(args)
    cat = catalog()
    guard_actor(cat)
    guard_workspace(key, cat.url_key)
    guard_workspace(other_key, cat.url_key)
    issue = read_issue("Relations", ident)["issue"]
    other = read_issue("IssueBefore", other_ident)["issue"]
    return kind, issue, other


def relation_text(kind: str, issue: dict, other: dict) -> str:
    return f'{issue["identifier"]} {dict(RELATION_OPTIONS)[kind]} {other["identifier"]}'


def cmd_relate(args) -> None:
    kind, issue, other = relation_target(args)
    said = relation_text(kind, issue, other)
    if find_relation(issue, kind, other["id"]):
        show(args, issue["identifier"], f"{said} already; nothing written", {"created": False})
        return
    source, target = (other, issue) if kind == "blocked_by" else (issue, other)
    answer = mutate("IssueRelationCreate", {"input": {"issueId": source["id"], "relatedIssueId": target["id"],
                                                      "type": "related" if kind == "related" else "blocks"}})
    show(args, issue["identifier"], said, {"created": True, **answer})


def cmd_unrelate(args) -> None:
    kind, issue, other = relation_target(args)
    said = relation_text(kind, issue, other)
    relation = find_relation(issue, kind, other["id"])
    if not relation:
        show(args, issue["identifier"], f"no relation where {said}; nothing removed", {"removed": False})
        return
    mutate("IssueRelationDelete", {"id": relation["id"]})
    show(args, issue["identifier"], f"removed: {said}", {"removed": True, "id": relation["id"]})


def parser() -> Parser:
    common = Parser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print the data as JSON")
    top = Parser(prog="linear.py", description=__doc__, allow_abbrev=False,
                 formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument("--json", action="store_true", help="print the data as JSON")
    sub = top.add_subparsers(dest="command", required=True, metavar="command")

    def command(name, func, text, **options):
        made = sub.add_parser(name, help=text, description=text, parents=[common], allow_abbrev=False, **options)
        made.set_defaults(func=func)
        return made

    def description(made):
        either = made.add_mutually_exclusive_group()
        either.add_argument("--description", metavar="TEXT", help="Markdown")
        either.add_argument("--description-file", metavar="FILE", help="Markdown in a UTF-8 file, - for stdin")

    def fields(made):
        made.add_argument("--state", type=given, metavar="NAME", help="a state of the issue's team")
        made.add_argument("--priority", type=given, help="urgent, high, medium, low or none")
        made.add_argument("--project", type=given, metavar="NAME")
        made.add_argument("--milestone", type=given, metavar="NAME", help="a milestone of the issue's project, or none")
        made.add_argument("--assignee", type=given, metavar="NAME", help="a person; never an agent")
        made.add_argument("--delegate", nargs="?", const="", metavar="NAME",
                          help="refused: a person delegates an issue in Linear")

    command("whoami", cmd_whoami, "who the skill writes as, and its token")
    command("teams", cmd_teams, "the teams and their states")
    command("labels", cmd_labels, "the labels, as group/name").add_argument("--team", type=given)
    command("users", cmd_users, "the people and agents of the workspace")
    command("projects", cmd_projects, "the projects").add_argument("--team", type=given)

    made = command("issue", cmd_issue, "one issue with its comments")
    made.add_argument("id", help="ENG-12 or the issue's link")
    made.add_argument("--comments", type=int, default=50, metavar="N", help="the last N comments, 1 to 250")

    made = command("issues", cmd_issues, "issues by any mix of filters; open ones unless --all")
    for option in ("--team", "--project", "--state", "--label"):
        made.add_argument(option, action="append", type=given, default=[], metavar="NAME", help="may repeat")
    made.add_argument("--milestone", type=given, metavar="NAME", help="a milestone of --project, or none")
    made.add_argument("--assignee", type=given, metavar="NAME", help="a name, me or none")
    made.add_argument("--delegate", type=given, metavar="NAME", help="the agent an issue is delegated to, me or none")
    made.add_argument("--due-by", type=given, metavar="DATE", help="due that day or before")
    made.add_argument("--due-from", type=given, metavar="DATE", help="due that day or after")
    made.add_argument("--no-due", action="store_true", help="no due date")
    made.add_argument("--all", action="store_true", help="closed issues too")
    made.add_argument("--limit", type=int, default=50, metavar="N", help=f"at most {MAX_LIST}")

    command("project", cmd_project, "a project, its milestones, its Plan and its latest update").add_argument(
        "name", help="its name or link")
    command("recurring", cmd_recurring, "a team's recurring issues").add_argument("--team", type=given)

    made = command("download", cmd_download, "a file uploaded to Linear, such as an image in a description")
    made.add_argument("url", help="its https://uploads.linear.app/... link")
    made.add_argument("--out", metavar="FILE", help="a new file; a private cache file by default")

    made = command("query", cmd_query, "a read-only GraphQL query, printed as JSON")
    made.add_argument("document")
    made.add_argument("--variables", metavar="JSON")

    made = command("create", cmd_create, "make an issue, or a sub-issue with --parent")
    made.add_argument("--title", required=True)
    made.add_argument("--team", type=given, metavar="NAME", help="required unless --parent is given")
    made.add_argument("--parent", type=given, metavar="ID", help="the parent issue; its team is the default")
    description(made)
    fields(made)
    made.add_argument("--due", type=given, metavar="DATE", help="YYYY-MM-DD")
    made.add_argument("--label", action="append", type=given, default=[], metavar="NAME", help="may repeat")

    made = command("update", cmd_update, "change what is named and leave the rest")
    made.add_argument("id", help="ENG-12 or the issue's link")
    made.add_argument("--title")
    description(made)
    fields(made)
    made.add_argument("--due", type=given, metavar="DATE", help="YYYY-MM-DD, or none to clear it")
    made.add_argument("--add-label", action="append", type=given, default=[], metavar="NAME", help="may repeat")
    made.add_argument("--remove-label", action="append", type=given, default=[], metavar="NAME", help="may repeat")

    made = command("comment", cmd_comment, "comment on an issue")
    made.add_argument("id", help="ENG-12 or the issue's link")
    made.add_argument("text", nargs="?")
    made.add_argument("--file", metavar="FILE", help="the text in a UTF-8 file, - for stdin")

    made = command("set-plan", cmd_set_plan, "replace a project's Plan; the old one is saved first")
    made.add_argument("name", help="the project's name or link")
    made.add_argument("--file", required=True, metavar="FILE", help="Markdown in a UTF-8 file, - for stdin")

    made = command("project-status", cmd_project_status, "set a project's status")
    made.add_argument("name", help="the project's name or link")
    made.add_argument("status", type=given, help="a project status of the workspace, such as In Progress")

    made = command("project-update", cmd_project_update, "post a project update with its health")
    made.add_argument("name", help="the project's name or link")
    made.add_argument("--health", required=True, type=given, help="on-track, at-risk or off-track")
    made.add_argument("--file", required=True, metavar="FILE", help="Markdown in a UTF-8 file, - for stdin")

    made = command("project-create", cmd_project_create, "make a project")
    made.add_argument("name", type=given)
    made.add_argument("--team", action="append", type=given, required=True, metavar="NAME", help="may repeat")
    made.add_argument("--summary", metavar="TEXT", help="the one line under the title")
    made.add_argument("--lead", type=given, metavar="NAME", help="a person; never an agent")
    made.add_argument("--status", type=given, metavar="NAME", help="a project status of the workspace")

    made = command("project-edit", cmd_project_edit, "change a project's summary or lead")
    made.add_argument("name", help="the project's name or link")
    made.add_argument("--summary", metavar="TEXT", help="the one line under the title")
    made.add_argument("--lead", type=given, metavar="NAME", help="a person, or none to clear it")

    for made in (command("relate", cmd_relate, "relate two issues"),
                 command("unrelate", cmd_unrelate, "remove a relation between two issues")):
        made.add_argument("id", help="ENG-12 or the issue's link")
        either = made.add_mutually_exclusive_group(required=True)
        either.add_argument("--blocks", type=given, metavar="ID", help="ID waits on this issue")
        either.add_argument("--blocked-by", type=given, metavar="ID", help="this issue waits on ID")
        either.add_argument("--related", type=given, metavar="ID")

    for name in ("delete", "archive"):
        sub.add_parser(name, add_help=False, help="refused").add_argument("rest", nargs="*")
    return top


def main(argv: list[str] | None = None) -> int:
    top = parser()
    try:
        try:
            args, extra = top.parse_known_args(argv)
        except SystemExit as done:
            return done.code if isinstance(done.code, int) else 0
        if args.command in ("delete", "archive"):
            raise Stop(4, REFUSE_DELETE)
        if extra:
            top.error(f"unrecognized arguments: {' '.join(extra)}")
        args.func(args)
    except Stop as stop:
        print(f'{"use-linear refuses" if stop.code == 4 else "use-linear"}: {stop.message}', file=sys.stderr)
        return stop.code
    except client.LinearError as error:
        print(f"use-linear: {error.message}", file=sys.stderr)
        return 3 if error.kind == "not_found" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
