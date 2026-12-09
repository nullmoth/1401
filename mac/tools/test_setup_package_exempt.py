"""Every setup option the app sends without a package must be exempt from the package check.

A switch the app runs with pkg "" (Wi-Fi, GPU kit, RX 9070, Ryzen limits, ...) reached "Checking the driver package"
and stopped with "package not found:" whenever its variable was missing from phase_check_package's list. This reads the
options from the app's own source, maps each to setup's variable through setup's option parser, and evaluates the real
package-check condition with only that variable set.
"""
import os, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
setup = pathlib.Path(os.environ.get("SETUP_UNDER_TEST", ROOT / "Resources/nullmoth-setup.sh")).read_text()
swift = "\n".join(p.read_text() for p in (ROOT / "Sources").glob("*.swift"))
fails = []

def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + detail[:400]))
    if not ok:
        fails.append(name)

optmap = dict(re.findall(r'(--[a-z0-9-]+)\) ([A-Z_][A-Z0-9_]*)=', setup))
sent = set()
for line in swift.splitlines():
    if 'pkg: ""' in line:
        sent.update(f for f in re.findall(r'"(--[a-z0-9-]+)"', line) if f not in ("--pkg", "--sha"))
arm("the app's no-package runs send options (the source was read)", len(sent) >= 10, repr(sorted(sent)))
line = next(l for l in setup.splitlines() if l.startswith('if [ -z "$USBMAP" ] && [ -z "$VERB" ]'))
cond = line[3:line.rindex("; then")]
harness = ('USBMAP=""; VERB=""; EFIREAD=""; UPD=""; PKG=""; INSTALL_THEN_PREPARE=0\n'
           'eval "$1=on"; if ' + cond + '; then echo "STOP package not found:"; else echo "PASSED"; fi')
for f in sorted(sent):
    var = optmap.get(f)
    if var is None:
        arm(f"{f}: setup knows the option", False, "not in setup's option parser")
        continue
    r = subprocess.run(["/bin/bash", "-c", harness, "h", var], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
    arm(f"{f} ({var}) skips the package check", "PASSED" in r.stdout and "package not found" not in r.stdout, r.stdout + r.stderr)
r = subprocess.run(["/bin/bash", "-c", harness, "h", "NOSUCHVAR"], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
arm("control: with no option set the package check still stops on a missing package", "package not found" in r.stdout, r.stdout + r.stderr)
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
