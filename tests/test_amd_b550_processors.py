"""B550/A520 boards declare their CPUs only as ACPI0007 devices under \\_SB.PLTF; macOS needs Processor objects and the
boot hangs without them (1401 #168, Ryzen 9 5900X / ProArt B550). The build now adds SSDT-CPUR.aml for exactly those
boards with exactly the CPUs the MADT enables; every other machine is left alone."""
import os
import plistlib
import tempfile
import unittest

from p1401 import acpi_cpus, dsdt_pass1 as d
from tests.test_acpi_extra_processors import cpu
from tests.test_madt_x2apic import table as madt_table, lapic

B550 = {"CPU": {"Manufacturer": "AMD"}, "Motherboard": {"Chipset": "B550"}}


def dsdt(n, platform=True):
    devs = b"".join(cpu(b"C%03X" % i, i) for i in range(n))
    inner = (b"\x5b\x82" + d._encode_pkglen(4 + len(devs)) + b"PLTF" + devs) if platform else devs
    scope = b"\x10" + d._encode_pkglen(len(b"\\_SB_") + len(inner)) + b"\\_SB_" + inner
    t = bytearray(b"DSDT" + (36 + len(scope)).to_bytes(4, "little") + b"\x02\x00" + b"ALASKA" + b"A M I   " +
                  (1).to_bytes(4, "little") + b"INTL" + (0x20230331).to_bytes(4, "little")) + scope
    t[9] = (-sum(t)) & 0xFF
    return bytes(t)


def run(dsdt_bytes, madt_bytes, hw, twice=False, present=None):
    t = tempfile.mkdtemp()
    acpi, out = os.path.join(t, "a"), os.path.join(t, "o")
    os.makedirs(acpi); os.makedirs(os.path.join(out, "EFI", "OC", "ACPI"))
    for n, b in (("DSDT.aml", dsdt_bytes), ("APIC.aml", madt_bytes)):
        with open(os.path.join(acpi, n), "wb") as f: f.write(b)
    for n, b in (present or {}).items():   # tables the builder already put in the EFI, with their Add entries
        with open(os.path.join(out, "EFI", "OC", "ACPI", n), "wb") as f: f.write(b)
    with open(os.path.join(out, "EFI", "OC", "config.plist"), "wb") as f:
        plistlib.dump({"ACPI": {"Add": [{"Comment": "", "Enabled": True, "Path": n} for n in present or {}], "Patch": []}}, f)
    ch = acpi_cpus.apply_amd(acpi, out, hw)
    if twice:
        acpi_cpus.apply_amd(acpi, out, hw)
    with open(os.path.join(out, "EFI", "OC", "config.plist"), "rb") as f: add = plistlib.load(f)["ACPI"]["Add"]
    p = os.path.join(out, "EFI", "OC", "ACPI", acpi_cpus.AMD_TABLE)
    return ch, add, (open(p, "rb").read() if os.path.exists(p) else None)


MADT12 = madt_table(b"".join(lapic(i, 2 * i) for i in range(12)))


class AmdB550(unittest.TestCase):
    def test_b550_gets_one_processor_per_enabled_cpu(self):
        ch, add, t = run(dsdt(12), MADT12, B550)
        self.assertEqual([c["rule"] for c in ch], [acpi_cpus.AMD_RULE])
        self.assertEqual([e["Path"] for e in add], [acpi_cpus.AMD_TABLE])
        self.assertEqual(t[:4], b"SSDT"); self.assertEqual(sum(t) & 0xFF, 0); self.assertEqual(int.from_bytes(t[4:8], "little"), len(t))
        self.assertEqual(t.count(b"\x5b\x83"), 12)
        self.assertIn(b"_OSI\x0dDarwin\x00", t)

    def test_only_the_cpus_the_madt_enables(self):
        m = madt_table(b"".join(lapic(i, 2 * i, 1 if i < 8 else 0) for i in range(12)))
        _, _, t = run(dsdt(12), m, B550)
        self.assertEqual(t.count(b"\x5b\x83"), 8)

    def test_a520_too(self):
        self.assertIsNotNone(run(dsdt(12), MADT12, {"CPU": {"Manufacturer": "AMD"}, "Motherboard": {"Chipset": "A520"}})[2])

    def test_control_intel_x570_and_no_platform_device_are_left_alone(self):
        for hw, tbl in (({"CPU": {"Manufacturer": "Intel"}, "Motherboard": {"Chipset": "B550"}}, dsdt(12)),
                        ({"CPU": {"Manufacturer": "AMD"}, "Motherboard": {"Chipset": "X570"}}, dsdt(12)),
                        (B550, dsdt(12, platform=False))):
            ch, add, t = run(tbl, MADT12, hw)
            self.assertEqual((ch, add, t), ([], [], None), hw)

    def test_the_builders_own_processor_table_is_not_declared_twice(self):
        # #168 #176: the builder already made SSDT-PLUG-ALT (ZPSS/CpuPlugA) for this board and the policy pass keeps it
        from tests.test_amd_laptop_acpi_mmio import ssdt
        ch, add, t = run(dsdt(12), MADT12, B550, present={"SSDT-PLUG-ALT.aml": ssdt(b"ZPSS\0\0", b"CpuPlugA")})
        self.assertEqual((ch, [e["Path"] for e in add], t), ([], ["SSDT-PLUG-ALT.aml"], None))
        # control: some other table under that name does not stop SSDT-CPUR
        ch, add, t = run(dsdt(12), MADT12, B550, present={"SSDT-PLUG-ALT.aml": ssdt(b"ACDT  ", b"CpuPlugA")})
        self.assertEqual([c["rule"] for c in ch], [acpi_cpus.AMD_RULE])
        self.assertIsNotNone(t)

    def test_a_second_build_adds_no_second_entry(self):
        _, add, _ = run(dsdt(12), MADT12, B550, twice=True)
        self.assertEqual(len(add), 1)


if __name__ == "__main__":
    unittest.main()
