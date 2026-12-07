"""Intel Xe GPUs get a build notice naming their path: basic display, plus the Mac app's opt-in WhateverXe for the IDs it
covers. A Tiger Lake laptop (1135G7, Iris Xe) built with no word on what its graphics would do; an Intel GPU macOS
already drives must get nothing new. No network."""
import os
import re
import sys
import unittest

from p1401 import engine, intel_gpu

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The GPU pass imports the engine's Scripts package; run alone (or first) this module must put it on the path itself,
# as tests/test_amd_rdna4.py does, or the BuildNotice arms fail with "No module named 'Scripts'".
if engine.UPSTREAM not in sys.path:
    sys.path.insert(0, engine.UPSTREAM)


class FakeChecker:
    def __init__(self, gpus, monitors=None):
        self.hardware_report = {"GPU": gpus, "Monitor": monitors or {}}

    def check_gpu_compatibility(self):
        pass

    def _widest_compatibility(self, comps):
        return None

    def _restrict_native_compatibility(self, widest):
        pass


class FakeHeadless:
    def __init__(self):
        self.policy, self.notices = engine.Policy(), []


def run(gpus):
    c, h = FakeChecker(gpus), FakeHeadless()
    engine._nullmoth_gpu_pass(c, h)
    c.check_gpu_compatibility()
    return h.notices


def intel(did, device_type="Integrated GPU"):
    return {"Manufacturer": "Intel", "Device ID": "8086-" + did, "Device Type": device_type}


def graphics(notes):
    return [n for n in notes if n.startswith("Graphics:")]


class Classify(unittest.TestCase):
    def test_a_tiger_lake_iris_xe_the_mac_app_covers_is_whateverxe(self):
        self.assertEqual(intel_gpu.classify(intel("9A49")), ("Tiger Lake (Xe-LP)", intel_gpu.WHATEVERXE))

    def test_a_meteor_lake_gpu_has_no_driver_to_offer(self):
        self.assertEqual(intel_gpu.classify(intel("7D55"))[1], intel_gpu.NO_DRIVER)

    def test_rocket_lake_is_xe_but_not_one_whateverxe_covers(self):
        self.assertEqual(intel_gpu.classify(intel("4C8A")), ("Rocket Lake (Xe-LP)", intel_gpu.NO_DRIVER))

    def test_negative_an_intel_gpu_macos_drives_is_not_classified(self):
        for did in ("3E92", "9BC5", "8A52", "5917"):   # Coffee Lake UHD 630, Comet Lake, Ice Lake, Kaby Lake
            self.assertIsNone(intel_gpu.classify(intel(did)), did)

    def test_negative_an_amd_or_nvidia_gpu_is_not_classified(self):
        self.assertIsNone(intel_gpu.classify({"Device ID": "1002-9A49"}))
        self.assertIsNone(intel_gpu.classify({"Device ID": "10DE-2684"}))
        self.assertIsNone(intel_gpu.classify({}))

    def test_every_whateverxe_id_has_a_family(self):
        self.assertEqual([d for d in intel_gpu.WHATEVERXE_IDS if intel_gpu.classify(intel(d)) is None], [])


class SameListAsTheMacApp(unittest.TestCase):
    """The build notice promises what the Mac app offers, so its ID list is the Mac app's, exactly."""

    def ids_in(self, rel, pattern):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            m = re.search(pattern, fh.read(), re.S)
        self.assertIsNotNone(m, rel)
        return re.findall(r"\b[0-9A-F]{4}\b", m.group(1))

    def test_the_swift_list_is_the_same(self):
        ids = self.ids_in("mac/Sources/main.swift", r"static let xeIds: Set<String> = \[(.*?)\]")
        self.assertEqual(sorted(ids), sorted(intel_gpu.WHATEVERXE_IDS))

    def test_the_setup_script_list_is_the_same(self):
        ids = self.ids_in("mac/Resources/nullmoth-setup.sh", r'case " (9A40 [0-9A-F ]*) " in')
        self.assertEqual(sorted(ids), sorted(intel_gpu.WHATEVERXE_IDS))


