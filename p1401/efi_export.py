"""Saves the built EFI folder as a zip instead of writing a stick (GitHub #539).

The zip holds EFI/ exactly as the stick would get it, plus a short README. It carries no macOS recovery image: whoever uses it
puts EFI/ on a FAT32 volume's root and supplies the installer themselves. Nothing is erased and no disk is touched.
Usage: python -m p1401.efi_export <build dir> <zip path>   (prints "EXPORT {json}")
"""
import json
import os
import sys
import zipfile

README = ("This is the EFI folder 1401 built for this PC.\n"
          "Copy the EFI folder to the root of a FAT32 volume (a stick, or the EFI system partition) and boot it from the firmware's\n"
          "boot menu. It holds OpenCore and the drivers only; the macOS installer is not included.\n"
          "The folder is made for the PC it was built on (its machine profile is inside config.plist).\n")


class ExportError(Exception):
    pass


def export(build_dir, dest):
    efi = os.path.join(build_dir, "EFI")
    cfg = os.path.join(efi, "OC", "config.plist")
    if not os.path.isfile(cfg):
        raise ExportError("there is no built EFI to save (EFI/OC/config.plist is missing); build it first")
    if os.path.isfile(dest) and os.path.samefile(dest, cfg):
        raise ExportError("the zip path is the config file")
    dest = os.path.abspath(dest)
    if os.path.commonpath([dest, os.path.abspath(efi)]) == os.path.abspath(efi):
        raise ExportError("the zip would be written inside the EFI folder it is saving")
    tmp = dest + ".part"
    count = 0
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.txt", README)
            for root, dirs, files in os.walk(efi):
                dirs.sort()
                for name in sorted(files):
                    path = os.path.join(root, name)
                    z.write(path, os.path.relpath(path, build_dir).replace(os.sep, "/"))
                    count += 1
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return {"zip": dest, "files": count, "bytes": os.path.getsize(dest)}


def main(argv):
    if len(argv) != 2:
        print("usage: python -m p1401.efi_export <build dir> <zip path>")
        return 2
    try:
        print("EXPORT " + json.dumps(export(argv[0], argv[1])))
        return 0
    except (ExportError, OSError) as e:
        print("EXPORT " + json.dumps({"error": str(e)}))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
