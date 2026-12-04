"""Intel Smart Sound (SOF/DSP) and AMD ACP-only PCs get a "may not work" notice; a normal HD Audio PC and a PC with
a USB audio device get none. Fixtures: one SOF-mode, one ACP-only, one normal, plus the mixed cases."""
import unittest

from p1401 import audio_notice as an

SST = ("8086-51CA", "8086-A0C8")


def snd(**kw):
    return {"Sound": {n: dict(p) for n, p in kw.items()}}


class Notice(unittest.TestCase):
    def test_sof_mode_laptop(self):
        out = an.notes(snd(**{"Smart Sound": {"Device ID": "8086-51CA", "Bus Type": "PCI"}}), SST)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("Sound:"))
        self.assertIn("Intel Smart Sound", out[0])
        self.assertIn("may not work", out[0])
        self.assertIn("USB audio adapter", out[0])

    def test_acp_only_laptop(self):
        out = an.notes(snd(**{"ACP": {"Device ID": "1022-15E2", "Bus Type": "PCI"}}), SST)
        self.assertEqual(len(out), 1)
        self.assertIn("AMD audio coprocessor", out[0])

    def test_normal_hd_audio_gets_nothing(self):
        self.assertEqual(an.notes(snd(**{"Realtek": {"Device ID": "10EC-0897", "Bus Type": "HDAUDIO"}}), SST), [])
        self.assertEqual(an.notes(snd(**{"Intel HDA": {"Device ID": "8086-A170", "Bus Type": "PCI"}}), SST), [])

    def test_other_working_audio_silences_the_notice(self):
        rep = snd(**{"Smart Sound": {"Device ID": "8086-51CA", "Bus Type": "PCI"},
                     "Dock": {"Device ID": "1234-0001", "Bus Type": "USB"}})
        self.assertEqual(an.notes(rep, SST), [])

    def test_graphics_card_audio_alone_does_not_count_as_working(self):
        rep = snd(**{"Smart Sound": {"Device ID": "8086-51CA", "Bus Type": "PCI"},
                     "NVIDIA HDMI": {"Device ID": "10DE-228B", "Bus Type": "PCI"}})
        self.assertEqual(len(an.notes(rep, SST)), 1)

    def test_empty_and_missing_report(self):
        self.assertEqual(an.notes({}, SST), [])
        self.assertEqual(an.notes({"Sound": {}}, SST), [])


if __name__ == "__main__":
    unittest.main()
