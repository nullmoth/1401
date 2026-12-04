"""A legacy driver kit that arrives with the wrong bytes (a proxy page, a cut file) is fetched again from the site's copy
before the write is refused, and the refusal says what arrived. Field, 3.1: 24 writes stopped at 'driver kit download
does not match its SHA-256' with no second try and no hint."""
import hashlib
import os
import tempfile
import unittest
from unittest import mock

from p1401 import legacy

GOOD = b"kit-bytes" * 100
URL = "https://github.com/nullmoth/nvidia-macos-driver/releases/download/v3.1/nullmoth-nvidia-legacy-12-3.1.tar.gz"


class Stage(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.cache = os.path.join(self.t.name, "cache")
        self.usb = os.path.join(self.t.name, "usb")
        os.makedirs(self.cache)
        os.makedirs(self.usb)
        k = {"name": "kit.tar.gz", "url": URL, "sha256": hashlib.sha256(GOOD).hexdigest()}
        p = mock.patch.object(legacy, "kit", lambda d: k)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.t.cleanup)

    def fetcher(self, by_url, calls):
        def fetch(url, dest):
            calls.append(url)
            data = by_url[url]
            if isinstance(data, Exception):
                raise data
            with open(dest, "wb") as fh:
                fh.write(data)
        return fetch

    def test_wrong_bytes_from_github_fall_through_to_the_site_copy(self):
        mirror = legacy.__dict__.get("nullmoth") or __import__("p1401.nullmoth", fromlist=["x"])
        m = mirror.mirror_of(URL)
        calls = []
        legacy.stage(self.usb, self.cache, 20, fetch=self.fetcher({URL: b"<html>proxy</html>", m: GOOD}, calls))
        self.assertEqual(calls, [URL, m])
        self.assertTrue(os.path.exists(os.path.join(self.usb, "NullMoth", "kit.tar.gz")))

    def test_both_wrong_says_what_arrived(self):
        m = __import__("p1401.nullmoth", fromlist=["x"]).mirror_of(URL)
        with self.assertRaisesRegex(RuntimeError, r"18 bytes, a web page arrived"):
            legacy.stage(self.usb, self.cache, 20, fetch=self.fetcher({URL: b"<html>proxy</html>", m: b"<html>proxy</html>"}, []))
        self.assertFalse(os.path.exists(os.path.join(self.cache, "kit.tar.gz.part")))

    def test_a_leftover_part_file_is_not_resumed_onto(self):
        with open(os.path.join(self.cache, "kit.tar.gz.part"), "wb") as fh:
            fh.write(b"stale")
        seen = []

        def fetch(url, dest):
            seen.append(os.path.exists(dest))
            with open(dest, "wb") as fh:
                fh.write(GOOD)
        legacy.stage(self.usb, self.cache, 20, fetch=fetch)
        self.assertEqual(seen, [False])

    def test_negative_control_good_bytes_make_one_fetch(self):
        calls = []
        legacy.stage(self.usb, self.cache, 20, fetch=self.fetcher({URL: GOOD}, calls))
        self.assertEqual(calls, [URL])


if __name__ == "__main__":
    unittest.main()
