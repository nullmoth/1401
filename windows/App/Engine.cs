using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Security.Cryptography;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Text.RegularExpressions;

namespace A1401
{
    /// <summary>Runs the 1401 engine (portable Python + p1401, next to this exe) and streams its output.</summary>
    static class Engine
    {
        public static string Home { get { return AppDomain.CurrentDomain.BaseDirectory; } }
        public static string Python { get { return Path.Combine(Home, "engine", "python", "python.exe"); } }
        public static string AppDir { get { return Path.Combine(Home, "engine", "app"); } }
        // Never beside the exe: a OneDrive Desktop denies deleting there ("Access denied" on Check this PC)
        public static string Work { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "NullMoth", "1401"); } }
        public static string NullMothDir { get { return Path.Combine(Home, "NullMoth"); } }
        // Interpreter options for every engine process: isolated from the PC's own Python (see Run).
        internal const string PythonFlags = "-E -s -B -X utf8 -u";

        public static string Missing()
        {
            if (!File.Exists(Python)) return Loc.T("The engine folder is missing next to 1401.exe (engine\\python\\python.exe). Copy the whole 1401 folder, not just the exe.");
            if (!Directory.Exists(Path.Combine(AppDir, "p1401"))) return Loc.T("The engine folder is incomplete (engine\\app\\p1401).");
            return null;
        }

        /// <summary>Runs python -m args in engine\app; every output line goes to onLine (on a worker thread).</summary>
        internal static DurableReport.Outcome LastReport;

        static string integrityResult;   // null = not checked yet; "" = ok; otherwise the refusal text (checked once per run)

        /// <summary>The app runs elevated and starts Python from beside the exe, so a program running as an ordinary user must
        /// not be able to change anything that is then executed. Every engine file and the exe must hash to what
        /// BUILD-MANIFEST.json recorded at build time, and no *.py, *.pyd, *.dll or *.pth may sit under engine\ unlisted.
        /// Returns null when the folder matches, otherwise text for the user. Same rules as tools/engine_integrity.py.
        /// --skip-integrity on the command line is the only way past it, and it is a flag an administrator types.</summary>
        internal static string CheckEngineIntegrity()
        {
            if (integrityResult != null) return integrityResult.Length == 0 ? null : integrityResult;
            foreach (var arg in Environment.GetCommandLineArgs())
                if (arg == "--skip-integrity") { integrityResult = ""; return null; }
            var problems = new List<string>();
            try
            {
                var manifest = Path.Combine(Home, "BUILD-MANIFEST.json");
                if (!File.Exists(manifest) || new FileInfo(manifest).Length > 8 * 1024 * 1024)
                    problems.Add("BUILD-MANIFEST.json is missing or too large");
                else
                {
                    var value = new JavaScriptSerializer { MaxJsonLength = 8 * 1024 * 1024 }.Deserialize<Dictionary<string, object>>(File.ReadAllText(manifest));
                    object fileMap;
                    var files = value.TryGetValue("files", out fileMap) ? fileMap as Dictionary<string, object> : null;
                    if (files == null || files.Count == 0) problems.Add("BUILD-MANIFEST.json lists no files");
                    else
                    {
                        var listed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                        foreach (var item in files)
                        {
                            var name = item.Key;
                            if (name.StartsWith("/") || name.Contains(":") || name.Contains("\\") || Array.IndexOf(name.Split('/'), "..") >= 0)
                            { problems.Add("manifest names an unsafe path: " + name); continue; }
                            if (!(name.StartsWith("engine/") || name == "1401.exe")) continue;
                            listed.Add(name);
                            var path = Path.Combine(Home, name.Replace('/', Path.DirectorySeparatorChar));
                            var info = new FileInfo(path);
                            if (!info.Exists || (info.Attributes & FileAttributes.ReparsePoint) != 0) { problems.Add("missing: " + name); continue; }
                            using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
                            using (var hash = SHA256.Create())
                                if (BitConverter.ToString(hash.ComputeHash(file)).Replace("-", "").ToLowerInvariant() != ("" + item.Value))
                                    problems.Add("changed: " + name);
                        }
                        var engineDir = Path.Combine(Home, "engine");
                        if (Directory.Exists(engineDir))
                            foreach (var path in Directory.EnumerateFiles(engineDir, "*", SearchOption.AllDirectories))
                            {
                                var lower = path.ToLowerInvariant();
                                if (!(lower.EndsWith(".py") || lower.EndsWith(".pyd") || lower.EndsWith(".dll") || lower.EndsWith(".pth"))) continue;
                                var rel = path.Substring(Home.Length).TrimStart('\\', '/').Replace('\\', '/');
                                if (!listed.Contains(rel)) problems.Add("not in the build manifest: " + rel);
                            }
                    }
                }
            }
            catch (Exception error) { problems.Add("the check could not finish (" + error.GetType().Name + ", code " + error.HResult + ")"); }
            integrityResult = problems.Count == 0 ? "" :
                Loc.T("1401 will not start its engine: the files next to 1401.exe are not the ones this version was built with. Download 1401 again and unpack it into a new folder.")
                + "\r\n" + string.Join("\r\n", problems.GetRange(0, Math.Min(problems.Count, 8)).ToArray());
            return integrityResult.Length == 0 ? null : integrityResult;
        }

        /// <summary>True when no ordinary-user group can write into the folder the exe runs from. The elevated app runs the
        /// engine from here, so a user-writable folder lets an unprivileged program change what runs as administrator.</summary>
        internal static bool HomeIsAdminOnly()
        {
            try
            {
                var rules = Directory.GetAccessControl(Home).GetAccessRules(true, true, typeof(System.Security.Principal.SecurityIdentifier));
                var writable = System.Security.AccessControl.FileSystemRights.Write | System.Security.AccessControl.FileSystemRights.Modify
                    | System.Security.AccessControl.FileSystemRights.FullControl;
                foreach (System.Security.AccessControl.FileSystemAccessRule rule in rules)
                {
                    if (rule.AccessControlType != System.Security.AccessControl.AccessControlType.Allow) continue;
                    var sid = ((System.Security.Principal.SecurityIdentifier)rule.IdentityReference).Value;
                    if ((sid == "S-1-5-32-545" || sid == "S-1-5-11" || sid == "S-1-1-0") && (rule.FileSystemRights & writable) != 0) return false;
                }
                return true;
            }
            catch (Exception) { return false; }
        }

        static string InputFingerprints()
        {
            var text = new StringBuilder("fingerprint scope: files observed before this attempt; not executed-memory identity\r\n");
            foreach (var item in new[] {
                new[] { "app", Path.Combine(Home, "1401.exe") },
                new[] { "build-manifest", Path.Combine(Home, "BUILD-MANIFEST.json") },
                new[] { "engine-source", Path.Combine(AppDir, "p1401", "engine.py") },
                new[] { "upstream-pin", Path.Combine(AppDir, "upstream", "PINNED.json") },
                new[] { "iasl", Path.Combine(AppDir, "upstream", "OpCore-Simplify", "Scripts", "iasl.exe") }
            })
            {
                try
                {
                    var info = new FileInfo(item[1]);
                    if (!info.Exists || info.Length > 32 * 1024 * 1024 || (info.Attributes & FileAttributes.ReparsePoint) != 0)
                    { text.AppendLine(item[0] + ": unavailable"); continue; }
                    using (var file = new FileStream(item[1], FileMode.Open, FileAccess.Read, FileShare.Read))
                    using (var hash = SHA256.Create())
                        text.AppendLine(item[0] + ": SHA256 " + BitConverter.ToString(hash.ComputeHash(file)).Replace("-", "").ToLowerInvariant());
                }
                catch (Exception error) { text.AppendLine(item[0] + ": unavailable (" + error.GetType().Name + ", code " + error.HResult + ")"); }
            }
            try
            {
                var manifest = Path.Combine(Home, "BUILD-MANIFEST.json");
                if (File.Exists(manifest) && new FileInfo(manifest).Length <= 2 * 1024 * 1024)
                {
                    var value = new JavaScriptSerializer { MaxJsonLength = 2 * 1024 * 1024 }.Deserialize<Dictionary<string, object>>(File.ReadAllText(manifest));
                    object source;
                    if (value.TryGetValue("source_commit", out source) && Regex.IsMatch("" + source, @"\A[0-9a-f]{40}\z"))
                        text.AppendLine("manifest declared source commit: " + source);
                    object fileMap;
                    if (value.TryGetValue("files", out fileMap) && fileMap is Dictionary<string, object>)
                        foreach (var item in (Dictionary<string, object>)fileMap)
                            if (Regex.IsMatch(item.Key, @"\ANullMoth/(nullmoth-nvidia-\d+\.\d+\.\d+\.tar\.gz|1401-Mac-\d+\.\d+\.\d+\.zip)\z") &&
                                Regex.IsMatch("" + item.Value, @"\A[0-9a-f]{64}\z"))
                                text.AppendLine("manifest declared companion pin " + Path.GetFileName(item.Key) + ": " + item.Value);
                }
            }
            catch (Exception error) { text.AppendLine("manifest pins unavailable (" + error.GetType().Name + ", code " + error.HResult + ")"); }
            return text.ToString();
        }

        public static Task<int> Run(string args, Action<string> onLine)
        {
            return Task.Run(() =>
            {
                LastReport = null;
                string attempt = Guid.NewGuid().ToString("N");
                string stage = args.StartsWith("p1401.scan ", StringComparison.Ordinal) ? "scan" :
                    args.StartsWith("p1401 build ", StringComparison.Ordinal) ? "build" :
                    args.StartsWith("p1401.usbwriter ", StringComparison.Ordinal) ? "write" : "operation";
                string context = "app-reported distribution version: " + System.Windows.Forms.Application.ProductVersion + "\r\nengine identity: engine-source SHA256 observation below; no separate engine version is declared\r\nattempt: " + attempt + "\r\nstage: " + stage + "\r\noperation: " + args + "\r\n";
                var started = DurableReport.Save(Work, stage + "-start", System.Windows.Forms.Application.ProductVersion,
                    context + "state: attempt recorded before execution\r\n");
                if (!started.Saved)
                {
                    LastReport = started;
                    onLine(started.Failure + " The operation was not started.");
                    return 1;
                }
                var output = new StringBuilder();
                var sync = new object();
                bool truncated = false;
                Action<string> record = line =>
                {
                    lock (sync)
                    {
                        int left = DurableReport.MaxCharacters - output.Length;
                        if (left > 0) output.AppendLine(line.Length > left ? line.Substring(0, left) : line);
                        if (line.Length > left) truncated = true;
                    }
                    try { onLine(line); }
                    catch (Exception notification)
                    {
                        lock (sync)
                            if (output.Length < DurableReport.MaxCharacters - 256)
                                output.AppendLine("Output notification failed (" + notification.GetType().Name + ", code " + notification.HResult + "); local reporting continues.");
                    }
                };
                int exit = 1;
                try
                {
                    context += InputFingerprints();
                    var refused = CheckEngineIntegrity();
                    if (refused != null)
                    {
                        // the finally below still saves the report; the engine is never started
                        record("engine-integrity: REFUSED");
                        foreach (var refusal in refused.Split('\n')) record(refusal.TrimEnd('\r'));
                        return exit;
                    }
                    record("engine-integrity: ok");
                    if (!HomeIsAdminOnly()) record("engine-integrity: note: this folder can be changed by ordinary users; running 1401 from C:\\Program Files\\1401 closes that");
                    // The portable Python must see only its own packages. A PC with its own Python had PYTHONPATH and a
                    // user site-packages with an old certifi and a half-installed pywin32, and the bundled engine imported
                    // those ("module 'certifi' has no attribute 'where'", "win32com has no attribute '__gen_path__'").
                    // -E ignores every PYTHON* variable, -s skips the user site; -I is not usable here because -m p1401
                    // relies on the working directory being on the import path. -E also drops PYTHONIOENCODING and
                    // PYTHONDONTWRITEBYTECODE, so -X utf8 and -B carry those two instead.
                    var psi = new ProcessStartInfo(Python, PythonFlags + " -m " + args)
                    {
                        WorkingDirectory = AppDir, UseShellExecute = false, CreateNoWindow = true,
                        RedirectStandardOutput = true, RedirectStandardError = true,
                        StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
                    };
                    foreach (var name in new[] { "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "PYTHONEXECUTABLE", "PYTHONSAFEPATH" })
                        psi.EnvironmentVariables.Remove(name);
                    // The engine's own child processes (the scan worker) read the environment, so it says the same.
                    psi.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
                    psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                    psi.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"] = "1";
                    // The engine's pages and messages (the install guide, the stick-log fixes) follow the app's language;
                    // Windows has no LANG, so without this a Chinese PC got the app in Chinese and those pages in English.
                    psi.EnvironmentVariables["A1401_LANG"] = Loc.Language == "zh" ? "zh-CN" : "en";
                    using (var p = new Process { StartInfo = psi })
                    {
                        p.OutputDataReceived += (s, e) => { if (e.Data != null) record(e.Data); };
                        p.ErrorDataReceived += (s, e) => { if (e.Data != null) record(e.Data); };
                        p.Start(); p.BeginOutputReadLine(); p.BeginErrorReadLine();
                        p.WaitForExit();
                        exit = p.ExitCode;
                    }
                }
                catch (Exception error)
                {
                    record("Engine operation failed (" + error.GetType().Name + ", code " + error.HResult + "). Check the complete extracted app folder and send the saved local report.");
                    var cause = error.InnerException;
                    for (int depth = 0; cause != null && depth < 4; depth++, cause = cause.InnerException)
                        record("Engine exception cause (" + cause.GetType().Name + ", code " + cause.HResult + ").");
                }
                finally
                {
                    string saved;
                    lock (sync) saved = context + "exit code: " + exit + "\r\n" + output + (truncated ? "\r\n[output truncated]" : "");
                    LastReport = DurableReport.Save(Work, stage + "-final", System.Windows.Forms.Application.ProductVersion, saved);
                }
                return exit;
            });
        }

        // One argument for the Windows command line (CommandLineToArgvW / the C runtime rules): a run of backslashes is
        // literal unless a quote follows it, so before a quote, and before the closing quote, each one is doubled. The
        // old form left "E:\" (a drive root from the folder picker) as "E:\" whose last \" read as a literal quote, so
        // the path ran into the next option.
        public static string Q(string s)
        {
            var b = new System.Text.StringBuilder("\"");
            int slashes = 0;
            foreach (char c in s ?? "")
            {
                if (c == '\\') { slashes++; continue; }
                if (c == '"') { b.Append('\\', slashes * 2 + 1); b.Append('"'); }
                else { b.Append('\\', slashes); b.Append(c); }
                slashes = 0;
            }
            b.Append('\\', slashes * 2);
            return b.Append('"').ToString();
        }
    }
}
