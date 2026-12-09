#!/usr/bin/env python3
"""The app's own uninstaller (Resources/nullmoth-uninstall.sh, the one "Remove" runs) and the driver package's
(package/uninstall.sh) are the same script apart from the list of state files they clear. They drifted once: the driver's
learned the code-signing list kext (NMTrustList) and the app's did not, so "Remove" would have refused every 3.3 driver
("the removal collection still lists the NVIDIA driver": the list kext it did not know stayed behind).
Needs the driver repository beside this one (NULLMOTH_DRIVER_REPO, or ../wt-next-3.3, ../driver)."""
import os
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parents[1]
cands = [os.environ.get("NULLMOTH_DRIVER_REPO", ""), root.parents[1] / "wt-next-3.3", root.parents[1] / "driver"]
drv = next((pathlib.Path(c) for c in cands if c and (pathlib.Path(c) / "package/uninstall.sh").is_file()), None)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + (f" ({detail})" if detail and not ok else ""))
    fails += 0 if ok else 1


app = (root / "Resources/nullmoth-uninstall.sh").read_text()
check("the app's uninstaller removes the code-signing list kext", "NMGopFB NMTrustList\"" in app)
check("it stops only on the kexts it removes, never on any com.nullmoth name",
      app.count('l=$(ours_listed "$INS") && die') == 1 and app.count('l=$(ours_listed "$FINAL_INS") && die') == 1
      and "grep -Eq 'com\\.nullmoth|" not in app)
if drv is None:
    # a comparison that did not run is not a pass: say so and end with its own exit code
    print("UNKNOWN: no driver repository found beside this one; the line-by-line comparison did not run")
    sys.exit(1 if fails else 2)
else:
    d = (drv / "package/uninstall.sh").read_text().splitlines()
    a = app.splitlines()
    diff = [(x, y) for x, y in zip(d, a) if x != y]
    check("same length as the driver's uninstall.sh", len(d) == len(a), f"{len(d)} vs {len(a)}")
    # identical is in step too; the one difference allowed is the line that clears state files
    check("the two differ at most in the line that clears state files", not diff or (len(diff) == 1
          and diff[0][0].startswith("rm -rf /Library/NullMoth/kexts") and diff[0][1].startswith("rm -rf /Library/NullMoth/kexts")),
          str([x[:60] for x, _ in diff]))
sys.exit(1 if fails else 0)
