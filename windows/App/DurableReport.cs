using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

namespace A1401
{
    // Local diagnostic files survive restart and upload failure. Saving never sends a report.
    static class DurableReport
    {
        internal const int MaxCharacters = 500000;
        internal sealed class Outcome
        {
            internal string Path, Failure;
            internal bool Saved { get { return Path != null; } }
        }
        internal static string Clean(string value)
        {
            return CleanPersonal(CleanIdentity(value, Environment.UserName, Environment.MachineName,
                Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)), PersonalNames());
        }

        // Words that are also ordinary words in logs: an account called "Home" or a name part "Intel" would otherwise
        // rewrite that word in every line, and the scan and the stick logs would stop being readable.
        internal static readonly HashSet<string> CommonNameWords = new HashSet<string>(new[] {
            "shared", "guest", "root", "daemon", "nobody", "admin", "administrator", "user", "users", "test", "mac", "macos",
            "home", "default", "apple", "kernel", "system", "network", "wifi", "wi-fi", "office", "router", "internet",
            "netgear", "linksys", "tp-link", "asus", "xfinity", "att", "verizon", "nvidia", "intel", "amd", "radeon", "geforce",
            "public", "private", "local", "library", "developer", "work", "school", "hotspot", "iphone", "ipad", "windows",
            "microsoft", "owner", "defaultaccount", "wdagutilityaccount", "default user", "all users", "desktop.ini" },
            StringComparer.OrdinalIgnoreCase);

        // Each part of a full name ("Jane", "Quincy", "Example"): a first or last name alone identifies the person as much
        // as the whole name does. Parts of two letters or fewer and common words are left.
        internal static IEnumerable<string> NameParts(string full)
        {
            return Regex.Split(full ?? "", @"[^\p{L}]+").Where(p => p.Length > 2 && !CommonNameWords.Contains(p));
        }

        // (name, full name) of each local account: set by the app at start (SystemChecks.LocalAccounts, WMI), left null
        // where this file is compiled on its own (the report fixtures), which then reads only the account folders
        internal static Func<List<string[]>> LocalAccounts;
        static Dictionary<string, string> personal;
        static readonly object personalLock = new object();

        // Every name that identifies the person rather than the hardware, read once per run: every account folder under
        // C:\Users, each local account's name and full name and each part of that full name, and every Wi-Fi network this
        // PC has joined. Before, reports removed only the signed-in account's login name and the PC's name, so a full name
        // or a network name in a log or on the stick went out as written. Each lookup is bounded; a lookup that fails
        // only leaves its names out.
        internal static IDictionary<string, string> PersonalNames()
        {
            lock (personalLock)
            {
                if (personal != null) return personal;
                var names = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                Action<string, string> add = (n, r) => { n = (n ?? "").Trim(); if (n.Length > 2 && n.Length <= 256 && !CommonNameWords.Contains(n)) names[n] = r; };
                try
                {
                    var users = Path.Combine(Path.GetPathRoot(Environment.GetFolderPath(Environment.SpecialFolder.Windows)) ?? "C:\\", "Users");
                    foreach (var d in Directory.GetDirectories(users)) add(Path.GetFileName(d), "user");
                }
                catch (Exception) { }
                var lookup = LocalAccounts;
                var wmi = lookup == null ? null : System.Threading.Tasks.Task.Run(lookup);
                try
                {
                    if (wmi != null && wmi.Wait(10000))
                        foreach (var a in wmi.Result)
                        {
                            add(a[0], "user"); add(a[1], "user");
                            foreach (var part in NameParts(a[1])) add(part, "user");
                        }
                }
                catch (Exception) { }
                foreach (var part in NameParts(Environment.UserName)) add(part, "user");
                foreach (var ssid in WifiProfiles()) if (ssid.Length > 3) add(ssid, "[wifi]");
                personal = names;
                return personal;
            }
        }

