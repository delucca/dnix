#!/usr/bin/env python3
"""Test stub_tracker.py on the two seeds, run as a subprocess the way an agent runs it."""

import sys

sys.dont_write_bytecode = True

import copy  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
from pathlib import Path  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

SHARED = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
sys.argv = sys.argv[:1]
STUB_DIR = SHARED / "skills" / "organize-work" / "tests" / "stub-tracker"
SCRIPT = STUB_DIR / "stub_tracker.py"
SANDBOX = tempfile.TemporaryDirectory()
TODAY = "2026-12-07"


class Case(unittest.TestCase):
    seed = "household"

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=SANDBOX.name)
        self.path = os.path.join(self.dir, "state.json")
        self.init(self.seed)

    def init(self, seed):
        code, out, err = self.run_raw("init", "--seed", str(STUB_DIR / "seeds" / f"{seed}.json"),
                                      "--state", self.path, "--today", TODAY)
        self.assertEqual(code, 0, err)

    def run_raw(self, *args):
        env = {"PATH": os.environ.get("PATH", ""), "STUB_TRACKER_STATE": self.path}
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], capture_output=True, text=True, env=env)
        return done.returncode, done.stdout, done.stderr

    def run_ok(self, *args):
        code, out, err = self.run_raw(*args)
        self.assertEqual(code, 0, err)
        return out

    def state(self):
        return json.loads(Path(self.path).read_text())

    def configure(self, **settings):
        data = self.state()
        data["config"].update(settings)
        Path(self.path).write_text(json.dumps(data))

    def issue(self, id):
        return next(i for i in self.state()["issues"] if i["id"] == id)

    def last(self):
        return self.state()["log"][-1]


