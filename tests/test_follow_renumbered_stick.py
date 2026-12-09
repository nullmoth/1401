"""3.1-3.3 write logs: 22 DISK-RENUMBERED stops where the number was not the problem. refind() found nothing (the write's disk
list spells the stick differently from the window's) and the disk still at the picked number was thrown away; a stick only
Win32_DiskDrive lists was never looked for there."""
import unittest
from unittest.mock import patch

from p1401 import usbwriter as w

ARGS = ["3", "efi", "24", "--stick-id", "USBSTOR\\X", "--stick-size", "15676211200", "--stick-name", "JetFlash Transcend 16GB"]
SYSTEM = {"Number": 0, "BusType": "SATA", "Size": 5 * 10**11, "FriendlyName": "System"}


def run_write(listed, wmi=()):
    with patch.object(w, "list_disks", return_value=listed), patch.object(w, "_wmi_disks", return_value=list(wmi)), \
         patch.object(w, "find_stick_again", return_value=None), \
         patch.object(w, "repair_offline", side_effect=lambda d, **k: d), \
         patch.object(w, "eligible", side_effect=lambda d, a=False: (False, [f"STOPHERE {d['Number']}"])), \
         patch("builtins.print") as out:
        w.cli_write(list(ARGS))
    return " ".join(str(c.args[0]) for c in out.call_args_list if c.args)


class FollowTheStick(unittest.TestCase):
    def test_the_disk_still_at_the_picked_number_is_kept(self):
        # field case: disk 3 listed, same model, size from another class (-1.4%), id spelled differently
        here = {"Number": 3, "BusType": "SATA", "Size": 15461882265, "FriendlyName": "JetFlash Transcend 16GB", "UniqueId": "SCSI-Y"}
        line = run_write([SYSTEM, here])
        self.assertIn("STOPHERE 3", line)
        self.assertNotIn("1401-DISK-RENUMBERED", line)

    def test_a_stick_only_the_classic_list_has_is_followed_there(self):
        wmi = {"Number": 4, "BusType": "USB", "Size": 15676211200, "FriendlyName": "JetFlash Transcend 16GB",
               "UniqueId": "USBSTOR\\X", "Via": "Win32_DiskDrive"}
        line = run_write([SYSTEM], [wmi])
        self.assertIn("STOPHERE 4", line)
        self.assertNotIn("1401-DISK-RENUMBERED", line)

    def test_another_model_at_the_number_still_stops(self):
        other = {"Number": 3, "BusType": "USB", "Size": 15676211200, "FriendlyName": "Kingston", "UniqueId": "K"}
        line = run_write([other])
        self.assertIn("1401-DISK-RENUMBERED", line)
        self.assertNotIn("STOPHERE", line)

    def test_the_stop_names_disks_on_other_buses(self):
        self.assertIn("other buses: 0: System", run_write([SYSTEM]))


if __name__ == "__main__":
    unittest.main()
