#!/usr/bin/env python3
"""check_downloads.py TREE... : every download a shipped app or script can make must answer, at its pinned size.

A release once pinned a mirror file (the Intel / older-card GPU kits, nullmothsystems.com/mirror/<sha256>) that was
never uploaded: the app stopped with "the kit could not be downloaded" on every machine that used it. This checks the
whole class, for each tree given (a git checkout; its HEAD is read):
  1. every nullmothsystems.com/mirror/<sha256> written anywhere in a tracked file, every p1401/mirror.json entry and
     every own_gpu.py package pin: the mirror answers 200 at the pinned size
  2. every p1401/components.json url (components and alternates): the source answers 200 at the pinned size, and a
     component with no mirror copy is listed (it has no fallback when GitHub is blocked)
  3. every legacy kit in p1401/legacy_kits.json: GitHub and the site's copy (/download/nvidia/<tag>/<name>) answer
  4. every concrete nullmothsystems.com/download/... file address in a tracked file, and the url/sig each site
     manifest (download/**/manifest.json) names
  5. --driver-tag vX.Y: every asset of that nvidia-macos-driver release has the site's fallback copy at the same size
Exit 1 when anything required is missing. --selftest plants a missing mirror file and a missing download and must
report both (a checker that finds nothing has to prove it can find something)."""
import concurrent.futures, json, re, subprocess, sys, urllib.error, urllib.request

SITE = "https://nullmothsystems.com"
SHA_URL = re.compile(r"nullmothsystems\.com/mirror/([0-9a-f]{64})")
# any concrete https address in what an app ships (scripts, page, sources): a template ($v, {x}) is not concrete
ANY_URL = re.compile(r"https://[A-Za-z0-9.-]+\.[a-z]{2,}/[A-Za-z0-9/._%~+=?${}-]*[A-Za-z0-9/_=}-]")
# a download, not a web page or an API: a release asset, a raw file, an archive, or a file name with a package extension
DOWNLOAD = re.compile(r"/releases/download/|raw\.githubusercontent\.com/|/-/(raw|archive)/|/archive/|"
                      r"\.(zip|pkg|gz|tgz|tar|dmg|kext|plist|bin|efi|exe|msi|dylib|sig|bsig)(\?|$)")
ASSIGN = re.compile(r"(?:^|[\s;(])([A-Za-z_][A-Za-z0-9_]*)=(['\"]?)([^\s;'\"$`()|&<>]+)\2(?=[\s;)]|$)", re.M)
VAR = re.compile(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)(?:%/)?\}?")


def expand(url, values, limit=64):
    """Every concrete address a shell template can become from the literal values its script assigns; [] when a part
    is set only at run time (then the template itself is not checkable here)."""
    out = [url]
    while True:
        m = next((VAR.search(u) for u in out if VAR.search(u)), None)
        if not m:
            return out
        name = m.group(1)
        if name not in values:
            return []
        nxt = []
        for u in out:
            mm = VAR.search(u)
            if mm and mm.group(1) == name:
                nxt += [u[:mm.start()] + v.rstrip("/") + u[mm.end():] if mm.group(0).endswith("%/}") else u[:mm.start()] + v + u[mm.end():]
                        for v in values[name]]
            else:
                nxt.append(u)
        out = nxt[:limit]
SHIPPED = re.compile(r"^(mac/Resources/[^/]+\.(sh|js|html|json)|mac/Sources/[^/]+\.swift|windows/.*\.cs|p1401/[^/]+\.py)$")
# addresses in docstrings that show the format, never fetched
EXAMPLES = {"https://github.com/other/file.zip", "https://github.com/acidanthera/Lilu/releases/download/1.0.0/Lilu-1.0.0-RELEASE.zip"}
SKIP_HOST = ("api.github.com", "nullmothsystems.com/api/", "discord.gg", "discord.com", "www.w3.org", "www.apple.com/DTDs",
             "polyformproject.org", "example.", "localhost", "127.0.0.1")
FILE_URL = re.compile(r"https://nullmothsystems\.com/download/[A-Za-z0-9/._-]+\.(?:json|zip|gz|tgz|sig|bsig|txt|pkg|dmg|exe|msi)\b")
UA = {"User-Agent": "NullMoth-download-check/1", "Accept-Encoding": "identity"}


