"""The 'another program is using the stick' stop names programs running from the stick when it can. Windows is not
needed: the PowerShell call is replaced by a fake runner."""
import types
import unittest

from p1401 import stick_holders as sh

VOL = r"\\?\Volume{12345678-1234-1234-1234-123456789abc}" + "\\"


def runner(stdout="", rc=0, boom=None):
    def run(cmd, **kw):
        if boom:
            raise boom
        return types.SimpleNamespace(returncode=rc, stdout=stdout)
    return run


class Holders(unittest.TestCase):
    def test_names_are_listed_and_deduplicated(self):
        self.assertEqual(sh.holder_names(VOL, runner("setup\nrufus\nsetup\n")), ["setup", "rufus"])

    def test_sentence_names_them(self):
        self.assertIn("setup, rufus", sh.describe(["setup", "rufus"]))
        self.assertEqual(sh.describe([]), "")

    def test_failures_and_odd_output_give_nothing(self):
        self.assertEqual(sh.holder_names(VOL, runner(rc=1)), [])
        self.assertEqual(sh.holder_names(VOL, runner(boom=OSError("no powershell"))), [])
        self.assertEqual(sh.holder_names(VOL, runner("$(evil)\n; rm\n")), [])
        self.assertEqual(sh.holder_names(VOL, runner("")), [])

    def test_a_path_that_is_not_a_volume_guid_never_reaches_powershell(self):
        called = []
        for bad in ("C:\\", "\\\\?\\Volume{x'; calc; '}\\", "", None):
            self.assertEqual(sh.holder_names(bad, lambda *a, **k: called.append(a)), [])
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
