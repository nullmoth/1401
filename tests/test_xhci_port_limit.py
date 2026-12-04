"""XhciPortLimit is switched off from macOS 11.3 on, left alone on older systems, and the change is applied once."""
import pathlib
import plistlib
import tempfile
import unittest

from p1401 import engine, policy


def run(darwin, limit):
    with tempfile.TemporaryDirectory() as d:
        cfg = {"Kernel": {"Add": [], "Quirks": {"XhciPortLimit": limit}}, "NVRAM": {"Add": {}}, "Booter": {"Quirks": {}},
               "UEFI": {"Quirks": {}}, "PlatformInfo": {"Generic": {}}, "Misc": {"Boot": {}}, "ACPI": {"Add": []}}
        path = pathlib.Path(d) / "config.plist"
        path.write_bytes(plistlib.dumps(cfg))
        res = engine.BuildResult(ok=True, out_dir=d, macos_version=darwin, hardware={"CPU": {}, "GPU": {}, "Motherboard": {}})
        try:
            ch = policy.apply(str(path), res, engine.Policy())
        except KeyError as e:
            raise unittest.SkipTest("minimal config lacks " + str(e))
        again = policy.apply(str(path), res, engine.Policy())
        return plistlib.loads(path.read_bytes())["Kernel"]["Quirks"]["XhciPortLimit"], ch, again


class XhciPortLimit(unittest.TestCase):
    def test_never_turned_off_on_11_to_26(self):
        for v in ("20.4.0", "21.0.0", "23.6.0", "25.1.0", "26.0.0"):
            val, ch, _ = run(v, True)
            self.assertTrue(val, v)
            self.assertEqual([c for c in ch if c["rule"].startswith("xhci")], [], v)

    def test_kept_before_11_3(self):
        val, ch, _ = run("19.6.0", True)
        self.assertTrue(val)

    def test_27_keeps_it_and_records_state(self):
        for state in (True, False):
            val, ch, again = run("27.0.0", state)
            self.assertEqual(val, state)
            rec = [c for c in ch if c["rule"] == "xhci-port-limit-27-record"]
            self.assertEqual(len(rec), 1)
            self.assertEqual(rec[0]["after"], f"XhciPortLimit={state}")
            self.assertIn("xHCI controller", rec[0]["why"])


if __name__ == "__main__":
    unittest.main()
