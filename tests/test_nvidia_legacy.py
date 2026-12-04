"""Pre-Turing NVIDIA cards get a "not supported, basic display" notice; Turing and newer get none (the driver covers
them). Ids are real field ids: 0FC6 GTX 650, 128B GT 710, 1401 GTX 960, 1D01 GT 1030. 1FBC (Quadro T1200 laptop)
was once refused as older and must stay accepted; 2189 (CMP 30HX) is Turing-class and must get no "older" notice."""
import unittest

from p1401 import nvidia_legacy as nl


def gpu(did, ven="10DE"):
    return {"Manufacturer": "NVIDIA", "Device ID": ven + "-" + did}


class Legacy(unittest.TestCase):
    def test_field_ids_get_the_notice(self):
        for did, fam in (("0FC6", "Kepler"), ("128B", "Kepler"), ("1401", "Maxwell"), ("1D01", "Pascal")):
            with self.subTest(device=did):
                n = nl.note("GeForce", gpu(did))
                self.assertTrue(n.startswith("Graphics:"))
                self.assertIn(fam, n)
                self.assertIn("firmware framebuffer", n)
                self.assertIn("no graphics acceleration", n)

    def test_only_kepler_names_the_community_route(self):
        self.assertIn("OpenCore Legacy Patcher", nl.note("GT 710", gpu("128B")))
        self.assertIn("we do not install it", nl.note("GT 710", gpu("128B")))
        for did in ("1401", "1D01"):
            self.assertNotIn("OpenCore", nl.note("GeForce", gpu(did)))

    def test_turing_and_newer_get_no_notice(self):
        for did in ("1E02", "1FBC", "2189", "2D85", "2D05"):
            with self.subTest(device=did):
                self.assertIsNone(nl.note("GeForce", gpu(did)))

    def test_boundary_is_1e00(self):
        self.assertIsNone(nl.note("x", gpu("1E00")))
        self.assertIsNotNone(nl.note("x", gpu("1DFF")))

    def test_non_nvidia_and_junk_ids_are_ignored(self):
        self.assertIsNone(nl.note("x", gpu("67FF", ven="1002")))   # AMD Polaris id: the id-mismatch noise in the field
        self.assertIsNone(nl.note("x", {"Device ID": "10DE-ZZZZ"}))
        self.assertIsNone(nl.note("x", {}))

    def test_notes_walks_the_report(self):
        rep = {"GPU": {"GTX 650": gpu("0FC6"), "RTX 2080": gpu("1E04"), "bad": "x"}}
        out = nl.notes(rep)
        self.assertEqual(len(out), 1)
        self.assertIn("GTX 650", out[0])


if __name__ == "__main__":
    unittest.main()
