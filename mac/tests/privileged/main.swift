import Foundation

// Privileged.run reports that the command has started, while it is still running (admin: false needs no password).
var failures = 0
func arm(_ name: String, _ ok: Bool, _ detail: String = "") {
    print((ok ? "  ok   " : "  FAIL ") + name + (detail.isEmpty ? "" : "   [\(detail)]"))
    if !ok { failures += 1 }
}

let lock = NSLock()
var startedAt: Date? = nil
let begun = Date()
let r = Privileged.run("/bin/sleep 3; echo finished", timeout: 30, admin: false, started: {
    lock.lock(); startedAt = Date(); lock.unlock()
})
let ended = Date()
lock.lock(); let s = startedAt; lock.unlock()
arm("the started call comes while the command is still running", s != nil && s! < ended.addingTimeInterval(-1.5),
    s.map { String(format: "started %.2fs, ended %.2fs", $0.timeIntervalSince(begun), ended.timeIntervalSince(begun)) } ?? "never called")
arm("the command's output still comes back", r.output.contains("finished") && r.error == nil, r.output)

var calls = 0
let q = Privileged.run("echo quick", timeout: 30, admin: false, started: { lock.lock(); calls += 1; lock.unlock() })
Thread.sleep(forTimeInterval: 1)
lock.lock(); let n = calls; lock.unlock()
arm("a command that finishes at once calls started at most once", n <= 1 && q.output.contains("quick"), "calls=\(n)")

let none = Privileged.run("echo plain", timeout: 30, admin: false)
arm("no callback is fine", none.output.contains("plain") && none.error == nil)
// The root line ignores the caller's environment. It is run here as this user with the environment a program running as
// this user could give 1401: BASH_ENV, an exported shell function named cp, and a script test variable. The same line
// without the clean start must show all three (the negative arm), or the clean arms prove nothing.
func rootLine(clean: Bool) -> String {
    let td = FileManager.default.temporaryDirectory.appendingPathComponent("1401-rootshell-\(getpid())-\(clean)")
    try? FileManager.default.removeItem(at: td)
    try! FileManager.default.createDirectory(at: td, withIntermediateDirectories: false)
    defer { try? FileManager.default.removeItem(at: td) }
    let marker = td.appendingPathComponent("bash-env-ran"), benv = td.appendingPathComponent("benv.sh")
    try! "/usr/bin/touch \(Privileged.shellQuote(marker.path))\n".write(to: benv, atomically: true, encoding: .utf8)
    let out = td.appendingPathComponent("output.txt").path
    let cmd = "/bin/bash -c 'cp /nonexistent-1401-probe /dev/null 2>/dev/null; echo cp-rc=$?'; echo state=${NULLMOTH_STATE_DIR:-unset}; "
        + "NULLMOTH_SAMPLE=flicker /bin/bash -c 'echo sample=$NULLMOTH_SAMPLE'"
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/sh")
    p.arguments = ["-c", Privileged.rootShell(cmd, outPath: out, uid: getuid(), clean: clean)]
    p.environment = ["PATH": "/usr/bin:/bin", "BASH_ENV": benv.path, "BASH_FUNC_cp%%": "() { echo FUNCTION-RAN; }",
                     "NULLMOTH_STATE_DIR": td.path]
    try! p.run(); p.waitUntilExit()
    let text = (try? String(contentsOfFile: out, encoding: .utf8)) ?? ""
    return text + (FileManager.default.fileExists(atPath: marker.path) ? "BASH_ENV-RAN\n" : "")
}
let dirty = rootLine(clean: false), cleanOut = rootLine(clean: true)
arm("negative: without the clean start the caller's BASH_ENV, cp function and state folder all reach the shell",
    dirty.contains("BASH_ENV-RAN") && dirty.contains("FUNCTION-RAN") && !dirty.contains("state=unset"), dirty)
arm("the root line runs no BASH_ENV file of the caller's", !cleanOut.contains("BASH_ENV-RAN"), cleanOut)
arm("the root line runs the real cp, not a function the caller exported", cleanOut.contains("cp-rc=1") && !cleanOut.contains("FUNCTION-RAN"), cleanOut)
arm("the root line does not see the caller's NULLMOTH_STATE_DIR", cleanOut.contains("state=unset"), cleanOut)
arm("a value passed inside the command (bundleScript's env) still reaches the script", cleanOut.contains("sample=flicker"), cleanOut)
// The OUTER shell. "do shell script" starts /bin/sh with osascript's environment before the clean line can replace it,
// and bash reads SHELLOPTS and PS4 from there: with xtrace on, PS4's command substitution runs ahead of every command.
// The same root line is run by /bin/sh under (a) the hostile environment as it is: the marker must appear, or the
// arms prove nothing; (b) what promptEnvironment makes of it, which is what osascript now starts with.
func outerShell(_ env: [String: String]) -> Bool {
    let td = FileManager.default.temporaryDirectory.appendingPathComponent("1401-outershell-\(getpid())-\(env.count)")
    try? FileManager.default.removeItem(at: td)
    try! FileManager.default.createDirectory(at: td, withIntermediateDirectories: false)
    defer { try? FileManager.default.removeItem(at: td) }
    let marker = td.appendingPathComponent("ps4-ran").path
    var e = env
    if e["PS4"] != nil { e["PS4"] = "$(/usr/bin/touch \(Privileged.shellQuote(marker)))+ " }
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/sh")
    p.arguments = ["-c", Privileged.rootShell("echo ran", outPath: td.appendingPathComponent("output.txt").path, uid: getuid(), clean: true)]
    p.environment = e
    p.standardError = FileHandle.nullDevice
    try! p.run(); p.waitUntilExit()
    return FileManager.default.fileExists(atPath: marker)
}
let hostile = ["PATH": "/tmp/evil:/usr/bin:/bin", "SHELLOPTS": "xtrace", "PS4": "x", "BASH_ENV": "/tmp/x", "ENV": "/tmp/x",
               "BASHOPTS": "extdebug", "BASH_FUNC_env%%": "() { :; }", "CDPATH": "/tmp", "GLOBIGNORE": "*", "HOME": "/var/empty",
               "NULLMOTH_STATE_DIR": "/tmp/x"]
arm("negative: SHELLOPTS and PS4 from the caller run code in the outer shell before the clean line", outerShell(hostile))
let kept = Privileged.promptEnvironment(hostile)
arm("the prompt's environment keeps only the fixed names",
    Set(kept.keys).isSubset(of: Set(["PATH", "LANG"] + Privileged.promptKeep)) && kept["PATH"] == "/usr/bin:/bin:/usr/sbin:/sbin"
    && kept["HOME"] == "/var/empty", "\(kept)")
arm("with it, nothing of the caller's runs in the outer shell", !outerShell(kept))
if failures > 0 { exit(1) }
