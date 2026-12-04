"""Chassis and battery section: canned Win32_SystemEnclosure rows for types 3, 9, 10, 31, an all-in-one and an empty
result. An empty or failed read must say "unavailable", never "desktop"."""
import unittest

from p1401 import chassis


def enc(*types):
    return [{"ChassisTypes": list(types)}]


class Chassis(unittest.TestCase):
    def kind(self, rows, **kw):
        return chassis.section(rows, [], **kw)["Chassis"]

    def test_known_types(self):
        for t, want in ((3, "desktop"), (9, "laptop"), (10, "laptop"), (31, "laptop"), (13, "all-in-one"), (2, "other")):
            with self.subTest(type=t):
                got = self.kind(enc(t))
                self.assertEqual((got["status"], got["Type"]), ("measured", want))

    def test_empty_result_is_unavailable_not_desktop(self):
        for rows in ([], [{}], [{"ChassisTypes": []}], None, [{"ChassisTypes": ["x"]}]):
            with self.subTest(rows=rows):
                got = self.kind(rows)
                self.assertEqual(got["status"], "unavailable")
                self.assertNotIn("Type", got)

    def test_a_failed_read_carries_its_reason(self):
        got = self.kind(None, enclosure_error="powershell exit 1")
        self.assertEqual((got["status"], got["reason"]), ("unavailable", "powershell exit 1"))

    def test_single_integer_and_dock_style_multiple_types(self):
        self.assertEqual(self.kind([{"ChassisTypes": 10}])["Type"], "laptop")
        self.assertEqual(self.kind(enc(3, 10))["Type"], "laptop")

    def test_battery_present_with_design_capacity_and_absent(self):
        out = chassis.section(enc(9), [{"DesignCapacity": 56000, "BatteryStatus": 2}])
        self.assertEqual(out["Battery"], {"status": "measured", "Present": True, "Design Capacity": 56000, "Battery Status": 2})
        self.assertEqual(chassis.section(enc(3), [])["Battery"], {"status": "measured", "Present": False})
        self.assertEqual(chassis.section(enc(3), None, battery_error="boom")["Battery"]["status"], "unavailable")

    def test_collect_is_empty_off_windows(self):
        import platform
        if platform.system() != "Windows":
            self.assertEqual(chassis.collect(), {})


if __name__ == "__main__":
    unittest.main()
