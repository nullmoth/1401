import Foundation

// WebLock.ours: the bridge pages are the app's own Resources files and nothing else, after ".." and symlinks.
var fails = 0
func check(_ name: String, _ ok: Bool) { print((ok ? "ok   " : "FAIL ") + name); if !ok { fails += 1 } }

let tmp = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("weblock-\(getpid())")
let res = tmp.appendingPathComponent("Resources"), outside = tmp.appendingPathComponent("Elsewhere")
try? FileManager.default.createDirectory(at: res, withIntermediateDirectories: true)
try? FileManager.default.createDirectory(at: outside, withIntermediateDirectories: true)
FileManager.default.createFile(atPath: res.appendingPathComponent("index.html").path, contents: Data())
FileManager.default.createFile(atPath: outside.appendingPathComponent("evil.html").path, contents: Data())
try? FileManager.default.createSymbolicLink(at: res.appendingPathComponent("link.html"), withDestinationURL: outside.appendingPathComponent("evil.html"))
let lock = WebLock(root: res)

check("the app's own page is trusted", lock.ours(res.appendingPathComponent("index.html")))
check("negative: a file outside Resources is not", !lock.ours(outside.appendingPathComponent("evil.html")))
check("negative: .. out of Resources is not", !lock.ours(URL(fileURLWithPath: res.path + "/../Elsewhere/evil.html")))
check("negative: a symlink inside Resources that points outside is not", !lock.ours(res.appendingPathComponent("link.html")))
check("negative: a sibling folder sharing the prefix is not", !lock.ours(URL(fileURLWithPath: res.path + "Evil/index.html")))
check("negative: https is not", !lock.ours(URL(string: "https://example.com/index.html")))
check("negative: no URL is not", !lock.ours(nil))
try? FileManager.default.removeItem(at: tmp)
exit(fails == 0 ? 0 : 1)
