"""A stick that came back from an offline/online cycle under a new disk number is found again before diskpart runs
(1.15 log: diskpart "select disk 3" -> "The disk you specified is not valid")."""
import inspect
import unittest
from unittest import mock

from p1401 import usbwriter

STICK = {"Number": 3, "FriendlyName": "ADATA USB Flash Drive", "SerialNumber": "2A57", "BusType": "USB", "Size": 32017047552}


class Renumbered(unittest.TestCase):
    def number(self, ps_out):
        with mock.patch.object(usbwriter.platform, "system", return_value="Windows"), \
             mock.patch.object(usbwriter, "_ps", return_value=ps_out) as ps, mock.patch.object(usbwriter.time, "sleep"):
            return usbwriter.current_number(STICK), ps.call_args_list[0][0][0]

    def test_the_new_number_is_used(self):
        n, script = self.number("NUMBER=4\n")
        self.assertEqual(n, 4)
        self.assertIn("'2A57'", script)

    def test_no_single_match_stops_instead_of_guessing(self):
        # the picked number may name another disk after a renumbering; it is never erased unchecked
        for out in ("", "NUMBER=\n"):
            with self.assertRaises(usbwriter.UsbError):
                self.number(out)

    def test_only_a_usb_disk_of_the_picked_size_that_windows_does_not_boot_or_run_from_is_a_candidate(self):
        _, script = self.number("NUMBER=4\n")
        line = next(ln for ln in script.splitlines() if ln.startswith("$all"))
        for need in ("$_.BusType -eq 'USB'", "-not $_.IsBoot", "-not $_.IsSystem", "$_.Size -eq $sz"):
            self.assertIn(need, line)
        self.assertNotIn("Get-Disk", script.split("$all", 2)[2])   # both searches run over the filtered list only

    def answers(self, disk, outs):
        calls = []

        def ps(script, *a, **k):
            calls.append(script)
            return outs[min(len(calls), len(outs)) - 1]
        with mock.patch.object(usbwriter.platform, "system", return_value="Windows"), \
             mock.patch.object(usbwriter, "_ps", side_effect=ps), mock.patch.object(usbwriter.time, "sleep"):
            try:
                return usbwriter.current_number(disk), calls
            except usbwriter.UsbError:
                return None, calls

    def test_a_stick_listed_through_wmi_is_found_again_there(self):
        # Get-Disk's size differs from Win32_DiskDrive's, so the Get-Disk search cannot match such a stick: it is looked
        # up again by its device instance path, and the diskpart fallback made for these sticks goes on
        wmi_stick = dict(STICK, Via="Win32_DiskDrive", UniqueId="USBSTOR\\DISK&VEN_ADATA\\2A57&0")
        n, calls = self.answers(wmi_stick, ["GETDISK=2\n", "GETDISK=2\n", "NUMBER=5\n"])
        self.assertEqual(n, 5)
        self.assertEqual(len(calls), 3)
        self.assertIn("Win32_DiskDrive", calls[2])
        self.assertIn("$sys -notcontains $_.Index", calls[2])          # never the disk Windows runs from
        self.assertIn("'USBSTOR\\DISK&VEN_ADATA\\2A57&0'", calls[2])
        self.assertIn("-like 'USBSTOR\\*'", calls[2])                  # one backslash reaches PowerShell

    def test_get_disk_listing_nothing_falls_back_to_wmi(self):
        n, calls = self.answers(STICK, ["GETDISK=0\n", "GETDISK=0\n", "NUMBER=3\n"])
        self.assertEqual((n, len(calls)), (3, 3))

    def test_negative_control_get_disk_answers_but_the_stick_is_gone_stops(self):
        # Get-Disk works and listed this stick before: no second route, nothing is erased
        n, calls = self.answers(STICK, ["GETDISK=2\n"])
        self.assertIsNone(n)
        self.assertEqual(len(calls), 2)                                 # asked twice (one retry), WMI never

    def test_the_retry_finds_a_stick_that_was_still_coming_back(self):
        n, calls = self.answers(STICK, ["GETDISK=2\n", "NUMBER=4\nGETDISK=2\n"])
        self.assertEqual((n, len(calls)), (4, 2))

    def test_off_windows_the_picked_number_stands(self):
        with mock.patch.object(usbwriter.platform, "system", return_value="Darwin"):
            self.assertEqual(usbwriter.current_number(STICK), 3)

    def test_both_diskpart_fallbacks_look_the_stick_up_again(self):
        src = inspect.getsource(usbwriter._write_erased)
        self.assertEqual(src.count("n = current_number(disk)"), 2)
        self.assertEqual(src.count('_diskpart(diskpart_script({**disk, "Number": n}, letter))'), 2)
        self.assertNotIn("_diskpart(diskpart_script(disk, letter))", src)


if __name__ == "__main__":
    unittest.main()


class PowerShellTimeout(unittest.TestCase):
    """A PowerShell step that runs past the limit is a UsbError the format step falls back from, not a raw TimeoutExpired."""

    def test_timeout_is_a_usb_error(self):
        import subprocess
        def boom(*a, **k):
            raise subprocess.TimeoutExpired(cmd="powershell", timeout=300)
        with mock.patch.object(usbwriter.platform, "system", return_value="Windows"), \
             mock.patch.object(usbwriter.subprocess, "run", boom):
            with self.assertRaises(usbwriter.UsbError) as cm:
                usbwriter._ps("Format-Volume ...")
        self.assertIn("did not finish preparing", str(cm.exception))

    def test_the_format_fallback_accepts_a_timeout(self):
        src = inspect.getsource(usbwriter._write_erased)
        self.assertIn('"did not finish preparing" not in str(e)', src)
