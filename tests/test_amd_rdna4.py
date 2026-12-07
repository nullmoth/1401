"""RDNA 4 (RX 9070 / Navi 48). The community AMDRadeonRDNA4 driver 0.5.0 (RX4Darwin, BSD-3), fetched from its author's
release pinned by SHA-256 and size, is added to the EFI by default, only for the Navi 48 device IDs it handles; its author's
EFI rules come with it (policy 3a); the Mac app installs its Metal package after macOS starts. No other card loads it."""
import sys
import unittest

from p1401 import amd_rdna4, engine, mirror


def amd(did, device_type="Discrete GPU"):
    return {"Manufacturer": "AMD", "Device ID": "1002-" + did, "Device Type": device_type}


class FakeKextMgr:
    def __init__(self):
        self.checked = []

    def check_kext(self, idx, mv):
        self.checked.append((idx, mv))
        return True


class FakeOcpe:
    def __init__(self):
        self.k = FakeKextMgr()


class Applies(unittest.TestCase):
    def test_navi48_ids_apply(self):
        for did in ("7550", "7551"):
            self.assertTrue(amd_rdna4.applies({"GPU": {"RX 9070": amd(did)}}), did)

    def test_navi44_applies_with_the_experimental_notice(self):
        self.assertTrue(amd_rdna4.applies({"GPU": {"RX 9060 XT": amd("7590")}}))
        self.assertIn("EXPERIMENTAL", amd_rdna4.NOTICE_NAVI44)
        self.assertIn("rdna4-off=1", amd_rdna4.NOTICE_NAVI44)
        self.assertNotIn("EXPERIMENTAL", amd_rdna4.NOTICE)          # the RX 9070 keeps its own, unchanged notice

    def test_other_amd_and_non_amd_do_not_apply(self):
        for did in ("73BF", "7480", "15D8"):   # native, RDNA3, APU
            self.assertFalse(amd_rdna4.applies({"GPU": {"card": amd(did)}}), did)
        self.assertFalse(amd_rdna4.applies({"GPU": {"RTX": {"Device ID": "10DE-7550"}}}))  # same low 16 bits, NVIDIA
        self.assertFalse(amd_rdna4.applies({"GPU": {}}))


class MirrorRecorded(unittest.TestCase):
    def test_the_artifact_is_pinned_and_from_its_author_or_in_the_mirror(self):
        url = amd_rdna4.PACKAGE["url"]
        self.assertEqual(len(amd_rdna4.PACKAGE["sha256"]), 64)
        self.assertGreater(amd_rdna4.PACKAGE["size"], 0)
        e = mirror.entries().get(url)
        if e is not None:                       # a mirrored copy must be byte-identical
            self.assertEqual((e["sha256"], e["size"]), (amd_rdna4.PACKAGE["sha256"], amd_rdna4.PACKAGE["size"]))
        else:                                   # otherwise only the author's own release
            self.assertTrue(url.startswith("https://github.com/RX4Darwin/"), url)

    def test_notice_says_how_metal_arrives_and_what_to_do_if_a_start_hangs(self):
        self.assertTrue(amd_rdna4.NOTICE.startswith("Graphics:"))
        self.assertIn("AMD RDNA 4 graphics", amd_rdna4.NOTICE)
        self.assertIn("rdna4-off=1", amd_rdna4.NOTICE)


class RegisterAndApply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if engine.UPSTREAM not in sys.path:
            sys.path.insert(0, engine.UPSTREAM)

    def test_register_adds_the_kext_with_a_direct_download_and_lilu_dependency(self):
        amd_rdna4.register()
        from Scripts.datasets import kext_data
        idx = kext_data.kext_index_by_name.get(amd_rdna4.KEXT)
        self.assertIsNotNone(idx)
        k = kext_data.kexts[idx]
        self.assertEqual(k.download_info, {"url": amd_rdna4.PACKAGE["url"], "sha256": amd_rdna4.PACKAGE["sha256"]})
        self.assertIn("Lilu", k.requires_kexts)
        self.assertFalse(k.github_repo)  # no GitHub release; fetched by direct url + sha256
        amd_rdna4.register()  # idempotent
        self.assertEqual(kext_data.kext_index_by_name.get(amd_rdna4.KEXT), idx)

    def test_apply_turns_the_kext_on_for_a_navi48_machine_when_experimental_drivers_are_on(self):
        amd_rdna4.register()
        from Scripts.datasets import kext_data
        ocpe, notices = FakeOcpe(), []
        amd_rdna4.apply_kexts(ocpe, {"GPU": {"RX 9070 XT": amd("7550")}}, "24.0.0", notices, experimental=True)
        self.assertEqual(ocpe.k.checked, [(kext_data.kext_index_by_name[amd_rdna4.KEXT], "24.0.0")])
        self.assertTrue(any("RX 9070" in n for n in notices), notices)

    def test_a_navi44_machine_gets_the_kext_and_the_experimental_notice(self):
        amd_rdna4.register()
        from Scripts.datasets import kext_data
        ocpe, notices = FakeOcpe(), []
        amd_rdna4.apply_kexts(ocpe, {"GPU": {"RX 9060 XT": amd("7590")}}, "25.0.0", notices)
        self.assertEqual(ocpe.k.checked, [(kext_data.kext_index_by_name[amd_rdna4.KEXT], "25.0.0")])
        self.assertEqual(notices, [amd_rdna4.NOTICE_NAVI44])

    def test_by_default_a_navi48_machine_gets_the_kext(self):
        amd_rdna4.register()
        from Scripts.datasets import kext_data
        ocpe, notices = FakeOcpe(), []
        amd_rdna4.apply_kexts(ocpe, {"GPU": {"RX 9070 XT": amd("7550")}}, "25.0.0", notices)
        self.assertEqual(ocpe.k.checked, [(kext_data.kext_index_by_name[amd_rdna4.KEXT], "25.0.0")])
        self.assertIn(amd_rdna4.NOTICE, notices)

    def test_negative_control_no_navi48_means_no_kext_and_no_notice(self):
        amd_rdna4.register()
        ocpe, notices = FakeOcpe(), []
        amd_rdna4.apply_kexts(ocpe, {"GPU": {"RX 7900 XTX": amd("744C")}}, "24.0.0", notices)
        self.assertEqual(ocpe.k.checked, [])
        self.assertEqual(notices, [])

    def test_fail_safe_a_broken_engine_object_never_raises(self):
        notices = []
        amd_rdna4.apply_kexts(object(), {"GPU": {"RX 9070": amd("7550")}}, "24.0.0", notices,
                              experimental=True)  # object() has no .k
        self.assertTrue(any("could not be applied" in n for n in notices), notices)


