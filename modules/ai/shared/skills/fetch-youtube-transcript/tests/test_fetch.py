#!/usr/bin/env python3
"""Test fetch.sh against a stand-in yt-dlp that writes chosen subtitle files."""

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SHARED = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[3])
FETCH = SHARED / "skills/fetch-youtube-transcript/scripts/fetch.sh"

YT_DLP = """#!/usr/bin/env bash
for a in "$@"; do
  if [[ "$a" == --print ]]; then echo "TITLE: t"; echo "DURATION: 0:01"; exit 0; fi
done
while [[ $# -gt 0 ]]; do [[ "$1" == -o ]] && out="$2"; shift; done
for lang in $FAKE_LANGS; do
  echo "{\\"events\\":[{\\"segs\\":[{\\"utf8\\":\\"text $lang\\"}]}]}" > "$out.$lang.json3"
done
"""


def fetch(langs_written, pattern):
    with tempfile.TemporaryDirectory() as bin_dir:
        stand_in = Path(bin_dir) / "yt-dlp"
        stand_in.write_text(YT_DLP)
        stand_in.chmod(stand_in.stat().st_mode | stat.S_IXUSR)
        env = dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"], FAKE_LANGS=langs_written)
        done = subprocess.run(["bash", str(FETCH), "https://example.invalid", pattern], env=env, capture_output=True, text=True)
    return done.returncode, done.stdout


class PickSub(unittest.TestCase):
    def test_all_takes_any_language(self):
        code, out = fetch("es", "all")
        self.assertEqual(code, 0)
        self.assertIn("SUBTITLES: manual (es)", out)
        self.assertIn("text es", out)

    def test_a_list_keeps_its_order_even_after_an_all_wildcard(self):
        code, out = fetch("en fr", "all.*,fr.*,en.*")
        self.assertEqual(code, 0)
        self.assertIn("SUBTITLES: manual (fr)", out)

    def test_no_subtitles_exit_3(self):
        code, _ = fetch("", "all")
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=1)
