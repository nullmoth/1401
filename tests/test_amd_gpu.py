"""AMD GPU family classification: every device ID below is a real card, and most are device IDs seen in the field
uploads (support-cycle, 2026-10-14). The decision per family is what 1401 tells the user they will get. A card macOS
drives natively must never be called basic display; a card with no Apple driver (RDNA 3/4, RDNA iGPUs) must never be
called full acceleration. The negative controls prove a non-AMD GPU and an unknown AMD ID are handled, not misread."""
import unittest

from p1401 import amd_gpu


# (device id DDDD, expected path, a word the notice must contain). Field IDs are marked.
CASES = {
    # Native (Apple's own driver) - full acceleration.
    "67DF": (amd_gpu.NATIVE, "full acceleration"),       # Polaris 10 - RX 480/580
    "67EF": (amd_gpu.NATIVE, "full acceleration"),       # Polaris 11 - RX 460/560 (field)
    "6FDF": (amd_gpu.NATIVE_UNPROVEN, "basic display only"),       # RX 580 2048SP
    "687F": (amd_gpu.NATIVE, "full acceleration"),       # Vega 64
    "66AF": (amd_gpu.NATIVE, "full acceleration"),       # Radeon VII
    "731F": (amd_gpu.NATIVE, "full acceleration"),       # Navi 10 - RX 5700 XT (field)
    "7340": (amd_gpu.NATIVE, "full acceleration"),       # Navi 14 - RX 5500 XT (field)
    "73BF": (amd_gpu.NATIVE, "full acceleration"),       # Navi 21 - RX 6800/6900 (field)
    "73DF": (amd_gpu.NATIVE_UNPROVEN, "basic display only"),       # Navi 22 - RX 6700 XT (field)
    "73EF": (amd_gpu.NATIVE, "full acceleration"),       # Navi 23 - RX 6650 (field)
    "73FF": (amd_gpu.NATIVE, "full acceleration"),       # Navi 23 - RX 6600 (field)
    "743F": (amd_gpu.NATIVE_UNPROVEN, "basic display only"),       # Navi 24 - RX 6400/6500
    # Pre-Polaris GCN - dropped by current macOS.
    "683F": (amd_gpu.NATIVE_LEGACY, "older AMD card"),   # Cape Verde (field)
    "6660": (amd_gpu.NATIVE_LEGACY, "older AMD card"),   # Mars (field)
    "6821": (amd_gpu.NATIVE_LEGACY, "older AMD card"),   # Pitcairn (Mac Pro D500)
    "7300": (amd_gpu.NATIVE_LEGACY, "older AMD card"),   # Fiji
    # RDNA 3 (RX 7000) - no Apple driver.
    "744C": (amd_gpu.RDNA3, "opt-in NullMoth test driver"),  # Navi 31 - RX 7900 XTX
    "747E": (amd_gpu.RDNA3, "opt-in NullMoth test driver"),  # Navi 32 - RX 7800 XT (field)
    "7480": (amd_gpu.RDNA3, "opt-in NullMoth test driver"),  # Navi 33 - RX 7600 (field)
    # RDNA 4 (RX 9070/9060) - experimental community only.
    "7550": (amd_gpu.RDNA4, "community"),                # Navi 48 - RX 9070 (field)
    "7590": (amd_gpu.RDNA4, "community"),                # Navi 44 - RX 9060
    # APU Vega iGPU - NootedRed covers it (not bundled).
    "15D8": (amd_gpu.APU_VEGA, "NootedRed"),             # Picasso (field)
    "1636": (amd_gpu.APU_VEGA, "NootedRed"),             # Renoir (field)
    "1638": (amd_gpu.APU_VEGA, "NootedRed"),             # Cezanne (field)
    # APU RDNA iGPU - no proven community driver.
    "1681": (amd_gpu.APU_RDNA, "no proven community driver"),  # Rembrandt (field)
    "164E": (amd_gpu.APU_RDNA, "no proven community driver"),  # Raphael (field)
    "15BF": (amd_gpu.APU_RDNA, "no proven community driver"),  # Phoenix 780M (field)
    "150E": (amd_gpu.APU_RDNA, "no proven community driver"),  # Strix (field)
}


def gpu(did, device_type="Discrete GPU"):
    return {"Manufacturer": "AMD", "Device ID": "1002-" + did, "Device Type": device_type}


