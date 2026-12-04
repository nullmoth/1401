"""OpenCorePkg missing from the engine's download history (it reused a cached zip): the validator finds the cached zip
whose SHA-256 Dortania's build list publishes. A cached zip with any other hash is never accepted."""
import hashlib
import os
import tempfile
import unittest
from unittest import mock

from p1401 import validate


class HistoryFallback(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.mkdtemp()
        self.zipbytes = b"opencore zip bytes"
        with open(os.path.join(self.cache, "OpenCore-1.0.9-DEBUG.zip"), "wb") as fh:
            fh.write(self.zipbytes)
        self.listing = {"OpenCorePkg": {"versions": [{"links": {"debug": "https://x/OpenCore-1.0.9-DEBUG.zip",
                                                                "release": "https://x/OpenCore-1.0.9-RELEASE.zip"},
                                                      "hashes": {"debug": {"sha256": hashlib.sha256(self.zipbytes).hexdigest()},
                                                                 "release": {"sha256": "0" * 64}}}]}}

    def test_the_cached_zip_dortania_lists_is_used(self):
        with mock.patch.object(validate, "CACHE", self.cache):
            url, sha = validate._opencore_from_builds(fetch=lambda u: self.listing)
        self.assertTrue(url.endswith("-DEBUG.zip"))
        self.assertEqual(sha, hashlib.sha256(self.zipbytes).hexdigest())

    def test_a_cached_zip_with_another_hash_is_never_accepted(self):
        with open(os.path.join(self.cache, "OpenCore-1.0.9-DEBUG.zip"), "wb") as fh:
            fh.write(b"tampered")
        with mock.patch.object(validate, "CACHE", self.cache):
            url, sha = validate._opencore_from_builds(fetch=lambda u: self.listing)
        # the tampered file is not returned as the verified one: the list's own release entry is, to be downloaded and
        # checked against the published hash
        self.assertEqual((url, sha), ("https://x/OpenCore-1.0.9-RELEASE.zip", "0" * 64))

    def test_nothing_cached_uses_the_lists_newest_release_instead_of_stopping(self):
        # field, 3.1: 33 builds stopped at "no cached OpenCore matches Dortania's list"
        empty = tempfile.mkdtemp()
        with mock.patch.object(validate, "CACHE", empty):
            self.assertEqual(validate._opencore_from_builds(fetch=lambda u: self.listing),
                             ("https://x/OpenCore-1.0.9-RELEASE.zip", "0" * 64))

    def test_an_empty_list_still_stops(self):
        with mock.patch.object(validate, "CACHE", self.cache):
            with self.assertRaises(validate.ValidatorUnavailable):
                validate._opencore_from_builds(fetch=lambda u: {"OpenCorePkg": {"versions": []}})

    def test_the_efis_own_opencore_version_is_chosen_over_the_newest(self):
        self.listing["OpenCorePkg"]["versions"].insert(0, {
            "links": {"release": "https://x/OpenCore-1.1.0-RELEASE.zip"}, "hashes": {"release": {"sha256": "1" * 64}}})
        self.listing["OpenCorePkg"]["versions"][1]["hashes"]["release"]["sha256"] = "2" * 64
        empty = tempfile.mkdtemp()
        with mock.patch.object(validate, "CACHE", empty), mock.patch.dict(validate._WANT, {"version": "1.0.9", "label": ""}):
            self.assertEqual(validate._opencore_from_builds(fetch=lambda u: self.listing),
                             ("https://x/OpenCore-1.0.9-RELEASE.zip", "2" * 64))
            self.assertEqual(validate._WANT["label"], "")

    def test_an_unreadable_version_uses_the_newest_and_labels_a_failure(self):
        empty = tempfile.mkdtemp()
        with mock.patch.object(validate, "CACHE", empty), mock.patch.dict(validate._WANT, {"version": None, "label": ""}):
            validate._opencore_from_builds(fetch=lambda u: self.listing)
            self.assertEqual(validate._WANT["label"], "validator version differs from your OpenCore (1.0.9 vs unknown)")

    REAL = os.path.expanduser(os.environ.get("OC109_ROOT", "~/Work/apple/beta4/scratch-1116/oc109"))

    @unittest.skipUnless(os.path.isfile(os.path.join(REAL, "oc.zip")) and os.path.isfile(os.path.join(REAL, "x/X64/EFI/OC/OpenCore.efi")),
                         "needs a real OpenCore 1.0.9 release zip (OC109_ROOT)")
    def test_the_version_comes_from_the_real_opencore_efi_matched_to_its_release_zip(self):
        # a REAL 1.0.9 release: OpenCore.efi has no version string, so the built file is matched to the cached zip by hash
        import shutil
        cache = tempfile.mkdtemp()
        shutil.copy(os.path.join(self.REAL, "oc.zip"), os.path.join(cache, "OpenCore-1.0.9-RELEASE.zip"))
        shutil.copy(os.path.join(self.REAL, "oc.zip"), os.path.join(cache, "OpenCore-1.0.8-RELEASE.zip.tmp"))
        efi = tempfile.mkdtemp()
        os.makedirs(os.path.join(efi, "EFI", "OC"))
        shutil.copy(os.path.join(self.REAL, "x/X64/EFI/OC/OpenCore.efi"), os.path.join(efi, "EFI", "OC", "OpenCore.efi"))
        with mock.patch.object(validate, "CACHE", cache), mock.patch.object(validate, "_engine_cache", lambda: cache):
            self.assertEqual(validate.efi_opencore_version(efi), "1.0.9")
            with open(os.path.join(efi, "EFI", "OC", "OpenCore.efi"), "ab") as fh:
                fh.write(b"changed")
            self.assertIsNone(validate.efi_opencore_version(efi))   # no zip holds these bytes, and no record names one

    def test_the_engines_download_record_is_the_second_source(self):
        cache = tempfile.mkdtemp()
        import json as _json
        with open(os.path.join(cache, "history.json"), "w") as fh:
            _json.dump([{"product_name": "OpenCorePkg", "url": "https://x/OpenCore-1.0.8-RELEASE.zip", "sha256": "a"}], fh)
        efi = tempfile.mkdtemp()
        with mock.patch.object(validate, "CACHE", cache), mock.patch.object(validate, "_engine_cache", lambda: cache):
            self.assertEqual(validate.efi_opencore_version(efi), "1.0.8")


if __name__ == "__main__":
    unittest.main()
