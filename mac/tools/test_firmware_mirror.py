#!/usr/bin/env python3
"""GPU firmware comes from NullMoth's mirror first, by SHA-256, so an install does not depend on GitLab or kernel.org,
which rate-limit installs that fetch file by file (users saw a column of HTTP 429 and the install stopped).
mirror_fw is run as the scripts define it, with a curl stand-in that serves the mirror from a folder."""
import hashlib, os, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = [p for p in (ROOT / "Resources/nullmoth-setup.sh", ROOT.parent / "kit/driver_test/install-igpu.sh") if p.exists()]
fails = 0


def arm(name, ok, detail=""):
    global fails
    fails += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f" ({detail})"))


def helper(src):
    m = re.search(r"^mirror_fw\(\) \{.*?^  return 0; \}\n", src, re.S | re.M)
    return m.group(0) if m else None


# curl stand-in: a mirror URL is served from $MIRROR/<sha>, anything else is refused the way GitLab refused (429)
CURL = '''#!/bin/bash
out=""; url=""
while [ $# -gt 0 ]; do case $1 in -o) out=$2; shift;; http*) url=$1;; esac; shift; done
echo "$url" >> "$CALLS"
case $url in https://nullmothsystems.com/mirror/*) f="$MIRROR/${url##*/}"; [ -f "$f" ] && cp "$f" "$out" && exit 0; exit 22;; esac
exit 22
'''


def run(fn, files, mirror_has, mirror_bad=()):
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d); (d / "bin").mkdir(); (d / "m").mkdir(); (d / "out").mkdir()
        (d / "bin/curl").write_text(CURL); (d / "bin/curl").chmod(0o755)
        lst = d / "list"
        lines = []
        for path, data in files.items():
            sha = hashlib.sha256(data).hexdigest(); lines.append(f"{sha}  {path}")
            if path in mirror_has: (d / "m" / sha).write_bytes(b"corrupt" if path in mirror_bad else data)
        lst.write_text("\n".join(lines) + "\n")
        env = dict(os.environ, PATH=f"{d/'bin'}:/usr/bin:/bin", MIRROR=str(d / "m"), CALLS=str(d / "calls"))
        r = subprocess.run(["/bin/bash", "-c", fn + 'mirror_fw "$1" "$2"', "t", str(d / "out"), str(lst)], env=env,
                           capture_output=True, text=True, timeout=60)
        got = {p: (d / "out" / p).read_bytes() for p in files if (d / "out" / p).exists()}
        calls = (d / "calls").read_text().split() if (d / "calls").exists() else []
        return r.returncode, got, calls


FILES = {"i915/a.bin": b"alpha", "i915/b.bin": b"beta", "LICENSES/LICENSE.i915": b"licence"}
for s in SCRIPTS:
    src = s.read_text(); fn = helper(src); name = s.name
    arm(f"{name}: defines mirror_fw", fn is not None)
    if not fn:
        continue
    rc, got, calls = run(fn, FILES, set(FILES))
    arm(f"{name}: every listed file comes from the mirror, checked", rc == 0 and got == FILES, str(got))
    arm(f"{name}:   by its SHA-256, one request each and nothing upstream", len(calls) == 3 and all("/mirror/" in c for c in calls), str(calls))
    rc, got, _ = run(fn, FILES, set(FILES), mirror_bad={"i915/b.bin"})
    arm(f"{name}: a mirror file that fails its checksum is removed (the fallback fetches it)", "i915/b.bin" not in got and got.get("i915/a.bin") == b"alpha", str(got))
    rc, got, _ = run(fn, FILES, {"i915/a.bin"})
    arm(f"{name}: what the mirror lacks is left for the fallback and the call still succeeds", rc == 0 and set(got) == {"i915/a.bin"}, str(got))
    up = src.find("gitlab.com/kernel-firmware"); call = src.find('mirror_fw "')
    arm(f"{name}: the mirror is asked before GitLab", 0 <= call < up, f"mirror_fw call at {call}, GitLab at {up}")

# negative control: the fetch as it was (no mirror) is caught by the first arm
planted = helper(SCRIPTS[0].read_text())
arm("control: a script without mirror_fw is caught", planted is not None and helper(SCRIPTS[0].read_text().replace("mirror_fw() {", "gone() {")) is None)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
