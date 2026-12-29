"""AMD laptops: the 0xFF000000 region stays at its address (type-14 fault at 0xFF00004C, 1401 #147), and the Intel
SSDT-PLUG tables never load on an AMD machine (AM5 hang after CoreAnalyticsHub, 1401 #21), while the builder's own
per-machine processor table does (#226)."""
import os
import plistlib
import tempfile
import unittest

from p1401 import engine, policy


def build(cpu_name, platform, devirt=True, add=None, vendor="AMD", wl=None, tables=None):
    t = tempfile.mkdtemp()
    path = os.path.join(t, "config.plist")
    os.makedirs(os.path.join(t, "ACPI"))
    for name, data in (tables or {}).items():
        with open(os.path.join(t, "ACPI", name), "wb") as f:
            f.write(data)
    cfg = {"NVRAM": {"Add": {}, "Delete": {}}, "Kernel": {"Add": [], "Patch": [], "Quirks": {}},
           "Booter": {"Quirks": {"DevirtualiseMmio": devirt, "SetupVirtualMap": True}, "MmioWhitelist": wl or []}, "Misc": {},
           "ACPI": {"Add": add or []}, "UEFI": {"Drivers": [], "Quirks": {}}, "PlatformInfo": {"Generic": {}}}
    with open(path, "wb") as f:
        plistlib.dump(cfg, f)
    res = engine.BuildResult(ok=True, out_dir=t, macos_version="24.6.0", hardware={
        "Motherboard": {"Name": "Some Board", "Chipset": "", "Platform": platform},
        "CPU": {"Manufacturer": vendor, "Processor Name": cpu_name, "Codename": ""}, "GPU": {}})
    changes = policy.apply(path, res, engine.Policy())
    with open(path, "rb") as f:
        return plistlib.load(f), [c["rule"] for c in changes]


ZEN4_LAPTOP = "AMD Ryzen 9 8945HX with Radeon Graphics"
ZEN4_DESKTOP = "AMD Ryzen 7 7800X3D 8-Core Processor"
def ssdt(oem, table_id):
    body = b"\x10\x05\\_SB_"    # a stand-in body; only the header is read
    t = bytearray(b"SSDT" + (36 + len(body)).to_bytes(4, "little") + b"\x02\x00" + oem + table_id + (0x3000).to_bytes(4, "little")
                  + b"INTL" + (1).to_bytes(4, "little") + body)
    t[9] = (-sum(t)) & 0xFF
    return bytes(t)


PLUG = [{"Comment": "", "Enabled": True, "Path": "SSDT-PLUG-ALT.aml"}, {"Comment": "", "Enabled": True, "Path": "SSDT-EC.aml"}]


class AmdLaptopMmio(unittest.TestCase):
    def test_a_zen4_laptop_whitelists_0xff000000(self):
        cfg, rules = build(ZEN4_LAPTOP, "Laptop")
        self.assertEqual([(w["Address"], w["Enabled"]) for w in cfg["Booter"]["MmioWhitelist"]], [(0xFF000000, True)])
        self.assertIn("amd-laptop-mmio-ff000000", rules)

    def test_a_desktop_and_an_intel_laptop_get_no_such_entry(self):
        for name, platform, vendor in ((ZEN4_DESKTOP, "Desktop", "AMD"), ("Intel(R) Core(TM) i9-13900HX", "Laptop", "Intel")):
            cfg, rules = build(name, platform, vendor=vendor)
            self.assertEqual(cfg["Booter"]["MmioWhitelist"], [], name)
            self.assertNotIn("amd-laptop-mmio-ff000000", rules)

    def test_zen3_laptops_keep_devirtualisation_off_so_nothing_is_whitelisted(self):
        cfg, rules = build("AMD Ryzen 7 5800H with Radeon Graphics", "Laptop", devirt=False)
        self.assertFalse(cfg["Booter"]["Quirks"]["DevirtualiseMmio"])
        self.assertFalse(any(w["Enabled"] for w in cfg["Booter"]["MmioWhitelist"]))

    def test_an_existing_entry_is_switched_on_not_duplicated_and_a_second_pass_changes_nothing(self):
        cfg, _ = build(ZEN4_LAPTOP, "Laptop", wl=[{"Address": 0xFF000000, "Comment": "x", "Enabled": False}])
        self.assertEqual([(w["Address"], w["Enabled"]) for w in cfg["Booter"]["MmioWhitelist"]], [(0xFF000000, True)])


class AmdPlugOff(unittest.TestCase):
    def test_ssdt_plug_alt_is_off_on_amd_and_other_tables_stay_on(self):
        for name, platform in ((ZEN4_DESKTOP, "Desktop"), (ZEN4_LAPTOP, "Laptop")):
            cfg, rules = build(name, platform, add=[dict(e) for e in PLUG])
            self.assertEqual({e["Path"]: e["Enabled"] for e in cfg["ACPI"]["Add"]}, {"SSDT-PLUG-ALT.aml": False, "SSDT-EC.aml": True})
            self.assertIn("amd-ssdt-plug-off", rules)

    def test_the_builders_own_cpu_table_stays_on_and_the_others_go_off(self):
        # #226 (Ryzen 5 7500F, B650, 3.4.1): the stick's SSDT-PLUG-ALT was the builder's per-machine table (OEM ZPSS,
        # CpuPlugA, one Processor per thread); switched off, the boot froze after "CoreAnalyticsHub start completed"
        add = [{"Comment": "", "Enabled": True, "Path": "SSDT-PLUG-ALT.aml"}, {"Comment": "", "Enabled": True, "Path": "SSDT-PLUG.aml"},
               {"Comment": "", "Enabled": True, "Path": "SSDT-EC.aml"}]
        for name, platform in ((ZEN4_DESKTOP, "Desktop"), (ZEN4_LAPTOP, "Laptop")):
            cfg, rules = build(name, platform, add=[dict(e) for e in add],
                               tables={"SSDT-PLUG-ALT.aml": ssdt(b"ZPSS\0\0", b"CpuPlugA"), "SSDT-PLUG.aml": ssdt(b"ZPSS\0\0", b"CpuPlug\0")})
            self.assertEqual({e["Path"]: e["Enabled"] for e in cfg["ACPI"]["Add"]},
                             {"SSDT-PLUG-ALT.aml": True, "SSDT-PLUG.aml": False, "SSDT-EC.aml": True})
            self.assertIn("amd-ssdt-plug-off", rules)

    def test_a_static_template_under_the_same_name_still_goes_off(self):
        # #21: a hand-made EFI carried OpenCore's 64-processor sample; same file name, different table
        for oem, tid in ((b"ACDT  ", b"CpuPlugA"), (b"ZPSS\0\0", b"CpuPlug\0")):
            cfg, rules = build(ZEN4_DESKTOP, "Desktop", add=[dict(e) for e in PLUG], tables={"SSDT-PLUG-ALT.aml": ssdt(oem, tid)})
            self.assertFalse(cfg["ACPI"]["Add"][0]["Enabled"], (oem, tid))
            self.assertIn("amd-ssdt-plug-off", rules)

    def test_intel_keeps_its_plug_table(self):
        cfg, rules = build("Intel(R) Core(TM) i7-4770K", "Desktop", add=[dict(e) for e in PLUG], vendor="Intel")
        self.assertTrue(all(e["Enabled"] for e in cfg["ACPI"]["Add"]))
        self.assertNotIn("amd-ssdt-plug-off", rules)


if __name__ == "__main__":
    unittest.main()
