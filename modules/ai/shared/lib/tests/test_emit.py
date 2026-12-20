#!/usr/bin/env python3
"""Test emit's inline limit, spill file and cache folder."""

import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

LIB = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.argv = sys.argv[:1]
os.environ["HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(LIB))
import emit  # noqa: E402


def run(fn, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        fn(*args, **kwargs)
    return out.getvalue()


class EmitToTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_a_short_payload_prints_inline(self):
        self.assertEqual(run(emit.emit_to, self.dir, "x", "hello"), "hello\n")
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_the_limit_counts_bytes(self):
        text = "é" * 30
        self.assertEqual(run(emit.emit_to, self.dir, "x", text, inline_limit=59).count("saved to"), 1)
        self.assertEqual(run(emit.emit_to, self.dir, "x", text, inline_limit=60), text + "\n")

    def test_the_header_of_a_spill_names_its_length_in_bytes(self):
        text = "é" * 30
        header = run(emit.emit_to, self.dir, "x", text, inline_limit=10).splitlines()[0]
        self.assertIn("60 bytes", header)

    def test_a_label_with_separators_gives_one_file_in_the_folder(self):
        run(emit.emit_to, self.dir, "a/b c", "x" * 100, inline_limit=10)
        files = list(self.dir.iterdir())
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].name.endswith("-a_b_c.json"))

    def test_none_prints_an_empty_response_note(self):
        self.assertEqual(run(emit.emit_to, self.dir, "x", None), "(empty response)\n")

    def test_a_dict_prints_as_indented_json(self):
        self.assertEqual(run(emit.emit_to, self.dir, "x", {"a": 1}), '{\n  "a": 1\n}\n')


class SecureCacheDirTest(unittest.TestCase):
    def test_creates_the_folder_private(self):
        path = emit.secure_cache_dir("fresh")
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_resets_an_open_folder_to_private(self):
        path = Path.home() / ".cache" / "open-cm"
        path.mkdir(parents=True)
        path.chmod(0o755)
        emit.secure_cache_dir("open")
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)

    def test_removes_an_old_file_and_keeps_a_fresh_one(self):
        path = emit.secure_cache_dir("prune")
        old, new = path / "old", path / "new"
        old.write_text("x")
        new.write_text("x")
        age = time.time() - 30 * 86400
        os.utime(old, (age, age))
        emit.secure_cache_dir("prune")
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())

    def test_exits_on_a_symlink(self):
        target = Path(tempfile.mkdtemp())
        link = Path.home() / ".cache" / "link-cm"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
        with self.assertRaises(SystemExit):
            emit.secure_cache_dir("link")


if __name__ == "__main__":
    unittest.main(verbosity=2)
