import Foundation
import WebKit

/// The app's pages talk to a root shell through their script message handlers ("nm", "nmset"). A page from anywhere
/// else must never get that bridge: WebKit hands every frame of a web view the same handlers, so one navigation to a
/// remote page (a link clicked inside the window, a redirect) would let that page post the same messages ours do.
/// The web views therefore load only the app's own bundled pages, open https links in the default browser instead,
/// and every handler drops a message that did not come from the main frame of one of those pages.
final class WebLock: NSObject, WKNavigationDelegate {
    let root: URL
    init(root: URL) { self.root = root.standardizedFileURL.resolvingSymlinksInPath() }

    /// A file inside the app's own Resources folder, after resolving symlinks and "..".
    func ours(_ url: URL?) -> Bool {
        guard let u = url, u.isFileURL else { return false }
        let p = u.standardizedFileURL.resolvingSymlinksInPath().path
        return p == root.path || p.hasPrefix(root.path + "/")
    }

    /// The bridge only answers the main frame of a bundled page.
    func trusted(_ m: WKScriptMessage) -> Bool { m.frameInfo.isMainFrame && ours(m.frameInfo.request.url) }

    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if ours(a.request.url) { decisionHandler(.allow); return }
        if a.navigationType == .linkActivated, let u = a.request.url, u.scheme == "https" { NSWorkspace.shared.open(u) }
        decisionHandler(.cancel)
    }
}
