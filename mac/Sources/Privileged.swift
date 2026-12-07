import Foundation

/// Runs a shell command as root through the macOS administrator password prompt, OFF the main thread.
///
/// WAS: NSAppleScript. It is not thread-safe, so Send logs ran it on the main thread, and the whole app froze for as
/// long as log collection took (minutes, with tens of MB of output pulled back through the AppleScript result); users
/// force-quit it. Setup ran it on a background queue instead, where its password panel could hang unseen.
/// /usr/bin/osascript is its own process: the password panel works from any thread, the app keeps drawing, and the
/// command's output goes to a file instead of through the AppleScript result.
enum Privileged {
    struct Result {
        let output: String       // everything the command printed (stdout and stderr)
        let error: String?       // why it did not run or did not finish; nil when it ran
        let cancelled: Bool      // the user pressed Cancel at the password prompt
    }

    /// The one way a value is put inside a single-quoted word of a root shell line: every quote closes the word, is written
    /// as an escaped quote, and opens it again. Everything else (spaces, $, backticks, newlines, backslashes) is literal
    /// inside single quotes, so a value always reaches the command as exactly one argument.
    static func shellQuote(_ s: String) -> String { "'" + s.replacingOccurrences(of: "'", with: "'\\''") + "'" }

    /// The AppleScript source that runs `shell` through "do shell script": backslash and double quote are escaped for
    /// AppleScript's own string syntax. Factored out of run() so a test can build the exact source and run it.
    static func appleScriptSource(shell: String, admin: Bool) -> String {
        "do shell script \"" + shell.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
            + (admin ? "\" with administrator privileges" : "\"")
    }

    /// A command that runs one of this app's own scripts as root, refusing first if anyone but the owner could have
    /// changed it. The scripts run from the app bundle, wherever the user keeps the app; if that folder or any folder
    /// above it is writable by other users, another account could replace the script between launch and the password
    /// prompt and have it run as root. The check runs inside the root shell, immediately before the script, so nothing
    /// can change between the check and the run. /Applications is group-admin writable by Apple's convention, so only
    /// the world-write bit is refused, the same rule the crash-check login item uses (nullmoth-setup.sh).
    ///
    /// The app bundle belongs to this user, so a program running as this user could still replace a script while the
    /// password prompt is up. The root shell therefore copies the bundle's resources into a folder only it can write,
    /// checks every copy against the hashes compiled into the app, and runs only from that folder. Paths into the
    /// bundle in `args` are rewritten to the copies, so a file a script installs is the one that was checked.
    static func bundleScript(_ script: String, _ args: [String], env: String = "", table: [String: String] = BundleHashes.table) -> String {
        let q = shellQuote
        let guardShell = "p=\(q(script)); "
            + "d=$(cd \"$(/usr/bin/dirname \"$p\")\" 2>/dev/null && pwd -P) || { echo \"STOP: cannot find $p\"; exit 97; }; "
            + "m=$(/usr/bin/stat -f %Lp \"$d/$(/usr/bin/basename \"$p\")\") || exit 97; "
            + "case \"$m\" in *[2367]) echo \"STOP: $p can be changed by other users; move 1401 into Applications\"; exit 97;; esac; "
            + "while :; do m=$(/usr/bin/stat -f %Lp \"$d\") || exit 97; "
            + "case \"$m\" in *[2367]) echo \"STOP: $d can be changed by other users; move 1401 into Applications\"; exit 97;; esac; "
            + "[ \"$d\" = / ] && break; d=$(/usr/bin/dirname \"$d\"); done; "
        let dir = (script as NSString).deletingLastPathComponent, name = (script as NSString).lastPathComponent
        guard table[name] != nil else {
            return "echo \"STOP: this build of 1401 has no check for \(name)\"; (exit 97)"
        }
        let names = table.keys.sorted()
        let sums = names.map { "\(table[$0]!)  \($0)\\n" }.joined()
        let copyArgs = args.map { a -> String in
            a.hasPrefix(dir + "/") ? "\"$r\"/" + q(String(a.dropFirst(dir.count + 1))) : q(a)
        }.joined(separator: " ")
        let verified = "r=$(/usr/bin/mktemp -d /var/tmp/1401-run.XXXXXX) || { echo \"STOP: no private folder\"; exit 97; }; "
            + "for f in \(names.map(q).joined(separator: " ")); do /bin/cp \(q(dir))/\"$f\" \"$r/\" || { /bin/rm -rf \"$r\"; echo \"STOP: cannot copy $f\"; exit 97; }; done; "
            + "/bin/chmod 755 \"$r\"; "
            + "(cd \"$r\" && /usr/bin/printf '\(sums)' | /usr/bin/env -u PERL5LIB -u PERL5OPT /usr/bin/shasum -a 256 --status -c -) "
            + "|| { /bin/rm -rf \"$r\"; echo \"STOP: 1401's scripts were changed after it was built. Reinstall 1401.\"; exit 97; }; "
        return guardShell + verified + env + "/bin/bash \"$r\"/\(q(name)) " + copyArgs + "; rc=$?; /bin/rm -rf \"$r\"; (exit $rc)"
    }