class UnprovenRanges(unittest.TestCase):
    def test_6fdf_is_unproven_and_not_promised_acceleration(self):
        self.assertEqual(amd_gpu.classify(gpu("6FDF"))[1], amd_gpu.NATIVE_UNPROVEN)
        self.assertNotIn("full acceleration", amd_gpu.note("Radeon", gpu("6FDF")))

    def test_navi_22_note_names_nootrx_and_the_licence(self):
        n = amd_gpu.note("Radeon", gpu("73DF"))
        self.assertIn("NootRX", n)
        self.assertIn("licence", n)

    def test_navi_24_has_no_nootrx_sentence(self):
        self.assertNotIn("NootRX", amd_gpu.note("Radeon", gpu("743F")))

    def test_navi_21_and_23_stay_native(self):
        for did in ("73BF", "73EF", "73FF"):
            self.assertEqual(amd_gpu.classify(gpu(did))[1], amd_gpu.NATIVE, did)


class Families(unittest.TestCase):
    def test_every_family_maps_to_the_right_path_and_notice(self):
        for did, (path, word) in CASES.items():
            with self.subTest(device=did):
                family, got = amd_gpu.classify(gpu(did))
                self.assertEqual(got, path, f"1002-{did} -> {family!r}")
                self.assertIn(word, amd_gpu.note("Radeon", gpu(did)))

    def test_every_amd_notice_starts_with_graphics_so_the_app_shows_it(self):
        # MainForm.IsSupportNotice only surfaces notices starting with "Graphics:" (among others).
        for did in CASES:
            self.assertTrue(amd_gpu.note("Radeon", gpu(did)).startswith("Graphics:"))

    def test_native_is_never_called_basic_and_unsupported_is_never_called_full(self):
        self.assertNotIn("basic display", amd_gpu.note("RX 6800", gpu("73BF")))
        self.assertIn("full acceleration after", amd_gpu.note("RX 6800", gpu("73BF")))
        for did in ("744C", "7550", "15D8"):
            # none of the unsupported cards promises acceleration ("- full acceleration after macOS installs")
            self.assertNotIn("full acceleration after", amd_gpu.note("Radeon", gpu(did)))
            self.assertIn("basic display", amd_gpu.note("Radeon", gpu(did)))

    def test_lower_case_device_id_is_accepted(self):
        self.assertEqual(amd_gpu.classify({"Device ID": "1002-73bf"})[1], amd_gpu.NATIVE)

    # --- negative controls: these must NOT be classified as a known AMD GPU ---
    def test_non_amd_gpu_is_not_classified(self):
        self.assertIsNone(amd_gpu.classify({"Manufacturer": "NVIDIA", "Device ID": "10DE-2D19"}))
        self.assertIsNone(amd_gpu.classify({"Manufacturer": "Intel", "Device ID": "8086-E340"}))
        self.assertIsNone(amd_gpu.note("GeForce", {"Device ID": "10DE-2D19"}))

    def test_an_unknown_amd_id_is_reported_not_silently_passed(self):
        family, path = amd_gpu.classify(gpu("1114"))  # a 1002 id in no table here
        self.assertEqual(path, amd_gpu.UNKNOWN)
        self.assertIn("report this device ID", amd_gpu.note("mystery", gpu("1114")))

    def test_placeholder_id_from_an_unreadable_card_is_unknown(self):
        # report.py plants 1002-0000 for an AMD card it could not read; it has no driver.
        self.assertEqual(amd_gpu.classify(gpu("0000"))[1], amd_gpu.UNKNOWN)

    def test_notes_skips_non_amd_and_lists_amd_in_order(self):
        report = {"GPU": {
            "NVIDIA GeForce RTX 4090": {"Device ID": "10DE-2684"},
            "AMD Radeon RX 7900 XTX": gpu("744C"),
            "AMD Radeon RX 6800": gpu("73BF"),
        }}
        out = amd_gpu.notes(report)
        self.assertEqual(len(out), 2)
        self.assertIn("RX 7900 XTX", out[0])
        self.assertIn("RX 6800", out[1])


if __name__ == "__main__":
    unittest.main()