# The kext and the graphics package are released as pairs and must be updated together (each CHANGELOG says
# "Use with ..."): WhateverXe 0.8.7 <-> WhateverXe Graphics 0.4.6.
PAIRS = {"0.8.7": "0.4.6"}


def pair_problem(s):
    """None when the setup text pins exactly one kext and one package and they are a released pair, else the reason."""
    kext = re.findall(r"WhateverXe/releases/download/([0-9.]+)/WhateverXe-\1-RELEASE\.zip [0-9a-f]{64}", s)
    pkg = re.findall(r"WhateverXe-Graphics/releases/download/v([0-9.]+)/WhateverXe-Graphics-\1\.pkg", s)
    if len(kext) != 1 or len(pkg) != 1:
        return "expected one kext pin and one package pin, found %r / %r" % (kext, pkg)
    if not re.search(r"XPKG_SHA=[0-9a-f]{64}\n", s):
        return "the package has no SHA-256 pin"
    if PAIRS.get(kext[0]) != pkg[0]:
        return "WhateverXe %s is not released with Graphics %s" % (kext[0], pkg[0])
    return None


class PinnedAsAPair(unittest.TestCase):
    def setup_text(self):
        with open(os.path.join(ROOT, "mac/Resources/nullmoth-setup.sh"), encoding="utf-8") as fh:
            return fh.read()

    def test_the_setup_pins_a_kext_and_package_that_belong_together(self):
        self.assertIsNone(pair_problem(self.setup_text()))

    def test_negative_a_mismatched_pair_is_caught(self):
        # the arm above must be able to fire: the 0.8.0 kext beside the 0.4.6 package is not a pair
        s = self.setup_text().replace("download/0.8.7/WhateverXe-0.8.7-RELEASE.zip", "download/0.8.0/WhateverXe-0.8.0-RELEASE.zip")
        self.assertIn("is not released with", pair_problem(s) or "")

    def test_the_comment_versions_follow_the_pin(self):
        s = self.setup_text()
        pinned = re.search(r"WhateverXe/releases/download/([0-9.]+)/", s).group(1)
        self.assertEqual(set(re.findall(r"WhateverXe ([0-9]+\.[0-9]+\.[0-9]+) (?:selects|runs)", s)), {pinned})


class BuildPins(unittest.TestCase):
    """The engine selects WhateverXe + the modified AMFIPass on its own for these IDs; the bytes must be the pinned pair."""

    def setUp(self):
        from Scripts.datasets import kext_data  # noqa: PLC0415 - the engine path is on sys.path (top of this module)
        self.kd = kext_data
        intel_gpu.pin_build_kexts()

    def test_the_engine_fetches_the_pinned_whateverxe_not_the_newest_release(self):
        k = self.kd.kexts[self.kd.kext_index_by_name["WhateverXe"]]
        self.assertEqual(k.download_info, {"url": intel_gpu.BUILD_KEXT["url"], "sha256": intel_gpu.BUILD_KEXT["sha256"]})

    def test_the_amfipass_build_is_a_commit_and_a_sha_not_a_branch(self):
        info = self.kd.AMFIPassModDownloadInfo
        self.assertNotIn("refs/heads", info["url"])
        self.assertEqual(info["sha256"], intel_gpu.BUILD_AMFIPASS["sha256"])
        from Scripts import kext_maestro  # noqa: PLC0415 - gathering_files reads it through this reference
        self.assertIs(kext_maestro.kext_data.AMFIPassModDownloadInfo, info)

    def test_pinning_twice_changes_nothing(self):
        before = (dict(self.kd.AMFIPassModDownloadInfo),
                  self.kd.kexts[self.kd.kext_index_by_name["WhateverXe"]].download_info)
        intel_gpu.pin_build_kexts()
        self.assertEqual(before, (dict(self.kd.AMFIPassModDownloadInfo),
                                  self.kd.kexts[self.kd.kext_index_by_name["WhateverXe"]].download_info))

    def test_the_build_and_the_mac_app_pin_the_same_bytes(self):
        with open(os.path.join(ROOT, "mac/Resources/nullmoth-setup.sh"), encoding="utf-8") as fh:
            s = fh.read()
        self.assertIn("%s %s" % (intel_gpu.BUILD_KEXT["url"], intel_gpu.BUILD_KEXT["sha256"]), s)
        self.assertIn("XAMFI_SHA=%s" % intel_gpu.BUILD_AMFIPASS["sha256"], s)
        xg = re.search(r"XG=([0-9a-f]{40})", s).group(1)
        self.assertIn(xg, intel_gpu.BUILD_AMFIPASS["url"])
        self.assertEqual(PAIRS.get(intel_gpu.BUILD_KEXT["version"]),
                         re.search(r"WhateverXe-Graphics-([0-9.]+)\.pkg", s).group(1))

    def test_a_mirrored_copy_would_be_byte_identical(self):
        from p1401 import mirror  # noqa: PLC0415
        for pin in (intel_gpu.BUILD_KEXT, intel_gpu.BUILD_AMFIPASS):
            e = mirror.entries().get(pin["url"])
            if e is not None:
                self.assertEqual((e["sha256"], e["size"]), (pin["sha256"], pin["size"]))
            else:
                self.assertTrue(pin["url"].startswith("https://github.com/b00t0x/"), pin["url"])


