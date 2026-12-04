"""The recovery image is part of the offline bundle, pack/unpack carries one zip, and cache_first uses it with no network."""
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from p1401 import apple, offline_bundle as ob, usbwriter

CHUNKS = lambda data: [(60, b"a"), (40, b"b")]  # noqa: E731


def image(d, size=100):
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "BaseSystem.dmg"), "wb").write(b"x" * size)
    open(os.path.join(d, "BaseSystem.chunklist"), "wb").write(b"CNKL")
    return d


class Recovery(unittest.TestCase):
    def test_add_and_restore_round_trip(self):
        with tempfile.TemporaryDirectory() as t, patch.object(apple, "parse_chunklist", CHUNKS):
            b = ob.Bundle(os.path.join(t, "b"))
            b.add_recovery("prod", image(os.path.join(t, "src")))
            self.assertEqual(ob.Bundle(os.path.join(t, "b")).verify(), [])
            info = ob.Bundle(os.path.join(t, "b")).restore_recovery("prod", os.path.join(t, "cache"))
            self.assertTrue(info["local"])
            self.assertEqual(os.path.getsize(info["image_path"]), 100)

    def test_a_cut_short_image_is_not_added_and_a_missing_product_fails_loud(self):
        with tempfile.TemporaryDirectory() as t, patch.object(apple, "parse_chunklist", CHUNKS):
            b = ob.Bundle(os.path.join(t, "b"))
            with self.assertRaises(ob.BundleError):
                b.add_recovery("prod", image(os.path.join(t, "src"), size=10))
            self.assertEqual(b.items, {})
            with self.assertRaises(ob.OfflineMissing) as e:
                b.restore_recovery("other", os.path.join(t, "c"))
            self.assertIn("recovery:other", str(e.exception))

    def test_a_flipped_byte_in_the_bundled_image_is_caught(self):
        with tempfile.TemporaryDirectory() as t, patch.object(apple, "parse_chunklist", CHUNKS):
            b = ob.Bundle(os.path.join(t, "b"))
            b.add_recovery("prod", image(os.path.join(t, "src")))
            with open(os.path.join(t, "b", "recovery", "prod", "BaseSystem.dmg"), "r+b") as f:
                f.write(b"y")
            self.assertTrue(ob.Bundle(os.path.join(t, "b")).verify())
            with self.assertRaises(ob.BundleError):
                ob.Bundle(os.path.join(t, "b")).restore_recovery("prod", os.path.join(t, "c"))

    def test_pack_then_unpack_gives_a_verified_bundle(self):
        with tempfile.TemporaryDirectory() as t, patch.object(apple, "parse_chunklist", CHUNKS):
            b = ob.Bundle(os.path.join(t, "b"))
            b.add_recovery("prod", image(os.path.join(t, "src")))
            b.add_content("https://x/t.txt", None, "hello")
            z = os.path.join(t, "bundle.zip")
            ob.pack(os.path.join(t, "b"), z)
            got = ob.unpack(z, os.path.join(t, "out"))
            self.assertEqual(got.verify(), [])
            self.assertEqual(got.get_content("https://x/t.txt", None), "hello")

    def test_pack_refuses_a_broken_bundle_and_unpack_refuses_traversal_and_damage(self):
        with tempfile.TemporaryDirectory() as t:
            b = ob.Bundle(os.path.join(t, "b"))
            b.add_content("https://x/t.txt", None, "hello")
            os.remove(os.path.join(t, "b", b.items["https://x/t.txt"]["file"]))
            with self.assertRaises(ob.BundleError):
                ob.pack(os.path.join(t, "b"), os.path.join(t, "z.zip"))
            self.assertFalse(os.path.exists(os.path.join(t, "z.zip")))
            evil = os.path.join(t, "evil.zip")
            with zipfile.ZipFile(evil, "w") as z:
                z.writestr("../escape.txt", "x")
            with self.assertRaises(ob.BundleError):
                ob.unpack(evil, os.path.join(t, "o1"))
            self.assertFalse(os.path.exists(os.path.join(t, "escape.txt")))
            bad = os.path.join(t, "bad.zip")
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("manifest.json", '{"items": {"u": {"kind":"text","file":"f","sha256":"0"}}}')
                z.writestr("f", "data")
            with self.assertRaises(ob.BundleError):
                ob.unpack(bad, os.path.join(t, "o2"))
            self.assertFalse(os.path.exists(os.path.join(t, "o2")))

    def test_cache_first_uses_the_bundle_and_never_downloads(self):
        with tempfile.TemporaryDirectory() as t, patch.object(apple, "parse_chunklist", CHUNKS):
            ob.Bundle(os.path.join(t, "b")).add_recovery("prod", image(os.path.join(t, "src")))
            env = {"NM_OFFLINE_BUNDLE": os.path.join(t, "b"), "NM_CACHE_DIR": os.path.join(t, "cache")}
            info = {"image_url": "https://oscdn/x.dmg", "product": "prod", "name": "macOS"}
            with patch.dict(os.environ, env), patch.object(apple, "download_to_cache", side_effect=AssertionError("network")):
                local, folder = usbwriter.cache_first(info, say=lambda *_: None)
                self.assertTrue(local["local"])
                with self.assertRaises(ob.OfflineMissing):
                    usbwriter.cache_first(dict(info, product="absent"), say=lambda *_: None)

    def test_cache_first_records_the_finished_download(self):
        with tempfile.TemporaryDirectory() as t, patch.object(apple, "parse_chunklist", CHUNKS):
            env = {"NM_RECORD_BUNDLE": os.path.join(t, "b"), "NM_CACHE_DIR": os.path.join(t, "cache")}
            info = {"image_url": "https://oscdn/x.dmg", "product": "prod", "name": "macOS"}
            def fake(i, folder, progress=None):
                image(folder)
            with patch.dict(os.environ, env), patch.object(apple, "download_to_cache", fake):
                usbwriter.cache_first(info, say=lambda *_: None)
            self.assertIn("recovery:prod", ob.Bundle(os.path.join(t, "b")).items)


if __name__ == "__main__":
    unittest.main()
