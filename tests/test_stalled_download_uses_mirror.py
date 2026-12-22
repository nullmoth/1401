"""GitHub opens a download and then stops sending (72 people on 3.4.1, nine days: "TimeoutError: The read operation
timed out" after four "Download stalled" lines). The mirror was only asked when the request itself failed, so a body
that stalled never reached it. These run the engine's own download_and_save_file with 1401's wrappers on it.
"""
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from p1401 import mirror

URL = "https://github.com/dortania/build-repo/releases/download/Lilu-0515f40/Lilu-1.7.2-RELEASE.zip"
OTHER = "https://github.com/example/unmirrored/releases/download/v1/file.zip"


def _zip():
    import zipfile  # noqa: PLC0415
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Lilu.kext/Contents/Info.plist", "<plist/>" * 2000)
    return buf.getvalue()


BODY = _zip()    # the download step refuses anything that is not a readable zip
SHA = hashlib.sha256(BODY).hexdigest()


class Stalls:
    """A response GitHub starts and never finishes."""
    def __init__(self):
        self.sent = False

    def getheader(self, name, default=None):
        return str(len(BODY)) if name == "Content-Length" else default

    def read(self, n=-1):
        if not self.sent:
            self.sent = True
            return BODY[:1000]
        raise TimeoutError("The read operation timed out")

    def getcode(self):
        return 200

    def close(self):
        pass


class StalledDownload(unittest.TestCase):
    def setUp(self):
        from p1401 import engine  # noqa: PLC0415
        engine._load_engine()
        engine._patient_downloads()
        from Scripts import resource_fetcher  # noqa: PLC0415
        self.fetcher = resource_fetcher.ResourceFetcher()
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "mirror.json")
        with open(path, "w") as fh:
            json.dump({"schema": 1, "entries": {URL: {"sha256": SHA, "size": len(BODY)}}}, fh)
        mirror._state.update(entries=None, preferred=False)
        mirror.entries(path)
        self.github, self.mirrored = [], []

    def tearDown(self):
        mirror._state.update(entries=None, preferred=False)
        self.tmp.cleanup()

    def download(self, url, mirror_works=True):
        from p1401 import downloads  # noqa: PLC0415

        def direct(fetcher, u, timeout):
            self.github.append(u)
            return Stalls()

        def from_mirror(u, *a, **kw):
            self.mirrored.append(u)
            if not mirror_works:
                raise mirror.MirrorError("mirror unreachable (TimeoutError)")
            return mirror.Response(BODY, u)
        dest = os.path.join(self.tmp.name, "out.zip")
        out = io.StringIO()
        with patch.object(downloads, "_direct", direct), patch.object(mirror, "fetch", from_mirror), \
                patch("time.sleep", lambda s: None), contextlib.redirect_stdout(out):
            try:
                ok = self.fetcher.download_and_save_file(url, dest, SHA)
            except TimeoutError as error:
                return error, dest, out.getvalue()
        return ok, dest, out.getvalue()

    def test_a_stalled_file_the_mirror_holds_comes_from_the_mirror(self):
        ok, dest, log = self.download(URL)
        self.assertIs(ok, True, log)
        with open(dest, "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), SHA)
        self.assertEqual(self.github, [URL], "GitHub is asked once, not four times")
        self.assertEqual(self.mirrored, [URL])
        self.assertIn("asking the verified NullMoth mirror", log)
        self.assertTrue(mirror.preferred(), "the rest of the build asks the mirror first")

    def test_control_a_stalled_file_the_mirror_does_not_hold_still_ends_as_before(self):
        result, _, log = self.download(OTHER)
        self.assertIsInstance(result, TimeoutError)
        self.assertEqual(self.github, [OTHER] * 4)
        self.assertEqual(self.mirrored, [])
        self.assertEqual(log.count("retrying in"), 3)

    def test_when_the_mirror_fails_too_github_is_tried_again(self):
        result, _, log = self.download(URL, mirror_works=False)
        self.assertIsInstance(result, TimeoutError)
        self.assertGreaterEqual(len(self.mirrored), 1)
        self.assertGreaterEqual(len(self.github), 2, "GitHub is still tried after the mirror failed")


if __name__ == "__main__":
    unittest.main()
