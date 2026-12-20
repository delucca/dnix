#!/usr/bin/env python3
"""Check organize-work's text against use-linear's commands and the stub tracker's, without a network."""

import sys

sys.dont_write_bytecode = True

import os  # noqa: E402
from pathlib import Path  # noqa: E402
import re  # noqa: E402
import shlex  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

SHARED = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
sys.argv = sys.argv[:1]
SKILLS = SHARED / "skills"
WORK = SKILLS / "organize-work"
LINEAR = (SKILLS / "use-linear" / "scripts" / "linear.py").read_text()
STUB = WORK / "tests" / "stub-tracker"
OPERATIONS = ["identity", "names", "read an issue", "list open issues", "list recurring issues", "read a project",
              "wider reads", "create", "comment", "update", "move team", "set plan", "set project status",
              "post project update", "create project", "edit project", "relate issues"]


def linear_commands():
    return set(re.findall(r'command\("([\w-]+)"', LINEAR)) | {"delete", "archive"}


def outside_fences(text):
    kept, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            kept.append(line)
    return kept


def operations_table():
    rows = []
    for line in (WORK / "references" / "tracker.md").read_text().split("## Operations")[1].split("\n## ")[0].splitlines():
        if line.startswith("|") and not line.startswith("|---") and "Operation" not in line:
            rows.append([c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))])
    return rows


class Contract(unittest.TestCase):
    def test_use_linear_named_on_two_lines_of_the_skill(self):
        lines = [x for x in (WORK / "SKILL.md").read_text().splitlines() if "use-linear" in x]
        self.assertEqual(len(lines), 2, lines)
        for line in lines:
            self.assertIn("tracker", line)

    def test_skill_names_no_use_linear_command(self):
        commands = linear_commands()
        self.assertLessEqual({"whoami", "issues", "query", "set-plan"}, commands)
        for line in outside_fences((WORK / "SKILL.md").read_text()):
            self.assertNotRegex(line, r"(?<![\w-])--[a-z]", line)
            self.assertNotRegex(line, r"\b(whoami|query|set-plan|linear\.py)\b", line)
            self.assertNotRegex(line, r"use-linear`? +`?(%s)\b" % "|".join(map(re.escape, commands)), line)
            for span in re.findall(r"`([^`]+)`", line):
                self.assertFalse(set(span.lower().split()) & commands, line)

    def test_tracker_operations_table(self):
        rows = operations_table()
        self.assertEqual(len(rows), len(OPERATIONS))
        for row, name in zip(rows, OPERATIONS):
            self.assertEqual(re.sub(r"[*]|\s*\(optional\)", "", row[0]).strip(), name)
        commands = linear_commands()
        for row in rows:
            for span in re.findall(r"`([^`]+)`", row[2]):
                for part in re.split(r",\s*", span):
                    words = part.split()
                    if words and re.fullmatch(r"[a-z][a-z-]*", words[0]):
                        self.assertIn(words[0], commands, part)
                    for flag in re.findall(r"--[\w-]+", part):
                        self.assertIn(f'"{flag}"', LINEAR, flag)

    def test_eval_cases_numbered_without_a_gap(self):
        numbers = [int(n) for n in re.findall(r"^(\d+)\. \*\*", (WORK / "tests" / "eval-prompts.md").read_text(), re.M)]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        self.assertGreaterEqual(len(numbers), 65)

    def test_no_skill_md_under_tests(self):
        for path in (WORK / "tests").rglob("*"):
            self.assertNotEqual(path.name.lower(), "skill.md", path)

    def test_fixture_shows_only_commands_the_stub_runs(self):
        env = {"PATH": os.environ.get("PATH", "")}
        script = str(STUB / "stub_tracker.py")
        sandbox = tempfile.mkdtemp()
        state = os.path.join(sandbox, "state.json")
        subprocess.run([sys.executable, "-B", script, "init", "--seed", str(STUB / "seeds" / "team.json"), "--state", state],
                       check=True, capture_output=True, env=env)
        env["STUB_TRACKER_STATE"] = state

        def stub(*args):
            return subprocess.run([sys.executable, "-B", script, *args], capture_output=True, text=True, env=env)

        listed = set(re.findall(r"^\s{4}([a-z][a-z-]*)\s{2,}", stub("--help").stdout, re.M))
        shown = 0
        for line in (STUB / "stub-tracker.skill.md").read_text().splitlines():
            found = re.search(r"python3 \$SCRIPT (.+)", line)
            if found:
                words = shlex.split(found.group(1), comments=True)
                if words and not words[0].startswith("<"):
                    shown += 1
                    self.assertIn(words[0], listed, line)
                    self.assertNotEqual(stub(*words).returncode, 2, line)
            elif line.startswith("`create` and `update` take"):
                for part in line.split(";"):
                    op = "create" if "`create` takes" in part or part.startswith("`create` and") else "update"
                    ops = ("create", "update") if part.startswith("`create` and") else (op,)
                    for flag in re.findall(r"`(--[\w-]+)`", part):
                        for each in ops:
                            self.assertIn(flag, stub(each, "--help").stdout, line)
        self.assertGreater(shown, 15)


if __name__ == "__main__":
    unittest.main(verbosity=1)
