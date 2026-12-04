"""Checks an unpacked 1401 Windows folder against its BUILD-MANIFEST.json: every listed engine file and the exe must hash to
the recorded value, and nothing executable may sit under engine\\ that the manifest does not list. This is the Python twin of
Engine.CheckEngineIntegrity in windows/App/Engine.cs (same rules, same messages' meaning); the release build runs it on the
staged folder so a manifest that would refuse its own build is caught before it ships."""
import hashlib
import json
import os
import sys

EXECUTABLE_SUFFIXES = (".py", ".pyd", ".dll", ".pth")
CHECKED_PREFIXES = ("engine/", "1401.exe")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _safe_relative(name):
    return (isinstance(name, str) and name and not name.startswith("/") and ":" not in name and "\\" not in name
            and ".." not in name.split("/"))


def check(home):
    """Returns the list of problems (empty = the folder is exactly what the manifest says)."""
    manifest = os.path.join(home, "BUILD-MANIFEST.json")
    try:
        with open(manifest, "r", encoding="utf-8") as fh:
            files = json.load(fh).get("files")
    except (OSError, ValueError, AttributeError) as error:
        return [f"BUILD-MANIFEST.json cannot be read ({type(error).__name__})"]
    if not isinstance(files, dict) or not files:
        return ["BUILD-MANIFEST.json lists no files"]
    problems = []
    listed = set()
    for name, want in sorted(files.items()):
        if not _safe_relative(name):
            problems.append(f"manifest names an unsafe path: {name!r}")
            continue
        if not name.startswith(CHECKED_PREFIXES):
            continue
        listed.add(name)
        path = os.path.join(home, *name.split("/"))
        if os.path.islink(path) or not os.path.isfile(path):
            problems.append(f"missing: {name}")
        elif _sha(path) != want:
            problems.append(f"changed: {name}")
    engine = os.path.join(home, "engine")
    for root, dirs, names in os.walk(engine):
        for n in names:
            if n.lower().endswith(EXECUTABLE_SUFFIXES):
                rel = os.path.relpath(os.path.join(root, n), home).replace(os.sep, "/")
                if rel not in listed:
                    problems.append(f"not in the build manifest: {rel}")
    return problems


if __name__ == "__main__":
    found = check(sys.argv[1])
    for line in found:
        print(line)
    print(f"engine-integrity: {'ok' if not found else 'REFUSED'} {len(found)} problem(s)")
    sys.exit(1 if found else 0)
