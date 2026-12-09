"""Send logs' whole-machine probe (nullmoth-probe.sh): findings name known problems, nothing personal in file names,
size caps keep a report's start and end, repeated errors fold. Runs under macOS's own /bin/bash (3.2)."""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROBE = ROOT / "Resources/nullmoth-probe.sh"
fails = []
def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:400]))
    if not ok:
        fails.append(name)
def bash(script, *args, env=None, stdin=""):
    return subprocess.run(["/bin/bash", "-c", f'. "{PROBE}"\n' + script, "h", *args], capture_output=True, text=True, input=stdin, env=env, timeout=120)

PLANTED = {
    "driver-kernel-log.txt": "x ACPI: PCI message controller without a vector range; MSI will not be delivered\n",
    "probe-kexts.txt": "kernelmanagerd: Authenticating extension failed: Bad code signature\n",
    "macos27-kernel-log.txt": "Still waiting for root device\n",
    "probe-crashes.txt": '"panicString" : "panic(cpu 0 caller 0xffff"\n',
    "probe-devices.txt": "+-o NVMe  <class IONVMeController, id 0x1, registered, matched, active, busy 1 (30001 ms), retain 9>\n",
    "golden-gate.txt": "STOP the Golden Gate state on the startup partition could not be read. Nothing was changed\n",
    "opencore-1.txt": "15:00 EXITBS:START\n",
    "crash-user-1-App.ips.txt": '"exception" : {"type":"EXC_BAD_ACCESS","signal":"SIGBUS"}\n',
}
with tempfile.TemporaryDirectory() as td:
    for n, body in PLANTED.items():
        pathlib.Path(td, n).write_text("noise line\n" + body)
    out = bash('probe_findings "$1"', td).stdout
    for needle, label in (("no MSI interrupts", "the MSI vector range"), ("rejected a kernel extension", "a rejected kext signature"),
                          ("start-up disk was not found", "a missing root device"), ("kernel panic", "a panic"),
                          ("stayed busy", "a busy device"), ("older than Beta 10", "the Golden Gate state bug"),
                          ("ExitBootServices", "an EXITBS stall"), ("crashed on a memory access", "an app crash")):
        arm(f"findings name {label}", needle in out, out)
    arm("each finding cites the file and its line", "driver-kernel-log.txt: x ACPI: PCI message controller" in out, out)
with tempfile.TemporaryDirectory() as td:
    pathlib.Path(td, "page-in-errors.txt").write_text("== files named by 'error 94' page-in failures\n(none)\n")
    out = bash('probe_findings "$1"', td).stdout
    arm("a section header that names an error is not a finding (the PC's page-in file had only its header)", "page-in errors" not in out, out)
    pathlib.Path(td, "page-in-errors.txt").write_text("== files named by 'error 94' page-in failures\n12:00 kernel: error 94 reading /Applications/X\n")
    out = bash('probe_findings "$1"', td).stdout
    arm("control: a real error 94 line still is", "page-in errors" in out, out)
with tempfile.TemporaryDirectory() as td:
    pathlib.Path(td, "driver-state.txt").write_text("all fine\nnothing to see\n")
    out = bash('probe_findings "$1"', td).stdout
    arm("control: a clean report has no findings", "(no known signature matched" in out and "* " not in out, out)

with tempfile.TemporaryDirectory() as td:
    stub = pathlib.Path(td, "scutil")
    stub.write_text('#!/bin/sh\ncase "$2" in LocalHostName) echo Janes-MacBook-Pro;; ComputerName) echo "Jane Mac";; esac\n')
    stub.chmod(0o755)
    env = dict(os.environ, PATH=f"{td}:/usr/bin:/bin")
    out = bash('probe_name "crash-system-8-Diag_2026-12-08_Janes-MacBook-Pro.diag"; echo; probe_name "x Jane-Mac y"', env=env).stdout
    arm("the Mac's name is taken out of copied report names", "Janes-MacBook-Pro" not in out and "this-mac.diag" in out and "Jane" not in out, out)

big = "".join(f"line {i} " + "x" * 90 + "\n" for i in range(20000))
out = bash("probe_cap 100000", stdin=big).stdout
arm("a capped file keeps its first and last lines and says what it left out",
    out.startswith("line 0 ") and out.rstrip().endswith("x" * 90) and "line 19999 " in out and "lines in the middle are left out" in out
    and len(out.encode()) < 110000, len(out.encode()))
