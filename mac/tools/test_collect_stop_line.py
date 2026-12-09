"""The collector import says what the privileged wrapper refused instead of "invalid record".

A user who patched nullmoth-setup.sh by hand got "STOP: 1401's scripts were changed after it was built. Reinstall
1401." from the wrapper's checksum check, and the app showed only "The collector returned an invalid record." This
compiles the real importCollection and feeds it the wrapper's line, a good collection, and an unknown line.
"""
import pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
src = (ROOT / "Sources/SavedReports.swift").read_text()
start = src.index("    static func importCollection(")
depth, i = 0, src.index("{", start)
while True:
    depth += {"{": 1, "}": -1}.get(src[i], 0)
    if depth == 0:
        break
    i += 1
func = src[start:i + 1]
harness = '''import Foundation
enum SavedReports {
    struct Failure: LocalizedError { let errorDescription: String?; init(_ m: String) { errorDescription = m } }
    static func create(_ data: Data, in directory: URL, name: String) throws -> URL {
        let u = directory.appendingPathComponent(name); try data.write(to: u); return u }
''' + func + '''
}
let dir = URL(fileURLWithPath: CommandLine.arguments[1])
func show(_ label: String, _ text: String) {
    do { let w = try SavedReports.importCollection(text, to: dir); print(label + "|ok|" + w.joined(separator: ";")) }
    catch { print(label + "|err|" + error.localizedDescription) }
}
show("stop", "STOP: 1401's scripts were changed after it was built. Reinstall 1401.\\n")
show("good", "NMCOLLECT_FILE setup-output.txt aGVsbG8=\\nNMCOLLECT_STATUS 0\\n")
show("junk", "something else\\nNMCOLLECT_STATUS 0\\n")
'''
fails = []
def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + detail[:300]))
    if not ok:
        fails.append(name)
with tempfile.TemporaryDirectory() as td:
    (pathlib.Path(td) / "main.swift").write_text(harness)
    exe = pathlib.Path(td) / "t"
    c = subprocess.run(["xcrun", "swiftc", "-Onone", str(pathlib.Path(td) / "main.swift"), "-o", str(exe)], capture_output=True, text=True)
    arm("the sliced importCollection compiles", c.returncode == 0, c.stderr)
    if c.returncode == 0:
        out = dict(l.split("|", 1) for l in subprocess.run([str(exe), td], capture_output=True, text=True).stdout.splitlines())
        arm("the wrapper's STOP line is shown as its own words", out.get("stop") == "err|1401's scripts were changed after it was built. Reinstall 1401.", repr(out.get("stop")))
        arm("a good collection still imports", out.get("good", "").startswith("ok|") and (pathlib.Path(td) / "setup-output.txt").read_bytes() == b"hello", repr(out.get("good")))
        arm("control: any other unknown line is still an invalid record", out.get("junk") == "err|The collector returned an invalid record.", repr(out.get("junk")))
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