class NoticeIsHonest(unittest.TestCase):
    def test_the_whateverxe_notice_excludes_macos_27_and_says_untested(self):
        n = intel_gpu.note("Intel(R) Iris(R) Xe Graphics", intel("9A49"))
        self.assertIn("not macOS 27", n)
        self.assertIn("NullMoth has not tested", n)

    def test_rocket_lake_and_meteor_lake_are_not_offered_whateverxe(self):
        # WhateverXe 0.8.7 lists Rocket Lake as needing more display work and Xe-LPG as not planned
        for did in ("4C8A", "4C8B", "4C90", "7D55", "7D45", "7DD5", "7D67"):
            self.assertEqual(intel_gpu.classify(intel(did))[1], intel_gpu.NO_DRIVER, did)


class BuildNotice(unittest.TestCase):
    def test_an_iris_xe_only_laptop_is_told_about_basic_display_and_the_opt_in(self):
        notes = graphics(run({"Intel(R) Iris(R) Xe Graphics": intel("9A49")}))
        self.assertTrue(any("Iris(R) Xe" in n and "WhateverXe" in n and "opt-in" in n and "basic display" in n
                            for n in notes), notes)
        self.assertFalse(any("NullMoth NVIDIA driver" in n for n in notes), notes)

    def test_the_specific_notice_replaces_the_generic_basic_display_one(self):
        notes = run({"Intel(R) Iris(R) Xe Graphics": intel("9A49")})
        self.assertFalse(any(n.startswith("Basic display:") for n in notes), notes)

    def test_a_meteor_lake_laptop_is_not_promised_whateverxe(self):
        notes = graphics(run({"Intel(R) Arc(TM) Graphics": intel("7D55")}))
        self.assertTrue(any("Meteor Lake" in n and "no driver 1401 can offer" in n for n in notes), notes)
        self.assertFalse(any("WhateverXe" in n for n in notes), notes)

    def test_with_an_nvidia_card_the_untested_pairing_is_said(self):
        notes = graphics(run({"Intel(R) Iris(R) Xe Graphics": intel("A7A0"),
                              "NVIDIA GeForce RTX 4060 Laptop GPU": {"Manufacturer": "NVIDIA", "Device Type": "Discrete GPU",
                                                                    "Device ID": "10DE-28E0"}}))
        self.assertTrue(any("WhateverXe" in n and "not been tested together with the NullMoth NVIDIA driver" in n
                            for n in notes), notes)

    def test_negative_a_uhd_630_desktop_gets_no_new_graphics_notice(self):
        self.assertEqual(graphics(run({"Intel(R) UHD Graphics 630": intel("3E92")})), [])


if __name__ == "__main__":
    unittest.main()
