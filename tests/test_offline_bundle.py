"""Offline bundle: record through the fetcher, replay with no network, fail loud on anything missing or damaged."""
import hashlib
import os
import tempfile
import unittest

from p1401 import offline_bundle as ob


class Fake:
    """Stands in for the upstream ResourceFetcher: serves a fixed table, counts calls."""
    calls = 0
    FILES = {"https://x/a.zip": b"ZIPDATA", "https://x/k.kext.zip": b"KEXT"}
    PAGES = {"https://x/list.json": {"v": [1, 2]}, "https://x/p.plist": {"a": "b"}, "https://x/t.txt": "hello"}

    def download_and_save_file(self, url, dest, sha256_hash=None):
        Fake.calls += 1
        if url not in self.FILES:
            return False
        with open(dest, "wb") as f:
            f.write(self.FILES[url])
        return True

    def fetch_and_parse_content(self, url, content_type=None):
        Fake.calls += 1
        return self.PAGES.get(url)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def fresh():
    class C(Fake):
        pass
    return C


def record(folder):
    c = fresh()
    ob.install(c, "record", folder)
    o = c()
    with tempfile.TemporaryDirectory() as d:
        for u in Fake.FILES:
            assert o.download_and_save_file(u, os.path.join(d, "f"), sha(Fake.FILES[u]))
    o.fetch_and_parse_content("https://x/list.json", "json")
    o.fetch_and_parse_content("https://x/p.plist", "plist")
    o.fetch_and_parse_content("https://x/t.txt", None)


class Bundle(unittest.TestCase):
    def test_record_then_replay_with_no_network(self):
        with tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as d:
            record(b)
            self.assertEqual(ob.Bundle(b).verify(), [])
            Fake.calls = 0
            c = fresh()
            ob.install(c, "replay", b)
            o = c()
            dest = os.path.join(d, "a.zip")
            self.assertTrue(o.download_and_save_file("https://x/a.zip", dest, sha(b"ZIPDATA")))
            self.assertEqual(open(dest, "rb").read(), b"ZIPDATA")
            self.assertEqual(o.fetch_and_parse_content("https://x/list.json", "json"), {"v": [1, 2]})
            self.assertEqual(o.fetch_and_parse_content("https://x/p.plist", "plist"), {"a": "b"})
            self.assertEqual(o.fetch_and_parse_content("https://x/t.txt"), "hello")
            self.assertEqual(Fake.calls, 0, "replay must never reach the real fetcher")

    def test_a_url_the_bundle_lacks_fails_loud_naming_it(self):
        with tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as d:
            record(b)
            c = fresh()
            ob.install(c, "replay", b)
            with self.assertRaises(ob.OfflineMissing) as e:
                c().download_and_save_file("https://x/other.zip", os.path.join(d, "o"), None)
            self.assertIn("https://x/other.zip", str(e.exception))
            with self.assertRaises(ob.OfflineMissing):
                c().fetch_and_parse_content("https://x/nope.json", "json")

    def test_a_damaged_file_and_a_wrong_expected_hash_are_refused(self):
        with tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as d:
            record(b)
            c = fresh()
            ob.install(c, "replay", b)
            with self.assertRaises(ob.BundleError):
                c().download_and_save_file("https://x/a.zip", os.path.join(d, "o"), "0" * 64)
            name = ob.Bundle(b).items["https://x/a.zip"]["file"]
            with open(os.path.join(b, name), "ab") as f:
                f.write(b"x")
            self.assertTrue(ob.Bundle(b).verify())
            with self.assertRaises(ob.BundleError):
                c().download_and_save_file("https://x/a.zip", os.path.join(d, "o"), None)

    def test_a_record_with_a_wrong_hash_is_not_kept(self):
        with tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as d:
            c = fresh()
            ob.install(c, "record", b)
            with self.assertRaises(ob.BundleError):
                c().download_and_save_file("https://x/a.zip", os.path.join(d, "o"), "f" * 64)
            self.assertNotIn("https://x/a.zip", ob.Bundle(b).items)

    def test_env_modes_and_an_empty_bundle(self):
        with tempfile.TemporaryDirectory() as b:
            self.assertIsNone(ob.install_from_env(fresh(), {}))
            with self.assertRaises(ob.BundleError):
                ob.install_from_env(fresh(), {"NM_OFFLINE_BUNDLE": b})   # empty folder is not a usable bundle
            with self.assertRaises(ob.BundleError):
                ob.install_from_env(fresh(), {"NM_OFFLINE_BUNDLE": b, "NM_RECORD_BUNDLE": b})
            ob.install_from_env(fresh(), {"NM_RECORD_BUNDLE": b})

    def test_prepare_checks_every_hash_with_a_fake_fetcher(self):
        with tempfile.TemporaryDirectory() as b:
            got = ob.prepare([("https://x/a.zip", sha(b"ZIPDATA"))], b, lambda u: b"ZIPDATA")
            self.assertEqual(got.verify(), [])
            with self.assertRaises(ob.BundleError):
                ob.prepare([("https://x/b.zip", sha(b"ZIPDATA"))], b, lambda u: b"OTHER")
            with self.assertRaises(ob.BundleError):
                ob.prepare([("https://x/c.zip", sha(b"1"))], b, lambda u: None)

    def test_the_engine_installs_the_hook(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "p1401", "engine.py")).read()
        self.assertIn("offline_bundle.install_from_env(cls)", src)


if __name__ == "__main__":
    unittest.main()
