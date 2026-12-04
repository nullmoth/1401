"""The community project refresh reports newer commits, changed licences and unreachable pages, and edits nothing."""
import unittest

from p1401 import community_gpu, community_refresh as cr

P = [{"repo": "a/x", "commit": "a" * 40, "licence": "BSD-3-Clause"}, {"repo": "b/y", "commit": "b" * 40, "licence": "MIT"},
     {"repo": "c/z", "commit": "c" * 40, "licence": "MIT"}, {"repo": "d/w", "commit": "d" * 40, "licence": "tools BSD-3 only"}]


class Refresh(unittest.TestCase):
    def test_each_kind_of_difference(self):
        live = {"a/x": {"commit": "a" * 40, "licence": "BSD-3-Clause"}, "b/y": {"commit": "f" * 40, "licence": "GPL-3.0"},
                "d/w": {"commit": "d" * 40, "licence": "BSD-3-Clause"}}
        got = {(r, k) for r, k, _ in cr.compare(P, live.get)}
        self.assertEqual(got, {("b/y", "newer-commit"), ("b/y", "licence-changed"), ("c/z", "unreachable")})

    def test_negative_control_nothing_differs(self):
        live = {p["repo"]: {"commit": p["commit"], "licence": p["licence"]} for p in P}
        self.assertEqual(cr.compare(P, live.get), [])

    def test_a_raising_lookup_is_unreachable_and_the_projects_are_not_mutated(self):
        def boom(r):
            raise OSError("down")
        before = [dict(p) for p in P]
        self.assertEqual({k for _, k, _ in cr.compare(P, boom)}, {"unreachable"})
        self.assertEqual(P, before)

    def test_the_real_project_table_runs_through(self):
        out = cr.compare(community_gpu.PROJECTS, lambda r: None)
        self.assertEqual(len(out), len(community_gpu.PROJECTS))


if __name__ == "__main__":
    unittest.main()