    /// The environment a root command starts with: nothing from this app's own. "do shell script" hands the calling
    /// process's whole environment to the shell, with administrator privileges too, so whatever a program running as this
    /// user put there (launchctl setenv, or starting 1401 itself) reached the root shell: BASH_ENV made every /bin/bash run
    /// a file of its choosing before the script, an exported shell function named cp, cd or rm replaced that command in the
    /// checks and in the scripts, and the scripts' test variables (NULLMOTH_STATE_DIR, NULLMOTH_GM_PYTHON) moved root's files
    /// and interpreter into folders that user can write. The hash check in bundleScript is worth nothing if the shell that
    /// runs it is not clean. /usr/bin/env is named by its full path, so no shell function can stand in for it, and it starts
    /// a fresh /bin/sh with only these variables. A value a script needs is passed inside the command (bundleScript's env).
    static let rootEnv = ["PATH=/usr/bin:/bin:/usr/sbin:/sbin", "HOME=/var/root", "USER=root", "LOGNAME=root", "SHELL=/bin/sh",
                          "LANG=en_US.UTF-8"]

    /// The environment the password prompt's process (osascript) starts with: a short fixed list, never this app's own.
    /// "do shell script" starts an outer /bin/sh, as root, with osascript's environment, and that shell runs BEFORE the
    /// clean line below can start its own: bash reads SHELLOPTS from the environment, and with xtrace in it expands PS4
    /// (command substitution included) ahead of every command. A program running as this user that set SHELLOPTS and PS4
    /// (launchctl setenv, or starting the app itself) ran its code as root at the next administrator action (measured:
    /// the marker printed before /usr/bin/env ran). Only names that carry no meaning to a shell are passed on.
    static let promptKeep = ["HOME", "USER", "LOGNAME", "TMPDIR", "__CF_USER_TEXT_ENCODING"]
    static func promptEnvironment(_ env: [String: String] = ProcessInfo.processInfo.environment) -> [String: String] {
        var out = ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8"]
        for k in promptKeep { if let v = env[k] { out[k] = v } }
        return out
    }

    /// The line "do shell script" runs. root writes the output, then hands the file back to this user so the app can read
    /// and delete it. The folder belongs to this user, so any program running as this user can swap output.txt for a
    /// symlink while the password prompt is up. A plain ">" then truncated the symlink's target as root, and chown followed
    /// it and handed that file (for example /etc/sudoers) to this user. noclobber (set -C) makes root create the file
    /// itself and refuse one that already exists, symlink or not, and chown -h never follows a link. `clean` (every
    /// administrator run) starts the line in the environment above instead of the caller's.
    static func rootShell(_ command: String, outPath: String, uid: uid_t, clean: Bool) -> String {
        let q = shellQuote
        let body = "set -C; { \(command) ; } > \(q(outPath)) 2>&1; /usr/sbin/chown -h \(uid) \(q(outPath)); exit 0"
        guard clean else { return body }
        return "/usr/bin/env -i " + rootEnv.map(q).joined(separator: " ") + " /bin/sh -c " + q(body)
    }

    /// `started` is called once, from a background thread, when the command has begun: root creates the output file only
    /// after the password was accepted, so its appearance is the end of "Waiting for your Mac password". Send logs used
    /// to show that sentence for the whole collection (minutes), which read as a hang (1401 #369, #373, #525).
    static func run(_ command: String, timeout: TimeInterval, admin: Bool = true, started: (() -> Void)? = nil) -> Result {
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent("1401-run-" + UUID().uuidString)
        do { try fm.createDirectory(at: dir, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700]) }
        catch { return Result(output: "", error: "Could not make a temporary folder: \(error.localizedDescription)", cancelled: false) }
        defer { try? fm.removeItem(at: dir) }
        let out = dir.appendingPathComponent("output.txt")
        let shell = rootShell(command, outPath: out.path, uid: getuid(), clean: admin)
        let source = appleScriptSource(shell: shell, admin: admin)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-e", source]
        p.environment = promptEnvironment()
        let err = Pipe()
        p.standardError = err
        p.standardOutput = FileHandle.nullDevice
        let finished = DispatchSemaphore(value: 0)
        let over = NSLock()
        var done = false
        p.terminationHandler = { _ in over.lock(); done = true; over.unlock(); finished.signal() }
        do { try p.run() } catch {
            return Result(output: "", error: "Could not start the password prompt: \(error.localizedDescription)", cancelled: false)
        }
        if let started = started {
            DispatchQueue.global().async {
                let limit = Date().addingTimeInterval(timeout)
                while Date() < limit {
                    over.lock(); let ended = done; over.unlock()
                    if ended { return }
                    if fm.fileExists(atPath: out.path) { started(); return }
                    Thread.sleep(forTimeInterval: 0.25)
                }
            }
        }
        let timedOut = finished.wait(timeout: .now() + timeout) == .timedOut
        if timedOut { p.terminate(); _ = finished.wait(timeout: .now() + 5) }
        let stderr = String(decoding: err.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        let output = (try? String(contentsOf: out, encoding: .utf8)) ?? ""
        if timedOut { return Result(output: output, error: "Stopped after \(Int(timeout / 60)) minutes without finishing.", cancelled: false) }
        // osascript reports Cancel at the password prompt as error -128 ("User canceled.")
        let cancelled = stderr.contains("-128")
        if p.terminationStatus != 0 {
            return Result(output: output, error: cancelled ? "Cancelled at the password prompt." : stderr.trimmingCharacters(in: .whitespacesAndNewlines), cancelled: cancelled)
        }
        return Result(output: output, error: nil, cancelled: false)
    }
}
