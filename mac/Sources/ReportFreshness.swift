// 1401
// Copyright (c) 2026 NullMoth Systems. SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import Foundation

// One send carries only what changed, and stands on its own. Before this, every Send logs retried the unsent copies of
// every earlier send and sent every log in ~/Library/Logs/NullMoth again, so the same stop arrived dozens of times. Now
// a log that has not changed since its last confirmed send is left out, earlier unsent copies are dropped (the new
// collection replaces them), and a random per-install reporter token lets the server keep only this install's newest
// send. Because the server keeps only the newest send, a changed log goes WHOLE (a snapshot copy, so a log still being
// written cannot change under the upload), never as a continuation of a report the server has since dropped; a log over
// the upload limit goes as its newest part, which is where the stop line is.
// "Clear old reports" deletes the local reports, asks the server to delete this install's, marks every current log as
// handled, and starts a new token.
enum ReportFreshness {
    /// ~/Library/Application Support/NullMoth/SentLogs (0700): the same private folder as the sent markers.
    static func stateDir() throws -> URL { try ReportQueue.sentMarkers() }

    /// 32 hex characters from the system's random source; never from the hardware, the account or the network.
    static func token() -> String {
        if let dir = try? stateDir(), let data = try? ReportQueue.read(dir.appendingPathComponent("reporter.txt"), privateFile: true),
           let s = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
           s.range(of: #"^[0-9a-f]{32}$"#, options: .regularExpression) != nil { return s }
        return rotateToken() ?? ""
    }

    @discardableResult
    static func rotateToken() -> String? {
        var bytes = [UInt8](repeating: 0, count: 16)
        arc4random_buf(&bytes, bytes.count)       // the kernel's random source
        let s = bytes.map { String(format: "%02x", $0) }.joined()
        guard let dir = try? stateDir() else { return nil }
        _ = SoftFail.value("remove the old reporter token") { try FileManager.default.removeItem(at: dir.appendingPathComponent("reporter.txt")) }
        return (try? SavedReports.create(Data((s + "\n").utf8), in: dir, name: "reporter.txt")) != nil ? s : nil
    }

    // path -> bytes of that log already confirmed sent, and path -> SHA-256 of the log's first bytes at that time: a log
    // that was rotated or rewritten and has since grown past the old offset starts with other bytes, and goes whole.
    static func offsets() -> [String: Int] { readMap("log-offsets.json") as? [String: Int] ?? [:] }
    static func heads() -> [String: String] { readMap("log-heads.json") as? [String: String] ?? [:] }
    private static func readMap(_ name: String) -> Any? {
        guard let dir = try? stateDir(), let data = try? ReportQueue.read(dir.appendingPathComponent(name), privateFile: true) else { return nil }
        return try? JSONSerialization.jsonObject(with: data)
    }
    private static func writeMap(_ map: Any, _ name: String) {
        guard let dir = try? stateDir(), let data = try? JSONSerialization.data(withJSONObject: map, options: [.sortedKeys]) else { return }
        _ = SoftFail.value("replace \(name)") { try FileManager.default.removeItem(at: dir.appendingPathComponent(name)) }
        _ = SoftFail.value("write \(name)") { try SavedReports.create(data, in: dir, name: name) }
    }
    static func saveOffsets(_ merged: [String: Int]) { writeMap(merged, "log-offsets.json") }
    static func headHash(_ data: Data, upTo n: Int) -> String { ReportQueue.hash(data.prefix(min(n, 4096))) }

    /// Under ReportQueue's 2 MB read limit, with room for the note on a shortened log.
    static let sendLimit = 1_900_000

    /// What one log sends: nil when it has not changed since its last confirmed send (same size, same first bytes).
    /// Otherwise the whole log, or, past `sendLimit`, its newest part headed by a note. `size` and `head` describe the
    /// snapshot read here, and become the log's record once the server confirms this send.
    static func snapshot(of file: URL, sentBytes: Int?, sentHead: String? = nil) -> (data: Data, size: Int, head: String, cut: Bool)? {
        guard let all = try? Data(contentsOf: file), !all.isEmpty else { return nil }
        let head = headHash(all, upTo: all.count)
        if sentBytes == all.count, sentHead == nil || sentHead == head { return nil }
        guard all.count > sendLimit else { return (all, all.count, head, false) }
        let keep = sendLimit - 200
        let note = "(this log is \(all.count) bytes: the first \(all.count - keep) are left out, this is its newest part)\n"
        return (Data(note.utf8) + all.suffix(keep), all.count, head, true)
    }

    /// One log of this send: the snapshot copy that goes up, and what the log's record becomes, written only when the
    /// server confirmed that very copy.
    struct Item { let send: URL; let log: String; let size: Int; let head: String }

    /// Every regular file directly in `logs` that changed, each as a snapshot copy in `dir`. The copy's name starts
    /// "log-", so it never meets a collector file of the same name; a copy that cannot be made is named in `missed`.
    static func freshLogs(in logs: URL, copyInto dir: URL) -> (files: [URL], items: [Item], missed: [String]) {
        let fm = FileManager.default, sent = offsets(), heads = heads()
        var items: [Item] = [], missed: [String] = []
        for f in (try? fm.contentsOfDirectory(at: logs, includingPropertiesForKeys: [.isRegularFileKey])) ?? []
        where (try? f.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true {
            guard let s = snapshot(of: f, sentBytes: sent[f.path], sentHead: heads[f.path]) else { continue }
            if let copy = try? SavedReports.create(s.data, in: dir, name: "log-" + f.lastPathComponent) {
                items.append(Item(send: copy, log: f.path, size: s.size, head: s.head))
            } else {
                missed.append(f.lastPathComponent)
            }
        }
        return (items.map(\.send), items, missed)
    }

    /// After a send: the offsets move only for the logs whose own file the server confirmed. A log left out by the
    /// upload limit, or refused, goes again next time (the confirmation marker is keyed by the file's own checksum).
    static func recordConfirmed(_ items: [Item]) {
        var off = offsets(), hd = heads()
        for i in items {
            guard let raw = try? ReportQueue.read(i.send, privateFile: false), ReportQueue.alreadySent(ReportQueue.hash(raw), besides: i.send) else { continue }
            off[i.log] = i.size; hd[i.log] = i.head
        }
        saveOffsets(off); writeMap(hd, "log-heads.json")
    }

    /// Marks every current log as handled (Clear old reports): nothing written before now goes up again.
    static func markAllHandled(in logs: URL) {
        var merged = offsets(), hd = heads()
        for f in (try? FileManager.default.contentsOfDirectory(at: logs, includingPropertiesForKeys: [.isRegularFileKey])) ?? []
        where (try? f.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true {
            if let all = try? Data(contentsOf: f) { merged[f.path] = all.count; hd[f.path] = headHash(all, upTo: all.count) }
        }
        saveOffsets(merged); writeMap(hd, "log-heads.json")
    }

    /// Asks the server to delete every report this install sent. Returns how many it removed, or nil when unreachable.
    static func forgetOnServer(token: String) -> Int? {
        guard token.range(of: #"^[0-9a-f]{32}$"#, options: .regularExpression) != nil,
              let url = URL(string: "https://nullmothsystems.com/api/forget") else { return nil }
        var req = URLRequest(url: url, timeoutInterval: 30)
        req.httpMethod = "POST"; req.httpBody = Data()
        req.setValue(token, forHTTPHeaderField: "X-Reporter")
        let done = DispatchSemaphore(value: 0)
        var removed: Int?
        timedSession(30).dataTask(with: req) { data, resp, _ in
            if (resp as? HTTPURLResponse)?.statusCode == 200, let data,
               let j = try? JSONSerialization.jsonObject(with: data) as? [String: Any] { removed = j["removed"] as? Int }
            done.signal()
        }.resume()
        _ = done.wait(timeout: .now() + 35)
        return removed
    }
}
