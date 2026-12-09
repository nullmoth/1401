import Foundation
import Darwin

/// Redact complete identity tokens, never substrings inside hardware symbols.
func redactSupportText(_ source: String, homes: [String], identities: [String: String]) -> String {
    var text = source
    for home in homes.filter({ !$0.isEmpty }).sorted(by: { $0.count > $1.count }) {
        text = text.replacingOccurrences(of: NSRegularExpression.escapedPattern(for: home) + #"(?=/|\s|["']|$)"#,
                                         with: "[home]", options: [.regularExpression, .caseInsensitive])
    }
    for (identity, replacement) in identities.filter({ $0.key.count > 2 }).sorted(by: { $0.key.count > $1.key.count }) {
        let pattern = #"(?<![\p{L}\p{N}_.-])"# + NSRegularExpression.escapedPattern(for: identity) + #"(?![\p{L}\p{N}_.-])"#
        text = text.replacingOccurrences(of: pattern, with: replacement, options: [.regularExpression, .caseInsensitive])
    }
    // Validate colon-separated candidates so PCI IDs and technical symbols survive.
    let ipv6 = try! NSRegularExpression(pattern: #"(?<![A-Za-z0-9_:])([0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*)(?:%[A-Za-z0-9_.-]+)?(?![A-Za-z0-9_:])"#)
    let ns = text as NSString
    for match in ipv6.matches(in: text, range: NSRange(location: 0, length: ns.length)).reversed() {
        let address = ns.substring(with: match.range(at: 1))
        var parsed = in6_addr()
        if address.withCString({ inet_pton(AF_INET6, $0, &parsed) }) == 1 {
            if let range = Range(match.range, in: text) { text.replaceSubrange(range, with: "[ip]") }
        }
    }
    let rules: [(String, String)] = [
        (#"(?i)[/]Users[/][^/\s"']+"#, "[home]"),
        (#"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b"#, "[uuid]"),
        (#"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"#, "[mac]"),
        (#"\b(?:\d{1,3}\.){3}\d{1,3}\b"#, "[ip]"),
        // the host starts with a letter and the last label is not a file type: "Foo@1.2.3.dylib" is an image name
        (#"[A-Za-z0-9._%+-]+@[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+)*\.(?!(?:dylib|kext|framework|bundle|plist|txt|log|ips|json|app|so|o)\b)[A-Za-z]{2,}\b"#, "[email]"),
        (#"(?i)"(crashReporterKey|deviceIdentifierForVendor|sessionID|userID|incident|bootSessionUUID|sleepWakeUUID|serial[A-Za-z]*)"\s*:\s*"[^"]*""#, "\"$1\":\"[removed]\""),
        (#"(?i)(serial number|system serial|hardware uuid|provisioning udid)[^\n]*"#, "$1: [removed]"),
    ]
    // A crash report's binary-image UUIDs name the build of each library or kext in its stack ("uuid" : "..." in
    // usedImages, ["...", base, "K"] in a stackshot), not the machine; without them no frame can be resolved (2.1.0
    // WindowServer watchdog reports arrived with every image as [uuid]). They are set aside before the UUID rule and
    // put back after it. Machine identities (crashReporterKey, bootSessionUUID, hardware UUID) are matched by key above.
    var kept: [String] = []
    let image = try! NSRegularExpression(pattern: #"("uuid"\s*:\s*"|\[")([0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12})(?=",)"#)
    let ins = text as NSString
    for match in image.matches(in: text, range: NSRange(location: 0, length: ins.length)).reversed() {
        guard let range = Range(match.range(at: 2), in: text) else { continue }
        kept.append(String(text[range]))
        text.replaceSubrange(range, with: "\u{1}IMG\(kept.count - 1)\u{1}")
    }
    for (pattern, replacement) in rules { text = text.replacingOccurrences(of: pattern, with: replacement, options: .regularExpression) }
    for (i, uuid) in kept.enumerated() { text = text.replacingOccurrences(of: "\u{1}IMG\(i)\u{1}", with: uuid) }
    return text
}

/// Names that identify the person rather than the hardware: every account folder on this Mac and on its other
/// volumes (macOS 27's accounts are read from macOS 26 too), each account's full name, and every Wi-Fi network this Mac
/// has joined. Reports carried only the current account's names before, so another account's name, a full name on the
/// macOS 27 volume or a network name in a log went out as written. Common words are not treated as names.
/// Words that are also ordinary words in logs: a network called "Home" or a name part "Mac" would otherwise rewrite
/// that word in every kernel line and crash stack, and the findings signatures would stop matching.
let commonNameWords: Set<String> = ["shared", "guest", "root", "daemon", "nobody", "admin", "administrator", "user", "users", "test",
                             "mac", "macos", "deleted users", "home", "default", "apple", "kernel", "system", "network",
                             "wifi", "wi-fi", "office", "router", "internet", "netgear", "linksys", "tp-link", "asus",
                             "xfinity", "att", "verizon", "nvidia", "intel", "amd", "radeon", "geforce", "macbook", "imac",
                             "studio", "pro", "air", "mini", "public", "private", "local", "library", "developer",
                             "work", "school", "guest network", "hotspot", "iphone", "ipad"]
/// Each part of a full name ("Jane", "Quincy", "Example"): a first or last name alone in a log identifies the person
/// as much as the whole name does. Parts of two letters or fewer and common words are left (they would rewrite
/// ordinary text everywhere).
func nameParts(_ full: String) -> [String] {
    full.components(separatedBy: CharacterSet.letters.inverted).filter { $0.count > 2 && !commonNameWords.contains($0.lowercased()) }
}
func personalIdentities(run: (String, [String]) -> String) -> [String: String] {
    var out: [String: String] = [:]
    let fm = FileManager.default
    // Names that are also ordinary words in logs are left alone: a network called "Home" or "Apple" would otherwise
    // rewrite that word in every kernel line and crash stack, and the findings signatures would stop matching.
    let skip = commonNameWords
    // local volumes only, from the mount table without waiting on any file system: listing a stale network share
    // under /Volumes can block, and Send logs would then never start
    var dirs = ["/Users"]
    var mounts: UnsafeMutablePointer<statfs>?
    let count = Int(getmntinfo(&mounts, MNT_NOWAIT))
    for i in 0..<max(count, 0) {
        guard var m = mounts?[i], m.f_flags & UInt32(MNT_LOCAL) != 0 else { continue }
        let on = withUnsafePointer(to: &m.f_mntonname) { $0.withMemoryRebound(to: CChar.self, capacity: Int(MAXPATHLEN)) { String(cString: $0) } }
        if on.hasPrefix("/Volumes/") { dirs.append(on + "/Users") }
    }
    var names = Set<String>()
    for d in dirs {
        for n in (try? fm.contentsOfDirectory(atPath: d)) ?? [] where !n.hasPrefix(".") && !skip.contains(n.lowercased()) { names.insert(n) }
    }
    for n in names where n.count > 2 {
        out[n] = "user"
        let real = run("/usr/bin/dscl", [".", "-read", "/Users/" + n, "RealName"])
        if real.hasPrefix("RealName:") {
            let v = real.dropFirst("RealName:".count).trimmingCharacters(in: .whitespacesAndNewlines)
            if v.count > 2 && !skip.contains(v.lowercased()) { out[v] = "user" }
            for part in nameParts(v) { out[part] = "user" }
        }
    }
    let ports = run("/usr/sbin/networksetup", ["-listallhardwareports"]).components(separatedBy: "\n")
    for (i, line) in ports.enumerated() where line.hasPrefix("Hardware Port: Wi-Fi") && i + 1 < ports.count {
        let dev = ports[i + 1].replacingOccurrences(of: "Device: ", with: "").trimmingCharacters(in: .whitespaces)
        guard !dev.isEmpty else { continue }
        for ssid in run("/usr/sbin/networksetup", ["-listpreferredwirelessnetworks", dev]).components(separatedBy: "\n").dropFirst() {
            let s = ssid.trimmingCharacters(in: .whitespaces)
            if s.count > 3 && !skip.contains(s.lowercased()) { out[s] = "[wifi]" }
        }
    }
    return out
}

/// A fresh send-run identifier; it contains no account or machine identity.
func newUploadBatch() -> String {
    "1401-mac-" + (0..<8).map { _ in String(format: "%02x", UInt8.random(in: 0...255)) }.joined()
}
