"""No request in the Mac app runs on URLSession.shared. Its handlers share one serial queue, so a request waited on from
inside another shared-session handler cannot finish until the wait expires; every request uses timedSession
(mac/Sources/Net.swift) or a session of its own."""
import pathlib
import unittest

SOURCES = pathlib.Path(__file__).resolve().parents[1] / "mac" / "Sources"


def uses(text):
    return [l.strip() for l in text.splitlines() if "URLSession.shared" in l and not l.lstrip().startswith("//")]


class NoSharedSession(unittest.TestCase):
    def test_no_source_uses_the_shared_session(self):
        files = sorted(SOURCES.glob("*.swift"))
        self.assertGreater(len(files), 20)
        found = {p.name: uses(p.read_text()) for p in files if uses(p.read_text())}
        self.assertEqual(found, {})

    def test_control_a_shared_session_call_is_caught_and_a_comment_is_not(self):
        self.assertTrue(uses("        URLSession.shared.dataTask(with: rq) { d, r, e in"))
        self.assertFalse(uses("// never URLSession.shared: its handlers share one queue"))


if __name__ == "__main__":
    unittest.main()