small = "a\nb\n"
arm("control: a small file passes unchanged", bash("probe_cap 100000", stdin=small).stdout == small)

log = "".join(f"2026-12-08 10:00:0{i % 10}.123 E  WindowServer[123:4a{i}] CGX failed for display 0x{i:x} after {i} ms\n" for i in range(50))
log += "2026-12-08 10:01:00.000 F  kernel[0:1] something else\n"
out = bash("probe_fold", stdin=log).stdout
arm("repeated errors fold into one counted line", "2 distinct" in out and "    50x" in out and "WindowServer: CGX failed" in out, out)
src = PROBE.read_text()
arm("every report file is read through probe_read (as the home's owner under /Users), never by a bare head as root",
    src.count("probe_read \"$f\"") == 3 and 'head -c 480000 "$f"' not in src and 'sudo -n -u "$owner" /usr/bin/head' in src)
with tempfile.TemporaryDirectory() as td:
    secret = pathlib.Path(td, "secret"); secret.write_text("TOP SECRET\n"); secret.chmod(0o600)
    out = bash('probe_read "$1" 100', str(secret)).stdout
    arm("probe_read reads a plain file outside /Users", out == "TOP SECRET\n", out)
    link = pathlib.Path(td, "link.ips"); link.symlink_to(secret)
    out = bash('probe_read "$1" 100', str(link)).stdout
    arm("control: outside /Users a link is not followed", out == "", out)
FX = ROOT / "tools/fixtures/nvram-a2x-panic"
with tempfile.TemporaryDirectory() as td:
    stub = pathlib.Path(td, "nvram")
    stub.write_text(f'#!/bin/sh\n[ -f "{FX}/$2.plist" ] && cat "{FX}/$2.plist"\n'); stub.chmod(0o755)
    env = dict(os.environ, PATH=f"{td}:/usr/bin:/bin")
    out = bash('bounded() { shift; "$@"; }\nprobe_nvram_panic', env=env).stdout
    arm("the NVRAM panic record of a real macOS 27 start decodes to its panic text",
        "panic(cpu 4 caller 0xffffff800846d348): System KC UUID" in out and "pid 130: kernelmanagerd" in out and "Boot args: -v keepsyms=1" in out, out[:500])
    empty = pathlib.Path(td, "empty"); empty.mkdir(); stub2 = empty / "nvram"; stub2.write_text("#!/bin/sh\nexit 1\n"); stub2.chmod(0o755)
    out = bash('bounded() { shift; "$@"; }\nprobe_nvram_panic', env=dict(os.environ, PATH=f"{empty}:/usr/bin:/bin")).stdout
    arm("control: no record reads as none", "NVRAM: none" in out, out)
import plistlib, base64, gzip
with tempfile.TemporaryDirectory() as td:
    dsdt = b"DSDT" + b"\x40\x00\x00\x00" + b"X" * 56
    plist = plistlib.dumps([{"IOClass": "A2XACPIPlatformExpert", "ACPI Tables": {"DSDT": dsdt, "MSDM": b"MSDM" + b"KEY-12345-SECRET", "SLIC": b"SLIC" + b"OEMKEY"}}])
    pathlib.Path(td, "tables.plist").write_bytes(plist)
    stub = pathlib.Path(td, "ioreg"); stub.write_text(f'#!/bin/sh\ncat "{td}/tables.plist"\n'); stub.chmod(0o755)
    out = bash('bounded() { shift; "$@"; }\nprobe_acpi', env=dict(os.environ, PATH=f"{td}:/usr/bin:/bin")).stdout
    body = "".join(l for l in out.splitlines()[2:] if not l.startswith("table "))
    arm("ACPI tables are read from the platform expert's ACPI Tables and decode back byte for byte",
        "table DSDT: 64 bytes" in out and gzip.decompress(base64.b64decode(body)) == dsdt, out[:300])
    arm("the Windows licence tables (MSDM, SLIC) are left out", "KEY-12345" not in out and "OEMKEY" not in out
        and "table MSDM: left out" in out and "table SLIC: left out" in out and "S0VZLTEyMzQ1" not in out, out[:300])
r = subprocess.run(["/bin/bash", "-n", str(PROBE)], capture_output=True, text=True)
arm("the probe parses under /bin/bash (3.2)", r.returncode == 0, r.stderr)
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