def head(url, timeout=30):
    """(status, size or None, final url). GitHub release downloads redirect; HEAD follows. Errors are a status, never raised."""
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers=dict(UA, **({"Range": "bytes=0-0"} if method == "GET" else {})))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                size = r.headers.get("Content-Length")
                if method == "GET":   # a ranged GET answers 206 with the whole length after the slash
                    cr = r.headers.get("Content-Range", "")
                    size = cr.rsplit("/", 1)[-1] if "/" in cr else size
                return r.status, int(size) if size and size.isdigit() else None, r.geturl()
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405):   # some hosts refuse HEAD: ask for one byte instead
                continue
            return e.code, None, url
        except Exception as e:   # noqa: BLE001  the reason is the result
            return f"error {type(e).__name__}: {e}", None, url
    return "no answer", None, url


def git_files(tree):
    out = subprocess.run(["git", "-C", tree, "grep", "-lIE", "nullmothsystems\\.com/(mirror|download)/", "HEAD", "--"],
                         capture_output=True, text=True).stdout.split()
    return [p.split(":", 1)[1] for p in out]


def git_show(tree, path):
    r = subprocess.run(["git", "-C", tree, "show", f"HEAD:{path}"], capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def gather(tree):
    """[(kind, url, size or None, where)] everything this tree can download."""
    want = []
    for path in git_files(tree):
        if re.search(r"(^|/)(tests?|test_[^/]*|fixtures)(/|$)|\.md$", path):
            continue   # tests plant fake addresses on purpose; prose is not a download
        text = git_show(tree, path) or ""
        for sha in set(SHA_URL.findall(text)):
            want.append(("mirror pin", f"{SITE}/mirror/{sha}", None, f"{tree}:{path}"))
        for url in set(FILE_URL.findall(text)):
            want.append(("site file", url, None, f"{tree}:{path}"))
    ls = subprocess.run(["git", "-C", tree, "ls-tree", "-r", "--name-only", "HEAD"], capture_output=True, text=True).stdout.split()
    for path in ls:
        if not SHIPPED.match(path):
            continue
        text = git_show(tree, path) or ""
        values = {}
        if path.endswith(".sh"):
            for name, _, v in ASSIGN.findall(text):
                values.setdefault(name, set()).add(v)
        # "$BASE/$FILE" where BASE holds an https address: the address is never written whole anywhere
        bases = {n: v for n, vs in values.items() for v in vs if v.startswith("https://")}
        templated = set()
        lines = text.split("\n")
        for n in bases:
            for suffix in re.findall(r"\$\{?" + n + r"\}?/([^\s\"')]+)", text):
                templated.add("${" + n + "}/" + suffix)
                sv = VAR.fullmatch(suffix)
                if sv and sv.group(1) not in values:
                    # the file name comes from a loop over pairs ("for pair in "$A $SHA" ...; zf=${pair%% *}"): the
                    # candidates are the file names assigned near the base, which is where such a step lists them
                    at = next((i for i, l in enumerate(lines) if f"{n}=" in l), 0)
                    near = "\n".join(lines[max(0, at - 5):at + 60])
                    for _, _, v in ASSIGN.findall(near):
                        if re.search(r"\.(zip|pkg|gz|tgz|kext|plist|bin|dmg)$", v):
                            templated.add("${" + n + "}/" + v)
        for raw in set(ANY_URL.findall(text)) | templated:
            if any(h in raw for h in SKIP_HOST):
                continue
            if "{" in raw.replace("${", "") or re.search(r"\$[0-9]", raw) or raw in EXAMPLES:
                continue   # a Python format string, a shell function's own argument, or a documented example
            # every place it is written: the same prefix can sit inside a longer literal address elsewhere in the file
            nxts = {text[m.end():m.end() + 1] for m in re.finditer(re.escape(raw), text)}
            last = raw.rstrip("/").rsplit("/", 1)[-1]
            if "$" not in raw and (raw.endswith("/") or (nxts & {"$", "{", "+", "\\", '"', "'"} and "." not in last)):
                continue   # a base the code completes at run time; its completions are checked where they are literal
            if "$" not in raw and any(f"{n}={raw}" in text and re.search(r"\$\{?" + n + r"\}?/", text) for n in values):
                continue   # assigned as a base (X_BASE=...; "$X_BASE/$FILE"): the expanded files are what is fetched
            for url in (expand(raw, values) if "$" in raw else [raw]):
                if DOWNLOAD.search(url) and not url.endswith("/") and "${" not in url:
                    want.append(("shipped download", url, None, f"{tree}:{path}"))
    m = git_show(tree, "p1401/mirror.json")
    mirrored = {}
    if m:
        for src, e in json.loads(m).get("entries", {}).items():
            mirrored[src] = e
            want.append(("mirror.json", f"{SITE}/mirror/{e['sha256']}", e.get("size"), f"{tree}:p1401/mirror.json ({src})"))
    c = git_show(tree, "p1401/components.json")
    if c:
        d = json.loads(c)
        for e in d.get("components", []) + d.get("alternates", []):
            if e.get("url"):
                want.append(("component" if e["url"] in mirrored else "component (no mirror copy)", e["url"], e.get("size"),
                             f"{tree}:p1401/components.json ({e.get('id')})"))
    lk = git_show(tree, "p1401/legacy_kits.json")
    if lk:
        d = json.loads(lk)
        tag = "v" + d["version"]
        for osv, k in d.get("kits", {}).items():
            want.append(("legacy kit", d["base"] + k["name"], None, f"{tree}:p1401/legacy_kits.json ({osv})"))
            want.append(("legacy kit (site copy)", f"{SITE}/download/nvidia/{tag}/{k['name']}", None, f"{tree}:p1401/legacy_kits.json ({osv})"))
    return want


def manifests(urls):
    """The url and sig each site manifest names."""
    more = []
    for u in sorted({u for _, u, _, _ in urls if u.endswith("manifest.json")}):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
                d = json.load(r)
        except Exception:   # noqa: BLE001  the manifest itself is checked as a site file
            continue
        for k in ("url", "sig"):
            if isinstance(d.get(k), str):
                more.append(("manifest " + k, d[k], d.get("size") if k == "url" else None, u))
    return more


def driver_assets(tag):
    r = subprocess.run(["gh", "release", "view", tag, "-R", "nullmoth/nvidia-macos-driver", "--json", "assets"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return [("driver release", f"gh release view {tag}", None, r.stderr.strip()[:200])]
    return [("driver asset (site copy)", f"{SITE}/download/nvidia/{tag}/{a['name']}", a["size"], f"nvidia-macos-driver {tag}")
            for a in json.loads(r.stdout)["assets"]]


def check(items):
    seen, uniq = set(), []
    for it in items:
        if it[1] not in seen:
            seen.add(it[1]); uniq.append(it)
    bad, warn = [], []
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        for (kind, url, size, where), (st, got, _) in zip(uniq, ex.map(lambda i: head(i[1]) if i[1].startswith("http") else ("not a url", None, ""), uniq)):
            if st not in (200, 206):
                bad.append(f"MISSING  {kind}: {url} -> {st}  [{where}]")
            elif size and got and int(size) != got:
                bad.append(f"SIZE     {kind}: {url} is {got} B, pinned {size} B  [{where}]")
            elif kind.endswith("(no mirror copy)"):
                warn.append(f"no fallback  {url}  [{where}]")
    return uniq, bad, warn


def selftest():
    planted = [("mirror pin", f"{SITE}/mirror/" + "0" * 64, None, "planted"),
               ("site file", f"{SITE}/download/nm-download-check-planted.zip", None, "planted"),
               ("site file", f"{SITE}/download/channels.json", None, "control: a file that exists")]
    _, bad, _ = check(planted)
    ok = len(bad) == 2 and all("planted" in b for b in bad)
    print(("ok   " if ok else "FAIL ") + f"the planted missing mirror file and download are both reported, the real file is not ({len(bad)} reported)")
    for b in bad:
        print("     " + b)
    return 0 if ok else 1


def main(argv):
    if argv[:1] == ["--selftest"]:
        return selftest()
    tags = [argv[i + 1] for i, a in enumerate(argv) if a == "--driver-tag"]
    trees = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] != "--driver-tag")]
    if not trees and not tags:
        print(__doc__); return 2
    items = [i for t in trees for i in gather(t)]
    items += manifests(items)
    for t in tags:
        items += driver_assets(t)
    uniq, bad, warn = check(items)
    for w in warn:
        print(w)
    for b in bad:
        print(b)
    print(f"{len(uniq)} downloads checked, {len(bad)} missing or wrong size, {len(warn)} with no mirror fallback")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
