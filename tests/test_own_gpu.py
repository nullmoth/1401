"""NullMoth's experimental GPU drivers go into the EFI switched off, only for the card they are for, all or nothing.

Set EFI_GPU_DRIVERS_ZIP=<the built NullMoth-EFI-GPU-drivers.zip> to also check the pin against the real package."""
import hashlib
import io
import os
import pathlib
import plistlib
import tempfile
import unittest
import zipfile
from unittest import mock

from p1401 import own_gpu as og

ROOT = pathlib.Path(__file__).resolve().parents[1]

ALL_KEXTS = [k for kexts, _, _ in og.DRIVERS.values() for k in kexts]


def package(tamper=None, drop=None):
    buf, sums = io.BytesIO(), []
    with zipfile.ZipFile(buf, "w") as z:
        for k in ALL_KEXTS:
            if k == drop:
                continue
            body = f"ours {k}".encode()
            z.writestr(f"Kexts/{k}.kext/Contents/MacOS/{k}", b"changed" if k == tamper else body)
            z.writestr(f"Kexts/{k}.kext/Contents/Info.plist", "<plist/>")
            sums.append(f"{hashlib.sha256(body).hexdigest()}  {k}.kext")
        z.writestr("SHA256SUMS", "\n".join(sums) + "\n")
    data = buf.getvalue()
    return data, {"version": "t", "url": "https://nullmothsystems.com/mirror/x", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def efi(root, kexts):
    oc = pathlib.Path(root, "EFI", "OC")
    (oc / "Kexts").mkdir(parents=True, exist_ok=True)
    for n in kexts:
        (oc / "Kexts" / f"{n}.kext" / "Contents").mkdir(parents=True)
    cfg = {"Kernel": {"Add": [{"BundlePath": f"{n}.kext", "Enabled": True} for n in kexts]}}
    (oc / "config.plist").write_bytes(plistlib.dumps(cfg, sort_keys=False))
    return oc


def gpus(*ids):
    return {"GPU": {f"g{i}": {"Device ID": d} for i, d in enumerate(ids)}}


class KeepCards(unittest.TestCase):
    """The engine powers off (SSDT) or disable-gpu's a GPU macOS has no driver for; ours must still find the card."""
    D = {"Discrete GPU: AMD Radeon RX 6500 XT": {"Device ID": "1002-743F", "PCI Path": "x"},
         "Integrated GPU: AMD Radeon 680M": {"Device ID": "1002-1681"},
         "Integrated GPU: Intel UHD 750": {"Device ID": "8086-4C8A"},
         "Discrete GPU: NVIDIA GeForce GT 1030": {"Device ID": "10DE-1D01"},
         "Network: Intel AX211": {"Device ID": "8086-51F0"},
         "Storage: AMD 1681 lookalike": {"Device ID": "1002-1681"}}

    def test_a_gpu_one_of_our_drivers_is_for_stays_on_and_reaches_place(self):
        left, kept = og.keep_cards(dict(self.D), "25.0.0")
        self.assertEqual(kept, {"1002-743F", "1002-1681", "8086-4C8A"})
        self.assertEqual(sorted(left), ["Discrete GPU: NVIDIA GeForce GT 1030", "Network: Intel AX211", "Storage: AMD 1681 lookalike"])

    def test_negative_controls_other_gpus_and_non_gpus_stay_switched_off(self):
        left, kept = og.keep_cards({k: v for k, v in self.D.items() if "1030" in k or "AX211" in k}, "25.0.0")
        self.assertEqual(kept, set()); self.assertEqual(len(left), 2)

    def test_macos_15_keeps_only_cards_a_driver_runs_on_there(self):
        left, kept = og.keep_cards(dict(self.D), "24.0.0")
        self.assertEqual(kept, {"8086-4C8A"})                 # Rocket Lake runs on 15; Navi 24 and RDNA 2 iGPU do not
        self.assertIn("Discrete GPU: AMD Radeon RX 6500 XT", left)

    def test_engine_keeps_them_before_acpi_and_passes_them_to_place(self):
        eng = (ROOT / "p1401" / "engine.py").read_text()
        self.assertLess(eng.index("own_gpu.keep_cards(disabled, mv)"), eng.index("community.reclaim(cust, disabled"))
        self.assertIn("kept=getattr(sel, \"gpu_kept\", ())", eng)


class Place(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup)

    def run_place(self, kexts, cust, data=None, pin=None, macos=None):
        oc = efi(self.t.name, kexts)
        if data is None:
            data, pin = package()
        notices = []
        with mock.patch.object(og, "PACKAGE", pin):
            names = og.place(self.t.name, notices, cust, fetch=lambda url: data, macos=macos)
        return oc, names, notices, plistlib.loads((oc / "config.plist").read_bytes())["Kernel"]["Add"]

    def test_each_card_gets_its_own_driver_switched_off(self):
        for dev, name in (("1002-73DF", "Navi2xEnabler"), ("1002-1681", "RDNA2iGPU"), ("1002-15D8", "NMVegaAPU"),
                          ("1002-744C", "AMDRadeonRDNA3"), ("1002-15BF", "AMDRadeonRDNA3"), ("8086-4C8A", "WhateverXe")):
            with self.subTest(dev=dev):
                self.setUp()
                oc, names, notices, add = self.run_place(["Lilu"], gpus(dev))
                self.assertEqual(names, [name])
                placed = [e for e in add if e.get("Comment") == og.COMMENT]
                self.assertEqual([e["BundlePath"] for e in placed], [k + ".kext" for k in og.DRIVERS[name][0]])
                self.assertTrue(all(e["Enabled"] is False and e["MaxKernel"] == "26.99.99" for e in placed))
                self.assertEqual(add[0]["BundlePath"], "Lilu.kext")        # after Lilu
                for k in og.DRIVERS[name][0]:
                    self.assertTrue((oc / "Kexts" / f"{k}.kext" / "Contents" / "MacOS" / k).is_file())
                self.assertTrue(any("switched off" in n for n in notices), notices)

    def test_tahoe_built_drivers_are_not_placed_for_macos_15_and_never_load_there(self):
        # Lilu refuses Navi2xEnabler, RDNA2iGPU and NMVegaAPU below Tahoe (their minKernel); RDNA 3 and Rocket Lake run on 15
        for mac in ("24.0.0", "15"):
            for dev in ("1002-73DF", "1002-1681", "1002-15D8"):
                with self.subTest(mac=mac, dev=dev):
                    self.setUp()
                    self.assertEqual(self.run_place(["Lilu"], gpus(dev), macos=mac)[1], [])
            with self.subTest(mac=mac, dev="1002-744C"):
                self.setUp()
                self.assertEqual(self.run_place(["Lilu"], gpus("1002-744C"), macos=mac)[1], ["AMDRadeonRDNA3"])
        for mac in ("25.0.0", "26", "27", None):
            with self.subTest(mac=mac):
                self.setUp()
                _, names, _, add = self.run_place(["Lilu"], gpus("1002-73DF"), macos=mac)
                self.assertEqual(names, ["Navi2xEnabler"])
                self.assertEqual(add[1]["MinKernel"], "25.0.0")
        self.setUp()
        self.assertEqual(self.run_place(["Lilu"], gpus("8086-4C8A"))[3][1]["MinKernel"], "24.0.0")

    def test_a_kept_card_the_engine_switched_off_gets_its_driver(self):
        oc = efi(self.t.name, ["Lilu"]); data, pin = package(); notices = []
        with mock.patch.object(og, "PACKAGE", pin):
            names = og.place(self.t.name, notices, {"GPU": {}}, fetch=lambda url: data, macos="25.0.0", kept={"1002-743F"})
        self.assertEqual(names, ["Navi2xEnabler"])

    def test_rocket_lake_places_both_of_its_kexts(self):
        _, names, _, add = self.run_place(["Lilu"], gpus("8086-4C8A"))
        self.assertEqual([e["BundlePath"] for e in add[1:]], ["WhateverXe.kext", "AppleIntelTGLCompat.kext"])

    def test_negative_control_a_card_no_driver_is_for_gets_nothing(self):
        for dev in ("1002-73BF", "10DE-2684", "8086-9A49", "1002-7550"):
            with self.subTest(dev=dev):
                self.setUp()
                oc, names, notices, add = self.run_place(["Lilu"], gpus(dev))
                self.assertEqual((names, notices, len(add)), ([], [], 1))

    def test_no_lilu_no_driver(self):
        _, names, _, add = self.run_place([], gpus("1002-73DF"))
        self.assertEqual((names, add), ([], []))

    def test_rdna3_never_beside_rx4darwins_own_rdna4_kext(self):
        _, names, _, _ = self.run_place(["Lilu"], gpus("1002-744C", "1002-7550"))
        self.assertEqual(names, [])
        self.setUp()
        _, names, _, _ = self.run_place(["Lilu", "AMDRadeonRDNA4"], gpus("1002-744C"))
        self.assertEqual(names, [])

    def test_an_efi_with_its_own_whateverxe_is_left_alone(self):
        _, names, _, _ = self.run_place(["Lilu", "WhateverXe"], gpus("8086-4C8A"))
        self.assertEqual(names, [])

    def test_a_tampered_package_changes_nothing(self):
        data, pin = package(tamper="RDNA2iGPU")
        oc, names, notices, add = self.run_place(["Lilu"], gpus("1002-1681"), data, pin)
        self.assertEqual((names, len(add)), ([], 1))
        self.assertFalse((oc / "Kexts" / "RDNA2iGPU.kext").exists())
        self.assertTrue(any("were not added" in n for n in notices), notices)

    def test_a_package_missing_a_kext_or_off_its_pin_changes_nothing(self):
        data, pin = package(drop="AppleIntelTGLCompat")
        _, names, _, add = self.run_place(["Lilu"], gpus("8086-4C8A"), data, pin)
        self.assertEqual((names, len(add)), ([], 1))
        self.setUp()
        data, pin = package()
        _, names, _, add = self.run_place(["Lilu"], gpus("8086-4C8A"), data, dict(pin, sha256="0" * 64))
        self.assertEqual((names, len(add)), ([], 1))


@unittest.skipUnless(os.environ.get("EFI_GPU_DRIVERS_ZIP"), "set EFI_GPU_DRIVERS_ZIP to check the real package")
class RealPackage(unittest.TestCase):
    def test_the_pin_matches_the_built_package_and_it_unpacks(self):
        data = pathlib.Path(os.environ["EFI_GPU_DRIVERS_ZIP"]).read_bytes()
        self.assertEqual((len(data), hashlib.sha256(data).hexdigest()), (og.PACKAGE["size"], og.PACKAGE["sha256"]))
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(sorted(og._unpack(data, t)), sorted(ALL_KEXTS))


if __name__ == "__main__":
    unittest.main()
