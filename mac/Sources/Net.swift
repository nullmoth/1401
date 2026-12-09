// 1401
// Copyright (c) 2026 NullMoth Systems. SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

import Foundation

/// A session of its own with an explicit timeout: for a request that is waited on with a semaphore, so the wait is
/// bounded by the session too and no handler depends on the shared session's serial queue.
/// `resource` bounds a whole transfer (a download); without it only the idle time of each request is bounded.
func timedSession(_ timeout: TimeInterval, resource: TimeInterval? = nil) -> URLSession {
    let config = URLSessionConfiguration.ephemeral
    config.timeoutIntervalForRequest = timeout
    if let resource { config.timeoutIntervalForResource = resource }
    return URLSession(configuration: config)
}

// A small, bounded https GET used to fetch an update's detached signature before unpacking it. Returns nil on any
// non-200, non-https, timeout, or transport error. Runs off the main thread (the updater's completion handlers do).
// It uses a session of its own, never URLSession.shared: the app update calls this from inside a shared-session
// completion handler, and the shared session runs its handlers on one serial queue. A nested shared-session task's
// handler could not run until the outer one returned, so the wait below always expired and every app update ended
// with "could not download the update's signature" while the file sat on the release page (user report 10-17).
func syncGet(_ url: URL, timeout: TimeInterval) -> Data? {
    guard url.scheme == "https" else { return nil }
    var out: Data? = nil
    let sem = DispatchSemaphore(value: 0)
    let config = URLSessionConfiguration.ephemeral
    config.timeoutIntervalForRequest = timeout
    let session = URLSession(configuration: config)
    var rq = URLRequest(url: url); rq.timeoutInterval = timeout
    session.dataTask(with: rq) { d, resp, _ in
        if (resp as? HTTPURLResponse)?.statusCode == 200 { out = d }
        sem.signal()
    }.resume()
    _ = sem.wait(timeout: .now() + timeout + 5)
    session.finishTasksAndInvalidate()
    return out
}
