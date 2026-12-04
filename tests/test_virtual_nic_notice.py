"""An emulated Intel 82574L (VMware, Parallels) gets a one-line fix; a real 82574L and other cards get nothing.

Four arms from the route plan (RET-S6): VMware, Parallels, a real board's 82574L, an unrelated NIC. Run on the mini:
python3 tests/test_virtual_nic_notice.py
"""
import inspect
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from p1401 import netsupport


def _report(device, subsystem):
    return {"Network": {"Ethernet": {"Device ID": device, "Subsystem ID": subsystem}}}


class VirtualNicNotice(unittest.TestCase):
    def test_vmware_emulated_82574l_names_vmxnet3(self):
        text = netsupport.virtual_nic_notice(_report("8086-10D3", "07B015AD"))
        self.assertIn("VMware", text)
        self.assertIn("vmxnet3", text)
        # tests/test_unsupported_routes.py wants every "no macOS driver" notice to name its route in words it knows
        self.assertIn("Ethernet adapter", text)

    def test_parallels_emulated_82574l_names_vmxnet3(self):
        text = netsupport.virtual_nic_notice(_report("8086-10D3", "00001AB8"))
        self.assertIn("Parallels", text)
        self.assertIn("vmxnet3", text)

    def test_real_board_82574l_gets_no_notice(self):
        # Asus subsystem vendor 1043: a physical card must not be told to change a VM setting.
        self.assertEqual(netsupport.virtual_nic_notice(_report("8086-10D3", "82361043")), "")

    def test_unrelated_nic_with_a_vmware_subsystem_gets_no_notice(self):
        self.assertEqual(netsupport.virtual_nic_notice(_report("10EC-8168", "816815AD")), "")

    def test_report_without_network_section_is_quiet(self):
        self.assertEqual(netsupport.virtual_nic_notice({}), "")

    def test_the_notice_reaches_the_build_notes(self):
        # support_from_pci needs the engine's tables; the wiring is checked by reading the function instead.
        self.assertIn("virtual_nic_notice(customization)", inspect.getsource(netsupport.support_from_pci))


if __name__ == "__main__":
    unittest.main()
