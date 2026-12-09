"""Send logs sends only what changed, and each send stands on its own (the server keeps only an install's newest send): a
changed log goes whole as a snapshot copy, a log the server did not confirm goes again, a log over the upload limit goes
as its newest part, "Clear old reports" marks everything handled, and the reporter token is
random, stable, and replaced on demand. Compiles the real ReportFreshness.swift, ReportQueue.swift and
SavedReports.swift (with Net.swift and SoftFail.swift they use); the home folder is a sandbox."""
import os, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []
def arm(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(detail)[:400]))
    if not ok:
        fails.append(name)

HARNESS = r"""
import Foundation
func mirrorURL(_ u: URL) -> URL? { nil }
let tLogs = URL(fileURLWithPath: CommandLine.arguments[1]), tDir = URL(fileURLWithPath: CommandLine.arguments[2])
var sends = 0   // the app collects each send into a new session folder
func nd() -> URL { sends += 1; let u = tDir.appendingPathComponent("s\(sends)"); try! FileManager.default.createDirectory(at: u, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700]); return u }
func names(_ r: (files: [URL], items: [ReportFreshness.Item], missed: [String])) -> String { r.files.map(\.lastPathComponent).sorted().joined(separator: ",") }
func kind(_ r: (files: [URL], items: [ReportFreshness.Item], missed: [String])) -> String { r.files.map { $0.deletingLastPathComponent().deletingLastPathComponent().path == tDir.path ? "copy" : "original" }.joined(separator: ",") }
func confirm(_ u: URL) {
    let sha = ReportQueue.hash(try! Data(contentsOf: u)); let dir = try! ReportQueue.sentMarkers()
    let rec = try! JSONSerialization.data(withJSONObject: ["id": "NM-TEST0001", "sha256": sha, "source_sha256": sha])
    _ = try? SavedReports.create(rec, in: dir, name: "confirmed-source-" + sha + ".json")
}
let a = tLogs.appendingPathComponent("setup-goldengate.log"), b = tLogs.appendingPathComponent("driver-update-log.txt")
try! Data("run one\n".utf8).write(to: a); try! Data("update\n".utf8).write(to: b)
let r1 = ReportFreshness.freshLogs(in: tLogs, copyInto: nd())
print("first=" + names(r1))
for i in r1.items where i.log.hasSuffix("/setup-goldengate.log") { confirm(i.send) }
ReportFreshness.recordConfirmed(r1.items)
let r2 = ReportFreshness.freshLogs(in: tLogs, copyInto: nd())
print("second=" + names(r2))
for i in r2.items { confirm(i.send) }
ReportFreshness.recordConfirmed(r2.items)
print("third0=" + names(ReportFreshness.freshLogs(in: tLogs, copyInto: nd())))
let h = try! FileHandle(forWritingTo: a); h.seekToEndOfFile(); h.write(Data("run two STOP\n".utf8)); h.closeFile()
let r3 = ReportFreshness.freshLogs(in: tLogs, copyInto: nd())
print("third=" + names(r3) + "|" + kind(r3))
print("thirdbody=" + (r3.files.first.flatMap { String(data: try! Data(contentsOf: $0), encoding: .utf8) } ?? "").replacingOccurrences(of: "\n", with: "~"))
for i in r3.items { confirm(i.send) }
ReportFreshness.recordConfirmed(r3.items)
try! Data("a rotated log that is longer than the old one was\n".utf8).write(to: a)
let r4 = ReportFreshness.freshLogs(in: tLogs, copyInto: nd())
print("rotated=" + names(r4) + "|" + kind(r4))
for i in r4.items { confirm(i.send) }
ReportFreshness.recordConfirmed(r4.items)
let big = tLogs.appendingPathComponent("big.log")
try! Data((String(repeating: "x", count: 3_000_000) + "\nTHE STOP LINE\n").utf8).write(to: big)
let r5 = ReportFreshness.freshLogs(in: tLogs, copyInto: nd())
let bigSend = r5.items.first { $0.log.hasSuffix("/big.log") }?.send
let bigData = bigSend.flatMap { try? Data(contentsOf: $0) } ?? Data()
print("big=\(bigData.count)|" + (String(data: bigData.prefix(80), encoding: .utf8) ?? "").replacingOccurrences(of: "\n", with: "~") + "|" + ((String(data: bigData.suffix(20), encoding: .utf8) ?? "").contains("THE STOP LINE") ? "tail" : "notail"))
print("bigread=" + ((try? ReportQueue.read(bigSend!, privateFile: false)) != nil ? "ok" : "refused"))
ReportFreshness.markAllHandled(in: tLogs)
print("cleared=" + names(ReportFreshness.freshLogs(in: tLogs, copyInto: nd())))
let t1 = ReportFreshness.token(), t2 = ReportFreshness.token(), t3 = ReportFreshness.rotateToken() ?? ""
print("tokens=\(t1)|\(t2)|\(t3)")
"""

