"""A download holding two kexts with the same name builds with the first, instead of stopping (WinError 183)."""
import os, tempfile, types, unittest

from p1401 import engine


class KeepFirst(unittest.TestCase):
    def test_second_same_name_kext_is_skipped_and_the_first_kept(self):
        mod = types.SimpleNamespace(shutil=__import__("shutil"))
        engine._keep_first_kext(mod)
        with tempfile.TemporaryDirectory() as t:
            a, b, dst = (os.path.join(t, x) for x in ("a/x.kext", "b/x.kext", "out/x.kext"))
            for d, tag in ((a, "first"), (b, "second")):
                os.makedirs(d); open(os.path.join(d, "tag"), "w").write(tag)
            os.makedirs(os.path.dirname(dst))
            mod.shutil.move(a, dst)
            mod.shutil.move(b, dst)
            self.assertEqual(open(os.path.join(dst, "tag")).read(), "first")
            self.assertFalse(os.path.exists(os.path.join(dst, "x.kext")))

    def test_a_download_never_replaces_the_engines_own_macserial(self):
        # 1401 #238: the engine moved OpenCorePkg's macserial.exe over Scripts/macserial.exe during Build, and the next
        # start refused ("changed: engine/app/upstream/OpCore-Simplify/Scripts/macserial.exe")
        with tempfile.TemporaryDirectory() as t:
            scripts = os.path.join(t, "Scripts"); os.makedirs(scripts)
            mod = types.SimpleNamespace(shutil=__import__("shutil"), __file__=os.path.join(scripts, "gathering_files.py"))
            engine._keep_first_kext(mod)
            shipped, fresh = os.path.join(scripts, "macserial.exe"), os.path.join(t, "temp", "Utilities", "macserial.exe")
            os.makedirs(os.path.dirname(fresh))
            open(shipped, "w").write("shipped"); open(fresh, "w").write("downloaded")
            mod.shutil.move(fresh, shipped)
            self.assertEqual(open(shipped).read(), "shipped")
            # control: a file not already in the engine's folder still moves there, and moves elsewhere still replace
            other = os.path.join(t, "temp", "Utilities", "macserial.linux"); open(other, "w").write("downloaded")
            mod.shutil.move(other, os.path.join(scripts, "macserial.linux"))
            self.assertTrue(os.path.exists(os.path.join(scripts, "macserial.linux")))
            a, b = os.path.join(t, "a.txt"), os.path.join(t, "b.txt")
            open(a, "w").write("new"); open(b, "w").write("old"); mod.shutil.move(a, b)
            self.assertEqual(open(b).read(), "new")

    def test_control_other_moves_are_untouched(self):
        mod = types.SimpleNamespace(shutil=__import__("shutil"))
        engine._keep_first_kext(mod)
        with tempfile.TemporaryDirectory() as t:
            src, dst = os.path.join(t, "f.txt"), os.path.join(t, "g.txt")
            open(src, "w").write("x"); mod.shutil.move(src, dst)
            self.assertTrue(os.path.exists(dst) and not os.path.exists(src))
            self.assertIs(mod.shutil.rmtree, __import__("shutil").rmtree)


if __name__ == "__main__":
    unittest.main()
