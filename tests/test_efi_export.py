"""Export the built EFI as a zip (#539): same files the stick gets, no partial zip on failure, nothing outside EFI/."""
import os
import pathlib
import tempfile
import unittest
import zipfile

from p1401 import efi_export


def build(d):
    for rel in ("EFI/BOOT/BOOTx64.efi", "EFI/OC/config.plist", "EFI/OC/Kexts/A.kext/Contents/Info.plist"):
        p = pathlib.Path(d, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(rel.encode())
    pathlib.Path(d, "other.txt").write_text("not part of the EFI")


class Export(unittest.TestCase):
    def test_zip_has_the_efi_tree_and_a_readme_only(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            build(d)
            r = efi_export.export(d, os.path.join(o, "efi.zip"))
            names = zipfile.ZipFile(r["zip"]).namelist()
            self.assertEqual(sorted(n for n in names if n != "README.txt"),
                             ["EFI/BOOT/BOOTx64.efi", "EFI/OC/Kexts/A.kext/Contents/Info.plist", "EFI/OC/config.plist"])
            self.assertIn("README.txt", names)
            self.assertEqual(r["files"], 3)
            self.assertFalse(os.path.exists(r["zip"] + ".part"))

    def test_nothing_built_is_refused_and_leaves_no_file(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            with self.assertRaises(efi_export.ExportError):
                efi_export.export(d, os.path.join(o, "efi.zip"))
            self.assertEqual(os.listdir(o), [])

    def test_a_write_failure_leaves_no_part_file(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            build(d)
            real = zipfile.ZipFile.write
            def boom(self, *a, **k):
                raise OSError("disk full")
            zipfile.ZipFile.write = boom
            try:
                with self.assertRaises(OSError):
                    efi_export.export(d, os.path.join(o, "efi.zip"))
            finally:
                zipfile.ZipFile.write = real
            self.assertEqual(os.listdir(o), [])

    def test_zip_inside_the_efi_folder_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            build(d)
            with self.assertRaises(efi_export.ExportError):
                efi_export.export(d, os.path.join(d, "EFI", "x.zip"))

    def test_cli_prints_the_export_line(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            build(d)
            self.assertEqual(efi_export.main([d, os.path.join(o, "e.zip")]), 0)
            self.assertEqual(efi_export.main([d, os.path.join(o, "e.zip"), "x"]), 2)
            self.assertEqual(efi_export.main([o, os.path.join(o, "f.zip")]), 1)

    def test_main_form_wires_the_button_to_the_module(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "windows", "App", "MainForm.cs"), encoding="utf-8-sig").read()
        self.assertIn("saveZip.Click += (s, e) => SaveEfiZip();", src)
        self.assertIn('"p1401.efi_export "', src)
        self.assertEqual(src.count("Show(disks, refresh, saveZip, "), 2, "both page layouts show it")
        self.assertIn("disks, refresh, saveZip, osPick", src)


if __name__ == "__main__":
    unittest.main()