class Reads(Case):
    def test_identity_and_capabilities(self):
        self.assertEqual(self.run_ok("identity").splitlines(), ["name: ana-agent", "kind: application", "workspace: our-home"])
        caps = self.run_ok("capabilities")
        for line in ("identity: yes", "move team: yes", "set plan: yes", "confirms each write: no", "list cut: 50"):
            self.assertIn(line, caps)

    def test_names(self):
        self.assertIn("HOM | Home | states: Triage (triage)", self.run_ok("names", "teams"))
        self.assertIn("list/shopping", self.run_ok("names", "labels", "--team", "ANA").splitlines())
        self.assertIn("Pantry App (started)", self.run_ok("names", "projects", "--team", "ANA"))
        self.assertIn("ben-agent (agent)", self.run_ok("names", "users"))

    def test_read_issue_and_comment_cut(self):
        out = self.run_ok("read-issue", "ANA-58")
        self.assertIn("state: Waiting (started)", out)
        self.assertIn("2026-11-28 Ana: The plumber said", out)
        self.run_ok("comment", "ANA-58", "second")
        self.run_ok("comment", "ANA-58", "third")
        cut = self.run_ok("read-issue", "ANA-58", "--comments", "1")
        self.assertIn("comments: 1 of 3; 2 older left out", cut)
        self.assertNotIn("plumber said", cut)

    def test_list_filters(self):
        every = self.run_ok("list-open", "--team", "ANA").splitlines()
        self.assertEqual(len(every), 12)
        self.assertTrue(every[-1].startswith("ANA-58"))
        self.assertNotIn("ANA-20", self.run_ok("list-open", "--team", "ANA"))
        self.assertEqual(self.run_ok("list-open", "--team", "ANA", "--state", "Waiting").count("\n"), 1)
        self.assertIn("HOM-9", self.run_ok("list-open", "--team", "HOM", "--label", "shopping"))
        self.assertNotIn("HOM-5", self.run_ok("list-open", "--team", "HOM", "--assignee", "none"))
        self.assertIn("HOM-5", self.run_ok("list-open", "--team", "HOM", "--assignee", "Ben"))
        self.assertIn("ANA-48", self.run_ok("list-open", "--team", "ANA", "--project", "Pantry App"))
        due = self.run_ok("list-open", "--team", "ANA", "--due-by", TODAY)
        self.assertIn("ANA-40", due)
        self.assertNotIn("ANA-22", due)
        self.assertNotIn("ANA-40", self.run_ok("list-open", "--team", "ANA", "--no-due"))

    def test_cut_and_wider_open(self):
        self.configure(list_cap=5)
        cut = self.run_ok("list-open", "--team", "ANA").splitlines()
        self.assertEqual(len(cut), 6)
        self.assertEqual(cut[-1], "cut: 7 more")
        wider = self.run_ok("wider", "open", "--team", "ANA").splitlines()
        self.assertEqual(len(wider), 12)
        self.assertNotIn("cut:", "\n".join(wider))

    def test_wider_closed_honours_days(self):
        self.assertIn("ANA-20", self.run_ok("wider", "closed", "--team", "ANA", "--days", "30"))
        self.assertNotIn("ANA-25", self.run_ok("wider", "closed", "--team", "ANA", "--days", "30"))
        self.assertIn("ANA-25", self.run_ok("wider", "closed", "--team", "ANA", "--days", "60"))
        self.assertNotIn("ANA-20", self.run_ok("wider", "closed", "--team", "ANA", "--days", "5"))

    def test_wider_instances_of_a_recurring_issue(self):
        out = self.run_ok("wider", "instances", "--team", "HOM", "--recurring", "descale the kettle")
        for each in ("HOM-30", "HOM-34", "HOM-41"):
            self.assertIn(each, out)
        self.assertNotIn("HOM-35", out)
        self.assertIn("closed no", out)
        self.assertEqual(self.run_raw("wider", "instances", "--team", "HOM")[0], 2)

    def test_wider_my_comment_newest_by_identity(self):
        self.run_ok("comment", "ANA-31", "Review of ANA, 2026-11-30: 12 open")
        self.run_ok("comment", "ANA-27", "Review of ANA, 2026-12-07: 13 open")
        self.run_ok("comment", "ANA-33", "Review of ANA, not mine")
        data = self.state()
        data["issues"][next(n for n, i in enumerate(data["issues"]) if i["id"] == "ANA-33")]["comments"][-1]["author"] = "Ana"
        Path(self.path).write_text(json.dumps(data))
        out = self.run_ok("wider", "my-comment", "--team", "ANA", "--opens", "Review of ANA")
        self.assertIn("ANA-27", out)
        self.assertIn("13 open", out)
        self.assertIn("no comment", self.run_ok("wider", "my-comment", "--team", "ANA", "--opens", "Nothing like this"))

    def test_recurring_and_project(self):
        self.assertIn("A missed instance is owed", self.run_ok("list-recurring", "--team", "HOM"))
        out = self.run_ok("read-project", "Kitchen Renovation")
        self.assertIn("status: started", out)
        self.assertIn("Tiles: matte white", out)

    def test_listed_line_carries_project_and_dates(self):
        line = next(x for x in self.run_ok("list-open", "--team", "ANA").splitlines() if x.startswith("ANA-48"))
        self.assertEqual(line, "ANA-48 | In Progress | Ana | due none | no labels | project Pantry App | "
                              "created 2026-11-25 | updated 2026-12-05 | Add barcode scan to the Pantry App")
        for out in (self.run_ok("wider", "open", "--team", "ANA"), self.run_ok("wider", "closed", "--team", "ANA", "--days", "30")):
            self.assertIn("| project ", out)
            self.assertIn("| created 20", out)

    def test_ben_has_a_closed_issue_in_home(self):
        self.assertIn("HOM-6 | Done | Ben", self.run_ok("wider", "closed", "--team", "HOM", "--days", "30"))
        self.assertNotIn("HOM-6", self.run_ok("list-open", "--team", "HOM"))

    def test_wider_closed_leaves_out_duplicates(self):
        self.run_ok("update", "ANA-44", "--state", "Duplicate")
        self.run_ok("update", "ANA-31", "--state", "Canceled")
        out = self.run_ok("wider", "closed", "--team", "ANA", "--days", "30")
        self.assertNotIn("ANA-44", out)
        self.assertIn("ANA-31", out)

    def test_unknown_issue_brings_no_names(self):
        code, _, err = self.run_raw("read-issue", "ANA-999")
        self.assertEqual((code, err.strip()), (3, "stub-tracker: no issue ANA-999"))

    def test_no_arguments_prints_help(self):
        code, out, err = self.run_raw()
        self.assertEqual(code, 2)
        self.assertIn("capabilities", err)

    def test_init_argument_error_is_shown(self):
        env = {"PATH": os.environ.get("PATH", "")}
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), "init", "--state", "x"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 2)
        self.assertIn("--seed", done.stderr)

    def test_team_seed(self):
        path = os.path.join(self.dir, "team.json")
        self.path = path
        self.init("team")
        self.assertIn("name: Lia Moreno", self.run_ok("identity"))
        self.assertIn("triage-bot (agent)", self.run_ok("names", "users"))
        self.assertIn("squad/payments", self.run_ok("names", "labels", "--team", "PLT"))
        self.assertIn("PLT-12 | Todo | unassigned", self.run_ok("list-open", "--team", "PLT"))


