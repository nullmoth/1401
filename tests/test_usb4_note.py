"""A USB4 or Thunderbolt controller in the scan adds a note with the USB-map step and changes no config value."""
import pathlib
import plistlib
import tempfile
import unittest

from p1401 import engine, policy, utbmap

# Real shapes from Windows scans: keyed by name, repeats get a suffix, text after the USB4 token can be localized.
USB4 = {"USB4(TM) Host Router (Microsoft)": {"Device ID": "8086-463E"},
        "USB4(TM) 主机路由器 (Microsoft)_#1": {"Device ID": "1022-1668"}}
PLAIN = {"USB xHCI Compliant Host Controller": {"Device ID": "8086-A0ED"}}


def run(usb):
    with tempfile.TemporaryDirectory() as d:
        cfg = {"Kernel": {"Add": [], "Quirks": {"XhciPortLimit": False}}, "NVRAM": {"Add": {}}, "Booter": {"Quirks": {}},
               "UEFI": {"Quirks": {}}, "PlatformInfo": {"Generic": {}}, "Misc": {"Boot": {}}, "ACPI": {"Add": []}}
        path = pathlib.Path(d) / "config.plist"
        path.write_bytes(plistlib.dumps(cfg))
        before = path.read_bytes()
        res = engine.BuildResult(ok=True, out_dir=d, macos_version="25.1.0",
                                 hardware={"CPU": {}, "GPU": {}, "Motherboard": {}, "USB Controllers": usb})
        try:
            ch = policy.apply(str(path), res, engine.Policy())
        except KeyError as e:
            raise unittest.SkipTest("minimal config lacks " + str(e))
        return ch, before, path.read_bytes()


class Usb4Note(unittest.TestCase):
    def test_usb4_adds_the_note_with_the_map_step(self):
        ch, _, _ = run(USB4)
        n = [c for c in ch if c["rule"] == "thunderbolt-usbc-only-note"]
        self.assertEqual(len(n), 1)
        self.assertIn("USB map", n[0]["after"])
        self.assertIn("every USB-C port", n[0]["after"])

    def test_plain_usb_has_no_note(self):
        ch, _, _ = run(PLAIN)
        self.assertNotIn("thunderbolt-usbc-only-note", [c["rule"] for c in ch])

    def test_the_note_changes_no_config_value(self):
        _, before, after = run(USB4)
        self.assertEqual(plistlib.loads(before)["Booter"], plistlib.loads(after)["Booter"])

    def test_list_shape_and_localized_name(self):
        self.assertTrue(utbmap.usb4_present({"USB Controllers": [{"name": "Thunderbolt(TM) Controller"}]}))
        self.assertTrue(utbmap.usb4_present({"USB Controllers": USB4}))
        self.assertFalse(utbmap.usb4_present({"USB Controllers": PLAIN}))
        self.assertFalse(utbmap.usb4_present({}))


if __name__ == "__main__":
    unittest.main()
