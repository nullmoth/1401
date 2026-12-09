// 1401
// Copyright (c) 2026 NullMoth Systems. SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
import Foundation

/// A step that may fail without stopping what the user asked for (a leftover file that is not removed, a log copy that
/// is not written) still leaves one line in the system log naming what failed and why, instead of vanishing the way a
/// bare `try?` does. It returns nil on failure exactly as `try?` does, so a caller's handling is unchanged.
enum SoftFail {
    @discardableResult
    static func value<T>(_ what: String, _ body: () throws -> T) -> T? {
        do { return try body() } catch {
            NSLog("1401: %@ failed: %@", what, String(describing: error))
            return nil
        }
    }
}
