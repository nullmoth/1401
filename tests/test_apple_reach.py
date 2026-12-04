"""The make-USB step asks early whether Apple's download is reachable (p1401/apple_reach.py) and offers the full installer
where the recovery image is refused or cut. Field: 383 'Apple's recovery server refused this network', 131 SSL cuts."""
import io
import json
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

from p1401 import apple_reach


def failing(exc):
    def preflight(info):
        raise exc
    return preflight


class Reach(unittest.TestCase):
    def check(self, darwin, exc=None):
        return apple_reach.check(darwin, image_info=lambda d: {"d": d}, preflight=failing(exc) if exc else (lambda i: b""))

    def test_reachable_says_so_and_offers_nothing(self):
        r = self.check(25)
        self.assertEqual((r["state"], r["offer_full_installer"]), ("ok", False))

    def test_a_refusal_on_macos_26_offers_the_full_installer(self):
        r = self.check(25, urllib.error.HTTPError("http://x", 406, "Not Acceptable", {}, None))
        self.assertEqual((r["state"], r["offer_full_installer"]), ("refused", True))
        self.assertIn("full installer", r["text"])

    def test_a_tls_cut_on_macos_15_offers_it_too(self):
        r = self.check(24, OSError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred"))
        self.assertEqual((r["state"], r["offer_full_installer"]), ("cut", True))

    def test_an_experimental_older_release_is_told_without_an_offer(self):
        r = self.check(23, urllib.error.HTTPError("http://x", 403, "Forbidden", {}, None))
        self.assertEqual((r["state"], r["offer_full_installer"]), ("refused", False))
        self.assertNotIn("full installer", r["text"])

    def test_an_unclassified_failure_does_not_block_and_offers_nothing(self):
        r = self.check(25, ValueError("odd"))
        self.assertEqual((r["state"], r["offer_full_installer"]), ("other", False))
        self.assertIn("ValueError", r["text"])

    def test_the_command_prints_one_REACH_json_line(self):
        out = io.StringIO()
        with mock.patch.object(apple_reach, "check", return_value={"state": "ok", "text": "t", "offer_full_installer": False}), redirect_stdout(out):
            self.assertEqual(apple_reach.main(["25"]), 0)
        line = out.getvalue().strip()
        self.assertTrue(line.startswith("REACH "))
        self.assertEqual(json.loads(line[6:])["state"], "ok")

    def test_negative_control_no_darwin_argument_is_a_usage_error(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(apple_reach.main([]), 2)


class Wiring(unittest.TestCase):
    """The C# cannot be compiled on this machine (no .NET SDK): these arms hold its contract with the Python module."""
    SRC = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "windows/App/MainForm.cs"), encoding="utf-8").read()

    def test_the_window_runs_the_module_and_reads_the_REACH_line(self):
        self.assertIn('Engine.Run("p1401.apple_reach " + darwin', self.SRC)
        self.assertIn('line.StartsWith("REACH ")', self.SRC)
        self.assertIn("r[\"offer_full_installer\"]", self.SRC)

    def test_the_probe_runs_when_the_stick_step_opens_and_never_erases(self):
        self.assertIn("ProbeApple(); break;", self.SRC)
        body = self.SRC[self.SRC.index("async void ProbeApple()"):self.SRC.index("async void OnNext()")]
        for forbidden in ("usbwriter", "Erase", "wipe"):
            self.assertNotIn(forbidden, body)
        self.assertIn("Engine.LastReport = keptReport", body)

    def test_the_module_prints_the_prefix_the_window_reads(self):
        import inspect
        self.assertIn('"REACH "', inspect.getsource(apple_reach.main))


if __name__ == "__main__":
    unittest.main()
