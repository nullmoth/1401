// 1401
// Copyright (c) 2026 NullMoth Systems. SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import Cocoa
import CryptoKit
import IOKit
import Metal
import WebKit
import UniformTypeIdentifiers

struct Package {
    static let version = "3.4.1"
    static let name = "nullmoth-nvidia-3.4.1.tar.gz"
    static let url = URL(string: "https://github.com/nullmoth/nvidia-macos-driver/releases/download/v3.4.1/nullmoth-nvidia-3.4.1.tar.gz")!
    static let sha256 = "10919508bb2e3927e638f90b7b9e95af4aff96107fbd0821dea4c68866d55e2e"
}
// The AMD/Intel GPU and NPU driver (test): its own product and package, pinned like the NVIDIA driver's. An empty pin
// means no build of it is published yet.
struct GPUPackage {
    static let version = ""
    static let name = ""
    static let url: URL? = nil
    static let sha256 = ""
}
let uploadPage = URL(string: "https://nullmothsystems.com/#send")!
let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("NullMoth")
let logs = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask)[0].appendingPathComponent("Logs/NullMoth")

/// sh() with a time limit: "" when the command does not finish in `seconds` (it is stopped). For lookups that must
/// never hold up a send, such as a directory service or network query that can hang.
func shBounded(_ path: String, _ args: [String], seconds: Double) -> String {
    let p = Process(); p.executableURL = URL(fileURLWithPath: path); p.arguments = args
    let o = Pipe(); p.standardOutput = o; p.standardError = FileHandle.nullDevice
    do { try p.run() } catch { return "" }
    final class Box { var data = Data() }
    let box = Box(), done = DispatchSemaphore(value: 0)
    DispatchQueue.global().async { box.data = o.fileHandleForReading.readDataToEndOfFile(); done.signal() }
    if done.wait(timeout: .now() + seconds) == .timedOut { p.terminate(); return "" }
    p.waitUntilExit()
    return String(decoding: box.data, as: UTF8.self)
}
/// The privileged run (install, update, removal, Show me the changes) tees its output here as it goes
/// (nullmoth-operation-capture.sh), so the window shows what is happening instead of nothing until the run ends.
enum SetupLive { static let path = "/Library/NullMoth/logs/setup-live.log" }
func sh(_ path: String, _ args: [String]) -> String {
    let p = Process(); p.executableURL = URL(fileURLWithPath: path); p.arguments = args
    let o = Pipe(); p.standardOutput = o; p.standardError = Pipe()
    do { try p.run() } catch { return "" }
    let d = o.fileHandleForReading.readDataToEndOfFile(); p.waitUntilExit()
    return String(decoding: d, as: UTF8.self)
}
func sysctl(_ k: String) -> String { sh("/usr/sbin/sysctl", ["-n", k]).trimmingCharacters(in: .whitespacesAndNewlines) }
/// syncGet, then the site's copy of the same release file when GitHub does not answer 200.
func syncGetMirrored(_ url: URL, timeout: TimeInterval) -> Data? {
    if let d = syncGet(url, timeout: timeout) { return d }
    return mirrorURL(url).flatMap { syncGet($0, timeout: timeout) }
}
func sha256(_ url: URL) -> String? {
    guard let h = try? FileHandle(forReadingFrom: url) else { return nil }
    defer { try? h.close() }
    var hasher = SHA256()
    while let d = try? h.read(upToCount: 1 << 20), !d.isEmpty { hasher.update(data: d) }
    return hasher.finalize().map { String(format: "%02x", $0) }.joined()
}
func json(_ o: Any) -> String {
    (try? JSONSerialization.data(withJSONObject: o, options: [.prettyPrinted, .sortedKeys])).map { String(decoding: $0, as: UTF8.self) } ?? "{}"
}

func prop(_ e: io_registry_entry_t, _ k: String) -> Any? {
    IORegistryEntryCreateCFProperty(e, k as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue()
}
func u32(_ e: io_registry_entry_t, _ k: String) -> UInt32? {
    HardwareMap.integer(prop(e, k), maximum: UInt64(UInt32.max)).map { UInt32($0) }
}
func str(_ e: io_registry_entry_t, _ k: String) -> String? {
    if let s = prop(e, k) as? String { return s }
    if let d = prop(e, k) as? Data { return String(decoding: d.prefix { $0 != 0 }, as: UTF8.self) }
    return nil
}
func regName(_ e: io_registry_entry_t) -> String {
    var n = [CChar](repeating: 0, count: 128); IORegistryEntryGetName(e, &n); return String(cString: n)
}
func className(_ e: io_registry_entry_t) -> String {
    var n = [CChar](repeating: 0, count: 128); IOObjectGetClass(e, &n); return String(cString: n)
}
func children(_ e: io_registry_entry_t) -> [io_registry_entry_t] {
    var it: io_iterator_t = 0, out: [io_registry_entry_t] = []
    guard IORegistryEntryGetChildIterator(e, kIOServicePlane, &it) == KERN_SUCCESS else { return out }
    var c = IOIteratorNext(it); while c != 0 { out.append(c); c = IOIteratorNext(it) }
    IOObjectRelease(it); return out
}
func services(_ cls: String) -> [io_registry_entry_t] {
    var it: io_iterator_t = 0, out: [io_registry_entry_t] = []
    guard IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching(cls), &it) == KERN_SUCCESS else { return out }
    var s = IOIteratorNext(it); while s != 0 { out.append(s); s = IOIteratorNext(it) }
    IOObjectRelease(it); return out
}

func pciDisplays() -> [[String: Any]] {
    services("IOPCIDevice").compactMap { s in
        defer { IOObjectRelease(s) }
        guard let cls = u32(s, "class-code"), cls >> 16 == 0x03, let v = u32(s, "vendor-id"), let d = u32(s, "device-id") else { return nil }
        var path = [CChar](repeating: 0, count: 512)
        let located = IORegistryEntryGetPath(s, kIOServicePlane, &path) == KERN_SUCCESS
        var identity = Profile.displayIdentity(vendor: v, device: d,
                                               subsystemVendor: u32(s, "subsystem-vendor-id"),
                                               subsystemDevice: u32(s, "subsystem-id"),
                                               path: located ? String(cString: path) : "")
        identity["model"] = str(s, "model") ?? ""
        // the facts the NVIDIA kext publishes on the card (BAR window, Resizable BAR, Above 4G, link power); absent when it is not running
        var facts: [String: Any] = [:]
        for k in ["nvrm-bar1-mb", "nvrm-bar1-firmware-mb", "nvrm-rebar-max-mb"] { if let v = u32(s, k) { facts[k] = Int(v) } }
        for k in ["nvrm-rebar", "nvrm-above-4g", "nvrm-aspm"] { if let v = str(s, k) { facts[k] = v } }
        if !facts.isEmpty { identity["nvrm"] = facts }
        return identity
    }
}

func usbControllers() -> [[String: Any]] {
    var out: [[String: Any]] = []
    for x in services("AppleUSBXHCI") {
        var parent: io_registry_entry_t = 0
        IORegistryEntryGetParentEntry(x, kIOServicePlane, &parent)
        let ven = u32(parent, "vendor-id").map { $0 & 0xffff } ?? 0, dev = u32(parent, "device-id").map { $0 & 0xffff } ?? 0
        var path = [CChar](repeating: 0, count: 512)
        IORegistryEntryGetPath(parent, kIOServicePlane, &path)
        var ports: [[String: Any]] = []
        for p in children(x) {
            let cls = className(p)
            if cls.hasPrefix("AppleUSB"), cls.hasSuffix("XHCIPort") {
                let devs = children(p).filter { className($0).contains("USB") && className($0).contains("Device") || className($0) == "IOUSBHostDevice" }
                let names = devs.map { str($0, "USB Product Name") ?? str($0, "kUSBProductString") ?? regName($0) }
                ports.append(["name": regName(p), "port": Int(u32(p, "port") ?? 0), "usb3": cls.contains("30"),
                              "connector": Int(u32(p, "UsbConnector") ?? 255), "connectorKnown": u32(p, "UsbConnector") != nil, "devices": names,
                              "comment": str(p, "#comment") ?? ""])
                devs.forEach { IOObjectRelease($0) }
            }
            IOObjectRelease(p)
        }
        out.append(["controller": regName(parent), "key": String(cString: path), "vendor": String(format: "%04X", ven), "device": String(format: "%04X", dev),
                    "path": String(cString: path), "ports": ports.sorted { ($0["port"] as! Int) < ($1["port"] as! Int) }])
        IOObjectRelease(parent); IOObjectRelease(x)
    }
    return out
}

func usbControllerKey(_ c: [String: Any]) -> String {
    let key = c["key"] as? String ?? ""
    return key.isEmpty ? (c["controller"] as? String ?? "") : key
}

func utbMap(_ ctrls: [[String: Any]], _ sel: [String: [String: Int]]) -> ([String: Any]?, String?) {
    var pers: [String: Any] = [:]
    let keys = Set(ctrls.map(usbControllerKey))
    if sel.contains(where: { !keys.contains($0.key) && !$0.value.isEmpty }) { return (nil, "A selected USB controller is no longer present. Scan again.") }
    var matches = Set<String>()
    for c in ctrls {
        let name = c["controller"] as! String
        let key = usbControllerKey(c)
        guard let chosen = sel[key], !chosen.isEmpty else { continue }
        if chosen.count > 15 { return (nil, "\(name) has \(chosen.count) ports picked; macOS allows 15 per controller. Untick some.") }
        let id = "0x\(c["device"]!)\(c["vendor"]!)"
        let path = c["path"] as? String ?? ""
        let sameId = ctrls.filter { "0x\($0["device"]!)\($0["vendor"]!)" == id }.count
        if sameId > 1 && path.isEmpty { return (nil, "USB controllers share the PCI id \(id), but their registry paths are unavailable. Scan again.") }
        let match = path.isEmpty ? id : path
        if !matches.insert(match).inserted { return (nil, "Two selected USB controllers have the same identity. Scan again.") }
        var ports: [String: Any] = [:]
        var highest: UInt32 = 0
        var numbers = Set<UInt32>()
        for p in c["ports"] as! [[String: Any]] {
            let pn = p["name"] as! String
            guard let conn = chosen[pn] else { continue }
            guard let number = p["port"] as? Int, number > 0, let value = UInt32(exactly: number), numbers.insert(value).inserted,
                  [0, 3, 9, 10, 255].contains(conn) else { return (nil, "\(name) has an invalid port or connector selection. Scan again.") }
            highest = max(highest, value)
            var n = value.littleEndian
            ports[pn] = ["port": Data(bytes: &n, count: 4), "UsbConnector": conn,
                         "#comment": ((p["devices"] as? [String]) ?? []).joined(separator: ", ")]
        }
        if ports.count != chosen.count { return (nil, "Some selected ports on \(name) are no longer present. Scan again.") }
        var top = highest.littleEndian
        var personality: [String: Any] = ["CFBundleIdentifier": "com.dhinakg.USBToolBox.kext", "IOClass": "USBToolBox", "IOMatchCategory": "USBToolBox",
                      "IOPCIPrimaryMatch": id, "IOProviderClass": "IOPCIDevice",
                      "IOProviderMergeProperties": ["ports": ports, "port-count": Data(bytes: &top, count: 4)]]
        if !path.isEmpty { personality["IOPathMatch"] = path }
        pers["Controller-\(pers.count)"] = personality
    }
    if pers.isEmpty { return (nil, "No ports picked.") }
    return (["CFBundleDevelopmentRegion": "English", "CFBundleIdentifier": "com.nullmoth.UTBMap", "CFBundleInfoDictionaryVersion": "6.0",
             "CFBundleName": "UTBMap", "CFBundlePackageType": "KEXT", "CFBundleShortVersionString": "1.0", "CFBundleSignature": "????",
             "CFBundleVersion": "1.0", "IOKitPersonalities": pers, "OSBundleLibraries": ["com.dhinakg.USBToolBox.kext": "1.0.0"],
             "OSBundleRequired": "Root"], nil)
}

let crashDirs = ["/Library/Logs/DiagnosticReports", NSHomeDirectory() + "/Library/Logs/DiagnosticReports"]

let driverImages = ["NVMTLDriver", "libnvmtl_translate", "libvulkan_nouveau", "NVIDIAShared"]
let supportCrashProcesses = ["firefox", "plugin-container", "Blender"]
func supportCrashRank(_ name: String) -> Int? {
    if name.hasPrefix("macos-WindowServer") { return 3 }
    if supportCrashProcesses.contains(where: { name.lowercased().hasPrefix("macos-" + $0.lowercased() + "-") }) { return 3 }
    return nil
}