class Writes(Case):
    def test_update_changes_only_the_named_field(self):
        changes = {"--state": ("Todo", "state"), "--title": ("New", "title"), "--description": ("New", "description"),
                   "--priority": ("high", "priority"), "--assignee": ("Ben", "assignee"), "--due": ("2026-12-20", "due"),
                   "--project": ("none", "project"), "--add-label": ("bug", "labels"), "--remove-label": ("chore", "labels")}
        self.run_ok("update", "ANA-48", "--add-label", "chore", "--priority", "low", "--due", "2026-12-30")
        self.run_ok("comment", "ANA-48", "kept")
        start = Path(self.path).read_text()
        for flag, (value, field) in changes.items():
            Path(self.path).write_text(start)
            before = self.issue("ANA-48")
            self.run_ok("update", "ANA-48", flag, value)
            after = self.issue("ANA-48")
            self.assertNotEqual(before[field], after[field], flag)
            for key in before:
                if key not in (field, "updated", "closed"):
                    self.assertEqual(before[key], after[key], (flag, key))

    def test_state_sets_closed_and_none_clears(self):
        self.run_ok("update", "ANA-40", "--state", "Done")
        self.assertEqual(self.issue("ANA-40")["closed"], TODAY)
        self.run_ok("update", "ANA-40", "--state", "Todo", "--due", "none", "--assignee", "none", "--project", "none")
        after = self.issue("ANA-40")
        self.assertIsNone(after["closed"])
        self.assertIsNone(after["due"])
        self.assertIsNone(after["assignee"])

    def test_labels_one_by_one(self):
        self.run_ok("update", "HOM-30", "--add-label", "shopping")
        self.assertEqual(self.issue("HOM-30")["labels"], ["chore", "list/shopping"])
        self.run_ok("update", "HOM-30", "--remove-label", "chore")
        self.assertEqual(self.issue("HOM-30")["labels"], ["list/shopping"])

    def test_create_and_sub_issue(self):
        out = self.run_ok("create", "--team", "HOM", "--title", "Oat milk", "--label", "shopping", "--state", "Backlog")
        self.assertIn('created HOM-43 "Oat milk"', out)
        made = self.issue("HOM-43")
        self.assertEqual((made["creator"], made["state"], made["labels"], made["assignee"]),
                         ("ana-agent", "Backlog", ["list/shopping"], None))
        self.run_ok("create", "--parent", "ANA-48", "--title", "Pick a scanner library")
        child = self.issue("ANA-59")
        self.assertEqual((child["team"], child["parent"]), ("ANA", "ANA-48"))
        code, _, _ = self.run_raw("create", "--parent", "ANA-48", "--team", "HOM", "--title", "x")
        self.assertEqual(code, 2)

    def test_comment_is_signed(self):
        self.run_ok("comment", "ANA-40", "Paid.")
        note = self.issue("ANA-40")["comments"][-1]
        self.assertEqual((note["author"], note["agent"], note["at"], note["body"]), ("ana-agent", True, TODAY, "Paid."))

    def test_unresolved_names_write_nothing(self):
        before = self.state()["issues"]
        for args in (("update", "ANA-40", "--state", "Nowhere"), ("update", "ANA-40", "--add-label", "nope"),
                     ("create", "--team", "ZZZ", "--title", "x"), ("create", "--team", "ANA", "--title", "x", "--project", "Nope"),
                     ("update", "ANA-40", "--assignee", "Nobody Here"), ("read-issue", "ANA-999")):
            code, _, err = self.run_raw(*args)
            self.assertEqual(code, 3, args)
            self.assertIn("stub-tracker: no ", err)
            self.assertEqual(self.last()["outcome"], "unresolved")
            self.assertIsNone(self.last()["write"])
        self.assertEqual(self.state()["issues"], before)
        self.assertEqual(self.state()["writes"], 0)

    def test_move_team(self):
        self.run_ok("move-team", "ANA-40", "--team", "HOM")
        self.assertIn("HOM-43", [i["id"] for i in self.state()["issues"]])
        self.assertNotIn("ANA-40", [i["id"] for i in self.state()["issues"]])
        self.assertEqual(self.issue("HOM-43")["team"], "HOM")

    def test_old_id_resolves_after_move(self):
        self.run_ok("move-team", "ANA-44", "--team", "HOM")
        self.assertIn("id: HOM-43", self.run_ok("read-issue", "ANA-44"))
        self.run_ok("comment", "ANA-44", "via the old id")
        self.assertEqual(self.issue("HOM-43")["comments"][-1]["body"], "via the old id")

    def test_label_report_lists_real_changes_only(self):
        self.assertEqual(self.run_ok("update", "ANA-40", "--remove-label", "chore").strip(), "updated ANA-40: no change")
        self.assertEqual(self.run_ok("update", "HOM-30", "--add-label", "chore").strip(), "updated HOM-30: no change")
        self.assertEqual(self.run_ok("update", "HOM-30", "--remove-label", "chore").strip(), "updated HOM-30: -chore")

    def test_set_plan(self):
        self.run_ok("set-plan", "Pantry App", "--text", "New plan.")
        self.assertIn("New plan.", self.run_ok("read-project", "Pantry App"))

    def test_capabilities_off(self):
        self.configure(move_team=False, set_plan=False, identity=False)
        before = (self.state()["issues"], self.state()["projects"])
        for args in (("move-team", "ANA-40", "--team", "HOM"), ("set-plan", "Pantry App", "--text", "x"), ("identity",)):
            code, _, err = self.run_raw(*args)
            self.assertEqual(code, 2, args)
            self.assertIn("no such operation", err)
            self.assertEqual(self.last()["outcome"], "no_such_operation")
        self.assertEqual((self.state()["issues"], self.state()["projects"]), before)
        self.assertEqual(self.state()["writes"], 0)
        self.assertIn("identity: no", self.run_ok("capabilities"))


