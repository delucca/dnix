#!/usr/bin/env python3
"""Check that every ~/.config/ai/common path a shared Markdown file names exists in the shared tree."""

import re
import sys
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "shared")

NAMED = re.compile(r"(?:~|\$HOME|\$\{HOME\})/\.config/ai/common/([\w./-]*\w)")


def named_paths():
    for path in sorted(SHARED.rglob("*.md")):
        for target in NAMED.findall(path.read_text()):
            yield path.relative_to(SHARED), target


class CommonPathTests(unittest.TestCase):
    def test_some_file_names_a_path(self):
        self.assertTrue(list(named_paths()))

    def test_every_named_path_exists(self):
        for source, target in named_paths():
            with self.subTest(source=str(source), target=target):
                self.assertTrue((SHARED / target).exists())


if __name__ == "__main__":
    unittest.main()
