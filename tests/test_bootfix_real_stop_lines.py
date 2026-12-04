"""The two boot.efi stop lines as stick logs really print them (read from field uploads, nothing else kept).

The synthetic lines in the other bootfix tests end the stop at `Err(0xE)`; real logs continue with the failing callee
(`<- EB.MM.MKP` for the runtime area, `<- EB.M.BAPr2 <page counts> <size>` for the install's root image). These arms pin
that the finder reads the real shape: the runtime-area stop is not mistaken for the ramdisk stop, and the other way."""
import unittest

from p1401 import bootfix

AKM = ("AAPL: #[EB|MBA:OUT] <\"-v keepsyms=1\">\n"
       "AAPL: #[EB.MM.AKM|!] Err(0xE) <- EB.MM.MKP\n"
       "OCB: StartImage failed - Aborted\n")
AKMR = ("OCABC: No slide values are usable! Falling back to 123 with 0x137ED000 bytes!\n"
        "AAPL: #[EB.MM.AKMR|!] Err(0xE) <- EB.M.BAPr2 2 2 124031 0xf700000\n"
        "AAPL: #[EB.B.MN|!] Err(0xE) <- EB.MM.AKMR\n")


class RealStopLines(unittest.TestCase):
    def test_the_runtime_area_stop_is_not_the_ramdisk_stop(self):
        f = bootfix.findings([AKM])
        self.assertTrue(f["stop16"])
        self.assertFalse(f["ramdisk_stop"])

    def test_the_ramdisk_stop_with_its_page_counts_is_not_the_runtime_area_stop(self):
        f = bootfix.findings([AKMR])
        self.assertTrue(f["ramdisk_stop"])
        self.assertFalse(f["stop16"], "AKMR (capital R) must not count as the AKM runtime-area stop")

    def test_negative_control_a_log_with_neither_line_names_neither(self):
        f = bootfix.findings(["OC: Driver HfsPlus.efi at 0 loaded\n"])
        self.assertFalse(f["stop16"] or f["ramdisk_stop"])


if __name__ == "__main__":
    unittest.main()
