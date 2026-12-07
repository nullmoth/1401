#!/usr/bin/env python3
"""Send logs copies crash reports as root only when the path is a plain file (nullmoth-setup.sh copy_plain).

The function is cut out of the shipping script and run here as this user. Arms: a plain file is copied, a byte limit
keeps the head, and a symbolic link, a second hard link and the file a link points at through a hard link are refused
(the root-only file a link planted in a crash-report folder named). The negative arm shows plain cp would have copied
the link's target, so the refusals are not an artefact of the test."""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
src = (ROOT / "Resources/nullmoth-setup.sh").read_text()
start = src.index("copy_plain() {")
fn = src[start:src.index("\n}\n", start) + 3]
fails = 0


def arm(name, ok, detail=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    fails += not ok


def run(path, limit=""):
    sh = 'note() { echo "NOTE $*"; }\n' + fn + 'copy_plain "$1" "$2"\n'
    r = subprocess.run(["/bin/bash", "-c", sh, "_", str(path), limit], capture_output=True, text=True, timeout=20)
    return r.returncode, r.stdout, r.stderr


with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    secret = td / "root-only.txt"
    secret.write_text("SECRET\n")
    plain = td / "WindowServer-plain.ips"
    plain.write_text("report body\n" * 10)
    link = td / "WindowServer-link.ips"
    link.symlink_to(secret)
    hard = td / "WindowServer-hard.ips"
    hard.hardlink_to(secret)
    rc, out, _ = run(plain)
    arm("a plain report is copied whole", rc == 0 and out == plain.read_text(), out)
    rc, out, _ = run(plain, "11")
    arm("a byte limit keeps only the head", rc == 0 and out == "report body", repr(out))
    rc, out, err = run(link)
    arm("a symbolic link is refused and nothing of its target is copied", rc != 0 and "SECRET" not in out and "not collected" in err, out + err)
    rc, out, err = run(hard)
    arm("a second hard link to another file is refused", rc != 0 and "SECRET" not in out, out + err)
    rc, out, err = run(secret)
    arm("the linked file itself (two names now) is refused too", rc != 0 and "SECRET" not in out, out + err)
    neg = subprocess.run(["/bin/cp", str(link), str(td / "copy.txt")], capture_output=True)
    arm("negative: plain cp follows the link and copies the target", neg.returncode == 0 and (td / "copy.txt").read_text() == "SECRET\n")
    arm("the collector uses copy_plain for crash reports, watchdog samples and NPU reports",
        src.count('copy_plain "$f" > "$COLLECT/$prefix-') == 1 and src.count('copy_plain "$f" 524288 >') == 1
        and src.count('copy_plain "$ips" > "$npu_dst"') == 1 and 'cp "$ips"' not in src)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
