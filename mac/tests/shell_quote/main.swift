import Foundation

// Hostile strings through the privileged shell builders: shellQuote, bundleScript and the AppleScript layer of run().
// Each value must reach the command as exactly ONE argument, byte for byte, and must never run anything.
var failures = 0
func arm(_ name: String, _ ok: Bool, _ detail: String = "") {
    print((ok ? "  ok   " : "  FAIL ") + name + (detail.isEmpty ? "" : "   [\(detail)]"))
    if !ok { failures += 1 }
}

let fm = FileManager.default
let work = fm.temporaryDirectory.appendingPathComponent("1401-quote-" + UUID().uuidString)
try! fm.createDirectory(at: work, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
defer { try? fm.removeItem(at: work) }
let mark = work.appendingPathComponent("X").path

// no precomposed accents here: Process normalises argument strings to NFD, which changes the bytes before the shell sees them
let hostile: [String] = [
    "'", "\"", "\\", "$(/usr/bin/touch \(mark))", "`/usr/bin/touch \(mark)`", "; /usr/bin/touch \(mark); ",
    "line one\nline two", "\n'; /usr/bin/touch \(mark); '", "", String(repeating: "a'b\"c\\d$e ", count: 400),
    "snowman \u{2603} \u{1F600}", "a b  c\t d", "--help", "-n", "*", "~", "'\"'\"'", "\\'", "''", "$HOME ${PATH} $((1+1))",
]

func sh(_ command: String, args: [String] = []) -> (out: Data, status: Int32) {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/bash")
    p.arguments = ["-c", command] + args
    let pipe = Pipe()
    p.standardOutput = pipe
    p.standardError = FileHandle.nullDevice
    try! p.run()
    let data = pipe.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return (data, p.terminationStatus)
}

// 0. normal input is byte-identical to the closure it replaced
let legacy = { (s: String) in "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }
for normal in ["/Applications/1401.app/Contents/Resources/nullmoth-setup.sh", "/Volumes/Data/Downloads/pkg-2.8.1.tar.gz", "plain"] {
    arm("a normal value quotes exactly as before: \(normal.prefix(24))", Privileged.shellQuote(normal) == legacy(normal))
}

// 1. shellQuote: one argument, exact bytes, nothing executed
for v in hostile {
    let r = sh("/usr/bin/printf '%s' " + Privileged.shellQuote(v))
    arm("shellQuote keeps \(v.prefix(18).debugDescription) as itself", r.out == Data(v.utf8) && r.status == 0, r.out == Data(v.utf8) ? "" : "got \(r.out.count) bytes, want \(v.utf8.count), status \(r.status)")
}
arm("no hostile value ran a command (shellQuote)", !fm.fileExists(atPath: mark))

// negative control: quoting that does not close the word at a quote must be caught by the same check
let naive = { (s: String) in "'" + s + "'" }
let bad = sh("/usr/bin/printf '%s' " + naive("it's"))
arm("negative control: a quote that is not escaped does NOT come back intact", bad.out != Data("it's".utf8))
try? fm.removeItem(atPath: mark)

// 2. bundleScript: a stub script in a private folder, hashed into the table the way the app does it
let stubDir = work.appendingPathComponent("res")
try! fm.createDirectory(at: stubDir, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
let stub = stubDir.appendingPathComponent("stub.sh")
try! "#!/bin/bash\n/usr/bin/printf '%s\\0' \"$#\" \"$@\"\n".write(to: stub, atomically: true, encoding: .utf8)
try! fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: stub.path)
let sumOut = sh("/usr/bin/shasum -a 256 " + Privileged.shellQuote(stub.path) + " | /usr/bin/awk '{printf \"%s\", $1}'")
let table = ["stub.sh": String(decoding: sumOut.out, as: UTF8.self)]
arm("the stub script hashed", table["stub.sh"]!.count == 64)
for v in hostile {
    let cmd = Privileged.bundleScript(stub.path, [v, "second"], table: table)
    let r = sh(cmd)
    let parts = r.out.split(separator: 0, omittingEmptySubsequences: false).map { String(decoding: $0, as: UTF8.self) }
    // output is "<count>\0<arg1>\0<arg2>\0" -> the last element after the final NUL is empty
    arm("bundleScript passes \(v.prefix(18).debugDescription) as one argument", parts.count == 4 && parts[0] == "2" && parts[1] == v && parts[2] == "second",
        "status \(r.status), parts \(parts.count)")
}
arm("no hostile value ran a command (bundleScript)", !fm.fileExists(atPath: mark))
let hostileScript = stubDir.appendingPathComponent("a b'c.sh")
arm("a script path with a quote is refused or quoted, never run as code",
    { () -> Bool in
        let r = sh(Privileged.bundleScript(hostileScript.path, [], table: table))
        return !fm.fileExists(atPath: mark) && r.status != 0
    }())

// 3. the AppleScript layer: the exact source run() builds, through osascript without administrator privileges
for v in hostile {
    let source = Privileged.appleScriptSource(shell: "/usr/bin/printf '%s' " + Privileged.shellQuote(v), admin: false)
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
    p.arguments = ["-e", source]
    let pipe = Pipe()
    p.standardOutput = pipe
    p.standardError = FileHandle.nullDevice
    try! p.run()
    let data = pipe.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    // osascript prints the result plus one newline; "do shell script" turns line endings into CR, so compare normalised
    var got = String(decoding: data, as: UTF8.self)
    if got.hasSuffix("\n") { got.removeLast() }
    let want = v.replacingOccurrences(of: "\n", with: "\r")
    arm("the AppleScript layer keeps \(v.prefix(18).debugDescription) intact", got == want && p.terminationStatus == 0, "status \(p.terminationStatus)")
}
arm("no hostile value ran a command (AppleScript layer)", !fm.fileExists(atPath: mark))

// 4. Privileged.run end to end (admin: false needs no password)
let end = Privileged.run("/usr/bin/printf '%s' " + Privileged.shellQuote("it's \"q\" \\ $x"), timeout: 30, admin: false)
arm("Privileged.run returns the hostile value untouched", end.output == "it's \"q\" \\ $x" && end.error == nil, end.output)

if failures > 0 { exit(1) }