func userApplicationCrashes() -> [URL] {
    let fm = FileManager.default
    let dir = URL(fileURLWithPath: crashDirs[1])
    let files = ((try? fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: [.contentModificationDateKey])) ?? [])
        .filter { $0.pathExtension == "ips" }
        .sorted { ((try? $0.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast) >
                  ((try? $1.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast) }
    return supportCrashProcesses.compactMap { process in
        files.first { $0.lastPathComponent.lowercased().hasPrefix(process.lowercased() + "-") }
    }
}
func involvesDriver(_ u: URL) -> Bool {
    guard let t = try? String(contentsOf: u, encoding: .utf8) else { return false }
    let body = t.split(separator: "\n", maxSplits: 1).last.map(String.init) ?? t
    if let j = try? JSONSerialization.jsonObject(with: Data(body.utf8)) as? [String: Any] {
        if let ps = j["panicString"] as? String { return panicNamesDriver(ps) }
        guard let fi = j["faultingThread"] as? Int, let th = j["threads"] as? [[String: Any]], fi < th.count,
              let fr = th[fi]["frames"] as? [[String: Any]], let imgs = j["usedImages"] as? [[String: Any]] else { return false }
        return fr.prefix(30).contains { f in
            let ii = f["imageIndex"] as? Int ?? -1
            let n = ii >= 0 && ii < imgs.count ? (imgs[ii]["name"] as? String ?? "") : ""
            return driverImages.contains { n.contains($0) }
        }
    }
    return panicNamesDriver(t)
}
func panicNamesDriver(_ p: String) -> Bool {
    guard let r = p.range(of: "Kernel Extensions in backtrace") else { return false }
    let tail = p[r.upperBound...].prefix(4000)
    let block = tail.components(separatedBy: "\n\n").first ?? String(tail)
    return block.contains("com.nullmoth.")
}

func driverCrashes(sinceInstallOnly: Bool = true) -> [URL] {
    let fm = FileManager.default
    let installed = (try? fm.attributesOfItem(atPath: "/Library/NullMoth/state"))?[.modificationDate] as? Date
    var out: [URL] = []
    for d in crashDirs {
        for n in (try? fm.contentsOfDirectory(atPath: d)) ?? [] where !n.hasPrefix(".") && (n.hasSuffix(".panic") || n.hasSuffix(".ips")) {
            let u = URL(fileURLWithPath: d).appendingPathComponent(n)
            let m = (try? fm.attributesOfItem(atPath: u.path))?[.modificationDate] as? Date ?? .distantPast
            if sinceInstallOnly, let installed, m < installed { continue }
            if involvesDriver(u) { out.append(u) }
        }
    }
    return out.sorted { $0.lastPathComponent < $1.lastPathComponent }
}

// Read once per run of the app: every file of a send is redacted with the same list.
let personalNames: [String: String] = personalIdentities(run: { shBounded($0, $1, seconds: 10) })
func redact(_ s: String) -> String {
    let user = NSUserName(), full = NSFullUserName()
    let homes = [NSHomeDirectory(), URL(fileURLWithPath: "/Users").appendingPathComponent(user).path]
    var exact: [String: String] = [:]
    for k in ["ComputerName", "LocalHostName", "HostName"] {
        let v = sh("/usr/sbin/scutil", ["--get", k]).trimmingCharacters(in: .whitespacesAndNewlines)
        if v.count > 2 { exact[v] = "this-mac" }
    }
    for e in services("IOPlatformExpertDevice") {
        for k in ["IOPlatformSerialNumber", "IOPlatformUUID", "serial-number"] { if let v = str(e, k), v.count > 3 { exact[v] = "[removed]" } }
        IOObjectRelease(e)
    }
    for (k, v) in personalNames where exact[k] == nil { exact[k] = v }
    if full.count > 2 { exact[full] = "user" }
    for part in nameParts(full) where exact[part] == nil { exact[part] = "user" }
    if user.count > 2 { exact[user] = "user" }
    return redactSupportText(s, homes: homes, identities: exact)
}

func hardwareFacts() -> String {
    let os = ProcessInfo.processInfo.operatingSystemVersion
    let build = sh("/usr/bin/sw_vers", ["-buildVersion"]).trimmingCharacters(in: .whitespacesAndNewlines)
    let gpus = pciDisplays().map { "\($0["vendor"]!):\($0["device"]!) \($0["model"] as? String ?? "")" }.joined(separator: "; ")
    let mem = (UInt64(sysctl("hw.memsize")) ?? 0) >> 30
    let kexts = sh("/usr/bin/kmutil", ["showloaded", "--list-only"]).split(separator: "\n")
        .filter { $0.contains("com.nullmoth.") }.map { String($0.split(separator: " ").last(where: { $0.hasPrefix("com.") }) ?? "") }
    return """
    1401 crash report (made on this Mac; send it only if you want to)
    driver package : \(Package.version)
    macOS          : \(os.majorVersion).\(os.minorVersion).\(os.patchVersion) (\(build))
    CPU            : \(sysctl("machdep.cpu.brand_string")) (\(sysctl("hw.physicalcpu")) cores / \(sysctl("hw.logicalcpu")) threads)
    memory         : \(mem) GB
    Mac model      : \(sysctl("hw.model"))
    graphics       : \(gpus)
    driver kexts   : \(kexts.isEmpty ? "none loaded now" : kexts.joined(separator: ", "))
    OpenCore       : \(sh("/usr/sbin/nvram", ["4D1FDA02-38C7-4A6A-9CC6-4BCCA8B30102:opencore-version"]).split(separator: "\t").last.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) } ?? "unknown")

    """
}

func failurePart(_ u: URL) -> String {
    guard let t = try? String(contentsOf: u, encoding: .utf8) else { return "" }
    var body = t
    if let j = t.split(separator: "\n", maxSplits: 1).last.flatMap({ try? JSONSerialization.jsonObject(with: Data($0.utf8)) as? [String: Any] }) {
        if let ps = j["panicString"] as? String { body = ps }
        else {
            var parts: [String] = []
            if let ex = j["exception"] { parts.append("exception: \(ex)") }
            if let te = j["termination"] { parts.append("termination: \(te)") }
            // Which memory the bad address fell in (a surface, a staging buffer, freed heap) and which plugin build
            // was loaded: the header names the package installed now, which may not be the one that crashed.
            if let vm = j["vmRegionInfo"] as? String { parts.append("vm region: \(vm.prefix(600))") }
            if let imgs = j["usedImages"] as? [[String: Any]] {
                for im in imgs where ["NVMTLDriver", "libvulkan_nouveau.dylib", "libnvmtl_translate.dylib"].contains(im["name"] as? String ?? "") {
                    parts.append("loaded \(im["name"] as? String ?? "?") uuid \(im["uuid"] as? String ?? "?")")
                }
            }
            if let fi = j["faultingThread"] as? Int, let th = j["threads"] as? [[String: Any]], fi < th.count,
               let fr = th[fi]["frames"] as? [[String: Any]], let imgs = j["usedImages"] as? [[String: Any]] {
                if let ts = th[fi]["threadState"] as? [String: Any] {
                    let names = ["rip", "rdi", "rsi", "rdx", "rcx", "rax", "rbx", "r8", "r9", "cr2", "x0", "x1", "x2", "x3", "pc", "far"]
                    let regs = names.compactMap { n -> String? in
                        guard let v = (ts[n] as? [String: Any])?["value"] as? NSNumber else { return nil }
                        return "\(n)=0x" + String(v.uint64Value, radix: 16)
                    }
                    if !regs.isEmpty { parts.append("registers: " + regs.joined(separator: " ")) }
                }
                parts.append("crashed thread \(fi):")
                for (i, f) in fr.prefix(40).enumerated() {
                    let ii = f["imageIndex"] as? Int ?? -1
                    let img = ii >= 0 && ii < imgs.count ? (imgs[ii]["name"] as? String ?? "?") : "?"
                    parts.append("  \(i) \(img) \(f["symbol"] as? String ?? "") +\(f["imageOffset"] ?? "")")
                }
            }
            body = parts.joined(separator: "\n")
        }
    }
    return String(body.prefix(120_000))
}

func makeReport(_ crashes: [URL]) -> String {
    var r = ""
    for u in crashes.suffix(3) {
        // The date and "before this install" ride in the header: 1.12 reports carried mediaanalysisd crashes from a 1.9
        // plugin (the return address fits only 1.3-1.9's drawPrimitives) and read as a 1.12 regression.
        let fmc = FileManager.default
        let when = (try? fmc.attributesOfItem(atPath: u.path))?[.modificationDate] as? Date
        let installed = (try? fmc.attributesOfItem(atPath: "/Library/NullMoth/state"))?[.modificationDate] as? Date
        let stamp = when.map { ISO8601DateFormatter().string(from: $0) } ?? "date unknown"
        let old = (when != nil && installed != nil && when! < installed!) ? ", BEFORE this driver install" : ""
        r += "\n=== \(u.lastPathComponent.replacingOccurrences(of: #"-\d{4}-\d{2}-\d{2}-\d{6}"#, with: "", options: .regularExpression)) (\(stamp)\(old)) ===\n"
        r += failurePart(u) + "\n"
    }
    return hardwareFacts() + redact(r)
}

/// What one upload run produced: the site's ids, what each confirmed, the errors, and whether the queue could be
/// written at all (queued false: nothing was sent, errors has the reason).
struct UploadOutcome {
    var queued = true
    var ids: [String] = []
    var errors: [String] = []
    var acknowledgements: [[String: String]] = []
}

/// Sends the files of one session as one batch: each is redacted and queued (ReportQueue, so an unsent file is retried
/// by the next send), uploaded with its SHA-256, confirmed, and the receipt is written beside them. Send logs and the
/// first-login report (ReachedDesktop) both send through here, so a redaction or queue rule changes in one place.
func uploadReports(files: [URL], pendingFiles: [URL], in dir: URL, notes: String, batch: String) -> UploadOutcome {
    var out = UploadOutcome()
    let prepared: ReportQueue.Prepared
    do {
        prepared = try ReportQueue.prepare(files: files, pendingFiles: pendingFiles, in: dir) { data in
            var bytes = data; bytes.removeAll { $0 == 0 }
            return Data(redact(String(decoding: bytes, as: UTF8.self)).utf8)
        }
    } catch {
        out.queued = false; out.errors.append(error.localizedDescription)
        return out
    }
    out.errors += prepared.warnings
    // the collector's own cap: Send logs now carries the whole-machine probe and findings.txt, and 16 left most of it
    // on the Mac (the server allows 120 uploads an hour from one address)
    let selected = ReportQueue.select(prepared.entries, limit: 48)
    if prepared.entries.count > selected.count { out.errors.append("More reports are saved for the next Send logs attempt.") }
    for entry in selected {
        let body = entry.bytes, sha = entry.sha, name = entry.name
        var req = URLRequest(url: URL(string: "https://nullmothsystems.com/api/upload")!, timeoutInterval: 60)
        req.httpMethod = "POST"; req.httpBody = body
        req.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        req.setValue(name.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "log.txt", forHTTPHeaderField: "X-File-Name")
        // reporter: this install's random token (ReportFreshness), so the server keeps only its newest send
        let meta = try! JSONSerialization.data(withJSONObject: ["consent": true, "notes": notes, "batch": batch,
                                                                 "reporter": ReportFreshness.token()])
        req.setValue(meta.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: ""), forHTTPHeaderField: "X-Meta")
        req.setValue(sha, forHTTPHeaderField: "X-Content-SHA256")
        let done = DispatchSemaphore(value: 0)
        let result = ReportUploadResult()
        let task = timedSession(90).dataTask(with: req) { data, response, error in
            result.finish(data: data, response: response, error: error, sha256: sha)
            done.signal()
        }
        task.resume()
        let timedOut = done.wait(timeout: .now() + 90) == .timedOut
        if timedOut { task.cancel() }
        let outcome = result.take(timedOut: timedOut)
        if let id = outcome.0 {
            out.ids.append(id); out.acknowledgements.append(["name": name, "sha256": sha, "id": id])
            do { try ReportQueue.confirm(entry, id: id, in: dir) }
            catch { out.errors.append("\(name): confirmed, but its local retry marker could not be updated.") }
        }
        if let error = outcome.1 { out.errors.append("\(name): \(error)") }
    }
    do {
        let receipt = try JSONSerialization.data(withJSONObject: ["batch": batch, "confirmed": out.acknowledgements, "errors": out.errors], options: [.prettyPrinted, .sortedKeys])
        _ = try SavedReports.create(receipt, in: dir, name: "upload-receipt.json")
    } catch { out.errors.append("The upload receipt could not be saved; collected files remain locally.") }
    return out
}

/// The driver part of Send logs' collection (driver state, this boot's kernel and plugin lines, WindowServer crashes),
/// run as the logged-in user with no password prompt: the same collector scripts in their "driver" scope
/// (nullmoth-log-capture.sh, nullmoth-setup.sh --collect-logs), the same import. Returns the collector's warnings;
/// the files land in dir.
func collectDriverLogs(into dir: URL) -> [String] {
    guard let script = Bundle.main.resourceURL?.appendingPathComponent("nullmoth-log-capture.sh").path else { return ["the collector script is missing from the app"] }
    let run = Privileged.run(Privileged.bundleScript(script, [], env: "NULLMOTH_COLLECT_SCOPE=driver "), timeout: 7 * 60, admin: false)
    var warnings: [String] = []
    do { warnings += try SavedReports.importCollection(run.output, to: dir) }
    catch { warnings.append("Driver log collection was incomplete: \(error.localizedDescription)") }
    if let error = run.error { warnings.append(redact(error)) }
    return warnings
}

func writeReport(_ crashes: [URL], to dst: URL) -> Bool {
    (try? makeReport(crashes).write(to: dst, atomically: true, encoding: .utf8)) != nil
}

