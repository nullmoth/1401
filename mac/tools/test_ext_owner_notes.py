#!/usr/bin/env python3
"""A kext in /Library/Extensions that is not root:wheel, or that others can write, is named before every auxiliary
collection is made (driver #721: kexts restored by an ordinary user were silently left out by kmutil, and the boot said
"Kexts in auxKC not all approved", which read like a signature problem). Runs the production function on temp folders."""
import os
import pathlib
import subprocess
import tempfile
import unittest

S = (pathlib.Path(__file__).resolve().parents[1] / "Resources/nullmoth-setup.sh").read_text()


def cut(start, end):
    assert S.count(start) == 1, f"anchor moved: {start[:50]}"
    i = S.index(start)
    return S[i:S.index(end, i)]


FN = cut("ext_owner_notes() {", "  done; }\n") + "  done; }\n"


def run(folder, stat_out=None):
    fake = f'stat() {{ echo "{stat_out}"; }}\n' if stat_out else ""
    script = 'note() { echo "NOTE $*"; }\n' + fake + FN + f'\next_owner_notes "{folder}"\n'
    return subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True, timeout=30).stdout


class ExtOwnerNotes(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.t, "NVDAGM100HalWeb.kext", "Contents"))

    def test_a_kext_owned_by_an_ordinary_user_is_named_with_the_fix(self):
        out = run(self.t)                      # created by this (non-root) user, as in the report (rj:staff)
        self.assertIn("NOTE NVDAGM100HalWeb.kext is ", out)
        self.assertIn("not all approved", out)
        self.assertIn("sudo chown -R root:wheel", out)

    def test_a_root_owned_kext_others_can_write_is_named(self):
        self.assertIn("NVDAGM100HalWeb.kext is root:wheel drwxrwxr-x", run(self.t, "root:wheel drwxrwxr-x"))
        self.assertIn("NOTE", run(self.t, "root:wheel drwxr-xrwx"))

    def test_control_root_wheel_closed_to_others_and_non_kexts_are_quiet(self):
        self.assertEqual(run(self.t, "root:wheel drwxr-xr-x"), "")
        empty = tempfile.mkdtemp()
        pathlib.Path(empty, "readme.txt").write_text("x")
        self.assertEqual(run(empty), "")

    def test_it_runs_before_every_collection_is_made(self):
        calls = [line for line in S.splitlines() if line.strip().startswith("ext_owner_notes ")]
        self.assertEqual(S.count("kmutil create -n aux"), len(calls))


if __name__ == "__main__":
    unittest.main()