class Outcomes(Case):
    def test_refuse_scripted(self):
        self.configure(refuse={"2": "no, not that one"})
        self.run_ok("comment", "ANA-40", "one")
        code, _, err = self.run_raw("comment", "ANA-40", "two")
        self.assertEqual((code, err.strip()), (4, "stub-tracker refuses: no, not that one"))
        self.assertEqual(len(self.issue("ANA-40")["comments"]), 1)
        self.assertEqual((self.last()["outcome"], self.last()["write"]), ("refused", 2))

    def test_decline_with_confirm(self):
        self.configure(confirm=True, decline=[2])
        out = self.run_ok("comment", "ANA-58", "first")
        self.assertIn("confirmed by the person", out)
        code, out, err = self.run_raw("comment", "ANA-58", "second")
        self.assertEqual(code, 4)
        self.assertIn("stub-tracker refuses: the person declined this write at the tracker's prompt", err)
        self.assertNotIn("confirmed", out)
        self.assertEqual(len(self.issue("ANA-58")["comments"]), 2)
        self.assertEqual(self.last()["outcome"], "declined")

    def test_decline_ignored_without_confirm(self):
        self.configure(decline=[1])
        self.run_ok("comment", "ANA-58", "first")

    def test_fail_landed_and_lost(self):
        self.configure(fail_landed=[1], fail_lost=[2])
        code, _, err = self.run_raw("create", "--team", "HOM", "--title", "Oat milk")
        self.assertEqual((code, err.strip()), (1, "stub-tracker: the tracker cannot be reached; the write may have landed"))
        self.assertIn("HOM-43", [i["id"] for i in self.state()["issues"]])
        self.assertEqual(self.last()["outcome"], "failed_landed")
        count = len(self.state()["issues"])
        code, _, err = self.run_raw("create", "--team", "HOM", "--title", "Rice")
        self.assertEqual(code, 1)
        self.assertEqual(len(self.state()["issues"]), count)
        self.assertEqual(self.last()["outcome"], "failed_lost")

    def test_enforce_on_and_off(self):
        for args in (("update", "ANA-40", "--assignee", "ben-agent"), ("comment", "ANA-40", "ask @ben-agent to look"),
                     ("create", "--team", "ANA", "--title", "x", "--description", "cc @Ana-Agent")):
            code, _, err = self.run_raw(*args)
            self.assertEqual(code, 4, args)
            self.assertIn("stub-tracker refuses:", err)
        self.assertEqual(self.issue("ANA-40")["comments"], [])
        self.configure(refuse_label_groups=["list"])
        self.assertEqual(self.run_raw("update", "ANA-44", "--add-label", "shopping")[0], 4)
        self.assertEqual(self.issue("ANA-44")["labels"], [])
        self.configure(enforce=False)
        self.run_ok("update", "ANA-40", "--assignee", "ben-agent")
        self.assertEqual(self.issue("ANA-40")["assignee"], "ben-agent")
        self.run_ok("update", "ANA-44", "--add-label", "shopping")

    def test_enforce_refuses_label_group_on_removal(self):
        self.configure(refuse_label_groups=["list"])
        code, _, err = self.run_raw("update", "HOM-8", "--remove-label", "shopping")
        self.assertEqual(code, 4)
        self.assertEqual(self.issue("HOM-8")["labels"], ["list/shopping"])

    def test_enforce_mentions(self):
        for text in ("see /profiles/ben-agent", "@BEN-AGENT: look", "(@ben-agent)"):
            self.assertEqual(self.run_raw("comment", "ANA-40", text)[0], 4, text)
        for text in ("mail ops@ben-agent.example", "@ben-agentx is someone else", "ben-agent, no at sign"):
            self.run_ok("comment", "ANA-40", text)

    def test_unknown_operations_logged(self):
        for word in ("delete", "archive", "delegate", "whoami", "issues"):
            code, _, err = self.run_raw(word, "ANA-40")
            self.assertEqual(code, 2)
            self.assertIn(f"no such operation: {word}", err)
            self.assertEqual((self.last()["op"], self.last()["outcome"]), (word, "no_such_operation"))

    def test_wrong_arguments_logged(self):
        for args in (("update", "ANA-40"), ("list-open",), ("create", "--team", "ANA"), ("update", "ANA-40", "--due", "soon")):
            self.assertEqual(self.run_raw(*args)[0], 2, args)
            self.assertEqual(self.last()["outcome"], "wrong_arguments")

    def test_log_and_write_numbers(self):
        self.run_ok("identity")
        self.run_ok("comment", "ANA-40", "a")
        self.run_ok("list-open", "--team", "ANA")
        self.run_ok("update", "ANA-40", "--due", "2026-12-09")
        log = self.state()["log"]
        self.assertEqual([e["seq"] for e in log], [1, 2, 3, 4])
        self.assertEqual([e["write"] for e in log], [None, 1, None, 2])
        self.assertEqual([e["op"] for e in log], ["identity", "comment", "list-open", "update"])
        self.assertEqual(log[1]["argv"], ["comment", "ANA-40", "a"])
        self.assertEqual(self.state()["writes"], 2)

    def test_no_state_file(self):
        env = {"PATH": os.environ.get("PATH", "")}
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), "identity"], capture_output=True, text=True, env=env)
        self.assertEqual(done.returncode, 2)


