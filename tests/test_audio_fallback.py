"""macOS 15 with a codec the upstream builder gave no audio kext gets nmxaudio=1; every other case is left alone."""
import unittest

from p1401 import audio_fallback as af

HDA = {"Sound": {"Realtek": {"Device ID": "10EC-0897", "Bus Type": "HDAUDIO"}}}


def cfg(args=""):
    return {"NVRAM": {"Add": {af.BOOT: {"boot-args": args}}}}


class Fallback(unittest.TestCase):
    def test_unlisted_codec_on_macos_15_gets_the_boot_arg(self):
        c, seen = cfg("-v"), []
        self.assertTrue(af.apply(c, HDA, {"Lilu.kext"}, 24, lambda *a: seen.append(a)))
        self.assertEqual(c["NVRAM"]["Add"][af.BOOT]["boot-args"], "-v nmxaudio=1")
        self.assertEqual(seen[0][0], "nmxaudio-fallback")

    def test_appleALC_or_voodoohda_present_means_no_fallback(self):
        for k in ("AppleALC.kext", "VoodooHDA.kext"):
            c = cfg()
            self.assertFalse(af.apply(c, HDA, {k}, 24, lambda *a: None))
            self.assertEqual(c["NVRAM"]["Add"][af.BOOT]["boot-args"], "")

    def test_other_macos_versions_are_untouched(self):
        for major in (23, 25, 26):
            self.assertFalse(af.wants_fallback(HDA, set(), major))

    def test_usb_gpu_hdmi_and_dsp_audio_do_not_count_as_a_codec(self):
        for snd in ({"U": {"Device ID": "1234-0001", "Bus Type": "USB"}},
                    {"G": {"Device ID": "10DE-228B", "Bus Type": "PCI"}},
                    {"S": {"Device ID": "8086-51CA", "Bus Type": "PCI"}},
                    {"A": {"Device ID": "1022-15E2", "Bus Type": "PCI"}}):
            self.assertFalse(af.wants_fallback({"Sound": snd}, set(), 24, sst_ids=("8086-51CA",)), snd)
        self.assertFalse(af.wants_fallback({}, set(), 24))

    def test_an_explicit_nmxaudio_choice_is_kept(self):
        c = cfg("nmxaudio=0")
        self.assertFalse(af.apply(c, HDA, set(), 24, lambda *a: None))
        self.assertEqual(c["NVRAM"]["Add"][af.BOOT]["boot-args"], "nmxaudio=0")


if __name__ == "__main__":
    unittest.main()
