"""The pre-build 'what will and will not work on this PC' list (p1401/prebuild_report.py), from three real upload scan
shapes (devices only: names and PCI IDs, nothing personal). It reuses the build's notices, so no sentence is new here."""
import unittest

from p1401 import prebuild_report as pr

TABLES = {"wifi_native": {"8086-2725", "14E4-43A0"}, "wifi_experimental": {"14C3-7922"},
          "wifi_unsupported": {"14C3-7925"}, "bluetooth": {"8086-0033"}, "ethernet": {"10EC-8168", "10EC-8125", "8086-125C"}}

# upload NM-039MM8ET: an old AMD desktop with a GT 630 and a USB Wi-Fi stick
OLD_DESKTOP = {"GPU": [{"name": "NVIDIA GeForce GT 630", "Manufacturer": "NVIDIA", "Device ID": "10DE-0F00",
                        "Device Type": "Discrete GPU", "Resizable BAR": "Disabled"}],
               "Network": [{"name": "Realtek PCIe GBE Family Controller", "Device ID": "10EC-8168"},
                           {"name": "802.11n USB Wireless LAN Card", "Device ID": "148F-3070"}]}
# upload NM-2ED0TX9X: RX 6800 + UHD 770, Broadcom Wi-Fi, Realtek 2.5GbE
AMD_INTEL = {"GPU": [{"name": "AMD Radeon RX 6800", "Manufacturer": "AMD", "Device ID": "1002-73BF", "Device Type": "Discrete GPU"},
                     {"name": "Intel(R) UHD Graphics 770", "Manufacturer": "Intel", "Device ID": "8086-A780", "Device Type": "Integrated GPU"}],
             "Network": [{"name": "Broadcom 802.11ac Network Adapter #4", "Device ID": "14E4-43A0"},
                         {"name": "Realtek Gaming 2.5GbE Family Controller", "Device ID": "10EC-8125"}]}
# upload NM-0YQFMYG0: RTX 5070 Ti, Intel I226-V, MediaTek MT7925 Wi-Fi 7
RTX_MTK = {"GPU": [{"name": "NVIDIA GeForce RTX 5070 Ti", "Manufacturer": "NVIDIA", "Device ID": "10DE-2C05", "Device Type": "Discrete GPU"}],
           "Network": [{"name": "Intel(R) Ethernet Controller I226-V", "Device ID": "8086-125C"},
                       {"name": "MediaTek Wi-Fi 7 MT7925 Wireless LAN Card", "Device ID": "14C3-7925"}]}


def by_part(rows, start):
    return next(r for r in rows if r["part"].startswith(start))


class Prebuild(unittest.TestCase):
    def test_every_row_has_the_four_fields_and_a_known_outcome(self):
        for scan in (OLD_DESKTOP, AMD_INTEL, RTX_MTK):
            for r in pr.build(scan, TABLES):
                self.assertEqual(set(r), {"part", "outcome", "why", "fix"})
                self.assertIn(r["outcome"], pr.OUTCOMES)

    def test_old_desktop_gt630_is_unsupported_and_the_usb_wifi_stick_needs_a_replacement(self):
        rows = pr.build(OLD_DESKTOP, TABLES)
        self.assertEqual(by_part(rows, "Graphics")["outcome"], "unsupported")
        self.assertIn("GTX 16", by_part(rows, "Graphics")["fix"] + by_part(rows, "Graphics")["why"])
        self.assertEqual(by_part(rows, "Network: Realtek")["outcome"], "works")
        wifi = by_part(rows, "Network: 802.11n")
        self.assertEqual(wifi["outcome"], "needs-dongle")
        self.assertIn("no macOS driver", wifi["why"])
        self.assertIn("Ethernet", wifi["fix"])
        self.assertEqual(by_part(rows, "Internet inside")["outcome"], "works")   # Ethernet carries the installer

    def test_amd_intel_pc_native_wifi_and_ethernet_work_and_graphics_are_left_to_the_build(self):
        rows = pr.build(AMD_INTEL, TABLES)
        self.assertEqual(by_part(rows, "Network: Broadcom")["outcome"], "works")
        self.assertEqual(by_part(rows, "Network: Realtek")["outcome"], "works")
        self.assertEqual(by_part(rows, "Graphics: AMD")["outcome"], "untested")

    def test_rtx_with_a_wifi7_card_without_a_driver_needs_a_dongle_but_the_installer_has_ethernet(self):
        rows = pr.build(RTX_MTK, TABLES)
        self.assertEqual(by_part(rows, "Network: MediaTek")["outcome"], "needs-dongle")
        self.assertEqual(by_part(rows, "Network: Intel")["outcome"], "works")
        self.assertEqual(by_part(rows, "Internet inside")["outcome"], "works")
        self.assertIn(by_part(rows, "Graphics")["outcome"], ("works", "untested"))

    def test_no_ethernet_and_no_native_wifi_says_so_in_the_installer_row(self):
        scan = {"GPU": [], "Network": [{"name": "MediaTek Wi-Fi 7 MT7925 Wireless LAN Card", "Device ID": "14C3-7925"}]}
        row = by_part(pr.build(scan, TABLES), "Internet inside")
        self.assertEqual(row["outcome"], "needs-dongle")
        self.assertIn("offline installer", row["fix"])

    def test_resizable_bar_off_on_a_supported_card_carries_the_bios_step(self):
        gpu = {"name": "NVIDIA GeForce RTX 5070 Ti", "Manufacturer": "NVIDIA", "Device ID": "10DE-2C05",
               "Device Type": "Discrete GPU", "Resizable BAR": "Disabled"}
        row = by_part(pr.build({"GPU": [gpu], "Network": []}, TABLES), "Graphics")
        self.assertIn("Resizable BAR", row["fix"])

    def test_an_empty_scan_names_only_the_missing_network_adapter(self):
        rows = pr.build({}, TABLES)
        self.assertEqual([r["part"] for r in rows], ["Internet inside the macOS installer"])
        self.assertEqual(rows[0]["outcome"], "needs-dongle")