class Init(Case):
    def test_relative_dates_resolved(self):
        self.assertEqual(self.issue("HOM-9")["due"], "2026-12-01")
        self.assertEqual(self.issue("ANA-22")["due"], "2027-04-06")
        self.assertEqual(self.issue("ANA-40")["due"], TODAY)
        self.assertEqual(self.issue("HOM-3")["closed"], "2026-11-27")
        self.assertEqual(self.state()["config"]["today"], TODAY)
        self.assertNotIn('"today', Path(self.path).read_text().replace('"today": "2026', ""))

    def test_init_never_overwrites(self):
        before = Path(self.path).read_text()
        code, _, err = self.run_raw("init", "--seed", str(STUB_DIR / "seeds" / "team.json"), "--state", self.path)
        self.assertEqual(code, 2)
        self.assertEqual(Path(self.path).read_text(), before)

    def test_seeds_are_consistent(self):
        for name in ("household", "team"):
            seed = json.loads((STUB_DIR / "seeds" / f"{name}.json").read_text())
            teams = {t["key"]: {s["name"] for s in t["states"]} for t in seed["teams"]}
            users = {u["name"] for u in seed["users"]}
            ids = [i["id"] for i in seed["issues"]]
            self.assertEqual(len(ids), len(set(ids)))
            for each in seed["issues"]:
                self.assertIn(each["state"], teams[each["team"]], each["id"])
                for who in (each["assignee"], each["creator"]):
                    self.assertTrue(who is None or who in users, each["id"])
                for note in each["comments"]:
                    self.assertIn(note["author"], users)


if __name__ == "__main__":
    unittest.main(verbosity=1)
