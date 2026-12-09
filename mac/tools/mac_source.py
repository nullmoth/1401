"""Reads the Mac app's Swift source for the anchor-text harnesses.

The harnesses look for anchors in what used to be one file, Sources/main.swift. Asking for main.swift returns main.swift
followed by every other file in the same folder, so an anchor is found wherever the code lives, and moving code out of
main.swift into its own file changes nothing a harness sees. Any other file is returned as it is."""
from pathlib import Path


def all_text(sources):
    sources = Path(sources)
    parts = [(sources / "main.swift").read_text()]
    parts += [p.read_text() for p in sorted(sources.glob("*.swift")) if p.name != "main.swift"]
    return "\n".join(parts)


def read_swift(path):
    path = Path(path)
    return all_text(path.parent) if path.name == "main.swift" and path.parent.name == "Sources" else path.read_text()
