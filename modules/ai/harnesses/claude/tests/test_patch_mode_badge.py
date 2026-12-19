#!/usr/bin/env python3
"""Test patch-mode-badge against fake Bun executables."""

import atexit
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "patch-mode-badge")
HOME = tempfile.mkdtemp()
atexit.register(shutil.rmtree, HOME, ignore_errors=True)
os.environ["HOME"] = HOME

# The module text starts with a character that is not part of a name, or (A) would match into the module's name.
SITES = (
    '// @bun\nvar q=[];if(a&&b?J(Bd,{mode:m,children:c},"mode"):null;'
    'x=J(T,{children:[k," for agents"]}),q[3]=L,q[4]=v;else v=q[4];return v}'
    'function h(){return Zi?J(K,{children:" "}):null}function h2(){return Zq()?J(K,{children:" "}):null}'
    'function h3(){return a?J(K,{children:" "}):null}function h4(){return !Zn?J(K,{children:" "}):null}'
    'function h5(){return o.Zm?J(K,{children:" "}):null}'
    'const d="column",mt=1,pr=2;J(B,{flexDirection:d,marginTop:mt,paddingRight:pr});'
    'p.push(!Yu?J(Ag,{},"fg-agents"):null);p.push(!Yu?J(Bg,{},"bg-detach"):null);'
)
TRAILER = b"\n---- Bun! ----\n"


def fake_binary(js=SITES, bytecode=7):
    name, contents = b"/$bunfs/root/cli.js", js.encode()
    data = name + contents + b"B" * bytecode
    record = struct.pack("<12L", 0, len(name), len(name), len(contents), 0, 0,
                         len(name) + len(contents), bytecode, 0, 0, 0, 0) + bytes(4)
    offsets = struct.pack("<QLL", len(data) + len(record), len(data), len(record)) + bytes(16)
    return b"\x7fFAKE" + data + record + offsets + TRAILER


def bytecode_length(blob):
    opos = blob.rindex(TRAILER) - 32
    byte_count, moff, _ = struct.unpack("<QLL", blob[opos:opos + 16])
    return struct.unpack("<L", blob[opos - byte_count + moff + 28:][:4])[0]


class PatchModeBadgeTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        stubs = self.dir / "stubs"
        stubs.mkdir()
        codesign = stubs / "codesign"
        codesign.write_text("#!/bin/sh\nexit 0\n")
        codesign.chmod(codesign.stat().st_mode | stat.S_IXUSR)
        self.env = dict(os.environ, PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}")
        self.bin = self.dir / "claude"
        self.bin.write_bytes(fake_binary())
        self.marker = Path(f"{self.bin}.claude-patched3")

    def run_script(self, *args):
        return subprocess.run(["bash", str(SCRIPT), *args, str(self.bin)], env=self.env,
                              capture_output=True, text=True)

    def test_the_first_run_patches_every_site(self):
        size = self.bin.stat().st_size
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        blob = self.bin.read_bytes()
        self.assertEqual(len(blob), size)
        text = blob.decode("latin-1")
        for site in ('!!!1?J(Bd,{mode:', 'return 0}', '!1?J(K,{children:" "})',
                     '!!!1?J(K,{children:" "})', ' 0?J(K,{children:" "})', 'mt=0',
                     '!!0?J(Ag,{},"fg-agents")', '!!0?J(Bg,{},"bg-detach")'):
            self.assertIn(site, text)
        self.assertEqual(bytecode_length(blob), 0)
        self.assertEqual(self.marker.read_text().strip(), str(os.stat(self.bin).st_ino))

    def test_a_negated_guard_and_a_member_guard_are_left_alone(self):
        self.run_script()
        text = self.bin.read_bytes().decode("latin-1")
        self.assertIn('!Zn?J(K,{children:" "}):null', text)
        self.assertIn('o.Zm?J(K,{children:" "}):null', text)

    def test_a_guard_that_only_ends_like_a_name_is_left_alone(self):
        guards = ('\u03c0Zi', 'o.#Zi', 'o.abc0', 'o. Zi', '! Zi', 'o. 0', 'o.\nZi')
        extra = "".join(f'function x{i}(){{return {g}?J(K,{{children:" "}}):null}}' for i, g in enumerate(guards))
        self.bin.write_bytes(fake_binary(SITES + extra))
        self.assertEqual(self.run_script().returncode, 0)
        first = self.bin.read_bytes()
        for g in guards:
            self.assertIn(f'{g}?J(K,{{children:" "}}):null'.encode(), first)
        for _ in range(2):
            self.marker.unlink()
            self.assertEqual(self.run_script().returncode, 0)
            self.assertEqual(self.bin.read_bytes(), first)

    def test_a_site_whose_guard_ends_in_a_digit_is_not_a_patched_site(self):
        hint = SITES.index("function h(){")
        end = SITES.index("const d=")
        for guard in ("o.abc0", "o. 0", "o. !1"):
            with self.subTest(guard=guard):
                only = SITES[:hint] + f'function h6(){{return {guard}?J(K,{{children:" "}}):null}}' + SITES[end:]
                self.bin.write_bytes(fake_binary(only))
                result = self.run_script()
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("hintbar-blank", result.stderr)

    def test_later_runs_without_the_marker_change_nothing(self):
        self.assertEqual(self.run_script().returncode, 0)
        first = self.bin.read_bytes()
        for _ in range(2):
            self.marker.unlink()
            result = self.run_script()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.bin.read_bytes(), first)
            self.assertTrue(self.marker.exists())

    def test_check_reports_whether_a_patch_is_due(self):
        self.assertEqual(self.run_script("--check").returncode, 1)
        self.run_script()
        self.assertEqual(self.run_script("--check").returncode, 0)

    def test_a_missing_binary_is_not_an_error(self):
        self.bin.unlink()
        self.assertEqual(self.run_script().returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