class AppleAcceleratorIds(unittest.TestCase):
    """Full acceleration is promised only for ids Apple's Metal accelerators match (macOS 26.7.1 IOPCIMatch) or field
    reports prove; the rest of a native range is unproven, and the RX 6950 XT gets the 6900 XT spoof."""

    def path(self, dev):
        return amd_gpu.classify({"Device ID": "1002-" + dev})[1]

    def test_ids_in_apples_accelerators_are_full(self):
        for dev in ("67DF", "67FF", "687F", "731F", "7340", "73BF", "73FF"):
            self.assertEqual(self.path(dev), amd_gpu.NATIVE, dev)

    def test_framebuffer_only_ids_are_not_promised_metal(self):
        for dev in ("73A0", "73AE", "73AF", "7362"):
            self.assertEqual(self.path(dev), amd_gpu.SPOOF, dev)   # same die as an accelerated id

    def test_field_proven_6650xt_stays_full(self):
        self.assertEqual(self.path("73EF"), amd_gpu.NATIVE)

    def test_6950xt_gets_the_6900xt_spoof_on_macos15_only(self):
        self.assertEqual(self.path("73A5"), amd_gpu.SPOOF)
        gpus = {"RX 6950 XT": {"Device ID": "1002-73A5", "PCI Path": "PciRoot(0x0)/Pci(0x1,0x0)/Pci(0x0,0x0)", "Bus Type": "PCIe"}}
        for darwin in ((24, 6, 0), (25, 0, 0), (26, 0, 0)):      # same die: macOS 15, 26 and 27 (Liberator)
            self.assertEqual([(r[2], r[3]) for r in amd_gpu.spoof_plan(gpus, darwin)], [(0x73A5, 0x73BF)], darwin)
        self.assertEqual(amd_gpu.spoof_plan(gpus, (23, 0, 0)), [])   # no Apple AMD driver choice below 15 here

    def test_every_spoof_is_a_non_accelerated_id_onto_an_accelerated_one(self):
        for old, new in amd_gpu.AMD_SPOOFS.items():
            self.assertNotIn(old, amd_gpu.APPLE_ACCEL_IDS | amd_gpu.FIELD_PROVEN_IDS, hex(old))
            self.assertIn(new, amd_gpu.APPLE_ACCEL_IDS, hex(new))
            self.assertEqual(self.path("%04X" % old), amd_gpu.SPOOF, hex(old))

    def test_gcn_unlisted_ids_borrow_a_listed_sibling_on_macos15_26_and_27(self):
        gpus = {"R9 290": {"Device ID": "1002-67B1", "PCI Path": "PciRoot(0x0)/Pci(0x1,0x0)/Pci(0x0,0x0)", "Bus Type": "PCIe"}}
        for darwin in ((24, 6, 0), (25, 0, 0), (26, 0, 0)):
            self.assertEqual([(r[2], r[3]) for r in amd_gpu.spoof_plan(gpus, darwin)], [(0x67B1, 0x67B0)], darwin)
        for darwin in ((23, 0, 0), None):          # no GCN kit below macOS 15; no target macOS known
            self.assertEqual(amd_gpu.spoof_plan(gpus, darwin), [], darwin)
        self.assertEqual(self.path("67B1"), amd_gpu.NATIVE_LEGACY)  # notice stays the older-card one (points at the kit)

    def test_gcn_spoof_targets_are_on_apples_gcn_lists_and_sources_are_not(self):
        apple_gcn = {0x6780, 0x6790, 0x6798, 0x679A, 0x679E, 0x6800, 0x6801, 0x6806, 0x6808, 0x6810, 0x6818, 0x6819,
                     0x6820, 0x6821, 0x6823, 0x6825, 0x6827, 0x682B, 0x682D, 0x682F, 0x6835, 0x6839, 0x683B, 0x683D,
                     0x683F, 0x6640, 0x6641, 0x6646, 0x6647, 0x6650, 0x6651, 0x665C, 0x665D, 0x67B0, 0x6920, 0x6921,
                     0x6930, 0x6938, 0x6939, 0x7300, 0x730F}   # macOS 12.7.4 AMD7000/8000/9000Controller IOPCIMatch
        for old, new in amd_gpu.GCN_SPOOFS.items():
            self.assertIn(new, apple_gcn, hex(new))
            self.assertNotIn(old, apple_gcn, hex(old))
            self.assertEqual(self.path("%04X" % old), amd_gpu.NATIVE_LEGACY, hex(old))

    def test_lexa_cross_die_spoof_on_macos15_and_26(self):
        gpus = {"WX 2100": {"Device ID": "1002-6995", "PCI Path": "PciRoot(0x0)/Pci(0x1,0x0)/Pci(0x0,0x0)", "Bus Type": "PCIe"}}
        self.assertEqual([(r[2], r[3]) for r in amd_gpu.spoof_plan(gpus, (24, 6, 0))], [(0x6995, 0x67FF)])
        self.assertEqual([(r[2], r[3]) for r in amd_gpu.spoof_plan(gpus, (25, 0, 0))], [(0x6995, 0x67FF)])
        for darwin in ((23, 0, 0), (26, 0, 0)):                 # not macOS 14, not macOS 27
            self.assertEqual(amd_gpu.spoof_plan(gpus, darwin), [], darwin)

    def test_navi22_and_navi24_have_no_sibling_to_borrow(self):
        for dev in ("73DF", "73C3", "743F", "7422"):
            self.assertEqual(self.path(dev), amd_gpu.NATIVE_UNPROVEN, dev)
