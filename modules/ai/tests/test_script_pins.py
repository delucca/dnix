#!/usr/bin/env python3
"""Check that every skill script pins its inline dependencies and bounds their resolution."""

import re
import sys
import tomllib
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "harnesses/shared")

BLOCK = re.compile(r"^# /// script\n((?:#.*\n)+?)# ///$", re.MULTILINE)
PINNED = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[^\]]+\])?==[0-9][^*,;\s]*$")
CUTOFF = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def blocks():
    files = [*SHARED.glob("skills/*/scripts/*.py"), *SHARED.glob("lib/*.py")]
    for path in sorted(files):
        match = BLOCK.search(path.read_text())
        if match:
            text = "".join(line[2:] if line.startswith("# ") else line[1:] for line in match.group(1).splitlines(True))
            yield path, tomllib.loads(text)


class ScriptPinTests(unittest.TestCase):
    def test_scripts_with_inline_metadata_exist(self):
        self.assertTrue(list(blocks()))

    def test_every_dependency_is_pinned_exactly(self):
        for path, meta in blocks():
            for dep in meta.get("dependencies", []):
                with self.subTest(script=str(path.relative_to(SHARED)), dep=dep):
                    self.assertRegex(dep, PINNED)

    def test_every_script_with_dependencies_has_a_resolution_cutoff(self):
        for path, meta in blocks():
            if meta.get("dependencies"):
                cutoff = meta.get("tool", {}).get("uv", {}).get("exclude-newer")
                with self.subTest(script=str(path.relative_to(SHARED))):
                    self.assertIsInstance(cutoff, str)
                    self.assertRegex(cutoff, CUTOFF)


if __name__ == "__main__":
    unittest.main(verbosity=2)