with tempfile.TemporaryDirectory() as td:
    home, logs, sess = (pathlib.Path(td, x) for x in ("home", "logs", "sess"))
    for p in (home, logs, sess):
        p.mkdir()
    sess.chmod(0o700)
    pathlib.Path(td, "main.swift").write_text(HARNESS)
    exe = pathlib.Path(td, "t")
    # the freshness code and the queue and saved-report helpers it calls (other helpers only where this app has them)
    srcs = [str(p) for p in (ROOT / "Sources" / f for f in ("ReportFreshness.swift", "ReportQueue.swift", "SavedReports.swift",
                                                                 "SoftFail.swift", "Net.swift")) if p.exists()]
    c = subprocess.run(["xcrun", "swiftc", "-Onone", *srcs, str(pathlib.Path(td, "main.swift")), "-o", str(exe)], capture_output=True, text=True)
    arm("the freshness code compiles with the queue it uses", c.returncode == 0, c.stderr[-1500:])
    if c.returncode == 0:
        r = subprocess.run([str(exe), str(logs), str(sess)], capture_output=True, text=True,
                           env=dict(os.environ, CFFIXED_USER_HOME=str(home), HOME=str(home)))
        kv = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
        arm("a first send carries every log, as copies named log-*", kv.get("first") == "log-driver-update-log.txt,log-setup-goldengate.log", r.stdout + r.stderr)
        arm("a log the server did not confirm goes again; the confirmed one does not", kv.get("second") == "log-driver-update-log.txt", r.stdout)
        arm("once both are confirmed, a send with nothing new carries nothing", kv.get("third0") == "", r.stdout)
        arm("a grown log goes again, as a snapshot copy", kv.get("third") == "log-setup-goldengate.log|copy", r.stdout)
        arm("it goes WHOLE: the earlier run is still in it, so the send stands on its own when the server drops the older one",
            "run one" in kv.get("thirdbody", "") and "run two STOP" in kv.get("thirdbody", "") and "continued" not in kv.get("thirdbody", ""), kv.get("thirdbody"))
        arm("a rotated log goes again", kv.get("rotated") == "log-setup-goldengate.log|copy", r.stdout)
        b = kv.get("big", "0||").split("|")
        arm("a log over the upload limit goes as its newest part, under 2 MB, with the stop line and a note",
            int(b[0] or 0) <= 2 * 1024 * 1024 and int(b[0] or 0) > 1_000_000 and b[1].startswith("(this log is 3000015 bytes") and b[2] == "tail", kv.get("big"))
        arm("the upload queue accepts that part (it refused the whole log before)", kv.get("bigread") == "ok", kv.get("bigread"))
        arm("after Clear old reports nothing written before goes up", kv.get("cleared") == "", r.stdout)
        t1, t2, t3 = (kv.get("tokens", "||").split("|") + ["", "", ""])[:3]
        arm("the reporter token is 32 random hex characters and stable", bool(re.fullmatch(r"[0-9a-f]{32}", t1 or "")) and t1 == t2, kv.get("tokens"))
        arm("a new token replaces it on demand", bool(re.fullmatch(r"[0-9a-f]{32}", t3 or "")) and t3 != t1, kv.get("tokens"))
        arm("control: the token file lives in the sandboxed home, 0600",
            any(oct(p.stat().st_mode)[-3:] == "600" for p in home.rglob("reporter.txt")), list(home.rglob("*")))
print("all passed" if not fails else f"{len(fails)} failed")
sys.exit(1 if fails else 0)
