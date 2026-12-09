"""AMD_Vanilla's patch list is fetched from one pinned commit and checked by SHA-256, never from the head of master."""
import hashlib
import plistlib
import unittest

from p1401 import kernel_patches
from p1401.downloads import DownloadError


class Resp:
    def __init__(self, data, code=200):
        self.data, self.code = data, code

    def getcode(self):
        return self.code

    def read(self):
        return self.data


class Fetcher:
    def __init__(self, data, code=200):
        self.resp, self.urls = Resp(data, code), []

    def _make_request(self, url, timeout=10):
        self.urls.append(url)
        return self.resp

    def fetch_and_parse_content(self, url, kind):
        self.urls.append(url)
        raise AssertionError("the unpinned fetch must not be used for the AMD list")


class G:
    def __init__(self, fetcher):
        self.fetcher = fetcher


PLIST = plistlib.dumps({"Kernel": {"Patch": [{"Comment": "cpuid", "MaxKernel": "25.99.99"}]}})


class Pin(unittest.TestCase):
    def setUp(self):
        self.old = kernel_patches.AMD_PINNED_SHA256
        kernel_patches.AMD_PINNED_SHA256 = hashlib.sha256(PLIST).hexdigest()
        cls = type("Gather", (G,), {})
        kernel_patches.harden(cls)
        self.cls = cls

    def tearDown(self):
        kernel_patches.AMD_PINNED_SHA256 = self.old

    def test_the_master_url_is_replaced_by_the_pinned_commit(self):
        f = Fetcher(PLIST)
        patches = self.cls(f).get_kernel_patches("AMD Vanilla Patches", kernel_patches.AMD_MASTER_URL)
        self.assertEqual(f.urls, [kernel_patches.AMD_PINNED_URL])
        self.assertEqual(patches[0]["Comment"], "cpuid")

    def test_a_gzipped_answer_is_checked_as_the_file(self):
        # #212 #214 #216 #218: GitHub sent the file gzipped (the fetcher asks for it) and every AMD build stopped
        import email.message, gzip as gz
        f = Fetcher(gz.compress(PLIST))
        h = email.message.Message(); h["Content-Encoding"] = "gzip"
        f.resp.info = lambda: h
        patches = self.cls(f).get_kernel_patches("AMD Vanilla Patches", kernel_patches.AMD_MASTER_URL)
        self.assertEqual(patches[0]["Comment"], "cpuid")

    def test_gzip_without_the_header_is_unpacked_too(self):
        import gzip as gz
        patches = self.cls(Fetcher(gz.compress(PLIST))).get_kernel_patches("AMD Vanilla Patches", kernel_patches.AMD_MASTER_URL)
        self.assertEqual(patches[0]["Comment"], "cpuid")

    def test_changed_bytes_are_refused_even_gzipped(self):
        import gzip as gz
        with self.assertRaisesRegex(DownloadError, "does not match the checked version"):
            self.cls(Fetcher(gz.compress(PLIST + b" "))).get_kernel_patches("AMD Vanilla Patches", kernel_patches.AMD_MASTER_URL)

    def test_changed_bytes_are_refused(self):
        with self.assertRaisesRegex(DownloadError, "does not match the checked version"):
            self.cls(Fetcher(PLIST + b" ")).get_kernel_patches("AMD Vanilla Patches", kernel_patches.AMD_MASTER_URL)

    def test_a_failed_download_stops_the_build(self):
        with self.assertRaisesRegex(DownloadError, "pinned version"):
            self.cls(Fetcher(b"", 404)).get_kernel_patches("AMD Vanilla Patches", kernel_patches.AMD_MASTER_URL)

    def test_the_pin_names_a_full_commit_and_a_hash(self):
        self.assertRegex(kernel_patches.AMD_PINNED_URL, r"/AMD_Vanilla/[0-9a-f]{40}/patches\.plist$")
        self.assertEqual(len(self.old), 64)
        self.assertNotIn("master", kernel_patches.AMD_PINNED_URL)


if __name__ == "__main__":
    unittest.main()
