"""RX 550/540 (Lexa 699F) gets a device-id spoof in DeviceProperties on macOS 15, written once, on the card's own PCI
path (Dortania GPU buyers guide, modern-gpus/amd-gpu.md); the RX 6650 XT (73EF) works without one and is never touched."""
import os
import plistlib
import tempfile
import unittest

from p1401 import engine, policy

PATH = "PciRoot(0x0)/Pci(0x1,0x0)/Pci(0x0,0x0)"


def build(gpus, macos="24.6.0", disabled=(), add=None):
    t = tempfile.mkdtemp()
    path = os.path.join(t, "config.plist")
    cfg = {"NVRAM": {"Add": {}, "Delete": {}}, "Kernel": {"Add": [], "Patch": [], "Quirks": {}},
           "Booter": {"Quirks": {}, "MmioWhitelist": []}, "Misc": {}, "ACPI": {"Add": []},
           "UEFI": {"Drivers": [], "Quirks": {}}, "PlatformInfo": {"Generic": {}}, "DeviceProperties": {"Add": add or {}}}
    with open(path, "wb") as f:
        plistlib.dump(cfg, f)
    res = engine.BuildResult(ok=True, out_dir=t, macos_version=macos, hardware={
        "Motherboard": {"Name": "B", "Chipset": ""}, "CPU": {"Manufacturer": "Intel", "Processor Name": "i5", "Codename": ""},
        "GPU": gpus, "Network": {}}, disabled_devices=list(disabled))
    changes = policy.apply(path, res, engine.Policy())
    with open(path, "rb") as f:
        return plistlib.load(f)["DeviceProperties"]["Add"], [c["rule"] for c in changes], path, res


def card(did, path=PATH):
    g = {"Manufacturer": "AMD", "Device Type": "Discrete GPU", "Device ID": "1002-" + did}
    if path:
        g["PCI Path"] = path
    return g


class AmdSpoof(unittest.TestCase):
    def test_lexa_is_spoofed_to_baffin_little_endian(self):
        add, rules, _, _ = build({"Radeon RX 550": card("699F")}, macos="24.6.0")
        self.assertEqual(add, {PATH: {"device-id": bytes.fromhex("ff670000")}})
        self.assertIn("amd-device-id-spoof", rules)

    def test_lexa_gets_its_spoof_on_macos_26_too(self):
        # macOS 26.7.1 keeps every Lexa path (caps rows 6980-699F, Polaris12 SMC/MC firmware), so the cross-die spoof that
        # is field-proven on macOS 15 is applied on 26 as well (one macOS 26 report showing Metal is still wanted).
        add, rules, _, _ = build({"Radeon RX 550": card("699F")}, macos="25.0.0")
        self.assertTrue(add)
        self.assertIn("amd-device-id-spoof", rules)

    def test_rx_6650_xt_is_never_spoofed_because_the_field_shows_it_working(self):
        for macos in ("24.6.0", "25.0.0"):
            add, rules, _, _ = build({"RX 6650 XT": card("73EF")}, macos=macos)
            self.assertEqual((add, "amd-device-id-spoof" in rules), ({}, False))

    def test_a_native_card_a_card_without_a_pci_path_and_a_disabled_card_are_untouched(self):
        add, rules, _, _ = build({"RX 6600": card("73FF")})
        self.assertEqual((add, "amd-device-id-spoof" in rules), ({}, False))
        add, rules, _, _ = build({"RX 550": card("699F", path=None)})
        self.assertEqual((add, "amd-device-id-spoof" in rules), ({}, False))
        add, rules, _, _ = build({"RX 550": card("699F")}, disabled=["GPU: RX 550"])
        self.assertEqual((add, "amd-device-id-spoof" in rules), ({}, False))

    def test_a_second_run_changes_nothing_and_other_properties_are_kept(self):
        add, _, path, res = build({"RX 550": card("699F")}, add={PATH: {"built-in": b"\x01"}})
        self.assertEqual(add[PATH], {"built-in": b"\x01", "device-id": bytes.fromhex("ff670000")})
        changes = policy.apply(path, res, engine.Policy())
        self.assertNotIn("amd-device-id-spoof", [c["rule"] for c in changes])
        with open(path, "rb") as f:
            self.assertEqual(plistlib.load(f)["DeviceProperties"]["Add"][PATH]["device-id"], bytes.fromhex("ff670000"))


if __name__ == "__main__":
    unittest.main()
