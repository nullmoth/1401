"""Re-reads the live source of every mirror.json entry and proposes refreshed records. It never edits mirror.json and never
drops an entry: the result is written beside it as mirror.json.proposed, a superset of the old entries, for a person to review.

Usage: python -m p1401.mirror_rerecord [mirror.json]    (needs the network; the logic is tested with a fake fetcher)
"""
import hashlib
import json
import os
import sys


def rerecord(manifest, fetch):
    """manifest: the parsed mirror.json. fetch(url) -> bytes or None. Returns (proposed manifest, report)."""
    old = manifest.get("entries", {})
    proposed = {url: dict(entry) for url, entry in old.items()}
    report = {"unchanged": [], "changed": [], "unreachable": []}
    for url in sorted(old):
        try:
            data = fetch(url)
        except OSError:
            data = None
        if data is None:
            report["unreachable"].append(url)      # the old record stays as it was
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest == old[url].get("source_sha256"):
            report["unchanged"].append(url)
            continue
        report["changed"].append({"url": url, "was": old[url].get("source_sha256"), "now": digest, "size": len(data)})
        proposed[url]["source_sha256"] = digest
        proposed[url]["source_size"] = len(data)
    assert set(old) <= set(proposed)                # records only: nothing is ever removed
    return dict(manifest, entries=proposed), report


def main(argv):
    import urllib.request  # noqa: PLC0415
    path = argv[0] if argv else os.path.join(os.path.dirname(os.path.abspath(__file__)), "mirror.json")
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)

    def get(url):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 - https URLs from the manifest
                return r.read()
        except OSError:
            return None
    proposed, report = rerecord(manifest, get)
    out = path + ".proposed"
    with open(out + ".part", "w", encoding="utf-8") as f:
        json.dump(proposed, f, indent=1, sort_keys=True)
    os.replace(out + ".part", out)
    print("MIRROR " + json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in report.items()} | {"proposed": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