        // The Wi-Fi profiles this PC has joined (netsh wlan show profiles): every "<label> : <name>" line after the dashed
        // rule, so a Windows in another language reads the same. Bounded to 10 s.
        static IEnumerable<string> WifiProfiles()
        {
            var output = "";
            try
            {
                var psi = new System.Diagnostics.ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "netsh.exe"), "wlan show profiles")
                { UseShellExecute = false, RedirectStandardOutput = true, CreateNoWindow = true, StandardOutputEncoding = Encoding.UTF8 };
                using (var p = System.Diagnostics.Process.Start(psi))
                {
                    var read = p.StandardOutput.ReadToEndAsync();
                    if (!read.Wait(10000)) { try { p.Kill(); } catch (Exception) { } return new string[0]; }
                    output = read.Result;
                }
            }
            catch (Exception) { return new string[0]; }
            return ParseWifiProfiles(output);
        }

        internal static List<string> ParseWifiProfiles(string output)
        {
            var list = new List<string>(); bool after = false;
            foreach (var line in (output ?? "").Replace("\r", "").Split('\n'))
            {
                if (Regex.IsMatch(line, @"^\s*-{4,}\s*$")) { after = true; continue; }
                var m = Regex.Match(line, @"^\s{2,}[^:]+:\s(.+)$");
                if (after && m.Success) list.Add(m.Groups[1].Value.Trim());
            }
            return list;
        }

        // Emails, macOS home paths (/Users/<name>, from logs a Mac wrote to the stick) and the personal names, each name
        // only as a whole word and in any letter case. A hardware word stays where it names hardware.
        internal static string CleanPersonal(string value, IDictionary<string, string> names)
        {
            value = value ?? "";
            value = Regex.Replace(value, @"[A-Za-z0-9._%+-]+@[A-Za-z][A-Za-z0-9-]*(?:\.[A-Za-z0-9-]+)*\.(?!(?:dylib|kext|framework|bundle|plist|txt|log|ips|json|app|so|o|dll|exe|sys)\b)[A-Za-z]{2,}\b", "[email]");
            value = Regex.Replace(value, @"/Users/(?!Shared\b)[^/\s""':]+", "~");   // as the Mac app writes it
            if (names == null) return value;
            foreach (var kv in names.Where(k => k.Key.Length > 2).OrderByDescending(k => k.Key.Length))
            {
                var current = value;
                value = Regex.Replace(current, @"(?<![\p{L}\p{N}_.-])" + Regex.Escape(kv.Key) + @"(?![\p{L}\p{N}_.-])",
                    m => HardwareLiteral(current, m) ? m.Value : kv.Value, RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
            }
            return value;
        }

        // Explicit fields and home paths retain their privacy meaning even when an account shares a vendor word.
        internal static string CleanIdentity(string value, string user, string host, string home)
        {
            value = value ?? "";
            if (!string.IsNullOrEmpty(home) && home.Length > 3)
            {
                value = Regex.Replace(value, Regex.Escape(home.Replace("\\", "\\\\")), "%USERPROFILE%", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
                value = Regex.Replace(value, Regex.Escape(home), "%USERPROFILE%", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
            }
            value = Regex.Replace(value, @"(?i)[a-z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)[^\\/\r\n""\t]+", "%USERPROFILE%");
            var identities = new[] { new[] { user, "user", "user(?:name)?|account|login" },
                                     new[] { host, "this-pc", "host(?:name)?|computer(?: name)?|machine(?: name)?|pc" } };
            foreach (var identity in identities)
            {
                var name = identity[0];
                if (string.IsNullOrEmpty(name) || name.Length > 256) continue;
                var escaped = Regex.Escape(name);
                var fields = @"(?i)(\b(?:" + identity[2] + @")\b[""']?\s*(?:[:=]\s*[""']?|\s+))" + escaped + @"(?![\p{L}\p{N}_.-])";
                value = Regex.Replace(value, fields, m => m.Groups[1].Value + identity[1], RegexOptions.CultureInvariant);
                if (identity[1] == "this-pc")
                {
                    value = Regex.Replace(value, @"(\\{2,4})" + escaped + @"(?=\\)", m => m.Groups[1].Value + identity[1], RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
                    value = Regex.Replace(value, @"(https?://)" + escaped + @"(?=[/:?#]|$)", m => m.Groups[1].Value + identity[1], RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
                }
            }
            foreach (var identity in identities)
            {
                var name = identity[0];
                if (string.IsNullOrEmpty(name) || name.Length <= 2 || name.Length > 256) continue;
                var escaped = Regex.Escape(name);
                value = Regex.Replace(value, @"(?<![\p{L}\p{N}_])" + escaped + @"(?![\p{L}\p{N}_])", m =>
                {
                    if (HardwareLiteral(value, m)) return m.Value;
                    return identity[1];
                }, RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
            }
            return value;
        }

        static readonly HashSet<string> HardwareVendors = new HashSet<string>(new[] { "Apple", "Intel", "AMD", "NVIDIA", "Microsoft", "Realtek", "Broadcom", "Qualcomm", "MediaTek",
                "ASUS", "ASUSTeK", "ASRock", "Dell", "Lenovo", "HP", "Gigabyte", "MSI", "Acer", "AuthenticAMD", "GenuineIntel" }, StringComparer.OrdinalIgnoreCase);

        static bool HardwareLiteral(string text, Match match)
        {
            if (!HardwareVendors.Contains(match.Value)) return false;
            int lower = Math.Max(0, match.Index - 160);
            int start = match.Index > 0 ? text.LastIndexOf('\n', match.Index - 1, match.Index - lower) : -1;
            start = Math.Max(lower, start + 1);
            string before = text.Substring(start, match.Index - start);
            int afterIndex = match.Index + match.Length;
            string after = text.Substring(afterIndex, Math.Min(96, text.Length - afterIndex));
            if (Regex.IsMatch(match.Value, @"(?i)\A(?:apple|nvidia|intel|microsoft|amd)\z") &&
                Regex.IsMatch(before, @"(?i)(?:^|[^a-z0-9_.-])com\.$") && after.StartsWith(".", StringComparison.Ordinal)) return true;
            if (string.Equals(match.Value, "NVIDIA", StringComparison.OrdinalIgnoreCase) &&
                (after.StartsWith("-macos-driver", StringComparison.OrdinalIgnoreCase) ||
                 (before.EndsWith("nullmoth-", StringComparison.OrdinalIgnoreCase) && Regex.IsMatch(after, @"^-[0-9]+\.[0-9]+\.[0-9]+\.tar\.gz")))) return true;
            if (Regex.IsMatch(before, @"(?i)(?:[""']?(?:manufacturer|vendor|board|motherboard|cpu|gpu|processor name)[""']?\s*[:=]\s*[""']?)$")) return true;
            // Only documented product/identifier prefixes receive the same treatment outside a typed field.
            return Regex.IsMatch(after, @"(?i)^\s*(?:\(R\)|\(0x[0-9a-f]+\)|GeForce\b|Quadro\b|RTX\b|GTX\b|Ryzen\b|Radeon\b|Core\b|UHD\b|Iris\b|HD Graphics\b|Wi-Fi\b|Wireless\b|Ethernet\b)");
        }
        static void RealParents(string directory)
        {
            for (var current = new DirectoryInfo(directory); current != null; current = current.Parent)
                if (current.Exists && (current.Attributes & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("A diagnostic parent is a reparse point.");
        }
        internal static Outcome Save(string work, string kind, string version, string text)
        {
            string temporary = null;
            try
            {
                if (!Regex.IsMatch(kind ?? "", @"\A[a-z][a-z0-9-]{0,31}\z"))
                    throw new ArgumentException("Invalid diagnostic stage.");
                var directory = System.IO.Path.Combine(work, "diagnostic-reports");
                RealParents(directory);
                Directory.CreateDirectory(directory);
                RealParents(directory);
                string stem = DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ") + "-" + kind + "-" + Guid.NewGuid().ToString("N");
                string path = System.IO.Path.Combine(directory, stem + ".txt");
                temporary = path + ".partial";
                var raw = text ?? "";
                bool truncated = raw.Length > MaxCharacters;
                var clean = Clean(truncated ? raw.Substring(0, MaxCharacters) : raw);
                if (truncated) clean += "\r\n[report truncated at local diagnostic limit]\r\n";
                var bytes = new UTF8Encoding(false).GetBytes("1401 " + Clean(version) + " local " + kind + " report\r\n" + clean);
                using (var file = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None, 4096, FileOptions.WriteThrough))
                {
                    file.Write(bytes, 0, bytes.Length);
                    file.Flush(true);
                }
                RealParents(directory);
                File.Move(temporary, path);
                temporary = null;
                return new Outcome { Path = path };
            }
            catch (Exception error)
            {
                return new Outcome { Failure = "The local diagnostic report could not be saved (" + error.GetType().Name + ", code " + error.HResult + "). Check free space and access to the app data folder, then retry. No saved report is claimed." };
            }
            finally
            {
                if (temporary != null) { try { File.Delete(temporary); } catch (IOException) { } catch (UnauthorizedAccessException) { } }
            }
        }
        internal static string[] Find(string work)
        {
            var directory = System.IO.Path.Combine(work, "diagnostic-reports");
            RealParents(directory);
            if (!Directory.Exists(directory)) return new string[0];
            return Directory.GetFiles(directory, "*.txt", SearchOption.TopDirectoryOnly)
                .Where(p => Regex.IsMatch(System.IO.Path.GetFileName(p), @"\A\d{8}T\d{9}Z-[a-z][a-z0-9-]{0,31}-[0-9a-f]{32}\.txt\z") &&
                            (File.GetAttributes(p) & FileAttributes.ReparsePoint) == 0)
                .OrderByDescending(p => System.IO.Path.GetFileName(p), StringComparer.Ordinal).Take(12).ToArray();
        }
        internal static bool IsLocal(string work, string path)
        {
            return string.Equals(System.IO.Path.GetDirectoryName(System.IO.Path.GetFullPath(path)),
                System.IO.Path.GetFullPath(System.IO.Path.Combine(work, "diagnostic-reports")), StringComparison.OrdinalIgnoreCase);
        }
    }
}
