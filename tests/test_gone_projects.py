"""A driver whose GitHub project was removed must not stop a build (125 people in nine days on 3.4.1).

These run the engine's own fetch_latest_products_info, with 1401's wrappers on it, against a GitHub stub that answers
the way the download layer does for a removed project: DownloadError "returned HTTP 404".
"""
import contextlib
import io
import types
import unittest

from p1401 import gone_projects
from p1401.downloads import DownloadError

GONE = "Dependency request to github.com returned HTTP 404. Access or dependency availability must be checked before rebuilding."
BUSY = "Dependency request to github.com returned HTTP 502. Access or dependency availability must be checked before rebuilding."


class RemovedProject(unittest.TestCase):
    def setUp(self):
        from p1401 import engine  # noqa: PLC0415
        engine._load_engine()
        engine._patient_downloads()
        from Scripts import gathering_files  # noqa: PLC0415
        from Scripts.kext_maestro import KextMaestro  # noqa: PLC0415
        self.gathering_files = gathering_files
        self.km = KextMaestro()
        self.by_name = {k.name: k for k in self.km.kexts}
        gone_projects.reset()
        self.asked = []

    def run_lookup(self, failing, message=GONE, page_gone=True):
        """failing: projects whose release lookup raises `message`. page_gone: whether the project's own page is gone
        too (a removed project) or still loads (a project with no release, or a page GitHub changed)."""
        def get_latest_release(owner, repo):
            self.asked.append(f"{owner}/{repo}")
            if repo in failing:
                raise DownloadError(message)
            return {}

        def fetch(url, kind):
            self.pages.append(url)
            if page_gone and any(url.endswith("/" + repo) for repo in failing):
                raise DownloadError(GONE)
            return {"OpenCorePkg": {"versions": [{"release": {"id": 1}, "links": {"release": "https://feed.invalid/OpenCore.zip"},
                                                  "hashes": {"release": {"sha256": "0" * 64}}}]}}
        self.pages = []
        gf = self.gathering_files.gatheringFiles.__new__(self.gathering_files.gatheringFiles)
        gf.fetcher = types.SimpleNamespace(fetch_and_parse_content=fetch)
        gf.github = types.SimpleNamespace(get_latest_release=get_latest_release)
        gf.dortania_builds_url = "https://feed.invalid/latest.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            products = gf.fetch_latest_products_info(self.km.kexts)
        return products, out.getvalue()

    def unpinned(self):
        """A real optional driver whose project holds only it and has no pinned copy, so the only way to get it is the
        lookup. (A driver that ships inside another's release, as SMCBatteryManager does in VirtualSMC's, is covered by
        that release's pinned copy.)"""
        repos = [k.github_repo["repo"] for k in self.km.kexts if k.github_repo]
        for k in self.km.kexts:
            if k.github_repo and not k.download_info and not k.required and repos.count(k.github_repo["repo"]) == 1 \
                    and gone_projects._pinned_product(k.name) is None \
                    and gone_projects._pinned_product(k.github_repo["repo"]) is None \
                    and not any(k.name in (o.requires_kexts or []) for o in self.km.kexts):
                return k
        self.skipTest("every optional driver has a pinned copy")

    def test_the_upstream_lookup_alone_still_dies_on_a_removed_project(self):
        """Control: the engine's own code, without this wrapper, lets the 404 end the build. If this stops failing the
        tests below prove nothing."""
        k = self.unpinned()
        k.checked = True
        from Scripts.gathering_files import gatheringFiles  # noqa: PLC0415
        inner = gatheringFiles.fetch_latest_products_info
        while getattr(inner, "__closure__", None):   # walk down through 1401's wrappers to the engine's function
            nxt = [c.cell_contents for c in inner.__closure__ if callable(c.cell_contents)
                   and getattr(c.cell_contents, "__name__", "") == "fetch_latest_products_info"]
            if not nxt:
                break
            inner = nxt[0]
        gf = gatheringFiles.__new__(gatheringFiles)
        gf.fetcher = types.SimpleNamespace(fetch_and_parse_content=lambda url, kind: {"OpenCorePkg": {"versions": [{}]}})

        def dead(owner, repo):
            raise DownloadError(GONE)
        gf.github = types.SimpleNamespace(get_latest_release=dead)
        gf.dortania_builds_url = "https://feed.invalid/latest.json"
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(DownloadError):
            inner(gf, self.km.kexts)

    def test_an_optional_driver_of_a_removed_project_is_left_out_and_the_build_goes_on(self):
        k = self.unpinned()
        k.checked = True
        products, log = self.run_lookup({k.github_repo["repo"]})
        self.assertIn(f"{k.github_repo['owner']}/{k.github_repo['repo']}", self.asked)   # the lookup really ran
        self.assertFalse(k.checked)
        self.assertIn("OpenCorePkg", products)
        self.assertIn("building without it", log)
        notes = gone_projects.notices()
        self.assertEqual(len(notes), 1)
        self.assertIn(k.name, notes[0])
        self.assertIn("removed from GitHub", notes[0])
        self.assertIn(k.description.rstrip("."), notes[0])

    def test_a_driver_that_needs_the_left_out_one_is_left_out_too(self):
        reader, friend = self.by_name["RealtekCardReader"], self.by_name["RealtekCardReaderFriend"]
        self.assertIn("RealtekCardReader", friend.requires_kexts)
        reader.checked = friend.checked = True
        saved = gone_projects.PINNED
        gone_projects.PINNED = {}   # as if nothing were pinned
        try:
            self.run_lookup({reader.github_repo["repo"]})
        finally:
            gone_projects.PINNED = saved
        self.assertFalse(reader.checked)
        self.assertFalse(friend.checked)
        self.assertTrue(any("RealtekCardReaderFriend" in n and "needs RealtekCardReader" in n for n in gone_projects.notices()))

    def test_a_pinned_copy_is_used_when_the_project_is_gone(self):
        reader = self.by_name["RealtekCardReader"]
        row = gone_projects.PINNED["RealtekCardReader"]
        self.assertTrue(row and row["sha256"])   # the tree pins it
        reader.checked = True
        products, log = self.run_lookup({reader.github_repo["repo"]})
        self.assertTrue(reader.checked)
        self.assertEqual(products["RealtekCardReader"]["sha256"], row["sha256"])
        self.assertIn("using the copy 1401 has pinned", log)
        self.assertEqual(gone_projects.notices(), [])

    def test_a_driver_macos_cannot_start_without_stops_the_build_and_is_named(self):
        lilu = self.by_name["Lilu"]
        self.assertTrue(lilu.required)
        saved = gone_projects.PINNED
        gone_projects.PINNED = {}   # as if nothing were pinned
        try:
            with self.assertRaises(DownloadError) as caught:
                self.run_lookup({lilu.github_repo["repo"]})
        finally:
            gone_projects.PINNED = saved
        self.assertIn("Lilu", str(caught.exception))
        self.assertIn("no longer on GitHub", str(caught.exception))

    def test_a_404_inside_the_lookup_while_the_project_page_still_loads_is_not_a_removed_project(self):
        # a project with no release, or a change in GitHub's page: the engine asks for ".../expanded_assets/None" and
        # gets 404. Calling that "removed" would strip every unpinned optional driver with only a notice.
        k = self.unpinned()
        k.checked = True
        with self.assertRaises(DownloadError) as caught:
            self.run_lookup({k.github_repo["repo"]}, page_gone=False)
        self.assertIn(f"{k.github_repo['owner']}/{k.github_repo['repo']}", str(caught.exception))
        self.assertTrue(k.checked)
        self.assertEqual(gone_projects.notices(), [])
        self.assertTrue(any(u.endswith(f"/{k.github_repo['owner']}/{k.github_repo['repo']}") for u in self.pages), "the project's own page was asked")

    def test_kexts_that_ship_in_one_release_are_kept_together_when_the_project_is_gone(self):
        # found in review: USBToolBox kept and its map (UTBDefault) dropped; BlueToolFixup kept and the Broadcom
        # firmware kexts dropped. The engine fetches such a release once, under the project's name.
        for names in (("USBToolBox", "UTBDefault"), ("BrcmPatchRAM3", "BrcmFirmwareData", "BlueToolFixup")):
            with self.subTest(names=names):
                self.setUp()
                group = [self.by_name[n] for n in names]
                repo = group[0].github_repo["repo"]
                self.assertEqual({k.github_repo["repo"] for k in group}, {repo}, "the dataset still ships these together")
                if gone_projects._pinned_product(repo) is None and not any(gone_projects._pinned_product(n) for n in names):
                    self.skipTest("no pinned copy for " + repo)
                for k in group:
                    k.checked = True
                products, _ = self.run_lookup({repo})
                self.assertEqual([k.name for k in group if not k.checked], [], "none of them is left out")
                self.assertEqual(gone_projects.notices(), [])
                self.assertTrue(all(gone_projects._has_product(k, products) for k in group))

    def test_kexts_of_one_gone_release_with_no_pinned_copy_are_all_left_out_and_each_is_named(self):
        group = [self.by_name[n] for n in ("USBToolBox", "UTBDefault")]
        for k in group:
            k.checked = True
        saved = gone_projects.PINNED
        gone_projects.PINNED = {}   # as if nothing were pinned
        try:
            self.run_lookup({group[0].github_repo["repo"]})
        finally:
            gone_projects.PINNED = saved
        self.assertEqual([k.checked for k in group], [False, False])
        self.assertEqual(len(gone_projects.notices()), 2)

    def test_the_four_projects_removed_in_december_each_build_from_a_pinned_file(self):
        # the field: 125 people in nine days could not build because one of these four lookups answered 404
        for name in sorted(gone_projects.PINNED):
            with self.subTest(name=name):
                self.setUp()
                k = self.by_name[name]
                wanted = [name] + list(k.requires_kexts or [])
                for need in wanted:
                    self.by_name[need].checked = True
                gone = {self.by_name[n].github_repo["repo"] for n in wanted if n in gone_projects.PINNED}
                products, _ = self.run_lookup(gone)
                got = products[k.github_repo["repo"]]
                self.assertTrue(k.checked, "still part of the build")
                self.assertEqual(gone_projects.notices(), [])
                self.assertEqual(got["sha256"], gone_projects.PINNED[name]["sha256"])
                self.assertRegex(got["url"], r"^https://(github\.com/0xFireWolf/|nullmothsystems\.com/mirror/[0-9a-f]{64}$)")

    def test_a_driver_whose_only_download_was_deleted_is_left_out_before_the_engine_asks_for_it(self):
        k = self.by_name["NullEthernet"]
        self.assertIn("bitbucket.org", k.download_info["url"], "the engine still points at the deleted file")
        k.checked = True
        products, log = self.run_lookup(set())
        self.assertFalse(k.checked)
        self.assertNotIn("NullEthernet", products)
        notes = gone_projects.notices()
        self.assertEqual(len(notes), 1)
        self.assertTrue(notes[0].startswith("Apple ID: "))
        self.assertIn("https://github.com/RehabMan/os-x-null-ethernet", notes[0])
        self.run_lookup(set())
        self.assertEqual(len(gone_projects.notices()), 1, "said once, however often the lookup runs")

    def test_the_table_names_exactly_the_four(self):
        self.assertEqual(sorted(gone_projects.PINNED),
                         ["Feixiao", "RealtekBluetoothFirmware", "RealtekCardReader", "RealtekCardReaderFriend"])
        for name, row in gone_projects.PINNED.items():
            self.assertRegex(row["sha256"], r"^[0-9a-f]{64}$")
            if row["url"].startswith(gone_projects.MIRROR):
                self.assertTrue(row["url"].endswith(row["sha256"]), name)   # the mirror is addressed by content

    def test_a_lookup_that_fails_for_another_reason_still_stops_and_names_the_project(self):
        k = self.unpinned()
        k.checked = True
        with self.assertRaises(DownloadError) as caught:
            self.run_lookup({k.github_repo["repo"]}, BUSY)
        self.assertIn(f"{k.github_repo['owner']}/{k.github_repo['repo']}", str(caught.exception))
        self.assertTrue(k.checked)
        self.assertEqual(gone_projects.notices(), [])


if __name__ == "__main__":
    unittest.main()
