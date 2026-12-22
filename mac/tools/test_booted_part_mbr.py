#!/usr/bin/env python3
"""booted_part finds the partition OpenCore started from when the stick is MBR (1401 #231).

The boot-path then reads .../USB(0x2,0x0)/HD(1,MBR,<signature>,0x800,0x400000)/EFI\\OC\\OpenCore.efi: there is no
partition GUID, so it never matched, and finish stopped on every start with "a USB stick that is not connected now"
while the stick was plugged in. Runs the production function with nvram, ioreg and diskutil replaced; a reduced IOKit
listing stands in for the real one."""
import pathlib
import subprocess
import unittest

S = (pathlib.Path(__file__).resolve().parents[1] / "Resources/nullmoth-setup.sh").read_text()
start = "booted_part() {"
assert S.count(start) == 1
FN = S[S.index(start):S.index("\ntool_index() {", S.index(start))]

MBR_PATH = r"PciRoot(0x0)/Pci(0x8,0x1)/Pci(0x0,0x3)/USB(0x2,0x0)/HD(1,MBR,0x12345678,0x800,0x400000)/\EFI\OC\OpenCore.efi"


def media(bsd, pid, base, size, bs=512):
    return (f'+-o {bsd}@{pid}  <class IOMedia, id 0x1, registered, matched, active, busy 0 (0 ms), retain 10>\n'
            '    {\n'
            f'      "Base" = {base}\n      "Preferred Block Size" = {bs}\n      "Size" = {size}\n'
            f'      "Partition ID" = {pid}\n      "BSD Name" = "{bsd}"\n    }}\n')


def run(boot_path, listing):
    script = (f"nvram() {{ printf 'x\\t%s\\n' '{boot_path}'; }}\n"
              f"ioreg() {{ cat <<'EOF'\n{listing}EOF\n}}\n"
              "diskutil() { case \"$1\" in list) echo ' 1: Windows_FAT_32 1401 2.1 GB disk5s1';; info) echo '   Partition UUID: 00000000-0000-0000-0000-000000000000';; esac; }\n"
              + FN + "\nbooted_part; echo \"rc=$?\"\n")
    r = subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True, timeout=30)
    return r.stdout.strip()


STICK = media("disk5s1", 1, 0x800 * 512, 0x400000 * 512)


class BootedPartMbr(unittest.TestCase):
    def test_the_mbr_stick_is_found_by_number_start_and_size(self):
        listing = media("disk0s1", 1, 20480, 209715200) + STICK + STICK      # a partition listed twice is one partition
        self.assertEqual(run(MBR_PATH, listing), "disk5s1\nrc=0")

    def test_control_no_partition_with_that_start_and_size(self):
        listing = media("disk0s1", 1, 20480, 209715200) + media("disk5s1", 1, 0x800 * 512, 0x200000 * 512)
        self.assertEqual(run(MBR_PATH, listing), "rc=1")

    def test_two_partitions_that_both_fit_are_not_guessed_between(self):
        self.assertEqual(run(MBR_PATH, STICK + media("disk6s1", 1, 0x800 * 512, 0x400000 * 512)), "rc=1")

    def test_a_gpt_path_still_goes_by_its_partition_guid(self):
        gpt = r"PciRoot(0x0)/Pci(0x1,0x1)/HD(1,GPT,00000000-0000-0000-0000-000000000000,0x28,0x64000)/\EFI\OC\OpenCore.efi"
        self.assertEqual(run(gpt, STICK), "disk5s1\nrc=0")


if __name__ == "__main__":
    unittest.main()
