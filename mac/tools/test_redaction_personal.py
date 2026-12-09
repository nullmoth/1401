"""Send logs removes what identifies the person: email addresses, every account's name and full name (not only the
current one), and the Wi-Fi networks this Mac joined; hardware identifiers stay (control). Compiles the real
Redaction.swift with a stand-in for the commands it runs."""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []
def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:400]))
    if not ok:
        fails.append(name)
me = os.environ.get("USER") or subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()
harness = r'''
import Foundation
func fake(_ path: String, _ args: [String]) -> String {
    if path.hasSuffix("dscl") { return "RealName:\n Jane Quincy Example" }
    if args.first == "-listallhardwareports" { return "Hardware Port: Ethernet\nDevice: en1\n\nHardware Port: Wi-Fi\nDevice: en0\n" }
    if args.first == "-listpreferredwirelessnetworks" { return "Preferred networks on en0:\n\tQuincyHouse5G\n\tab\n\tadmin\n" }
    return ""
}
let ids = personalIdentities(run: fake)
let me = CommandLine.arguments[1]
print("has-me=\(ids[me] == "user")")
print("has-real=\(ids["Jane Quincy Example"] == "user")")
print("has-wifi=\(ids["QuincyHouse5G"] == "[wifi]")")
print("short-wifi-kept-out=\(ids["ab"] == nil && ids["admin"] == nil)")
print("has-parts=\(ids["Jane"] == "user" && ids["Quincy"] == "user" && ids["Example"] == "user")")
let text = "mail jane.q@example.co.uk joined QuincyHouse5G as Jane Quincy Example; signed Jane; JANE's disk; Quincy alone; GPU 10de:2d05 at 00:02.0 kext com.nullmoth.NVRM@1.0 image AppleFoo@1.2.3.dylib bundle com.vendor.Bar@2.0.kext user " + me
print("OUT=" + redactSupportText(text, homes: [], identities: ids))
'''
with tempfile.TemporaryDirectory() as td:
    pathlib.Path(td, "main.swift").write_text(harness)
    exe = pathlib.Path(td, "t")
    c = subprocess.run(["xcrun", "swiftc", "-Onone", str(ROOT / "Sources/redaction.swift"), str(pathlib.Path(td, "main.swift")), "-o", str(exe)],
                       capture_output=True, text=True)
    arm("Redaction.swift compiles with the harness", c.returncode == 0, c.stderr)
    if c.returncode == 0:
        out = subprocess.run([str(exe), me], capture_output=True, text=True).stdout
        kv = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
        arm("this Mac's account folder names are found (positive control: the account running the test)", kv.get("has-me") == "true", out)
        arm("an account's full name is found", kv.get("has-real") == "true", out)
        arm("each part of the full name is found too", kv.get("has-parts") == "true", out)
        arm("a joined Wi-Fi network is found", kv.get("has-wifi") == "true", out)
        arm("short and common names are not treated as personal", kv.get("short-wifi-kept-out") == "true", out)
        o = kv.get("OUT", "")
        arm("an email address is removed", "jane.q@example.co.uk" not in o and "[email]" in o, o)
        arm("the network name and full name are removed", "QuincyHouse5G" not in o and "Jane Quincy Example" not in o and "[wifi]" in o, o)
        arm("the account name is removed", f"user {me}" not in o, o)
        arm("a first or last name alone is removed, in any letter case", "signed user;" in o and "user's disk" in o and "user alone" in o and "Jane" not in o and "JANE" not in o and "Quincy" not in o, o)
        arm("control: image names with an @ stay (they are not email addresses)", "AppleFoo@1.2.3.dylib" in o and "com.vendor.Bar@2.0.kext" in o, o)
        arm("control: PCI IDs, bus addresses and kext names stay", "10de:2d05" in o and "00:02.0" in o and "com.nullmoth.NVRM@1.0" in o, o)
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