if __name__ == "__main__":
    unittest.main()



def policy_run(kexts, bar=-1, args="-v"):
    """A minimal config with these Kernel -> Add entries, run through policy.apply on macOS 26 with an RX 9070 XT."""
    import os, plistlib, tempfile
    from p1401 import policy
    t = tempfile.mkdtemp(); path = os.path.join(t, "config.plist")
    cfg = {"NVRAM": {"Add": {policy.BOOT: {"boot-args": args}}, "Delete": {}},
           "Kernel": {"Add": [{"BundlePath": b, "Enabled": True} for b in kexts], "Patch": [], "Quirks": {}},
           "Booter": {"Quirks": {"ResizeAppleGpuBars": bar}, "MmioWhitelist": []}, "Misc": {}, "ACPI": {"Add": []},
           "UEFI": {"Drivers": [], "Quirks": {}}, "PlatformInfo": {"Generic": {}}, "DeviceProperties": {"Add": {}}}
    with open(path, "wb") as f:
        plistlib.dump(cfg, f)
    res = engine.BuildResult(ok=True, out_dir=t, macos_version="25.0.0", hardware={
        "Motherboard": {"Name": "B", "Chipset": ""}, "CPU": {"Manufacturer": "AMD", "Processor Name": "Ryzen", "Codename": ""},
        "GPU": {"RX 9070 XT": amd("7550")}, "Network": {}})
    rules = [c["rule"] for c in policy.apply(path, res, engine.Policy())]
    with open(path, "rb") as f:
        return plistlib.load(f), rules


class AuthorEfiRules(unittest.TestCase):
    """policy 3a: with AMDRadeonRDNA4 in the config, its author's EFI rules apply; without it, none do."""

    @classmethod
    def setUpClass(cls):
        if engine.UPSTREAM not in sys.path:
            sys.path.insert(0, engine.UPSTREAM)

    def test_with_the_kext_bar_claimers_amfi_and_sip_follow_its_author(self):
        from p1401 import policy
        cfg, rules = policy_run(["Lilu.kext", "AMDRadeonRDNA4.kext", "WhateverGreen.kext"])
        self.assertEqual(cfg["Booter"]["Quirks"]["ResizeAppleGpuBars"], 10)
        weg = [k for k in cfg["Kernel"]["Add"] if k["BundlePath"] == "WhateverGreen.kext"]
        self.assertTrue(all(not k["Enabled"] for k in weg))
        self.assertIn("amfi_get_out_of_my_way=0x1", cfg["NVRAM"]["Add"][policy.BOOT]["boot-args"].split())
        self.assertEqual(cfg["NVRAM"]["Add"][policy.BOOT]["csr-active-config"], policy.SIP_VOODOOHDA)
        for r in ("rdna4-bar", "rdna4-amfi"):
            self.assertIn(r, rules)

    def test_a_bar_already_in_range_and_amfipass_are_respected(self):
        from p1401 import policy
        cfg, rules = policy_run(["Lilu.kext", "AMDRadeonRDNA4.kext", "AMFIPass.kext"], bar=8)
        self.assertEqual(cfg["Booter"]["Quirks"]["ResizeAppleGpuBars"], 8)
        self.assertNotIn("amfi_get_out_of_my_way=0x1", cfg["NVRAM"]["Add"][policy.BOOT]["boot-args"].split())
        self.assertNotIn("rdna4-bar", rules)

    def test_negative_control_without_the_kext_nothing_changes(self):
        from p1401 import policy
        cfg, rules = policy_run(["Lilu.kext"])
        self.assertEqual(cfg["Booter"]["Quirks"]["ResizeAppleGpuBars"], -1)
        self.assertFalse([r for r in rules if r.startswith("rdna4-")])
        self.assertEqual(cfg["NVRAM"]["Add"][policy.BOOT].get("csr-active-config"), policy.SIP_ON)
