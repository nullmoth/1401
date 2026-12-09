"""31 uploads (12-02..12-08) stopped at Apple's recovery server answering HTTP 403: 7 with the full installer already
downloaded, which the old text never said still needs the small recovery image, and 3 with a --recovery-dir that held no
.chunklist (skipped without a word)."""
import unittest
from unittest.mock import patch

from p1401 import apple, usbwriter as w

ARGS = ["2", "efi", "24", "--stick-id", "X", "--stick-size", "16000000000", "--stick-name", "S"]
STICK = {"Number": 2, "BusType": "USB", "Size": 16 * 10**9, "FriendlyName": "S", "UniqueId": "X"}


def stop_line(extra=(), files=()):
    with patch.object(w, "list_disks", return_value=[STICK]), patch.object(w, "repair_offline", side_effect=lambda d, **k: d), \
         patch.object(w, "eligible", return_value=(True, [])), patch.object(w, "_folder_files", return_value=list(files)), \
         patch("p1401.machine_handoff.verified", return_value=None), patch.object(apple, "local_image", return_value=None), \
         patch.object(apple, "image_info", side_effect=apple.AppleError("HTTP Error 403: Forbidden")), \
         patch("builtins.print") as out:
        rc = w.cli_write(ARGS + list(extra))
    assert rc == 1
    return " ".join(str(c.args[0]) for c in out.call_args_list if c.args and str(c.args[0]).startswith("STOP"))


class Refused(unittest.TestCase):
    def test_a_downloaded_full_installer_is_said_not_to_replace_the_recovery_image(self):
        line = stop_line(["--full-installer", "pkg"])
        self.assertIn("full macOS installer you downloaded is not enough", line)
        self.assertIn("VPN or a phone hotspot", line)

    def test_a_recovery_folder_without_a_chunklist_is_named(self):
        line = stop_line(files=["InstallAssistant.pkg", "notes.txt"])
        self.assertIn("no .chunklist", line)

    def test_a_folder_with_a_chunklist_gets_no_such_note(self):
        self.assertNotIn("no .chunklist", stop_line(files=["BaseSystem.chunklist"]))

    def test_the_plain_text_is_unchanged_without_a_full_installer(self):
        line = stop_line()
        self.assertIn("Connect through a VPN or another network and press Next again", line)
        self.assertNotIn("you downloaded", line)


if __name__ == "__main__":
    unittest.main()