final class App: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKUIDelegate, URLSessionDownloadDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var webLock: WebLock?
    var table: [String: Any] = [:]
    var seenUsb: [String: Set<String>] = [:]
    var usbTimer: Timer?
    var usbGeneration = 0

    func applicationDidFinishLaunching(_ n: Notification) {
        let res = Bundle.main.resourceURL!
        if let d = try? Data(contentsOf: res.appendingPathComponent("nvidia_gsp_ids.json")),
           let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] { table = j }
        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(self, name: "nm")
        web = WKWebView(frame: .zero, configuration: cfg)
        web.uiDelegate = self
        webLock = WebLock(root: res); web.navigationDelegate = webLock   // only the bundled pages, see WebLock
        // The web view keeps its own background on. With it off, the window showed only the animated sky layers on
        // the NVIDIA driver (#646, RTX 2080, 3.0): a see-through web view's base layer was never put on screen, while
        // the same page in an opaque web view drew completely. The page paints its own background, so nothing
        // visible depends on the web view being see-through.
        // The page draws its own striped title bar under a transparent one, so the window's close, minimise and zoom
        // buttons sit on it; the strip below keeps the window draggable, since the web view takes every click.
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1100, height: 760),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "1401"; window.titlebarAppearsTransparent = true; window.titleVisibility = .hidden
        window.minSize = NSSize(width: 960, height: 620)
        window.backgroundColor = .black
        window.contentView = TitleBar.container(web: web, size: window.contentRect(forFrameRect: window.frame).size)
        window.center()
        window.makeKeyAndOrderFront(nil)
        web.loadFileURL(res.appendingPathComponent("index.html"), allowingReadAccessTo: res)
        NSApp.activate(ignoringOtherApps: true)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }

    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    func send(_ event: String, _ data: Any) {
        var payload = data
        let state = (data as? [String: Any])?["state"] as? String
        if (["dl", "upd"].contains(event) && ["start", "error"].contains(state ?? "")) || event == "usbErr" {
            do {
                let directory = try SavedReports.session(in: logs.appendingPathComponent("Reports"))
                let record: [String: Any] = ["event": event, "data": data,
                    "app_version": Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "unavailable",
                    "helper_version": Package.version, "helper_sha256": Package.sha256,
                    "os_version": ProcessInfo.processInfo.operatingSystemVersionString,
                    "time": ISO8601DateFormatter().string(from: Date())]
                _ = try SavedReports.create(Data(redact(json(record)).utf8), in: directory, name: "setup-" + event + ".txt")
            } catch {
                let warning = "The local operation report could not be saved: \(error.localizedDescription)"
                if var fields = data as? [String: Any] {
                    fields["why"] = ((fields["why"] as? String).map { $0 + " " } ?? "") + warning
                    payload = fields
                } else { payload = "\(data) \(warning)" }
            }
        }
        guard let j = try? JSONSerialization.data(withJSONObject: ["event": event, "data": payload]),
              let s = String(data: j, encoding: .utf8) else { return }
        DispatchQueue.main.async { self.web.evaluateJavaScript("NM.on(\(s))") }
    }

    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard webLock?.trusted(m) == true, let b = m.body as? [String: Any], let act = b["act"] as? String else { return }
        switch act {
        case "scan": DispatchQueue.global().async { self.send("scan", self.scan()) }
        case "download": download()
        case "checkUpdate": checkUpdate()
        case "updateDriver": updateDriver(efi: b["efi"] as? String ?? "auto")
        case "updateApp": updateApp()
        case "run":
            guard let mode = AppActions.directRunMode(b["mode"]) else { return }
            // install and dry runs use the package this app chose itself, never a path from the page (remove needs none)
            if mode == "remove" { run(mode: mode, pkg: "", efi: b["efi"] as? String ?? "auto", extra: []) }
            else if let pkg = rootPackage() { run(mode: mode, pkg: pkg.path, efi: b["efi"] as? String ?? "auto", extra: [], expectedSha: pkg.sha) }
            else { send("run", ["state": "end", "mode": mode, "ok": false, "why": "The checked driver package was not found, or it does not match this app's pinned SHA-256: download it again."]) }
        case "restart": NSAppleScript(source: "tell application \"System Events\" to restart")?.executeAndReturnError(nil)
        case "privacy": NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Security")!)
        case "logs": try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true); NSWorkspace.shared.open(logs)
        case "open": if let u = b["url"] as? String, let url = URL(string: u), url.scheme == "https" { NSWorkspace.shared.open(url) }
        case "usbStart": usbWatch(true)
        case "usbStop": usbWatch(false)
        case "usbWrite": usbWrite(b["sel"] as? [String: [String: Int]] ?? [:], efi: b["efi"] as? String ?? "auto")
        case "crashReport": crashReportFromWindow()
        case "sendLogs": sendLogs(sample: b["sample"] as? String ?? "")
        case "clearReports": clearReports()
        case "gpumap": mapGPU()   // "Map my GPU" (experimental, opt-in)
        case "tccGrant": tccGrant()
        case "mountEfi": DispatchQueue.global().async { self.send("efiMount", EfiCheck.mount()) }
        case "checkEfi": let efi = b["efi"] as? String ?? "auto"; DispatchQueue.global().async { self.send("efiCheck", EfiCheck.run(efi: efi)) }
        case "optionalDiagnostics": optionalDiagnostics()
        case "importDiagnosticReceipt": importDiagnosticReceipt()
        case "verbose": run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--verbose", (b["on"] as? Bool ?? false) ? "on" : "off"])
        case "backlight": run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto",
                              extra: ["--backlight", (b["on"] as? Bool ?? false) ? "on" : "off"])
        case "hidpi": run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto",
                          extra: ["--hidpi", (b["on"] as? Bool ?? false) ? "on" : "off"])
        // the opt-in AMD/Intel GPU driver (setup --gpu-test); --tool tells setup where the firmware list sits
        // a Mac with no NVIDIA card has no driver install behind it: the checked package rides along so setup can take
        // the AMD/Intel test driver from it (setup verifies the SHA-256 again on a root-owned copy)
        case "tester":
            let on = b["on"] as? Bool ?? false
            if let why = Tester.set(on: on) { send("tester", ["ok": false, "why": why]) }
            else { send("tester", ["ok": true, "on": on]) }
        // early updates: with "on" it is the switch; without, the page is asking where the switch stands
        case "early":
            if let on = b["on"] as? Bool { UpdateChannel.set(on: on) }
            send("early", ["on": UpdateChannel.isOn])
        // Intel Xe graphics through WhateverXe (setup --xe): setup downloads WhateverXe and its author's parts itself
        case "xe": run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--xe", (b["on"] as? Bool ?? false) ? "on" : "off"])
        // AMD RDNA 4 (RX 9070 family) through AMDRadeonRDNA4 (setup --rdna4): setup downloads its author's release itself
        case "rdna4": run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--rdna4", (b["on"] as? Bool ?? false) ? "on" : "off"])
        // macOS's code-signing checks back on, or off again (setup --code-signing on|off); setup checks the proof itself
        case "codesign": run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--code-signing", (b["on"] as? Bool ?? false) ? "on" : "off"])
        // older cards Apple dropped: AMD GCN 1-3, NVIDIA Kepler, Maxwell/Pascal, Intel HD 4000-Iris Pro 6200 (setup --gpukit kit:on|off)
        case "gpukit":
            guard let kit = b["kit"] as? String, ["amdgcn", "kepler", "legacyrm", "inteligpu"].contains(kit) else {
                send("run", ["state": "end", "mode": "verbose", "ok": false, "why": "That driver kit is not known; nothing was changed."]); break }
            run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--gpukit", kit + ":" + ((b["on"] as? Bool ?? false) ? "on" : "off")])
        // hybrid laptops: the Intel panel driver (NMIntelFB) and the nmhybrid boot argument (setup --hybrid off|copy|import).
        // The checked driver package rides along so setup can take the kext from it (it verifies the SHA-256 again).
        // the user's own OpenCore config.plist, for a Mac whose startup partition cannot be confirmed (setup --config)
        case "pickconfig":
            let panel = NSOpenPanel()
            panel.title = "Choose the OpenCore config.plist this Mac starts from"
            panel.canChooseFiles = true; panel.canChooseDirectories = false; panel.allowsMultipleSelection = false
            if panel.runModal() == .OK, let u = panel.url, ConfigChoice.path(u.path) != nil { send("configPicked", ["path": u.path]) }
        case "autologinoff": run(mode: "verbose", pkg: "", efi: "auto", extra: ["--autologin-off"])
        case "hybrid":
            let level = b["level"] as? String ?? "off", efi = b["efi"] as? String ?? "auto"
            guard ["off", "copy", "import"].contains(level) else { break }
            if level == "off" { run(mode: "verbose", pkg: "", efi: efi, extra: ["--hybrid", "off"]); break }
            guard let pkg = rootPackage() else {
                send("run", ["state": "end", "mode": "verbose", "ok": false, "why": "Hybrid laptop mode needs the checked driver package: download it first."]); break }
            run(mode: "verbose", pkg: "", efi: efi, extra: ["--hybrid", level, "--pkg", pkg.path, "--sha", pkg.sha])
        // Ryzen laptops: the power-limit profile (setup --ryzen-power on|off); the checked driver package rides along so setup can
        // take the NMSMN kext and the RyzenAdj build from it (it verifies the SHA-256 again). Off needs no package.
        // GPU boost (setup --gpu-boost on|off|remove): on takes the daemon from the checked package; status is read here, no password
        // Experimental features (setup --experimental <ids>): the page sends the whole list that should be on; unknown ids refuse it
        case "experimental":
            guard let list = Experimental.argument(b["items"]) else {
                send("run", ["state": "end", "mode": "verbose", "ok": false, "why": "That list of experimental features was not accepted; nothing was changed."]); break }
            run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--experimental", list])
        case "gpuboost":
            let op = b["op"] as? String ?? "status"
            if op == "status" { send("boostStatus", ["text": GPUBoost.describe(installed: GPUBoost.installed(), setting: GPUBoost.setting(), trusted: GPUBoost.installedProgram().map { GPUBoost.trusted($0) } ?? true)]); break }
            guard ["on", "off", "remove"].contains(op) else { break }
            if op != "on" { run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--gpu-boost", op]); break }
            guard let pkg = rootPackage() else {
                send("run", ["state": "end", "mode": "verbose", "ok": false, "why": "GPU boost needs the checked driver package: download it first."]); break }
            run(mode: "verbose", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--gpu-boost", "on", "--pkg", pkg.path, "--sha", pkg.sha])
        case "ryzenpower":
            let efi = b["efi"] as? String ?? "auto"
            if b["status"] as? Bool ?? false { run(mode: "verbose", pkg: "", efi: efi, extra: ["--ryzen-power", "status"]); break }
            guard b["on"] as? Bool ?? false else { run(mode: "verbose", pkg: "", efi: efi, extra: ["--ryzen-power", "off"]); break }
            // the four limits from the page, checked here as well as in setup; setup only ever installs the pinned RyzenAdj build the package carries
            let n = { (k: String) in (b[k] as? NSNumber)?.intValue ?? -1 }
            let lim = RyzenPower.limits(stapm: n("stapm"), slow: n("slow"), fast: n("fast"), temp: n("temp"))
            guard let limits = lim.limits else {
                send("run", ["state": "end", "mode": "verbose", "ok": false, "why": lim.why ?? "The limits were not accepted."]); break }
            guard let pkg = rootPackage() else {
                send("run", ["state": "end", "mode": "verbose", "ok": false, "why": "The Ryzen power profile needs the checked driver package: download it first."]); break }
            run(mode: "verbose", pkg: "", efi: efi, extra: ["--ryzen-power", "on", "--ryzen-limits", limits, "--pkg", pkg.path, "--sha", pkg.sha])
        case "settings": if !SettingsPanel.show() { send("run", ["state": "end", "mode": "verbose", "ok": false, "why": "The settings list is missing from this copy of the app."]) }
        case "gputest":
            let on = b["on"] as? Bool ?? false, efi = b["efi"] as? String ?? "auto"
            let extra = ["--gpu-test", on ? "on" : "off", "--tool", Bundle.main.resourceURL!.appendingPathComponent("NullMothSafe.efi").path]
            guard on else { run(mode: "verbose", pkg: "", efi: efi, extra: extra); break }
            // turning it on takes the AMD/Intel driver's own package (downloaded once, checked against its pin)
            DispatchQueue.global().async {
                guard let path = self.gpuPackage() else { return }
                DispatchQueue.main.async { self.run(mode: "verbose", pkg: "", efi: efi, extra: extra + ["--pkg", path, "--sha", self.gpuPackageSha]) }
            }
        // macOS 15 -> 26: setup's one-button path ("--update prepare" with the package) installs or updates the driver,
        // then parks it and sets the installer's small BAR; "--update cancel" puts it all back before the update
        case "osupdate":
            if b["cancel"] as? Bool ?? false {
                run(mode: "tahoecancel", pkg: "", efi: b["efi"] as? String ?? "auto", extra: ["--update", "cancel"])
            } else if let pkg = rootPackage() {
                run(mode: "tahoe", pkg: pkg.path, efi: b["efi"] as? String ?? "auto", extra: ["--update", "prepare"], expectedSha: pkg.sha)
            } else {
                send("run", ["state": "end", "mode": "tahoe", "ok": false, "why": "The checked driver package was not found, or it does not match this app's pinned SHA-256: download it again."])
            }
        // ARM apps (opt-in): translating Apple silicon apps for this Mac (ArmApps.swift)
        case "arm": armAction(b)
        // Game Mode: our own, on while a game is in front and full screen (GameMode.swift)
        case "gm": gmAction(b)
        case "swupdate": NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.Software-Update-Settings.extension")!)
        default: break
        }
    }

    func scan() -> [String: Any] { App.scanMac(table) }
    static func loadedDriverComponentCount(_ listing: String) -> Int {
        let expected: Set<String> = ["com.nullmoth.NVRM", "com.nullmoth.NVRMFB", "com.nullmoth.NVAccel", "com.nullmoth.NVRMAGDC"]
        let words = Set(listing.split(whereSeparator: { $0.isWhitespace }).map(String.init))
        return expected.intersection(words).count
    }
    // the Intel GPUs WhateverXe 0.8.7 selects a backend for (its docs/device-selection.md); setup checks the same list
    static let xeIds: Set<String> = ["9A40", "9A49", "9A59", "9A60", "9A68", "9A70", "9A78", "9AC0", "9AC9", "9AD9", "9AF8", "46D0", "46D1", "46D2",
        "46D3", "46D4", "4626", "4628", "462A", "46A0", "46A1", "46A2", "46A3", "46A6", "46A8", "46AA", "46B0", "46B1",
        "46B2", "46B3", "46C0", "46C1", "46C2", "46C3", "A720", "A7A0", "A7A8", "A7AA", "A7AB", "A721", "A7A1", "A7A9",
        "A7AC", "A7AD", "4680", "4682", "4688", "468A", "468B", "4690", "4692", "4693", "A780", "A781", "A782", "A783",
        "A788", "A789", "A78A", "A78B"]
    /// The older-card kit (setup --gpukit; driver repo package/<kit>) for a GPU, or "": the same ranges as each kit's installer.
    static func gpuKit(vendor: String, device: String) -> String {
        guard let d = Int(device, radix: 16) else { return "" }
        func r(_ lo: Int, _ hi: Int) -> Bool { d >= lo && d <= hi }
        switch vendor {
        case "1002": return r(0x6780, 0x67BF) || r(0x6800, 0x683F) || r(0x6600, 0x666F) || r(0x6920, 0x693F) || r(0x7300, 0x730F) ? "amdgcn" : ""
        case "10DE": return r(0x0FC0, 0x103F) || r(0x1180, 0x11FF) || r(0x1280, 0x12FF) ? "kepler" : r(0x1340, 0x1D7F) ? "legacyrm" : ""
        case "8086": return intelLegacyIds.contains(device) ? "inteligpu" : ""
        default: return ""
        }
    }
    /// The ids Apple's macOS 12 HD 4000, HD 5000 (Haswell) and Broadwell accelerators match (package/inteligpu installs those).
    static let intelLegacyIds: Set<String> = ["0152", "0156", "0162", "0166", "0412", "0A26", "0A2E", "0D22", "0D26", "0BD1", "0BD2",
        "0BD3", "1602", "1606", "160A", "160B", "160D", "160E", "1612", "1616", "161A", "161B", "161D", "161E", "1622", "1626", "162A",
        "162B", "162D", "162E", "1632", "1636", "163A", "163B", "163D", "163E"]
    static func scanMac(_ table: [String: Any]) -> [String: Any] {
        let ids = table["ids"] as? [String: String] ?? [:], tested = table["tested"] as? [String] ?? []
        let gpus: [[String: Any]] = pciDisplays().map { g in
            let nv = g["vendor"] as? String == "10DE", dev = g["device"] as? String ?? ""
            var r = g
            r["name"] = nv ? (ids[dev] ?? "NVIDIA \(dev)") : ((g["model"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "\(g["vendor"]!):\(dev)")
            r["supported"] = nv && ids[dev] != nil; r["tested"] = nv && tested.contains(dev)
            r["xe"] = g["vendor"] as? String == "8086" && App.xeIds.contains(dev.uppercased())
            r["rdna4"] = g["vendor"] as? String == "1002" && ["7550", "7551", "7590"].contains(dev.uppercased())   // 7590: RX 9060, experimental
            r["gpukit"] = App.gpuKit(vendor: g["vendor"] as? String ?? "", device: dev.uppercased())   // the older-card kit for it (setup --gpukit)
            return r
        }
        let os = ProcessInfo.processInfo.operatingSystemVersion
        let oc = sh("/usr/sbin/nvram", ["4D1FDA02-38C7-4A6A-9CC6-4BCCA8B30102:opencore-version"])
            .split(separator: "\t").dropFirst().first.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) } ?? ""
        let shown = sh("/usr/bin/kmutil", ["showloaded", "--list-only"])
        let kexts = loadedDriverComponentCount(shown)
        // WhateverXe's state for the page's first-start banner: the loaded version, and whether its graphics package (the second
        // step, which gives Metal) is installed; pkgutil only runs when WhateverXe is loaded
        let xeLoaded: String = shown.split(separator: "\n").lazy.compactMap { l -> String? in
            guard let a = l.range(of: "org.b00t0x.WhateverXe ("), let b = l[a.upperBound...].firstIndex(of: ")") else { return nil }
            return String(l[a.upperBound..<b]) }.first ?? ""
        let xePkg = !xeLoaded.isEmpty && sh("/usr/sbin/pkgutil", ["--pkgs"]).split(separator: "\n").contains { $0.hasPrefix("org.b00t0x.WhateverXe.") }
        // itlwm (not AirportItlwm) joins Wi-Fi through its HeliPort app, never the menu bar: 322 of 1,559 Macs that
        // reached the desktop (10-23 to 10-27) loaded it and reported "no Wi-Fi interface".
        let itlwmNeedsHeliPort = shown.contains("com.zxystd.itlwm ") && !shown.contains("com.zxystd.AirportItlwm")
            && !FileManager.default.fileExists(atPath: "/Applications/HeliPort.app")
        let fm = FileManager.default
        let files = fm.fileExists(atPath: "/Library/GPUBundles/NVMTLDriver.bundle") && fm.fileExists(atPath: "/Library/Extensions/NVRM.kext")
        // the older-card kits already turned on (setup --gpukit writes gpukit-<kit>-efi once its kit is in and its EFI set)
        let gpukitsOn = ["amdgcn", "kepler", "legacyrm", "inteligpu"].filter { fm.fileExists(atPath: "/Library/NullMoth/gpukit-\($0)-efi") || fm.fileExists(atPath: "/Library/NullMoth/gpukit-\($0)-efi.pending") }
        // Code signing (setup --code-signing): NMTrust reports through sysctl whether it is in place in the running kernel,
        // has the installer's file list and has let the driver's files through. "ready" = that proof is there while the
        // boot arguments that switch macOS's code-signing checks off are still set, and nothing else on this Mac needs
        // them off (the same conditions setup checks again as root). "on" = the user switched it on and it is running.
        let nmt = ["routed", "hashes", "allowed"].map { Int(sh("/usr/sbin/sysctl", ["-n", "debug.nmtrust_\($0)"]).trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0 }
        let bootArgs = " " + sh("/usr/sbin/sysctl", ["-n", "kern.bootargs"]).trimmingCharacters(in: .whitespacesAndNewlines) + " "
        let amfiOff = bootArgs.contains(" amfi_get_out_of_my_way=0x1 ") || bootArgs.contains(" amfi=0x80 ")
        // another macOS on this Mac with the driver starts from the same OpenCore (setup refuses beside it too)
        // /Volumes always holds a link to the running system (its volume's name -> /): that one is this macOS
        let otherMacOS = ((try? fm.contentsOfDirectory(atPath: "/Volumes")) ?? []).contains {
            (try? fm.destinationOfSymbolicLink(atPath: "/Volumes/\($0)")) == nil && fm.fileExists(atPath: "/Volumes/\($0)/Library/Extensions/NVRM.kext") }
        let otherGpu = !gpukitsOn.isEmpty || fm.fileExists(atPath: "/Library/NullMoth/xe-state") || fm.fileExists(atPath: "/Library/NullMoth/rdna4-state")
            || fm.fileExists(atPath: "/Library/Extensions/NMXGPU.kext") || otherMacOS
        let csRecord = fm.fileExists(atPath: "/Library/NullMoth/codesign")
        let codesign: [String: Any] = ["ready": os.majorVersion == 26 && files && nmt[0] == 2 && nmt[1] >= 1 && nmt[2] >= 1 && amfiOff && !otherGpu && !csRecord,
                                       "on": csRecord && !amfiOff && nmt[0] == 2, "pending": csRecord && amfiOff,
                                       "broken": csRecord && !amfiOff && nmt[0] != 2, "listed": nmt[1]]
        var arch = "x86_64"
        #if arch(arm64)
        arch = "arm64"
        #endif
        let safe = sh("/usr/sbin/nvram", ["boot-args"]).split(whereSeparator: { $0 == " " || $0 == "\t" || $0 == "\n" }).contains("-nvoff")
        let metal = metalDevices()
        // Why no NVIDIA card shows up, when that is the case. Users on hybrid laptops copy -wegnoegpu / -wegonogpu from
        // laptop guides (it hides every discrete GPU, NVIDIA included), and a disable-gpu property or a dGPU-off SSDT
        // does the same: the card is then on the bus with another class code, or not on the bus at all.
        let hiding = sysctl("kern.bootargs").split(separator: " ").map(String.init)
            .filter { ["-wegnoegpu", "-wegonogpu", "-nvoff", "-wegnoigpu"].contains($0) }
        let hiddenNvidia = services("IOPCIDevice").compactMap { s -> String? in
            defer { IOObjectRelease(s) }
            guard u32(s, "vendor-id").map({ $0 & 0xffff }) == 0x10DE, let cls = u32(s, "class-code"), cls >> 16 != 0x03,
                  cls >> 16 != 0x04, let d = u32(s, "device-id") else { return nil }
            return String(format: "10DE:%04X", d & 0xffff)
        }
        return ["macos": "\(os.majorVersion).\(os.minorVersion).\(os.patchVersion)", "major": os.majorVersion, "minor": os.minorVersion, "arch": arch,
                "gpus": gpus, "opencore": oc, "kexts": kexts, "xeLoaded": xeLoaded, "xePkg": xePkg, "gpukitsOn": gpukitsOn, "codesign": codesign, "files": files, "metal": metal.names, "metalSource": metal.source,
                "packages": findPackages(), "version": Package.version, "installedDriverVersion": recordedDriverVersion(), "vmdOrRaid": App.hasVmdOrRaid(), "experimentalOn": Experimental.on(record: (try? String(contentsOfFile: "/Library/NullMoth/experimental", encoding: .utf8)) ?? ""), "autologinByApp": FileManager.default.fileExists(atPath: "/private/var/db/.nullmoth-autologin"), "driverOsMajor": recordedDriverOsMajor().map { $0 as Any } ?? NSNull(), "safemode": safe,
                "record": fm.fileExists(atPath: "/Library/NullMoth/state"), "crashes": driverCrashes().map(\.lastPathComponent),
                "translated": sysctl("sysctl.proc_translated") == "1", "gpuHiding": hiding, "hiddenNvidia": hiddenNvidia,
                "hwModel": sysctl("hw.model"), "itlwmNeedsHeliPort": itlwmNeedsHeliPort,
                // A Mac Pro (2019) started by Apple's firmware: no OpenCore, and setup puts the driver's boot-args in its
                // NVRAM instead (the same three checks setup makes: no OpenCore, MacPro7,1, Apple's T2 chip).
                "nativeMacPro": oc.isEmpty && sysctl("hw.model") == "MacPro7,1"
                    && sh("/usr/sbin/system_profiler", ["SPiBridgeDataType"]).contains("Apple T2"),
                "profile": { var p = machineProfile(gpus); p["rules"] = Profile.select(rules(), p).ids; return p }()]
    }

    /// Metal device names, listed by nullmoth-metal-devices: this app runs with library validation, which refuses the
    /// ad-hoc signed NVIDIA Metal plugin, so a list taken in this process would leave the card out and the window would
    /// say the driver is not running. Bounded at 10 s. If the helper cannot run, the in-process list is used and
    /// "metalSource" says so in the report.
    static func metalDevices() -> (names: [String], source: String) {
        let p = Process()
        p.executableURL = Bundle.main.resourceURL!.appendingPathComponent("nullmoth-metal-devices")
        let o = Pipe(); p.standardOutput = o; p.standardError = Pipe()
        let done = DispatchSemaphore(value: 0)
        p.terminationHandler = { _ in done.signal() }
        var out = Data()
        let reader = DispatchQueue.global(qos: .userInitiated)
        let read = DispatchGroup()
        do { try p.run() } catch { return (MTLCopyAllDevices().map { $0.name }, "in-process (helper did not start)") }
        reader.async(group: read) { out = o.fileHandleForReading.readDataToEndOfFile() }
        if done.wait(timeout: .now() + 10) == .timedOut {
            p.terminate()
            return (MTLCopyAllDevices().map { $0.name }, "in-process (helper timed out)")
        }
        _ = read.wait(timeout: .now() + 2)
        guard p.terminationStatus == 0 else {
            return (MTLCopyAllDevices().map { $0.name }, "in-process (helper exited \(p.terminationStatus))")
        }
        let names = String(decoding: out, as: UTF8.self).split(separator: "\n").map(String.init).filter { !$0.isEmpty }
        return (names, "helper")
    }

    /// Runs a bundled tool with a time limit; the output and whether it was killed for running too long.
    static func runBounded(_ exe: URL, _ args: [String], seconds: Double) -> (status: Int32, out: Data, timedOut: Bool) {
        let p = Process(); p.executableURL = exe; p.arguments = args
        let o = Pipe(); p.standardOutput = o; p.standardError = Pipe()
        let done = DispatchSemaphore(value: 0); p.terminationHandler = { _ in done.signal() }
        var out = Data(); let read = DispatchGroup()
        do { try p.run() } catch { return (-1, Data(), false) }
        DispatchQueue.global(qos: .userInitiated).async(group: read) { out = o.fileHandleForReading.readDataToEndOfFile() }
        if done.wait(timeout: .now() + seconds) == .timedOut { p.terminate(); _ = read.wait(timeout: .now() + 2); return (-2, out, true) }
        _ = read.wait(timeout: .now() + 2)
        return (p.terminationStatus, out, false)
    }

    /// "Map my GPU" (experimental, opt-in): the measurements made by hand on the developer's RTX 5060, run on this Mac's
    /// GPU so the next driver can be tuned for it. Each test is its own nullmoth-gpumap process with a time limit; nothing
    /// on the Mac is changed. The result is saved as gpu-map-<time>.json in the log folder, and Send logs (which asks
    /// first) uploads it with the logs.
    /// "Let an app use the microphone and camera": the user picks the app, nullmoth-tcc-grant asks tccd for the grant.
    func tccGrant() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.applicationBundle]
        panel.directoryURL = URL(fileURLWithPath: "/Applications")
        panel.prompt = "Allow"
        panel.message = "Pick the app that should use the microphone, camera and screen recording"
        guard panel.runModal() == .OK, let app = panel.url else { send("tccStatus", ["text": ""]); return }
        DispatchQueue.global(qos: .userInitiated).async {
            let r = App.runBounded(Bundle.main.resourceURL!.appendingPathComponent("nullmoth-tcc-grant"), [app.path], seconds: 20)
            let j = (try? JSONSerialization.jsonObject(with: r.out) as? [String: Any]) ?? [:]
            let name = app.deletingPathExtension().lastPathComponent
            let text: String
            if j["ok"] as? Bool == true {
                let failed = (j["failed"] as? [String] ?? []).map { $0.replacingOccurrences(of: "kTCCService", with: "") }
                text = "\(name) may now use the microphone and camera" + (failed.isEmpty ? " and record the screen." : " (not: \(failed.joined(separator: ", "))).")
                    + " Quit and reopen \(name) if it is running."
            } else {
                // With code signing on, macOS stops this helper (it claims a permission only Apple's programs may have) and
                // asks for the microphone, camera and screen recording itself, as on any Mac: nothing needs granting here.
                let args = " " + sh("/usr/sbin/sysctl", ["-n", "kern.bootargs"]).trimmingCharacters(in: .whitespacesAndNewlines) + " "
                let amfiOn = !args.contains(" amfi_get_out_of_my_way=0x1 ") && !args.contains(" amfi=0x80 ")
                text = (j["why"] == nil && !r.timedOut && amfiOn)
                    ? "Not needed on this Mac: code signing is on, so macOS asks for the microphone, camera and screen recording itself when \(name) wants them."
                    : "Could not allow \(name): \(j["why"] as? String ?? (r.timedOut ? "the helper did not answer" : "macOS refused the change"))."
            }
            DispatchQueue.main.async { self.send("tccStatus", ["text": text, "ok": j["ok"] as? Bool ?? false]) }
        }
    }

    func mapGPU() {
        DispatchQueue.global(qos: .userInitiated).async {
            let res = Bundle.main.resourceURL!
            var map: [String: Any] = ["kind": "gpu-map", "version": 1,
                                      "app": Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?",
                                      "driver": App.recordedDriverVersion(), "macos": ProcessInfo.processInfo.operatingSystemVersionString,
                                      "date": ISO8601DateFormatter().string(from: Date())]
            let tests = ["identity", "correct", "bench", "corpus"]
            for (i, t) in tests.enumerated() {
                DispatchQueue.main.async { self.send("gpumapStatus", ["text": "Measuring (\(i + 1) of \(tests.count + 1)): \(t)..."]) }
                let r = App.runBounded(res.appendingPathComponent("nullmoth-gpumap"), [t], seconds: 90)
                var entry: [String: Any] = ["exit": Int(r.status), "timedOut": r.timedOut]
                if let j = try? JSONSerialization.jsonObject(with: r.out) as? [String: Any] { entry["result"] = j }
                else { entry["raw"] = String(decoding: r.out.prefix(2000), as: UTF8.self) }
                map[t] = entry
            }
            DispatchQueue.main.async { self.send("gpumapStatus", ["text": "Measuring (5 of 5): displays and driver state..."]) }
            let sp = App.runBounded(URL(fileURLWithPath: "/usr/sbin/system_profiler"), ["SPDisplaysDataType", "-json", "-detailLevel", "mini"], seconds: 60)
            if let j = try? JSONSerialization.jsonObject(with: sp.out) { map["displays"] = j }
            let sc = App.runBounded(URL(fileURLWithPath: "/usr/sbin/sysctl"), ["debug"], seconds: 10)
            map["driverCounters"] = String(decoding: sc.out, as: UTF8.self).split(separator: "\n")
                .filter { $0.hasPrefix("debug.nvaccel") || $0.hasPrefix("debug.nvrm") || $0.hasPrefix("debug.nmx") }.map(String.init)
            map["pci"] = App.scanMac(self.table)["gpus"] ?? []
            let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
            let file = logs.appendingPathComponent("gpu-map-\(stamp).json")
            var ok = false
            if let d = try? JSONSerialization.data(withJSONObject: map, options: [.prettyPrinted, .sortedKeys]) {
                try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
                ok = (try? d.write(to: file, options: .atomic)) != nil
            }
            DispatchQueue.main.async {
                self.send("gpumapStatus", ["text": ok ? "Done. Saved \(file.lastPathComponent); Send logs uploads it." : "Could not save the result.", "done": true])
                if ok { self.sendLogs() }
            }
        }
    }

    static func rules() -> [String: Any] {
        guard let d = try? Data(contentsOf: Bundle.main.resourceURL!.appendingPathComponent("nullmoth-rules.json")),
              let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { return [:] }
        return j
    }
    /// Live properties select per-system rules. Attached Windows profiles are
    /// diagnostic evidence until their identity is bound to this boot configuration.
    static func machineProfile(_ gpus: [[String: Any]]) -> [String: Any] {
        var p: [String: Any] = [:]
        if let nv = gpus.first(where: { $0["vendor"] as? String == "10DE" }), let dev = nv["device"] as? String {
            p["gpu_id"] = dev.uppercased(); p["arch"] = Profile.arch(dev)
        }
        let vendor = sysctl("machdep.cpu.vendor")
        p["cpu_vendor"] = vendor.contains("AMD") ? "amd" : vendor.contains("Intel") ? "intel" : vendor
        p["cpu"] = sysctl("machdep.cpu.brand_string")
        let bat = IOServiceGetMatchingService(kIOMainPortDefault, IOServiceMatching("AppleSmartBattery"))
        var installed: Bool? = nil
        if bat != 0 {
            if let value = prop(bat, "BatteryInstalled") as? NSNumber, CFGetTypeID(value) == CFBooleanGetTypeID() {
                installed = value.boolValue
            }
            IOObjectRelease(bat)
        }
        Profile.attachChassisEvidence(servicePresent: bat != 0, batteryInstalled: installed, to: &p)
        p["egpu"] = Profile.nvidiaBehindThunderbolt()
        p["macos_major"] = ProcessInfo.processInfo.operatingSystemVersion.majorVersion
        p["gpu_candidates"] = gpus
        p["gpu_rule_selection"] = gpus.filter { $0["vendor"] as? String == "10DE" }.count > 1 ? "first_registry_device_multiple_present" : "single_registry_device"
        var windowsProfiles: [[String: Any]] = []
        for v in ((try? FileManager.default.contentsOfDirectory(atPath: "/Volumes")) ?? []).sorted() {
            if let d = try? Data(contentsOf: URL(fileURLWithPath: "/Volumes/\(v)/NullMoth/system-profile.json")),
               let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] {
                windowsProfiles.append(j)
            }
        }
        Profile.attachWindowsDiagnostics(windowsProfiles, to: &p)
        return p
    }

    static func findPackages() -> [[String: String]] {
        let fm = FileManager.default
        var c = ((try? fm.contentsOfDirectory(atPath: "/Volumes")) ?? []).map { URL(fileURLWithPath: "/Volumes/\($0)/NullMoth/\(Package.name)") }
        c.append(fm.urls(for: .downloadsDirectory, in: .userDomainMask)[0].appendingPathComponent(Package.name))
        c.append(support.appendingPathComponent(Package.name))
        return c.filter { fm.fileExists(atPath: $0.path) }.map { u in
            ["path": u.path, "where": u.path.hasPrefix("/Volumes/") ? "the 1401 stick or disk image" : u.path.contains("/Downloads/") ? "Downloads" : "an earlier download",
             "ok": sha256(u) == Package.sha256 ? "yes" : "no"]
        }
    }

    // "Update driver": the newest driver release, not the version this app was built with. The package is checked against
    // the SHA256SUMS.txt published in the same release and installed by the normal install path (backup, OpenCore checks).
    struct DownloadPlan {
        let name: String
        let sha: String
        let efi: String?
        // A package from the newest release must also carry a NullMoth signature (Ed25519, release key compiled in):
        // its SHA-256 comes from SHA256SUMS.txt in that same release, so whoever can replace the release's files could
        // replace both, and the package runs as root. The package this app was built with is pinned by its compiled-in
        // SHA-256 instead (fromRelease false).
        var fromRelease = false
        var sig: String? = nil
        // the site's copy of the same file, tried once if GitHub refuses or drops the download
        var mirror: URL? = nil
    }
    var pendingDownload: (id: Int, plan: DownloadPlan)? = nil
    var runningSetup = false
    lazy var downloadSession = URLSession(configuration: .default, delegate: self, delegateQueue: .main)
    var latest: (version: String, name: String, url: URL, sha: String, sig: String?)? = nil
    var latestApp: (version: String, name: String, url: URL, sha: String, sig: URL?)? = nil
    static func releaseAppVersion(_ name: String) -> String? {
        guard let match = name.range(of: #"^1401-Mac-([0-9]+\.[0-9]+(?:\.[0-9]+)?)\.zip$"#, options: .regularExpression) else { return nil }
        return String(name[match].dropFirst("1401-Mac-".count).dropLast(".zip".count))
    }
    var appVersion: String { Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0" }
    static func releaseDriverVersion(_ name: String) -> String? {
        guard let match = name.range(of: #"^nullmoth-nvidia-([0-9]+\.[0-9]+(?:\.[0-9]+)?)\.tar\.gz$"#, options: .regularExpression) else { return nil }
        return String(name[match].dropFirst("nullmoth-nvidia-".count).dropLast(".tar.gz".count))
    }
    static func versionKey(_ v: String) -> [Int] { v.split(separator: ".").map { Int($0) ?? 0 } }
    static func newer(_ a: String, than b: String) -> Bool {
        let x = versionKey(a), y = versionKey(b)
        for i in 0..<max(x.count, y.count) { let p = i < x.count ? x[i] : 0, q = i < y.count ? y[i] : 0; if p != q { return p > q } }
        return false
    }
    static func recordedDriverVersion() -> String {
        let rec = (try? String(contentsOfFile: "/Library/NullMoth/driver-version", encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !rec.isEmpty { return rec }
        // A driver installed without leaving the record (put on from the 1401 stick, or older than the record) showed no
        // version, and Check for updates then offered the update every time (Discord 10-26). Every package since 2.1
        // stamps its version into NVRM.kext, so that is the fallback; an unstamped kext (0.1) stays unknown.
        let plist = NSDictionary(contentsOfFile: "/Library/Extensions/NVRM.kext/Contents/Info.plist")
        let v = plist?["CFBundleShortVersionString"] as? String ?? ""
        return v.range(of: #"^[0-9]+\.[0-9]+\.[0-9]+$"#, options: .regularExpression) != nil ? v : ""
    }
    /// The macOS major the driver was last set up for (written by setup), or nil when there is no record.
    static func recordedDriverOsMajor() -> Int? {
        guard let s = try? String(contentsOfFile: "/Library/NullMoth/os-major", encoding: .utf8) else { return nil }
        return Int(s.trimmingCharacters(in: .whitespacesAndNewlines))
    }
    func installedDriverVersion() -> String { App.recordedDriverVersion() }
    func checkUpdate() {
        // early updates first ask the site's channels file which pre-release (if any) is offered; everyone else, and
        // an early install whose channels file cannot be read, gets /releases/latest
        guard UpdateChannel.isOn else { return checkRelease(UpdateChannel.latestURL, early: false) }
        var crq = URLRequest(url: UpdateChannel.channelsURL); crq.timeoutInterval = 15
        timedSession(15).dataTask(with: crq) { data, resp, err in
            let doc = (err == nil && (resp as? HTTPURLResponse)?.statusCode == 200) ? data.flatMap { try? JSONSerialization.jsonObject(with: $0) } : nil
            self.checkRelease(UpdateChannel.releaseURL(early: true, channels: doc), early: true)
        }.resume()
    }
    func checkRelease(_ url: URL, early: Bool) {
        var rq = URLRequest(url: url); rq.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept"); rq.timeoutInterval = 30
        timedSession(30).dataTask(with: rq) { data, resp, err in
            let fail: (String) -> Void = { self.send("upd", ["state": "error", "why": $0]) }
            guard err == nil, (resp as? HTTPURLResponse)?.statusCode == 200, let data,
                  let payload = try? JSONSerialization.jsonObject(with: data),
                  let j = UpdateChannel.pick(payload, early: early),
                  j["assets"] is [[String: Any]] else {
                if let m = self.mirrorRelease() { return self.processRelease(m, early: early) }
                return fail("could not reach the release list (\(err?.localizedDescription ?? "HTTP \((resp as? HTTPURLResponse)?.statusCode ?? 0)"))") }
            self.processRelease(j, early: early)
        }.resume()
    }
    /// The release list when GitHub's API does not answer: the site's channels file names the stable version, and the
    /// site's copy of that release's SHA256SUMS.txt names its files. Each file keeps its GitHub address (and falls back to
    /// the mirror when downloaded); every file is still checked against SHA256SUMS.txt and the release signature, and a
    /// package older than the installed driver is still refused.
    func mirrorRelease() -> [String: Any]? {
        guard let cd = syncGet(UpdateChannel.channelsURL, timeout: 15),
              let doc = (try? JSONSerialization.jsonObject(with: cd)) as? [String: Any],
              let stable = doc["stable"] as? [String: Any], let v = stable["version"] as? String,
              v.range(of: #"^[0-9]+(\.[0-9]+)*$"#, options: .regularExpression) != nil,
              let sums = URL(string: mirrorBase + "v" + v + "/SHA256SUMS.txt"),
              let sd = syncGet(sums, timeout: 30), let txt = String(data: sd, encoding: .utf8) else { return nil }
        let base = "https://github.com/nullmoth/nvidia-macos-driver/releases/download/v\(v)/"
        var assets: [[String: Any]] = [["name": "SHA256SUMS.txt", "browser_download_url": base + "SHA256SUMS.txt"]]
        for l in txt.split(separator: "\n") {
            guard let n = l.split(whereSeparator: { $0 == " " || $0 == "\t" }).last.map(String.init), n != "SHA256SUMS.txt",
                  n.range(of: #"^[A-Za-z0-9][A-Za-z0-9._-]*$"#, options: .regularExpression) != nil else { continue }
            assets.append(["name": n, "browser_download_url": base + n])
        }
        return ["tag_name": "v\(v)", "prerelease": false, "assets": assets]
    }
    func processRelease(_ j: [String: Any], early: Bool) {
            let fail: (String) -> Void = { self.send("upd", ["state": "error", "why": $0]) }
            let assets = j["assets"] as? [[String: Any]] ?? []
            let prerelease = j["prerelease"] as? Bool ?? false
            var pkg: (String, String, URL)? = nil; var sums: URL? = nil; var appz: (String, String, URL)? = nil
            for a in assets {
                guard let n = a["name"] as? String, let u = (a["browser_download_url"] as? String).flatMap(URL.init(string:)), u.scheme == "https" else { continue }
                if n == "SHA256SUMS.txt" { sums = u }
                if let version = App.releaseAppVersion(n), appz == nil || App.newer(version, than: appz!.0) { appz = (version, n, u) }
                if let version = App.releaseDriverVersion(n), pkg == nil || App.newer(version, than: pkg!.0) {
                    pkg = (version, n, u)
                }
            }
            guard let pkg, let sums else { return fail("the latest release has no driver package or no SHA256SUMS.txt") }
            DispatchQueue.global(qos: .userInitiated).async {
                guard let sd = syncGetMirrored(sums, timeout: 30), let txt = String(data: sd, encoding: .utf8) else { return fail("could not read SHA256SUMS.txt") }
                let sha = txt.split(separator: "\n").compactMap { l -> String? in
                    let f = l.split(whereSeparator: { $0 == " " || $0 == "\t" }); return f.count >= 2 && f.last.map(String.init) == pkg.1 ? String(f[0]).lowercased() : nil }.first ?? ""
                guard sha.count == 64 else { return fail("SHA256SUMS.txt does not list \(pkg.1)") }
                let shaOf: (String) -> String = { name in txt.split(separator: "\n").compactMap { l -> String? in
                    let f = l.split(whereSeparator: { $0 == " " || $0 == "\t" }); return f.count >= 2 && f.last.map(String.init) == name ? String(f[0]).lowercased() : nil }.first ?? "" }
                let appSha = appz.map { shaOf($0.1) } ?? ""
                // The release carries a detached Ed25519 signature named "<app zip>.sig" beside the app zip; its URL
                // is remembered so updateApp() can verify it against the compiled-in release key before unpacking.
                let appSig: URL? = appz.flatMap { a in assets.compactMap { x -> URL? in
                    guard let n = x["name"] as? String, n == a.1 + ".bsig",
                          let u = (x["browser_download_url"] as? String).flatMap(URL.init(string:)), u.scheme == "https" else { return nil }
                    return u }.first }
                // the package's detached signature, read now (off the main thread) and checked before anything installs it
                let pkgSig: String? = assets.compactMap { x -> URL? in
                    guard let n = x["name"] as? String, n == pkg.1 + ".bsig",
                          let u = (x["browser_download_url"] as? String).flatMap(URL.init(string:)), u.scheme == "https" else { return nil }
                    return u }.first.flatMap { syncGetMirrored($0, timeout: 30) }.flatMap { String(data: $0, encoding: .utf8) }
                DispatchQueue.main.async {
                    self.latest = (pkg.0, pkg.1, pkg.2, sha, pkgSig)
                    if let a = appz, appSha.count == 64 { self.latestApp = (a.0, a.1, a.2, appSha, appSig) }
                }
                let have = self.installedDriverVersion()
                let appNewer = appz.map { appSha.count == 64 && App.newer($0.0, than: self.appVersion) } ?? false
                // outside macOS 15 and 26 a driver release is never offered (the app's own update still is)
                let driverOK = OSGate.driverInstallAllowed(major: OSGate.currentMajor)
                self.send("upd", ["state": "checked", "latest": pkg.0, "installed": have,
                                  "newer": driverOK && (have.isEmpty || App.newer(pkg.0, than: have)),
                                  "app": appz?.0 ?? "", "appHave": self.appVersion, "appNewer": appNewer,
                                  "channel": early ? "early" : "stable", "prerelease": prerelease])
            }
    }
    func startDownload(name: String, sha: String, url: URL, efi: String?, fromRelease: Bool = false, sig: String? = nil) {
        // A click while busy used to return silently, leaving "Downloading the newest driver..." on screen for good.
        if pendingDownload != nil { send("dl", ["state": "error", "why": "a download is already running; wait for it to finish"]); return }
        if runningSetup { send("dl", ["state": "error", "why": "setup is still running; try again when it has finished"]); return }
        do { try FileManager.default.createDirectory(at: support, withIntermediateDirectories: true) }
        catch { send("dl", ["state": "error", "why": error.localizedDescription]); return }
        let task = downloadSession.downloadTask(with: url)
        pendingDownload = (task.taskIdentifier, DownloadPlan(name: name, sha: sha, efi: efi, fromRelease: fromRelease, sig: sig, mirror: mirrorURL(url)))
        send("dl", ["state": "start"])
        task.resume()
    }
    func updateDriver(efi: String) {
        guard OSGate.driverInstallAllowed(major: OSGate.currentMajor) else {
            send("upd", ["state": "error", "why": OSGate.refusal(major: OSGate.currentMajor)]); return }
        guard let l = latest else { send("upd", ["state": "error", "why": "check for an update first"]); return }
        // Refused before the choice is offered: Cancel must never drop a download that is already running, and a chosen
        // file must not start a second install while one runs (run() would return without a word).
        if pendingDownload != nil { send("dl", ["state": "error", "why": "a download is already running; wait for it to finish"]); return }
        if runningSetup { send("dl", ["state": "error", "why": "setup is still running; try again when it has finished"]); return }
        let alert = NSAlert()
        alert.icon = NSApplication.shared.applicationIconImage
        alert.messageText = "Download a driver, or choose a driver file from your Mac."
        alert.addButton(withTitle: "Download Driver")
        alert.addButton(withTitle: "Choose Driver File…")
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { [self] response in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { [unowned self] in
                switch response {
                case .alertFirstButtonReturn:
                    startDownload(name: l.name, sha: l.sha, url: l.url, efi: efi, fromRelease: true, sig: l.sig)
                case .alertSecondButtonReturn:
                    selectLocalDriverFile(name: l.name, sha: l.sha, efi: efi, sig: l.sig)
                case .alertThirdButtonReturn:
                    cancelUpdateDriver()
                default: break
                }
            }
        }
    }
    /// An Intel storage controller in RAID / VMD mode (PCI class 01:04 or the Volume Management Device class 01:08 at 8086) is on
    /// this machine: the drives behind it are hidden from macOS, so the page explains the external-drive route.
    static func hasVmdOrRaid() -> Bool {
        services("IOPCIDevice").contains { s in
            defer { IOObjectRelease(s) }
            guard u32(s, "vendor-id").map({ $0 & 0xffff }) == 0x8086, let cls = u32(s, "class-code") else { return false }
            return cls >> 8 == 0x0104 || cls >> 8 == 0x0108 && (u32(s, "device-id").map { [0x467F, 0x9A0B, 0xA77F, 0x7D0B, 0xB60B, 0x09AB].contains($0 & 0xffff) } ?? false)
        }
    }
    /// The package for a root action: chosen here from the packages this app found, the first that hashes to the SHA-256
    /// compiled into the app (PackagePin). Nothing the page sends names it, and the hash setup gets is that pin.
    func rootPackage() -> (path: String, sha: String)? {
        PackagePin.choose(candidates: App.findPackages().compactMap { $0["path"] }, pinnedSha: Package.sha256, hash: { sha256(URL(fileURLWithPath: $0)) })
    }
    func selectLocalDriverFile(name: String, sha: String, efi: String?, sig: String?) {
        let panel = NSOpenPanel()
        panel.directoryURL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.allowedContentTypes = [.zip, .gzip]
        panel.title = "Choose a Driver File"
        panel.message = "Select a driver file to install."
        panel.prompt = "Choose"
        panel.beginSheetModal(for: window) { [unowned self] response in
            guard response == .OK, let url = panel.url else {
                cancelUpdateDriver()
                return
            }
            // The chosen file is installed only when it is byte for byte the package the release lists: the same
            // SHA-256 from SHA256SUMS.txt that a download is checked against. It is copied first and the copy is the one
            // checked and installed, so the file cannot change between the check and the install.
            let tmpDir = support.appendingPathComponent("local-\(UUID().uuidString)")
            let tmpURL = tmpDir.appendingPathComponent(name)
            defer { try? FileManager.default.removeItem(at: tmpDir) }
            do {
                try FileManager.default.createDirectory(at: tmpDir, withIntermediateDirectories: true)
                try FileManager.default.copyItem(at: url, to: tmpURL)
            } catch { send("dl", ["state": "error", "why": "could not read \(url.lastPathComponent): \(error.localizedDescription)"]); return }
            guard sha256(tmpURL) == sha else {
                send("dl", ["state": "error", "why": "\(url.lastPathComponent) is not \(name) (its SHA-256 does not match the release), so nothing was installed"])
                return
            }
            processDriverFile(at: tmpURL, plan: DownloadPlan(name: name, sha: sha, efi: efi, fromRelease: true, sig: sig))
        }
    }
    func cancelUpdateDriver() {
        // "dl" error, not "upd" error: it gives the Update driver button back instead of hiding it
        send("dl", ["state": "error", "why": "Driver update cancelled. Nothing was changed."])
    }
    func download() {
        guard OSGate.driverInstallAllowed(major: OSGate.currentMajor) else {
            send("dl", ["state": "error", "why": OSGate.refusal(major: OSGate.currentMajor)]); return }
        startDownload(name: Package.name, sha: Package.sha256, url: Package.url, efi: nil)
    }
    /// The AMD/Intel driver package on disk, matching its pin: the copy already downloaded, else a fresh download.
    /// nil (and the reason sent to the window) when none is published or the download does not match.
    var gpuPackageSha = ""   // the SHA-256 of the AMD/Intel package gpuPackage() last returned (release pin or test build)
    func gpuPackage() -> String? {
        let fail: (String) -> String? = { self.send("dl", ["state": "error", "why": $0]); return nil }
        guard let url = GPUPackage.url, !GPUPackage.sha256.isEmpty else {
            // no released package yet: the newest test build, signed by NullMoth (Tester.fetch checks both)
            guard let b = Tester.latest() else { return fail("could not read the AMD/Intel test build list") }
            send("dl", ["state": "start", "name": b.name])
            let got = Tester.fetch(b)
            guard let path = got.path else { return fail(got.why ?? "the test build could not be used") }
            var s = Tester.state(); s["build"] = b.version; s["sha256"] = b.sha256; Tester.save(s)
            gpuPackageSha = b.sha256
            return path
        }
        gpuPackageSha = GPUPackage.sha256
        let dst = support.appendingPathComponent(GPUPackage.name)
        if sha256(dst) == GPUPackage.sha256 { return dst.path }
        send("dl", ["state": "start", "name": GPUPackage.name])
        guard let data = syncGet(url, timeout: 600) else { return fail("the AMD/Intel driver package did not download") }
        do {
            try FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
            try data.write(to: dst, options: .atomic)
        } catch { return fail(error.localizedDescription) }
        guard sha256(dst) == GPUPackage.sha256 else {
            try? FileManager.default.removeItem(at: dst)
            return fail("the AMD/Intel driver package does not match its SHA-256, so it was thrown away") }
        return dst.path
    }
    // "Update the app": the newest 1401 Mac app from the same release, checked against SHA256SUMS.txt, unpacked, checked
    // again (bundle id, the version the release names, a valid signature), then swapped in place by a small script that
    // waits for this app to quit, keeps the old copy as a backup, puts it back if the copy fails, and opens the new one.
    // Users no longer download and reinstall the app by hand for every release.
    func updateApp() {
        let fail: (String) -> Void = { self.send("appupd", ["state": "error", "why": $0]) }
        guard let l = latestApp else { return fail("check for updates first") }
        // An older 1401 is signed too: a release page that names one as the latest must not become an install. The page
        // hides the button for it; this is the check that does not depend on the page.
        guard App.newer(l.version, than: appVersion) else { return fail("1401 \(l.version) is not newer than this one (\(appVersion))") }
        let me = Bundle.main.bundleURL, parent = me.deletingLastPathComponent()
        guard me.pathExtension == "app", FileManager.default.isWritableFile(atPath: parent.path) else {
            return fail("1401 cannot replace itself in \(parent.path); move it to Applications, or download the new version from the site") }
        let work = support.appendingPathComponent("app-update/\(l.version)")
        try? FileManager.default.removeItem(at: work)
        do { try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true) } catch { return fail(error.localizedDescription) }
        send("appupd", ["state": "start", "version": l.version])
        func fetch(_ u: URL, mirror: URL?) {
        timedSession(30, resource: 1800).downloadTask(with: u) { loc, resp, err in
            guard err == nil, (resp as? HTTPURLResponse)?.statusCode == 200, let loc else {
                if let m = mirror { return fetch(m, mirror: nil) }
                return fail("the download failed (\(err?.localizedDescription ?? "HTTP \((resp as? HTTPURLResponse)?.statusCode ?? 0)"))") }
            guard sha256(loc) == l.sha else { return fail("the download does not match its SHA-256, so it was thrown away") }
            let zip = work.appendingPathComponent(l.name), out = work.appendingPathComponent("unpacked")
            do { try FileManager.default.moveItem(at: loc, to: zip) } catch { return fail(error.localizedDescription) }
            // The SHA-256 above only proves the download matches what the release page lists; an attacker who controls
            // that page controls both. Refuse to unpack unless a detached Ed25519 signature over the exact zip bytes
            // verifies against the compiled-in NullMoth release key (R2).
            guard let sigURL = l.sig else { return fail("this release is not signed by NullMoth, so it was not installed") }
            guard let sigData = syncGetMirrored(sigURL, timeout: 30), let sigText = String(data: sigData, encoding: .utf8) else {
                return fail("could not download the update's signature, so it was not installed") }
            guard let zipData = try? Data(contentsOf: zip),
                  ReleaseSignature.verifyBound(data: zipData, product: "1401-mac", version: l.version, signatureBase64: sigText) else {
                return fail("the update's signature is not from NullMoth, so it was not installed") }
            _ = sh("/usr/bin/ditto", ["-x", "-k", zip.path, out.path])
            guard let new = (try? FileManager.default.contentsOfDirectory(at: out, includingPropertiesForKeys: nil))?.first(where: { $0.pathExtension == "app" }),
                  let info = NSDictionary(contentsOf: new.appendingPathComponent("Contents/Info.plist")),
                  info["CFBundleIdentifier"] as? String == Bundle.main.bundleIdentifier,
                  info["CFBundleShortVersionString"] as? String == l.version else { return fail("the download is not the 1401 \(l.version) app") }
            let v = Process(); v.executableURL = URL(fileURLWithPath: "/usr/bin/codesign"); v.arguments = ["--verify", "--deep", new.path]
            v.standardOutput = Pipe(); v.standardError = Pipe()
            guard (try? v.run()) != nil else { return fail("could not check the new app's signature") }
            v.waitUntilExit()
            guard v.terminationStatus == 0 else { return fail("the new app's signature does not verify") }
            let backup = support.appendingPathComponent("app-update/previous.app"), swap = work.appendingPathComponent("swap.sh")
            let script = """
            #!/bin/bash
            pid=$1; old=$2; new=$3; bak=$4
            for i in $(seq 1 120); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
            rm -rf "$bak"; mv "$old" "$bak" || { open "$old"; exit 1; }
            if ditto "$new" "$old"; then xattr -dr com.apple.quarantine "$old" 2>/dev/null; open "$old"
            else rm -rf "$old"; mv "$bak" "$old"; open "$old"; fi
            """
            do { try script.write(to: swap, atomically: true, encoding: .utf8) } catch { return fail(error.localizedDescription) }
            let p = Process(); p.executableURL = URL(fileURLWithPath: "/bin/bash")
            p.arguments = [swap.path, String(getpid()), me.path, new.path, backup.path]
            p.standardInput = FileHandle.nullDevice; p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
            guard (try? p.run()) != nil else { return fail("could not start the update") }
            self.send("appupd", ["state": "restarting", "version": l.version])
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { NSApp.terminate(nil) }
        }.resume()
        }
        fetch(l.url, mirror: mirrorURL(l.url))
    }
    func urlSession(_ s: URLSession, downloadTask t: URLSessionDownloadTask, didWriteData b: Int64, totalBytesWritten w: Int64, totalBytesExpectedToWrite e: Int64) {
        guard pendingDownload?.id == t.taskIdentifier else { return }
        send("dl", ["state": "progress", "done": w, "total": e])
    }
    func urlSession(_ s: URLSession, downloadTask t: URLSessionDownloadTask, didFinishDownloadingTo loc: URL) {
        guard let pending = pendingDownload, pending.id == t.taskIdentifier else { return }
        let plan = pending.plan
        let code = (t.response as? HTTPURLResponse)?.statusCode ?? 0
        guard code == 200 else {
            if retryFromMirror(plan) { return }
            send("dl", ["state": "error", "why": "the server answered HTTP \(code)"]); return }
        processDriverFile(at: loc, plan: plan)
    }
    /// A driver download that GitHub refused or dropped starts again once from the site's copy. The plan (SHA-256,
    /// signature, version checks) is unchanged, so the mirror cannot change what gets installed.
    private func retryFromMirror(_ plan: DownloadPlan) -> Bool {
        guard let m = plan.mirror else { return false }
        var next = plan; next.mirror = nil
        let task = downloadSession.downloadTask(with: m)
        pendingDownload = (task.taskIdentifier, next)
        send("dl", ["state": "start"])
        task.resume()
        return true
    }
    private func processDriverFile(at loc: URL, plan: DownloadPlan) {
        let dst = support.appendingPathComponent(plan.name)
        guard sha256(loc) == plan.sha else { send("dl", ["state": "error", "why": "the download does not match its SHA-256, so it was thrown away"]); return }
        if plan.fromRelease {
            guard let sig = plan.sig, let version = App.releaseDriverVersion(plan.name), let bytes = try? Data(contentsOf: loc),
                  ReleaseSignature.verifyBound(data: bytes, product: "nullmoth-nvidia", version: version, signatureBase64: sig) else {
                send("dl", ["state": "error", "why": "the driver package is not signed by NullMoth, so it was not installed"]); return }
            guard !ReleaseSignature.isDowngrade(version, installed: installedDriverVersion()) else {
                send("dl", ["state": "error", "why": "this driver package is older than the installed driver, so it was not installed"]); return }
        }
        do {
            if FileManager.default.fileExists(atPath: dst.path) {
                _ = try FileManager.default.replaceItemAt(dst, withItemAt: loc)
            } else { try FileManager.default.moveItem(at: loc, to: dst) }
        } catch { send("dl", ["state": "error", "why": error.localizedDescription]); return }
        pendingDownload = nil
        send("dl", ["state": "done", "path": dst.path])
        if let efi = plan.efi {
            run(mode: "install", pkg: dst.path, efi: efi, extra: [], expectedSha: plan.sha)
        }
    }
    func urlSession(_ s: URLSession, task: URLSessionTask, didCompleteWithError e: Error?) {
        guard let pending = pendingDownload, pending.id == task.taskIdentifier else { return }
        pendingDownload = nil
        if let e {
            if retryFromMirror(pending.plan) { return }
            send("dl", ["state": "error", "why": e.localizedDescription]) }
    }

    func usbWatch(_ on: Bool) {
        usbGeneration += 1
        usbTimer?.invalidate(); usbTimer = nil
        if on {
            seenUsb = [:]
            usbTimer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { _ in self.usbTick() }
            usbTick()
        }
    }
    func usbTick() {
        let generation = usbGeneration
        DispatchQueue.global().async {
            let c = usbControllers()
            DispatchQueue.main.async {
                guard self.usbGeneration == generation else { return }
                for ctl in c {
                    let n = usbControllerKey(ctl)
                    for p in ctl["ports"] as! [[String: Any]] where !((p["devices"] as? [String]) ?? []).isEmpty {
                        self.seenUsb[n, default: []].insert(p["name"] as! String)
                    }
                }
                self.send("usb", ["controllers": c, "seen": self.seenUsb.mapValues { Array($0) }])
            }
        }
    }
    func usbWrite(_ sel: [String: [String: Int]], efi: String) {
        let (plist, err) = utbMap(usbControllers(), sel)
        guard let plist else { send("usbErr", err ?? "could not build the map"); return }
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("nullmoth-utb-\(UUID().uuidString)/UTBMap.kext/Contents")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        guard let d = try? PropertyListSerialization.data(fromPropertyList: plist, format: .xml, options: 0),
              (try? d.write(to: dir.appendingPathComponent("Info.plist"))) != nil else { send("usbErr", "could not write the map"); return }
        // the script wants the folder that HOLDS UTBMap.kext (10-07: passing the .kext itself failed every map)
        run(mode: "usbmap", pkg: "", efi: efi, extra: ["--usbmap", dir.deletingLastPathComponent().deletingLastPathComponent().path])
    }

    func optionalDiagnostics() {
        guard let resources = Bundle.main.resourceURL else { return }
        send("diagnosticsStatus", ["text": "Checking availability. No trace starts."])
        DispatchQueue.global().async {
            let receipt = OptionalDiagnostics.prerequisites(executable: resources.appendingPathComponent("nullmoth-diagnostics-preflight"), targetPID: getpid())
            self.send("diagnosticsStatus", ["text": OptionalDiagnostics.guidance(receipt)])
        }
    }

    func importDiagnosticReceipt() {
        let panel = NSOpenPanel(); panel.title = "Choose a saved diagnostics receipt"
        panel.allowsMultipleSelection = false; panel.canChooseDirectories = false
        panel.allowedContentTypes = [.json]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            let data = try DiagnosticReceipts.privateFile(url)
            _ = try DiagnosticReceipts.validatedSummary(data)
            try FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
            try DiagnosticReceipts.stage(data, directory: support.appendingPathComponent("Diagnostics", isDirectory: true))
            send("diagnosticReceipt", ["text": "Saved receipt accepted. Only its validated count/configuration summary can be sent, after the separate Send logs confirmation. Nothing has been uploaded."])
        } catch {
            send("diagnosticReceipt", ["text": "Receipt refused. Choose an unchanged supported JSON receipt saved with this session's upload permission, owned by this account, with private file permissions (0600). Other logs remain available."])
        }
    }

    // "Send logs" (two clicks: the button, then Send). Collects 1401's own logs, the driver's state, a redacted crash
    // report when the driver crashed, and - after macOS asks for the password - OpenCore's boot logs and saved panics
    // from every OpenCore partition (sticks included). Every file is uploaded with its SHA-256, and the site refuses
    // any upload whose bytes differ from it.
    // sample: "" = the ordinary logs; "flicker" = first 20 s of display timing taken while the screen flickers.
    // It rides the same collector, consent and upload as Send logs.
    // "Clear old reports": the reports saved on this Mac go, every current log counts as handled (nothing written
    // before now is sent again), nullmothsystems.com deletes every report this install sent, and a new reporter token
    // starts. The token changes only when the server confirmed: a new one would leave the old reports out of reach.
    func clearReports() {
        let a = NSAlert()
        a.messageText = "Clear old reports?"
        a.informativeText = "1401 deletes the reports saved on this Mac, asks nullmothsystems.com to delete every report this Mac sent, and from now on Send logs sends only what is written after this. Your own logs in Library/Logs/NullMoth stay."
        a.addButton(withTitle: "Clear"); a.addButton(withTitle: "Cancel")
        guard a.runModal() == .alertFirstButtonReturn else { send("reportsCleared", ["ok": false, "why": "Nothing was cleared."]); return }
        DispatchQueue.global().async {
            let fm = FileManager.default
            var removed = 0
            for s in (try? fm.contentsOfDirectory(at: logs.appendingPathComponent("Reports"), includingPropertiesForKeys: nil)) ?? [] {
                if (try? fm.removeItem(at: s)) != nil { removed += 1 }
            }
            ReportFreshness.markAllHandled(in: logs)
            let server = ReportFreshness.forgetOnServer(token: ReportFreshness.token())
            if server != nil { ReportFreshness.rotateToken() }
            DispatchQueue.main.async { self.send("reportsCleared", ["ok": true, "local": removed, "server": server ?? -1]) }
        }
    }

    func sendLogs(sample: String = "") {
        guard ["", "flicker"].contains(sample) else { return }
        let a = NSAlert()
        a.messageText = sample == "flicker" ? "Record the flicker and send it to NullMoth" : "Send logs to NullMoth"
        a.informativeText = "1401 is sending this Mac's NullMoth logs to nullmothsystems.com so the problem can be found and fixed: what 1401 did, the driver's state, driver crash reports, recent WindowServer, Firefox and Blender crash reports, update diagnostics, OpenCore's startup logs, and a numeric device/CPU relationship map. A separately imported diagnostics receipt is included only if that session allowed upload, and only as a validated count/configuration summary. The map records kernel-visible hardware, not verified driver support. Your name, your Mac's name, serial numbers and addresses are removed first. macOS asks for your password so 1401 can read the startup logs."
        if sample == "flicker" {
            a.informativeText = "Start this while the screen is flickering. For 20 seconds 1401 records how the driver puts frames on the display (flip counts and timing, refused updates, the refresh rate and WindowServer's load), then sends it with the ordinary logs. Keep using the Mac normally while it records.\n\n" + a.informativeText
        }
        a.addButton(withTitle: "Send"); a.addButton(withTitle: "Cancel")
        guard a.runModal() == .alertFirstButtonReturn else { send("logsDone", ["ok": false, "why": "Not sent."]); return }
        DispatchQueue.global().async {
            let fm = FileManager.default
            let dir: URL
            do {
                dir = try SavedReports.session(in: logs.appendingPathComponent("Reports"))
                _ = try SavedReports.create(Data("Log collection started. Files are retained locally after upload.\n".utf8), in: dir, name: "session.txt")
            } catch {
                DispatchQueue.main.async { self.send("logsDone", ["ok": false, "why": "Could not save a local report: \(error.localizedDescription)"]) }
                return
            }
            let script = Bundle.main.resourceURL!.appendingPathComponent("nullmoth-log-capture.sh").path
            let cmd = Privileged.bundleScript(script, [], env: sample.isEmpty ? "" : "NULLMOTH_SAMPLE=\(sample) ")
            var collectionErrors: [String] = []
            DispatchQueue.main.async {
                self.send("logsStatus", ["text": "Waiting for your Mac password (a macOS window asks for it). Collecting takes a few minutes; 1401 keeps working."])
                NSApp.activate(ignoringOtherApps: true)
            }
            // off the main thread: the app stays responsive while the logs are collected (Privileged.swift)
            // the password prompt is over once root has started the collector: say so, or the page keeps saying "Waiting
            // for your Mac password" through the whole collection and it looks stuck
            let run = Privileged.run(cmd, timeout: 15 * 60, started: {
                DispatchQueue.main.async { self.send("logsStatus", ["text": "Collecting logs. This takes a few minutes; 1401 keeps working."]) }
            })
            if run.cancelled {
                DispatchQueue.main.async { self.send("logsDone", ["ok": false, "why": "Not sent: the password prompt was cancelled."]) }
                return
            }
            DispatchQueue.main.async { self.send("logsStatus", ["text": "Sending..."]) }
            do { collectionErrors += try SavedReports.importCollection(run.output, to: dir) }
            catch { collectionErrors.append("System log collection was incomplete: \(error.localizedDescription)") }
            let err = run.error
            if let error = err { collectionErrors.append(redact(error)) }
            if !collectionErrors.isEmpty {
                do { _ = try SavedReports.create(Data(collectionErrors.joined(separator: "\n").utf8), in: dir, name: "collection-errors.txt") }
                catch { collectionErrors.append("The collector error summary could not be saved.") }
            }
            if let executable = Bundle.main.executableURL {
                let map = HardwareMapWorker.run(executable: executable)
                let target = dir.appendingPathComponent("hardware-map.json")
                if let data = try? JSONSerialization.data(withJSONObject: map, options: [.prettyPrinted, .sortedKeys]) {
                    try? data.write(to: target, options: .atomic)
                    try? fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: target.path)
                }
            }
            var files = ((try? fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? [])
            let sessions = (try? fm.contentsOfDirectory(at: logs.appendingPathComponent("Reports"), includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
            // Only what is new goes up (ReportFreshness): an earlier send's unsent copies are dropped, because this
            // collection replaces them, and each log in ~/Library/Logs/NullMoth goes from where the last confirmed
            // send stopped. Before, every send repeated every earlier one and every log whole.
            for session in sessions where session != dir {
                for f in (try? fm.contentsOfDirectory(at: session, includingPropertiesForKeys: nil)) ?? []
                where f.lastPathComponent.hasPrefix("pending-") { SoftFail.value("remove an earlier send's pending file") { try fm.removeItem(at: f) } }
            }
            let pendingFiles: [URL] = []
            let fresh = ReportFreshness.freshLogs(in: logs, copyInto: dir)
            // the 24 most recently written logs, by the log's own date (the snapshot copies are all new)
            func written(_ i: ReportFreshness.Item) -> Date {
                (try? URL(fileURLWithPath: i.log).resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
            }
            files += fresh.items.sorted { written($0) < written($1) }.suffix(24).map(\.send)
            // the ARM translator's own logs (~/Library/Logs/NullMoth/arm), newest first, as copies in this report so the
            // queue redacts and uploads them like every other file
            files += self.armLogCopies(into: dir)
            for crash in userApplicationCrashes() {
                let target = dir.appendingPathComponent("macos-" + crash.lastPathComponent)
                if (try? fm.copyItem(at: crash, to: target)) != nil { files.append(target) }
            }
            let crashes = driverCrashes(sinceInstallOnly: false)
            if !crashes.isEmpty {
                let cr = dir.appendingPathComponent("crash-report.txt")
                if writeReport(Array(crashes.prefix(3)), to: cr) { files.append(cr) }
            }
            var ids: [String] = [], errs: [String] = collectionErrors + fresh.missed.map { "The log \($0) could not be copied into this report." }
            let savedReceipt = support.appendingPathComponent("Diagnostics/diagnostic-receipt.json")
            if fm.fileExists(atPath: savedReceipt.path) {
                do {
                    let data = try DiagnosticReceipts.privateFile(savedReceipt)
                    let summary = try DiagnosticReceipts.sanitized(data, sendLogsConsent: true)
                    let target = dir.appendingPathComponent("diagnostic-session.json")
                    try summary.write(to: target, options: .atomic)
                    try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: target.path)
                    files.append(target)
                } catch { errs.append("The optional diagnostics receipt was refused; ordinary logs are retained.") }
            }
            if err != nil { errs.append("Some system logs could not be collected. See collect.txt for details.") }
            // Directory enumeration is unordered: a stick with many boot logs could crowd out
            // the GPU state, kernel log, or crash report. Always send those first.
            let important = ["findings.txt", "display-flicker-sample.txt", "hardware-map.json", "probe-system.txt", "probe-devices.txt", "probe-kexts.txt", "probe-crashes.txt", "probe-macos27-errors.txt", "probe-errors-this-start.txt", "probe-errors-previous-starts.txt", "driver-state.txt", "driver-kernel-log.txt", "driver-display.txt", "previous-boot-kernel-log.txt", "macos27-kernel-log.txt", "display-trace.txt", "display-kernel.txt", "display-ws.txt", "gpu-all.txt", "driver-plugin-log.txt", "crash-report.txt", "driver-wsreset.log.txt", "diagnostic-session.json", "collect.txt", "driver-update-log.txt"]
            files.sort {
                let a = supportCrashRank($0.lastPathComponent) ?? (important.firstIndex(of: $0.lastPathComponent) ?? important.count)
                let b = supportCrashRank($1.lastPathComponent) ?? (important.firstIndex(of: $1.lastPathComponent) ?? important.count)
                let pendingA = $0.lastPathComponent.hasPrefix("pending-")
                let pendingB = $1.lastPathComponent.hasPrefix("pending-")
                if pendingA != pendingB { return pendingA }
                return a == b ? $0.lastPathComponent < $1.lastPathComponent : a < b
            }
            // One random value per send, shared by every file of it, so the site can group one run's logs. It names the
            // run, not the Mac: a new one each time.
            let batch = newUploadBatch()
            let notes = "1401 Mac \(Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?") (driver \(Package.version)) logs (sent from the app)"
            let sent = uploadReports(files: files, pendingFiles: pendingFiles, in: dir, notes: notes, batch: batch)
            guard sent.queued else {
                DispatchQueue.main.async { self.send("logsDone", ["ok": false, "why": "Could not save the report queue: \(sent.errors.first ?? "")", "localPath": dir.path]) }
                return
            }
            ids = sent.ids; errs += sent.errors
            // a log's sent offset moves only when the server confirmed that log's own file
            ReportFreshness.recordConfirmed(fresh.items)
            DispatchQueue.main.async { self.send("logsDone", ["ok": !ids.isEmpty, "ids": ids, "errors": errs, "localPath": dir.path]) }
        }
    }

    /// Up to 8 of the newest ARM translator logs, copied as arm-<name>.txt; a big log keeps its last 3 MB, where the
    /// failure is.
    func armLogCopies(into dir: URL) -> [URL] {
        let fm = FileManager.default
        let date = { (u: URL) in (try? u.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast }
        let found = ((try? fm.contentsOfDirectory(at: ArmApps.logDir, includingPropertiesForKeys: [.contentModificationDateKey, .isRegularFileKey])) ?? [])
            .filter { (try? $0.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true }
            .sorted { date($0) > date($1) }.prefix(8)
        var out: [URL] = []
        for f in found {
            guard let h = try? FileHandle(forReadingFrom: f) else { continue }
            defer { try? h.close() }
            let size = (try? h.seekToEnd()) ?? 0
            try? h.seek(toOffset: size > 3 << 20 ? size - (3 << 20) : 0)
            guard let data = try? h.readToEnd() else { continue }
            let target = dir.appendingPathComponent("arm-" + f.deletingPathExtension().lastPathComponent + ".txt")
            if (try? data.write(to: target, options: .atomic)) != nil {
                try? fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: target.path); out.append(target)
            }
        }
        return out
    }

    func crashReportFromWindow() {
        let cr = driverCrashes(sinceInstallOnly: false)
        guard !cr.isEmpty else { send("crashDone", ["ok": false, "why": "No crash that names the driver was found."]); return }
        let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd-HHmm"
        let dst = FileManager.default.urls(for: .desktopDirectory, in: .userDomainMask)[0].appendingPathComponent("1401-crash-\(f.string(from: Date())).txt")
        if writeReport(cr, to: dst) {
            NSWorkspace.shared.activateFileViewerSelecting([dst]); NSWorkspace.shared.open(uploadPage)
            send("crashDone", ["ok": true, "path": dst.path])
        } else { send("crashDone", ["ok": false, "why": "Could not write the report to the Desktop."]) }
    }

    func run(mode: String, pkg: String, efi: String, extra: [String], expectedSha: String? = nil) {
        guard ["dry", "install", "remove", "usbmap", "verbose", "tahoe", "tahoecancel"].contains(mode),
              !runningSetup, pendingDownload == nil else { return }
        // The driver this app carries is for macOS 15 and 26; on 27 it never installs, whatever the page sent (OSGate).
        if let why = OSGate.refusal(mode: mode, major: OSGate.currentMajor) {
            send("run", ["state": "end", "mode": mode, "ok": false, "why": why]); return
        }
        runningSetup = true
        // Ask once, at install time, whether to send a single confirmation when this Mac first reaches its desktop
        // after the install (ReachedDesktop). Nothing today tells us whether an install actually booted through, so a
        // working Mac and a dead one both go quiet. It is opt-in and the default is not to send: only a real install,
        // and only if the user chooses Send, arms it, and it is armed below once the install has succeeded.
        var reachedDesktopConsent = false
        if mode == "install" {
            let a = NSAlert()
            a.messageText = "Tell NullMoth this install worked?"
            a.informativeText = "After this Mac restarts and reaches its desktop, 1401 can send one small confirmation to nullmothsystems.com - the macOS version, this Mac's model and CPU, the graphics cards, whether the display and the NVIDIA driver came up, and 1401's and OpenCore's versions - so a working install can be told apart from one that failed silently. It is sent once, then removes itself. Your name, your Mac's name, serial numbers and addresses are removed first. Nothing is sent unless you choose Send."
            a.addButton(withTitle: "Send once after it boots"); a.addButton(withTitle: "Don't send")
            reachedDesktopConsent = a.runModal() == .alertFirstButtonReturn
        }
        let log: URL
        do {
            let directory = try SavedReports.session(in: logs.appendingPathComponent("Reports"))
            // The version and time ride in the log itself: a sent log is otherwise unattributable once it is retained.
            let stamp = ISO8601DateFormatter().string(from: Date())
            let app = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?"
            log = try SavedReports.create(Data("Setup \(mode) started (1401 Mac \(app), driver \(Package.version), \(stamp)).\n".utf8), in: directory, name: "setup-\(mode).log")
        } catch {
            runningSetup = false
            send("run", ["state": "end", "mode": mode, "ok": false, "why": "Could not save a local report: \(error.localizedDescription)"])
            return
        }
        // macOS checks its Removable Volumes privacy setting against this app even for the root shell that runs setup, so
        // a USB stick's OpenCore config could not be opened there ("Code=257", seven Macs on 1.10 to 1.14.5, reported as
        // "no OpenCore config"). Opening it here first lets macOS ask the user in 1401's name before setup needs it.
        // Off the main thread and bounded: a stalled stick or a spun-down disk must not freeze the window (1.15 review).
        // Network volumes are skipped: OpenCore never starts from them, and an unreachable share would only add a wait.
        // Each read's outcome goes into the setup log: 2.7.2 setups still stopped on "not letting 1401 read" (11-02, 11-06)
        // after this read, and only this line can say whether the app's own read was refused too (permission refused
        // before, so the System Settings switch is the fix) or allowed while the setup's root shell was refused.
        let preread = DispatchGroup()
        let prereadLock = NSLock()
        var prereadLines: [String] = []
        DispatchQueue.global(qos: .userInitiated).async(group: preread) {
            for volume in FileManager.default.mountedVolumeURLs(includingResourceValuesForKeys: [.volumeIsInternalKey, .volumeIsLocalKey], options: [.skipHiddenVolumes]) ?? [] {
                let values = try? volume.resourceValues(forKeys: [.volumeIsInternalKey, .volumeIsLocalKey])
                if values?.volumeIsInternal == true || values?.volumeIsLocal == false { continue }
                for rel in ["EFI/OC/config.plist", "EFI/BOOT/config.plist"] {
                    let file = volume.appendingPathComponent(rel)
                    guard FileManager.default.fileExists(atPath: file.path) else { continue }
                    let fd = open(file.path, O_RDONLY)
                    var outcome: String
                    if fd < 0 { outcome = "refused (errno \(errno))" } else {
                        var byte: UInt8 = 0
                        outcome = read(fd, &byte, 1) == 1 ? "read ok" : "read failed (errno \(errno))"
                        close(fd)
                    }
                    prereadLock.lock(); prereadLines.append("NOTE app read of \(file.path): \(outcome)\n"); prereadLock.unlock()
                }
            }
        }
        let prereadDone = preread.wait(timeout: .now() + 3) == .success
        prereadLock.lock()
        var prereadText = prereadLines.joined()
        prereadLock.unlock()
        if !prereadDone { prereadText += "NOTE app read of removable volumes not finished within 3 s (a macOS permission question may be open)\n" }
        if prereadText.isEmpty { prereadText = "NOTE app read: no OpenCore config on a mounted removable volume\n" }
        try? SavedReports.append(Data(prereadText.utf8), to: log)
        let res = Bundle.main.resourceURL!
        var args: [String]
        switch mode {
        case "remove": args = ["--remove", "--via", "app-button"]
        case "usbmap", "verbose", "tahoecancel": args = extra
        default:
            args = ["--pkg", pkg, "--sha", expectedSha ?? Package.sha256, "--tool", res.appendingPathComponent("NullMothSafe.efi").path,
                    "--app", Bundle.main.executablePath ?? ""]
            if mode == "dry" { args.append("--dry") }
            // per-system rules: this machine's profile picks the rules (nullmoth-rules.json); their knobs go to the setup script
            let prof = App.machineProfile(pciDisplays())
            let sel = Profile.select(App.rules(), prof)
            for (k, v) in sel.conf.sorted(by: { $0.key < $1.key }) { args += ["--knob", "\(k)=\(v)"] }
            var record = prof; record["rules"] = sel.ids
            let pf = FileManager.default.temporaryDirectory.appendingPathComponent("nullmoth-profile-\(UUID().uuidString).json")
            if let d = try? JSONSerialization.data(withJSONObject: record, options: [.prettyPrinted, .sortedKeys]), (try? d.write(to: pf)) != nil {
                args += ["--profile", pf.path]
            }
            args += extra
        }
        if let cfg = ConfigChoice.path(efi) { args += ["--config", cfg] }
        else if efi != "auto", !efi.isEmpty, !efi.hasPrefix("config:") { args += ["--efi", efi] }
        let cmd = Privileged.bundleScript(res.appendingPathComponent("nullmoth-operation-capture.sh").path, args)
        send("run", ["state": "start", "mode": mode, "log": log.path])
        NSApp.activate(ignoringOtherApps: true)
        DispatchQueue.global().async {
            var captureFailed = false
            // osascript in its own process (Privileged.swift): WAS NSAppleScript on this background queue, where its
            // password panel could hang unseen and the window sat on "Finding the OpenCore partition"
            var watch: DispatchSourceTimer?
            do {
                // Users saw nothing while an install ran (up to 30 min) and could not tell it was working. The run's
                // lines come from the live copy the root side writes, every 2 s, whole lines only, redacted like the
                // log; a file older than this run (an earlier one's) is never shown. The full log replaces them at the end.
                let start = Date()
                var seen: UInt64 = 0
                var last = start
                let t = DispatchSource.makeTimerSource(queue: DispatchQueue.global())
                t.schedule(deadline: .now() + 2, repeating: 2)
                t.setEventHandler { [self] in
                    let now = Date()
                    let path = SetupLive.path
                    if let a = try? FileManager.default.attributesOfItem(atPath: path),
                       let m = a[.modificationDate] as? Date, m >= start.addingTimeInterval(-1),
                       let size = (a[.size] as? NSNumber)?.uint64Value, let h = FileHandle(forReadingAtPath: path) {
                        if size < seen { seen = 0 }      // the run truncated the file after the first look
                        if size > seen, (try? h.seek(toOffset: seen)) != nil, let d = try? h.read(upToCount: Int(min(size - seen, 1 << 20))),
                           let cut = d.lastIndex(of: 0x0A) {
                            let whole = d[d.startIndex..<cut]
                            seen += UInt64(whole.count + 1)
                            let lines = String(decoding: whole, as: UTF8.self).split(separator: "\n", omittingEmptySubsequences: false)
                                .map { redact(String($0)) }.filter { !$0.hasPrefix("RESULT ") }
                            if !lines.isEmpty { self.send("live", lines); last = now }
                        }
                        try? h.close()
                    }
                    self.send("livestat", ["secs": Int(now.timeIntervalSince(start)), "quiet": Int(now.timeIntervalSince(last))])
                }
                t.resume(); watch = t
            }
            let run = Privileged.run(cmd, timeout: 30 * 60)
            watch?.cancel()
            let err = run.error
            if !run.cancelled {
                do {
                    let directory = log.deletingLastPathComponent()
                    let warnings = try SavedReports.importCollection(run.output, to: directory)
                    for name in ["setup-output.txt", "setup-output-head.txt", "setup-output-tail.txt"] {
                        let file = directory.appendingPathComponent(name)
                        if FileManager.default.fileExists(atPath: file.path) {
                            try SavedReports.append(Data(contentsOf: file), to: log)
                        }
                    }
                    for warning in warnings { try SavedReports.append(Data(("\n" + warning + "\n").utf8), to: log) }
                    captureFailed = !warnings.isEmpty
                } catch {
                    captureFailed = true
                    let message = "Could not retain setup output: \(error.localizedDescription)"
                    do { _ = try SavedReports.create(Data(message.utf8), in: log.deletingLastPathComponent(), name: "setup-capture-error.txt") }
                    catch { self.send("lines", ["The capture error could not be saved: \(error.localizedDescription)"]) }
                    self.send("lines", [message])
                }
            } else {
                captureFailed = true
            }
            self.send("liveclear", true)   // the full log below replaces the live lines
            _ = self.flush(log, from: 0)
            let cancelled = run.cancelled
            if let error = err {
                let message = redact(error)
                do { _ = try SavedReports.create(Data(message.utf8), in: log.deletingLastPathComponent(), name: "setup-launch-error.txt") }
                catch { DispatchQueue.main.async { self.send("lines", ["Could not save the setup error: \(error.localizedDescription)"]) } }
            }
            let text = (try? String(contentsOf: log, encoding: .utf8)) ?? ""
            let result = text.split(separator: "\n").last(where: { $0.hasPrefix("RESULT ") })
            let succeeded = err == nil && !captureFailed && result == "RESULT ok"
            // Arm the one-time "reached the desktop" confirmation only when a real install succeeded and the user
            // agreed above; it fires at the next login and then removes itself. A declined install leaves nothing.
            if mode == "install" { ReachedDesktop.arm(consent: succeeded && reachedDesktopConsent) }
            DispatchQueue.main.async {
                self.runningSetup = false
                if cancelled { self.send("run", ["state": "cancelled", "mode": mode]) }
                else { self.send("run", ["state": "end", "mode": mode, "ok": succeeded, "log": log.path]) }
            }
        }
    }
    func flush(_ log: URL, from: Int) -> Int {
        guard let t = try? String(contentsOf: log, encoding: .utf8) else { return from }
        let lines = t.split(separator: "\n", omittingEmptySubsequences: false).dropLast()
        if lines.count > from { send("lines", Array(lines[from...]).map(String.init)) }
        return max(from, lines.count)
    }
}

let argv = CommandLine.arguments
func table() -> [String: Any] {
    guard let d = try? Data(contentsOf: Bundle.main.resourceURL!.appendingPathComponent("nvidia_gsp_ids.json")) else { return [:] }
    return (try? JSONSerialization.jsonObject(with: d) as? [String: Any]) ?? [:]
}
if argv == [argv[0], "--hardware-map"] {
    var map = HardwareMap.collect()
    var bytesWritten = 0
    guard HardwareMapWorker.emitCheckpoint(map, phase: "baseline", bytesWritten: &bytesWritten) else { exit(75) }
    map["peripheral_facts"] = NativePeripheralFacts.collect()
    guard HardwareMapWorker.emitCheckpoint(map, phase: "final", bytesWritten: &bytesWritten) else { exit(75) }
    exit(0)
}
if argv.contains("--scan") { print(json(App.scanMac(table()))); exit(0) }
// the EFI check on a folder nullmoth-setup.sh --efi-read already filled (no password prompt; for tests and support)
if let i = argv.firstIndex(of: "--efi-check"), i + 1 < argv.count {
    let out = EfiCheck.check(folder: URL(fileURLWithPath: argv[i + 1]), rules: Bundle.main.resourceURL!.appendingPathComponent("efi_rules.json"))
    print(json(out)); exit(out["ok"] as? Bool == true ? 0 : 1)
}
if argv.contains("--usb") { print(json(usbControllers())); exit(0) }
if let i = argv.firstIndex(of: "--crash-report"), i + 1 < argv.count {
    let cr = driverCrashes(sinceInstallOnly: false)
    let ok = !cr.isEmpty && writeReport(cr, to: URL(fileURLWithPath: argv[i + 1]))
    print(json(["crashes": cr.map(\.lastPathComponent), "written": ok])); exit(ok ? 0 : 1)
}
// the AMD/Intel test program's once-per-start report (its login item runs this; see TesterLane.swift)
if argv.contains("--tester-report") { exit(Tester.report()) }
// the one-time "reached the desktop" confirmation, sent at the first login after an install (its login item runs this;
// see ReachedDesktop.swift). It removes its own login item once it has sent, so nothing is left running.
if argv.contains("--reached-desktop") { exit(ReachedDesktop.report()) }
let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()

