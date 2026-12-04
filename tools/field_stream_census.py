"""Read-only census of how long Apple download streams last before a network cuts them, from collected write logs.

Usage: python3 tools/field_stream_census.py <folder with dated subfolders of NM-*.txt> [--json out.json]

For every log that ends in the "Last connections:" trail it records the first connection (how many bytes one full stream
delivered before the cut) and whether the later windowed connections delivered bytes, were answered 206 with an empty body,
or were refused. It prints distributions only: no file names, ids, paths or serials leave this script. Used to set the
window ladder and timeouts in p1401/apple.py from measurements instead of guesses."""
import collections
import glob
import json
import os
import re
import sys

FIRST = re.compile(r"connection at 0 gave (\d+) B, then (\w+)")
LATER = re.compile(r"connection at (\d+) gave (\d+) B, then (\w+)([^;]{0,200})")
AFTER = re.compile(r"after (\d+) resumed connections, (\d+) in a row")
VERSION = re.compile(r"^1401 (\d+\.\d+\.\d+)", re.M)
BUCKETS = [(0, "0"), (1, "<=64 KiB"), (65537, "<=256 KiB"), (262145, "<=1 MiB"), (1048577, "1 MiB exactly+"),
           (1 << 22, ">4 MiB")]


def bucket(n):
    if n == 1 << 20:
        return "exactly 1 MiB"
    name = BUCKETS[0][1]
    for low, label in BUCKETS:
        if n >= low:
            name = label
    return name


def scan(root):
    first = collections.Counter(); shape = collections.Counter(); versions = collections.Counter()
    window_hits = collections.Counter(); logs = 0
    for path in glob.glob(os.path.join(root, "20*", "NM-*.txt")):
        try:
            if os.path.getsize(path) > 3_000_000:
                continue
            text = open(path, errors="replace").read()
        except OSError:
            continue
        if "Last connections:" not in text:
            continue
        logs += 1
        trail = text[text.index("Last connections:"):][:2500]
        v = VERSION.search(text)
        versions[v.group(1) if v else "?"] += 1
        m = FIRST.search(trail)
        if m:
            first[bucket(int(m.group(1)))] += 1
        later = LATER.findall(trail)
        empties = [x for x in later if int(x[1]) == 0]
        full_window = [x for x in later if int(x[1]) >= 524288]
        empty206 = [x for x in empties if "status 206" in x[3]]
        shape["later connections that delivered nothing: %s" % ("all" if later and len(empties) == len(later) else "some" if empties else "none")] += 1
        if empty206:
            shape["empty answers were 206 with a body promised (server-side empty window)"] += 1
        if full_window:
            shape["some window did arrive whole before giving up"] += 1
        a = AFTER.search(text)
        if a:
            window_hits["resumes before giving up: " + ("<=8" if int(a.group(1)) <= 8 else "9-20" if int(a.group(1)) <= 20 else ">20")] += 1
    return {"logs": logs, "first stream length before the cut": first, "pattern": shape, "give-up": window_hits, "versions": versions}


if __name__ == "__main__":
    out = scan(sys.argv[1])
    for key, val in out.items():
        print(key if key == "logs" else "", val if key == "logs" else "")
        if key != "logs":
            print(key)
            for k, n in sorted(val.items(), key=lambda kv: -kv[1]):
                print(f"  {n:6d}  {k}")
    if "--json" in sys.argv:
        with open(sys.argv[sys.argv.index("--json") + 1], "w") as fh:
            json.dump({k: (v if k == "logs" else dict(v)) for k, v in out.items()}, fh, indent=1)
