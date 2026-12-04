"""Mirror re-record: changed sources are reported, unreachable ones keep their old record, nothing is ever removed."""
import hashlib
import json
import os
import tempfile
import unittest

from p1401 import mirror_rerecord as mr


def sha(b):
    return hashlib.sha256(b).hexdigest()


M = {"schema": 1, "entries": {
    "https://h/a": {"sha256": "m1", "size": 1, "source_sha256": sha(b"A")},
    "https://h/b": {"sha256": "m2", "size": 1, "source_sha256": sha(b"B")},
    "https://h/c": {"sha256": "m3", "size": 1, "source_sha256": sha(b"C")}}}


class Rerecord(unittest.TestCase):
    def test_changed_unchanged_and_unreachable(self):
        live = {"https://h/a": b"A", "https://h/b": b"B2"}
        new, rep = mr.rerecord(M, live.get)
        self.assertEqual(rep["unchanged"], ["https://h/a"])
        self.assertEqual([c["url"] for c in rep["changed"]], ["https://h/b"])
        self.assertEqual(rep["unreachable"], ["https://h/c"])
        self.assertEqual(new["entries"]["https://h/b"]["source_sha256"], sha(b"B2"))
        self.assertEqual(new["entries"]["https://h/c"], M["entries"]["https://h/c"], "unreachable keeps its record")
        self.assertEqual(new["entries"]["https://h/b"]["sha256"], "m2", "the hosted copy's hash is not touched")

    def test_nothing_is_ever_removed_and_the_input_is_not_mutated(self):
        before = json.dumps(M, sort_keys=True)
        new, _ = mr.rerecord(M, lambda u: None)
        self.assertEqual(set(new["entries"]), set(M["entries"]))
        self.assertEqual(json.dumps(M, sort_keys=True), before)

    def test_a_fetcher_that_raises_counts_as_unreachable(self):
        def boom(u):
            raise OSError("down")
        _, rep = mr.rerecord(M, boom)
        self.assertEqual(len(rep["unreachable"]), 3)

    def test_the_real_manifest_survives_a_dry_pass(self):
        path = os.path.join(os.path.dirname(mr.__file__), "mirror.json")
        real = json.load(open(path))
        new, rep = mr.rerecord(real, lambda u: None)
        self.assertEqual(len(rep["unreachable"]), len(real["entries"]))
        self.assertEqual(new, real)


if __name__ == "__main__":
    unittest.main()
