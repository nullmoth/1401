"""Compares every community GPU project's pinned commit and licence with what its author publishes now, and reports the
difference. It edits nothing: a new commit or a changed licence is a decision for a person (the pin carries a verified date).

Usage: python -m p1401.community_refresh      (needs the network; the comparison is tested with a fake lookup)
"""
import json
import sys

from . import community_gpu


def compare(projects, lookup):
    """lookup(repo) -> {"commit": sha, "licence": spdx} or None. Returns a list of (repo, kind, detail) for each difference."""
    out = []
    for p in projects:
        try:
            now = lookup(p["repo"])
        except OSError:
            now = None
        if not now or not now.get("commit"):
            out.append((p["repo"], "unreachable", "no answer from the author's page; the pin stays"))
            continue
        if now["commit"] != p["commit"]:
            out.append((p["repo"], "newer-commit", f"pinned {p['commit'][:10]}, author now at {now['commit'][:10]}"))
        # the recorded text is free-form ("tools BSD-3 only"), so match on the SPDX id without its -Clause/-only/-or-later tail
        short = (now.get("licence") or "").replace("-Clause", "").replace("-only", "").replace("-or-later", "")
        if short and p["licence"] and short not in p["licence"]:
            out.append((p["repo"], "licence-changed", f"recorded '{p['licence']}', author now says '{now['licence']}'"))
    return out


def _github(repo):
    import urllib.request  # noqa: PLC0415

    def get(path):
        req = urllib.request.Request("https://api.github.com/repos/" + repo + path, headers={"User-Agent": "1401"})
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
            return json.load(r)
    try:
        commit = get("/commits/HEAD")["sha"]
        try:
            lic = (get("/license").get("license") or {}).get("spdx_id")
        except OSError:
            lic = None
        return {"commit": commit, "licence": lic}
    except OSError:
        return None


def main():
    diffs = compare(community_gpu.PROJECTS, _github)
    for d in diffs:
        print("REFRESH " + json.dumps(d))
    print(f"{len(diffs)} difference(s) across {len(community_gpu.PROJECTS)} projects; nothing was changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
