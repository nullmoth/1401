"""Two upstream laptop bugs the engine now works around: `if idx:` skips InputIDs[0], and ALS/PNLF read the LAST GPU in
dict order. Each arm first shows the upstream behaviour is really wrong (negative control), then that the fix holds."""
import unittest

from p1401 import engine


def laptop_report(gpus, inputs=None):
    return {"Motherboard": {"Platform": "Laptop", "Name": "ACME 1", "Chipset": "8086-0000"},
            "CPU": {"Manufacturer": "Intel", "Processor Name": "Core i7", "Codename": "Tiger Lake"},
            "GPU": gpus, "Input": inputs or {}, "Network": {}, "System Devices": {}}


IGPU = {"Device Type": "Integrated GPU", "Manufacturer": "Intel", "Device ID": "8086-9A49", "Codename": "Tiger Lake"}
DGPU = {"Device Type": "Discrete GPU", "Manufacturer": "NVIDIA", "Device ID": "10DE-2520"}


class InputIndexZero(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine._load_engine()
        from Scripts.datasets import pci_data
        cls.pci = pci_data

    def test_index_zero_is_found_and_other_indexes_are_not(self):
        first, second = self.pci.InputIDs[0], self.pci.InputIDs[1]
        rep = laptop_report({"g": IGPU}, {"pad": {"Device": first, "Device Type": "I2C"},
                                           "other": {"Device": second, "Device Type": "I2C"}})
        self.assertEqual(engine.input_index_zero(rep), ["pad"])

    def test_ps2_desktop_and_non_input_are_not_picked(self):
        first = self.pci.InputIDs[0]
        rep = laptop_report({"g": IGPU}, {"pad": {"Device": first, "Device Type": "PS/2"}})
        self.assertEqual(engine.input_index_zero(rep), [])
        rep = laptop_report({"g": IGPU}, {"pad": {"Device": first, "Device Type": "I2C"}})
        rep["Motherboard"]["Platform"] = "Desktop"
        self.assertEqual(engine.input_index_zero(rep), [])

    def test_negative_control_upstream_condition_is_false_for_index_zero(self):
        idx = self.pci.InputIDs.index(self.pci.InputIDs[0])
        self.assertEqual(idx, 0)
        self.assertFalse(bool(idx), "upstream tests `if idx:`")

    def test_alps_selected_through_check_kext(self):
        from Scripts.datasets import kext_data
        first = self.pci.InputIDs[0]
        rep = laptop_report({"g": IGPU}, {"pad": {"Device": first, "Device Type": "I2C"}})
        calls = []

        class KM:
            def check_kext(self, index, version):
                calls.append(index)
                return True
        self.assertTrue(engine._laptop_input_fixups(KM(), rep, "24.0.0"))
        self.assertEqual(calls, [kext_data.kext_index_by_name["AlpsHID"]])


class IntegratedGpuLast(unittest.TestCase):
    def test_a_hybrid_laptop_with_the_igpu_listed_first_gets_it_last(self):
        rep = laptop_report({"Intel": IGPU, "NVIDIA": DGPU})
        self.assertEqual(list(rep["GPU"])[-1], "NVIDIA")             # negative control: upstream would read the NVIDIA card
        out = engine.integrated_gpu_last(rep)
        self.assertEqual(list(out["GPU"]), ["NVIDIA", "Intel"])
        self.assertEqual(list(rep["GPU"]), ["Intel", "NVIDIA"])       # the input is not changed

    def test_order_already_right_or_no_igpu_is_unchanged(self):
        rep = laptop_report({"NVIDIA": DGPU, "Intel": IGPU})
        self.assertEqual(list(engine.integrated_gpu_last(rep)["GPU"]), ["NVIDIA", "Intel"])
        rep = laptop_report({"a": DGPU, "b": dict(DGPU)})
        self.assertEqual(list(engine.integrated_gpu_last(rep)["GPU"]), ["a", "b"])
        self.assertEqual(engine.integrated_gpu_last({}), {})

    def test_upstream_selects_pnlf_only_after_the_reorder(self):
        engine._load_engine()
        from Scripts import acpi_guru
        from Scripts.datasets import acpi_patch_data
        import copy
        rep = laptop_report({"Intel": IGPU, "NVIDIA": DGPU})

        def pnlf(report):
            guru = object.__new__(acpi_guru.ACPIGuru)
            guru.patches = copy.deepcopy(acpi_patch_data.patches)
            guru.select_acpi_patches(report, {})
            return next(p.checked for p in guru.patches if p.name == "PNLF")
        self.assertFalse(pnlf(rep), "negative control: upstream reads the last GPU, the NVIDIA card")
        self.assertTrue(pnlf(engine.integrated_gpu_last(rep)))

if __name__ == "__main__":
    unittest.main()
