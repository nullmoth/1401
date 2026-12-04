#!/usr/bin/env python3
"""Every road into "Remove NVIDIA driver" says which road it was in the log the next report carries (BUG-10: a report said
the removal "did not work" without saying whether the app button, the boot-menu tool or the uninstaller by hand ran).

Roads: the Mac app button (main.swift passes --via app-button), the boot-menu tool (nullmoth-recover.sh passes --via
boot-menu-tool), and the uninstaller run by hand (no NM_REMOVE_VIA). setup.sh --remove prints a "removal path:" NOTE and
hands the value to the uninstaller, which prints its own line first thing, before any check that can stop it.
Run on the mini: python3 mac/tools/test_remove_path_logged.py [Resources dir]"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

mac = pathlib.Path(__file__).resolve().parents[1]
res = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else mac / "Resources"
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    fails += not ok


setup = (res / "nullmoth-setup.sh").read_text()
swift = (mac / "Sources" / "main.swift").read_text()
uninst = res / "nullmoth-uninstall.sh"

check("the app button passes --via app-button", 'case "remove": args = ["--remove", "--via", "app-button"]' in swift)
heredoc = setup.split("cat > \"$ST/nullmoth-recover.sh\" <<'RS'\n", 1)[1].split("\nRS\n", 1)[0]
check("the boot-menu tool passes --via boot-menu-tool", "nullmoth-setup.sh --remove --via boot-menu-tool" in heredoc, heredoc)
check("setup.sh accepts --via", re.search(r"--via\) VIA=\$2; shift;;", setup) is not None)
check("setup.sh logs the path when removal starts", 'note "removal path: ${VIA:-not stated' in setup)
check("setup.sh hands the path to the uninstaller", 'NM_REMOVE_VIA="${VIA:-setup.sh --remove, path not stated}" "$UN"' in setup)
check("control: the old call carried no road", re.search(r'args = \["--remove", "--via"', 'case "remove": args = ["--remove"]') is None)

# the uninstaller prints its line before the SIP check can stop it (stand-in id, csrutil, sw_vers)
def run(via):
    with tempfile.TemporaryDirectory() as d:
        b = pathlib.Path(d)
        for name, body in (("id", 'case "$1" in -un) echo root;; *) echo 0;; esac'), ("sw_vers", "echo not-a-build"),
                           ("csrutil", "echo 'System Integrity Protection status: enabled.'")):
            (b / name).write_text(f"#!/bin/sh\n{body}\n")
            os.chmod(b / name, 0o755)
        text = uninst.read_text().replace("PATH=/usr/bin:/bin:/usr/sbin:/sbin; export PATH", "")
        (b / "under-test.sh").write_text(text)
        env = dict(os.environ, PATH=f"{b}:/usr/bin:/bin")
        env.pop("NM_REMOVE_VIA", None)
        if via:
            env["NM_REMOVE_VIA"] = via
        r = subprocess.run(["/bin/bash", str(b / "under-test.sh")], capture_output=True, text=True, env=env, timeout=60)
        return r.stdout


out = run("app-button")
check("the uninstaller prints the road it was given", "removal path: app-button;" in out, out)
out = run("")
check("run by hand, the uninstaller says so", "removal path: nullmoth-uninstall.sh run directly" in out, out)
sys.exit(1 if fails else 0)
