"""The experimental-driver, VirtualSMC and GPU-driver packages are fetched for real: through mirror.fetch, whose
result is a mirror.Response, and from a mirror address the manifest lists. 3.3 shipped all three failing (#224 #225):
the tests handed place() plain bytes, so a len() on the real Response was never run, and own_gpu's address was not in
mirror.json, so mirror.fetch refused it before asking."""
import json
import pathlib
import re
import unittest

from p1401 import mirror, own_experimental, own_gpu, own_virtualsmc

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULES = (own_experimental, own_virtualsmc, own_gpu)


class Packages(unittest.TestCase):
    def test_every_package_address_is_in_the_mirror_manifest_at_its_pin(self):
        entries = json.loads((ROOT / "p1401/mirror.json").read_text())["entries"]
        for m in MODULES:
            p = m.PACKAGE
            self.assertIn(p["url"], entries, m.__name__)
            self.assertEqual(entries[p["url"]], {"sha256": p["sha256"], "size": p["size"]}, m.__name__)

    def test_control_a_missing_address_is_refused_by_mirror_fetch(self):
        with self.assertRaisesRegex(mirror.MirrorError, "not in this build"):
            mirror.fetch_once("https://nullmothsystems.com/mirror/" + "0" * 64)

    def test_the_real_response_type_reads_as_bytes(self):
        r = mirror.Response(b"abc", "u")
        with self.assertRaises(TypeError):
            len(r)        # what 3.3 did: it raised on every build
        self.assertEqual(mirror.body(mirror.Response(b"abc", "u")), b"abc")
        self.assertEqual(mirror.body(b"abc"), b"abc")

    def test_each_module_reads_the_fetch_through_mirror_body(self):
        for m in MODULES:
            src = pathlib.Path(m.__file__).read_text()
            self.assertIn('mirror.body(fetch(PACKAGE["url"]))', src, m.__name__)
            self.assertIsNone(re.search(r"data = fetch\(PACKAGE\[\"url\"\]\)", src), m.__name__)

    def test_unpack_takes_what_mirror_body_returns(self):
        # the size check that raised on the Response now sees bytes: a wrong-size payload is refused for its pin
        for unpack in (own_experimental._unpack, own_virtualsmc._package_kexts, own_gpu._unpack):
            with self.assertRaisesRegex(ValueError, "pinned SHA-256"):
                unpack(mirror.body(mirror.Response(b"not the package", "u")), "/nonexistent")


if __name__ == "__main__":
    unittest.main()
