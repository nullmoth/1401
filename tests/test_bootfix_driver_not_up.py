"""Driver not up is three different stops and each gets its own sentence: slow start (BIOS), no Metal device (the driver
did not attach) and the AppleKeyStore stop (not the graphics driver). Each arm also shows the other two stay silent."""
import unittest

from p1401 import bootfix

SLOW = "busy timeout[0], (60s): 'NVRM' (1e,1)"
NOMETAL = "WindowServer: no Metal device: Failed to create MetalDevice"
KEYSTORE = "AppleKeyStore stop"


def report(text):
    return " | ".join(bootfix.after_handoff([], text)["report"])


class DriverNotUp(unittest.TestCase):
    def test_slow_start_is_the_bios_advice_only(self):
        r = report(SLOW)
        self.assertIn("Resizable BAR", r)
        self.assertNotIn("Metal device", r)
        self.assertNotIn("AppleKeyStore", r)

    def test_no_metal_device_asks_for_the_driver_log(self):
        r = report(NOMETAL)
        self.assertIn("did not attach", r)
        self.assertIn("driver-kernel-log.txt", r)
        self.assertNotIn("Resizable BAR", r)
        self.assertNotIn("AppleKeyStore", r)

    def test_keystore_stop_is_told_apart_from_the_graphics_driver(self):
        r = report(KEYSTORE)
        self.assertIn("AppleKeyStore", r)
        self.assertIn("not the graphics driver", r)
        self.assertNotIn("Metal device", r)

    def test_a_log_with_none_of_them_says_none(self):
        r = report("OCB: all fine")
        for word in ("Metal device", "AppleKeyStore", "Resizable BAR"):
            self.assertNotIn(word, r)


if __name__ == "__main__":
    unittest.main()
