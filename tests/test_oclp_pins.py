"""The four OpenCore Legacy Patcher files whose `main` links died are fetched from one fixed commit, by SHA-256."""
import inspect
import re
import unittest

from p1401 import engine, oclp_pins


class OclpPins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine._load_engine()
        from Scripts.datasets import kext_data  # noqa: PLC0415
        cls.kext_data = kext_data
        cls.before = {k.name: dict(k.download_info or {}) for k in kext_data.kexts if k.name in oclp_pins.PINS}
        cls.done = oclp_pins.register()

    def test_the_engine_listed_all_four_by_file_name_on_the_main_branch(self):
        self.assertEqual(sorted(self.before), sorted(oclp_pins.PINS))
        for name, info in self.before.items():
            if "/raw/" + oclp_pins.COMMIT in info["url"]:
                continue   # another test class registered first
            self.assertRegex(info["url"], r"OpenCore-Legacy-Patcher/(raw/)?main/", name)
            self.assertNotIn("sha256", info, name)

    def test_each_now_names_one_file_at_the_fixed_commit_with_its_hash(self):
        self.assertEqual(sorted(self.done), sorted(oclp_pins.PINS))
        for k in self.kext_data.kexts:
            if k.name in oclp_pins.PINS:
                file, sha, ident = oclp_pins.PINS[k.name]
                self.assertEqual(k.download_info, {"id": ident, "url": oclp_pins.BASE + file, "sha256": sha})
                self.assertRegex(k.download_info["url"], r"/raw/[0-9a-f]{40}/payloads/Kexts/Wifi/" + re.escape(k.name) + r"-v[0-9.]+\.zip$")
                self.assertRegex(sha, r"^[0-9a-f]{64}$")

    def test_a_changed_file_gets_a_new_download_id_so_a_cached_older_copy_is_not_reused(self):
        self.assertNotEqual(oclp_pins.PINS["AirPortAtheros40-Tahoe"][2], 716307761)
        for name in ("IOSkywalkFamily", "IO80211FamilyLegacy", "AirPortBrcmNIC-Tahoe"):
            self.assertEqual(oclp_pins.PINS[name][2], self.before[name].get("id", oclp_pins.PINS[name][2]), name)

    def test_the_build_registers_them(self):
        self.assertEqual(inspect.getsource(engine).count("oclp_pins.register()"), 1)

    def test_registering_twice_changes_nothing(self):
        first = {k.name: dict(k.download_info) for k in self.kext_data.kexts if k.name in oclp_pins.PINS}
        oclp_pins.register()
        self.assertEqual(first, {k.name: dict(k.download_info) for k in self.kext_data.kexts if k.name in oclp_pins.PINS})


if __name__ == "__main__":
    unittest.main()
