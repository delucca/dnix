#!/usr/bin/env python3
"""Test validate.sh against stand-in mmdc and npx programs."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
SCRIPT = SHARED / "skills/draw-diagram/scripts/validate.sh"
BASH = shutil.which("bash")

PASSING = '#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -o ] && : >"$2"; shift; done\nexit 0\n'
FAILING = '#!/bin/sh\necho "Parse error on line 1" >&2\nexit 1\n'
BSD_MKTEMP = """#!/bin/sh
# BSD mktemp randomises only a trailing run of X; any other template is taken literally and must not exist.
for last; do :; done
case "$last" in
  *XXXXXX) exec REAL "$@" ;;
esac
[ -e "$last" ] && { echo "mktemp: mkstemp failed on $last: File exists" >&2; exit 1; }
if [ "$1" = -d ]; then mkdir "$last"; else : >"$last"; fi
printf '%s\\n' "$last"
"""
MARKING = '#!/bin/sh\necho npx-ran\nexit 0\n'


class Env:
    def __init__(self, test):
        self.root = Path(tempfile.mkdtemp())
        test.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.tmp = self.root / "tmp"
        self.tmp.mkdir()
        self.fake = self.root / "fake"
        self.fake.mkdir()
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("rm", "cat"):
            (tools / name).symlink_to(shutil.which(name))
        mktemp = tools / "mktemp"
        mktemp.write_text(BSD_MKTEMP.replace("REAL", shutil.which("mktemp")))
        mktemp.chmod(0o755)
        self.tools = tools
        self.input = self.root / "a.mmd"
        self.input.write_text("graph TD\n  A --> B\n")

    def stand_in(self, name, body):
        path = self.fake / name
        path.write_text(body)
        path.chmod(0o755)

    def run(self, *args, **extra):
        env = {"PATH": f"{self.fake}:{self.tools}", "TMPDIR": str(self.tmp), **extra}
        return subprocess.run([BASH, str(SCRIPT), *args, str(self.input)],
                              env=env, capture_output=True, text=True, timeout=30)


class TempFolderTests(unittest.TestCase):
    def test_every_mktemp_template_ends_in_its_x_run(self):
        templates = re.findall(r'mktemp\s+(?:-d\s+)?"([^"]+)"', SCRIPT.read_text())
        self.assertTrue(templates)
        for t in templates:
            self.assertRegex(t, r"X{6}$", t)

    def test_valid_diagram_prints_valid_and_leaves_nothing_behind(self):
        env = Env(self)
        env.stand_in("mmdc", PASSING)
        r = env.run()
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "valid"), r.stderr)
        self.assertEqual(list(env.tmp.iterdir()), [])

    def test_stale_files_do_not_break_a_run(self):
        env = Env(self)
        env.stand_in("mmdc", PASSING)
        for name in ("draw-diagram-puppeteer.XXXXXX.json", "draw-diagram-out.XXXXXX.svg",
                     "draw-diagram-err.XXXXXX.log"):
            (env.tmp / name).write_text("")
        r = env.run()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_failing_mmdc_exits_one_with_its_message(self):
        env = Env(self)
        env.stand_in("mmdc", FAILING)
        r = env.run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("Parse error on line 1", r.stderr)
        self.assertEqual(list(env.tmp.iterdir()), [])


class RunnerTests(unittest.TestCase):
    def test_no_mmdc_and_no_npx_exits_two(self):
        env = Env(self)
        self.assertEqual(env.run().returncode, 2)

    def test_npx_runs_only_when_opted_in(self):
        env = Env(self)
        env.stand_in("npx", MARKING)
        self.assertEqual(env.run().returncode, 2)
        r = env.run(MERMAID_USE_NPX="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("npx-ran", r.stdout)

    def test_mmdc_wins_over_npx(self):
        env = Env(self)
        env.stand_in("mmdc", PASSING)
        env.stand_in("npx", FAILING)
        r = env.run(MERMAID_USE_NPX="1")
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