class Wiring(unittest.TestCase):
    """The C# cannot be compiled on this machine (no .NET SDK): these arms hold its contract with the Python module."""
    SRC = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "windows/App/MainForm.cs"), encoding="utf-8").read()

    def test_the_window_runs_the_module_on_the_saved_scan_and_reads_the_PREBUILD_line(self):
        self.assertIn('Engine.Run("p1401.prebuild_report " + Engine.Q(scan) + " " + darwin', self.SRC)
        self.assertIn('line.StartsWith("PREBUILD ")', self.SRC)
        self.assertIn("FillDisks(); ShowPrebuildReport(); ProbeApple(); break;", self.SRC)

    def test_every_outcome_the_python_returns_has_a_label_in_the_window(self):
        body = self.SRC[self.SRC.index("async void ShowPrebuildReport()"):self.SRC.index("string reachedFor;")]
        for outcome in ("works", "needs-dongle", "unsupported"):
            self.assertIn('"' + outcome + '"', body)
        for label in ("OK", "NEEDS AN ADAPTER", "NOT SUPPORTED", "NOT TESTED"):   # untested is the remaining label
            self.assertIn('"' + label + '"', body)

    def test_the_module_prints_the_prefix_the_window_reads(self):
        import inspect
        self.assertIn('"PREBUILD "', inspect.getsource(pr.main))

# an Intel 82574L as a hypervisor presents it (subsystem device first, vendor last: 15AD = VMware) and the same chip on a real board
VM_NIC = {"Network": [{"name": "Intel(R) 82574L Gigabit Network Connection", "Device ID": "8086-10D3", "Subsystem ID": "07D015AD"}]}
REAL_82574 = {"Network": [{"name": "Intel(R) 82574L Gigabit Network Connection", "Device ID": "8086-10D3", "Subsystem ID": "82361043"}]}
# Intel I219 ids the engine's own Ethernet table carries (IntelMausi's list): they are not a gap
I219_IDS = ("8086-15BC", "8086-15B8", "8086-15BB", "8086-15D8", "8086-0D4F", "8086-15FA", "8086-1A1C")


class EthernetGaps(unittest.TestCase):
    def test_a_virtual_82574l_is_told_to_change_the_adapter_type(self):
        row = by_part(pr.build(VM_NIC, TABLES), "Network")
        self.assertEqual(row["outcome"], "needs-dongle")
        self.assertIn("VMware", row["why"])
        self.assertIn("vmxnet3", row["fix"])
        self.assertNotIn("USB Ethernet adapter", row["fix"])

    def test_a_real_82574l_still_gets_the_usb_adapter_advice(self):
        row = by_part(pr.build(REAL_82574, TABLES), "Network")
        self.assertEqual(row["outcome"], "needs-dongle")
        self.assertIn("USB Ethernet adapter", row["fix"])
        self.assertNotIn("vmxnet3", row["why"] + row["fix"])

    def test_i219_ids_in_the_engine_table_are_not_reported_as_a_gap(self):
        tables = dict(TABLES, ethernet=set(TABLES["ethernet"]) | set(I219_IDS))
        for did in I219_IDS:
            row = by_part(pr.build({"Network": [{"name": "Intel(R) Ethernet Connection (7) I219-V", "Device ID": did}]}, tables), "Network")
            self.assertEqual(row["outcome"], "works", did)

    def test_the_engine_table_really_holds_the_i219_ids(self):
        # reads the engine's data file directly (pure data), so the test above cannot rest on ids the engine lacks
        import importlib.util, os
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "upstream", "OpCore-Simplify", "Scripts", "datasets", "pci_data.py")
        spec = importlib.util.spec_from_file_location("pci_data_for_test", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for did in I219_IDS:
            self.assertIn(did, mod.EthernetIDs, did)
        self.assertNotIn("8086-10D3", mod.EthernetIDs)      # the 82574L really has no driver in the table
        self.assertNotIn("1F0A-6801", mod.EthernetIDs)      # nor the Motorcomm YT6801


if __name__ == "__main__":
    unittest.main()
