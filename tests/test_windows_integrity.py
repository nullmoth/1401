"""The elevated Windows app runs its Python engine from beside the exe: the manifest check must refuse a changed file, a
planted .pth/.dll/.py and a missing file, and accept the folder the build produced. The C# check (Engine.CheckEngineIntegrity)
follows tools/engine_integrity.py rule for rule; the C# itself is not compiled here (no .NET SDK), so the wiring is asserted
from the source text."""
import hashlib, json, os, pathlib, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import engine_integrity  # noqa: E402


def build(home):
    files = {"engine/app/p1401/x.py": b"print('x')\n", "engine/python/python.exe": b"MZ", "1401.exe": b"MZ1401", "README.txt": b"hi"}
    listed = {}
    for rel, data in files.items():
        p = pathlib.Path(home, *rel.split("/")); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
        listed[rel] = hashlib.sha256(data).hexdigest()
    pathlib.Path(home, "BUILD-MANIFEST.json").write_text(json.dumps({"version": "x", "files": listed}))
    return listed


class Integrity(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.home = self.t.name; build(self.home)
    def tearDown(self): self.t.cleanup()

    def test_the_folder_the_build_made_is_accepted(self):
        self.assertEqual(engine_integrity.check(self.home), [])

    def test_one_flipped_byte_in_an_engine_file_is_refused(self):
        p = pathlib.Path(self.home, "engine/app/p1401/x.py"); p.write_bytes(b"print('y')\n")
        self.assertEqual(engine_integrity.check(self.home), ["changed: engine/app/p1401/x.py"])

    def test_a_planted_pth_dll_or_py_is_refused(self):
        for name in ("evil.pth", "engine/python/Lib/site-packages/evil.dll", "engine/app/p1401/new.py"):
            p = pathlib.Path(self.home, name if name.startswith("engine/") else "engine/python/" + name)
            p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b"x")
            self.assertTrue(any("not in the build manifest" in m for m in engine_integrity.check(self.home)), name)
            p.unlink()
        self.assertEqual(engine_integrity.check(self.home), [])

    def test_a_replaced_exe_and_a_missing_file_are_refused(self):
        pathlib.Path(self.home, "1401.exe").write_bytes(b"MZ-other")
        pathlib.Path(self.home, "engine/python/python.exe").unlink()
        got = engine_integrity.check(self.home)
        self.assertIn("changed: 1401.exe", got); self.assertIn("missing: engine/python/python.exe", got)

    def test_no_manifest_and_a_traversing_manifest_are_refused_not_passed(self):
        os.remove(pathlib.Path(self.home, "BUILD-MANIFEST.json"))
        self.assertTrue(engine_integrity.check(self.home)[0].startswith("BUILD-MANIFEST.json cannot be read"))
        pathlib.Path(self.home, "BUILD-MANIFEST.json").write_text(json.dumps({"files": {"../../x": "0" * 64}}))
        self.assertTrue(any("unsafe path" in m for m in engine_integrity.check(self.home)))

    def test_the_app_checks_before_it_starts_python_and_has_only_a_typed_flag_to_skip(self):
        src = (ROOT / "windows/App/Engine.cs").read_text()
        self.assertLess(src.index("var refused = CheckEngineIntegrity();"), src.index("new ProcessStartInfo(Python"))
        self.assertIn('arg == "--skip-integrity"', src)
        self.assertNotIn("GetEnvironmentVariable(\"A1401_SKIP", src)   # never an environment variable

    def test_the_release_build_runs_the_same_check_on_what_it_packages(self):
        src = (ROOT / "tools/windows_release.py").read_text()
        self.assertIn("engine_integrity.check(str(root))", src)


if __name__ == "__main__":
    unittest.main()
