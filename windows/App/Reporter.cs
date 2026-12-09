// 1401
// Copyright (c) 2026 NullMoth Systems. SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

using System;
using System.Collections.Generic;
using System.IO;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace A1401
{
    // One install's sends: a random token, made once from the system's cryptographic random source and never from the
    // PC, the account or the network, rides with every upload so nullmothsystems.com keeps only this install's newest
    // send. "Clear my old reports" asks the server to delete every report this install sent, then starts a new token.
    // The token changes only when the server confirmed: a new one would leave the old reports out of reach.
    internal static class Reporter
    {
        static string FilePath
        {
            get
            {
                var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "NullMoth");
                Directory.CreateDirectory(dir);
                return Path.Combine(dir, "reporter.txt");
            }
        }

        internal static bool Valid(string s) => s != null && Regex.IsMatch(s, "^[0-9a-f]{32}$");

        internal static string Token()
        {
            try
            {
                if (File.Exists(FilePath))
                {
                    var s = File.ReadAllText(FilePath).Trim();
                    if (Valid(s)) return s;
                }
                return Rotate();
            }
            catch (Exception) { return ""; }   // no token: the upload goes without one, as before
        }

        internal static string Rotate()
        {
            var b = new byte[16];
            using (var r = System.Security.Cryptography.RandomNumberGenerator.Create()) r.GetBytes(b);
            var s = BitConverter.ToString(b).Replace("-", "").ToLowerInvariant();
            File.WriteAllText(FilePath, s + "\n");
            return s;
        }

        // How many reports the server deleted, or -1 when it could not be reached or refused.
        internal static int Forget(out string why)
        {
            why = "";
            var token = Token();
            if (!Valid(token)) { why = "no reporter token on this PC"; return -1; }
            try
            {
                System.Net.ServicePointManager.SecurityProtocol |= System.Net.SecurityProtocolType.Tls12;
                var req = (System.Net.HttpWebRequest)System.Net.WebRequest.Create("https://nullmothsystems.com/api/forget");
                req.Method = "POST"; req.Timeout = 30000; req.ContentLength = 0;
                req.Headers.Add("X-Reporter", token);
                using (var resp = (System.Net.HttpWebResponse)req.GetResponse())
                using (var rd = new StreamReader(resp.GetResponseStream()))
                {
                    var j = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(rd.ReadToEnd());
                    if (j != null && j.ContainsKey("removed") && j["removed"] is int n) { Rotate(); return n; }
                    why = "the server gave no count"; return -1;
                }
            }
            catch (Exception e) { why = e.Message; return -1; }
        }
    }
}
