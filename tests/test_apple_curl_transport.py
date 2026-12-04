"""A network that cuts Python's TLS to osrecovery.apple.com (field: 131 stops 'SSL: UNEXPECTED_EOF_WHILE_READING', 39
WinErrors) is tried once through the system's curl, shaped like the urlopen answer. Image downloads never use it."""
import ssl
import unittest
import urllib.error
from unittest import mock

from p1401 import apple

CUT = urllib.error.URLError(ssl.SSLError(8, "[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol"))


class Done:
    def __init__(self, out, rc=0):
        self.stdout, self.returncode = out, rc


class Curl(unittest.TestCase):
    def test_via_curl_parses_status_headers_and_body_after_a_proxy_block(self):
        raw = (b"HTTP/1.1 200 Connection established\r\n\r\n"
               b"HTTP/2 200\r\nset-cookie: session=abc; Path=/\r\ncontent-type: text/plain\r\n\r\nbody-bytes")
        with mock.patch.object(apple, "_curl_path", lambda: "curl"):
            r = apple._via_curl("https://osrecovery.apple.com/", {"Host": "osrecovery.apple.com"}, None, run=lambda *a, **k: Done(raw))
        self.assertEqual((r.status, r.read()), (200, b"body-bytes"))
        self.assertEqual(r.headers.get("set-cookie"), "session=abc; Path=/")

    def test_an_http_error_or_a_failed_curl_gives_nothing(self):
        with mock.patch.object(apple, "_curl_path", lambda: "curl"):
            self.assertIsNone(apple._via_curl("https://x/", {}, None, run=lambda *a, **k: Done(b"HTTP/2 403\r\n\r\nno")))
            self.assertIsNone(apple._via_curl("https://x/", {}, None, run=lambda *a, **k: Done(b"", 35)))
        with mock.patch.object(apple, "_curl_path", lambda: None):
            self.assertIsNone(apple._via_curl("https://x/", {}, None))

    def test_a_tls_cut_on_osrecovery_is_answered_through_curl(self):
        got = apple._Curled(200, {}, b"ok", "u")
        with mock.patch("urllib.request.urlopen", side_effect=CUT), mock.patch.object(apple, "_via_curl", return_value=got) as v:
            r = apple._open("http://osrecovery.apple.com/", {"Host": "osrecovery.apple.com"}, sleep=lambda s: None)
        self.assertIs(r, got)
        self.assertEqual(v.call_count, 1)

    def test_the_image_cdn_never_goes_through_curl(self):
        with mock.patch("urllib.request.urlopen", side_effect=CUT), mock.patch.object(apple, "_via_curl", return_value=None) as v:
            with self.assertRaises(apple.AppleError):
                apple._open("http://oscdn.apple.com/x", {"Host": "oscdn.apple.com"}, sleep=lambda s: None, doh=lambda h: None)
        self.assertEqual(v.call_count, 0)

    def test_a_failed_curl_keeps_the_original_stop_with_its_tls_reason(self):
        with mock.patch("urllib.request.urlopen", side_effect=CUT), mock.patch.object(apple, "_via_curl", return_value=None):
            with self.assertRaisesRegex(apple.AppleError, "UNEXPECTED_EOF"):
                apple._open("http://osrecovery.apple.com/", {"Host": "osrecovery.apple.com"}, sleep=lambda s: None)


if __name__ == "__main__":
    unittest.main()
