#!/usr/bin/env python3
"""check_version_pins.py <version> [--driver <driver version>] [--site <site repo>] [--mac-zip <1401-Mac-V.zip>]

Every place that names the release version, checked against <version> before anything is published. 3.2 shipped
with the development tree still pinning 3.1 (the release edits were made in a separate clean clone and never came
back) and with the website still announcing 3.1: each of those was a line nobody re-read. Exit 1 on any mismatch.

--driver names the NVIDIA driver release the apps install when it is not this version: a release of the two apps
alone (3.4.2) keeps the driver package, its release tag and the legacy kits at the driver's own version (3.4.1).
Without it every pin must name <version>, as before.
"""
import argparse, hashlib, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("version")
    ap.add_argument("--driver", help="the driver release the apps install, when it is an earlier one than <version>")
    ap.add_argument("--site", help="the site repository (its next/build.py and app/moth_upload.py name the release)")
    ap.add_argument("--mac-zip", help="the built Mac zip: release-inputs.json must pin its SHA-256")
    a = ap.parse_args()
    v = a.version
    dv = a.driver or v   # what every driver pin must name
    w = ".".join((v.split(".") + ["0", "0"])[:3])
    bad = []

    def want(where, ok, got):
        print(("ok   " if ok else "FAIL ") + f"{where}: {got}")
        if not ok:
            bad.append(where)

    def text(rel):
        return (ROOT / rel).read_text()

    m = re.search(r"<Version>([^<]+)</Version>", text("windows/App/App.csproj"))
    want("windows/App/App.csproj Version", m and m.group(1) == w, m and m.group(1))
    m = re.search(r'<assemblyIdentity version="([^"]+)"', text("windows/App/app.manifest"))
    want("windows/App/app.manifest version", m and m.group(1) == w + ".0", m and m.group(1))
    ri = json.loads(text("windows/release-inputs.json"))
    want("release-inputs driver_release", ri.get("driver_release") == f"v{dv}", ri.get("driver_release"))
    want("release-inputs mac_asset", ri.get("mac_asset") == f"1401-Mac-{v}.zip", ri.get("mac_asset"))
    want("release-inputs baseline is an earlier release", f"/v{v}/" not in ri.get("baseline_url", ""), ri.get("baseline_url"))
    if a.mac_zip:
        d = hashlib.sha256(pathlib.Path(a.mac_zip).read_bytes()).hexdigest()
        want("release-inputs mac_sha256 = the built Mac zip", ri.get("mac_sha256") == d, (ri.get("mac_sha256") or "")[:16])
    m = re.search(r'PACKAGE = \{"name": "nullmoth-nvidia-([0-9.]+)\.tar\.gz",\s*"url": "[^"]*/download/v([0-9.]+)/nullmoth-nvidia-([0-9.]+)\.tar\.gz"',
                  text("p1401/nullmoth.py"))
    want("p1401/nullmoth.py driver package", m and m.groups() == (dv, dv, dv), m and m.groups())
    s = text("mac/Sources/main.swift")
    m1 = re.search(r'static let version = "([0-9.]+)"', s)
    m2 = re.search(r'/download/v([0-9.]+)/nullmoth-nvidia-([0-9.]+)\.tar\.gz', s)
    want("mac/Sources/main.swift driver package", m1 and m2 and (m1.group(1),) + m2.groups() == (dv, dv, dv),
         (m1 and m1.group(1), m2 and m2.groups()))
    m = re.search(r"<key>CFBundleShortVersionString</key><string>([0-9.]+)</string>", text("mac/build.sh"))
    want("mac/build.sh app version", m and m.group(1) == v, m and m.group(1))
    lk = json.loads(text("p1401/legacy_kits.json"))
    want("p1401/legacy_kits.json version and base", lk.get("version") == dv and f"/download/v{dv}/" in lk.get("base", ""),
         (lk.get("version"), lk.get("base")))
    want("p1401/legacy_kits.json names", all(k["name"].endswith(f"-{dv}.tar.gz") for k in lk.get("kits", {}).values())
         and len(lk.get("kits", {})) == 13, len(lk.get("kits", {})))
    want("CHANGELOG.md has a section for this release", f"\n## {v}\n" in text("CHANGELOG.md"), v)
    if a.site:
        site = pathlib.Path(a.site)
        m = re.search(r'^VER = "([0-9.]+)"', (site / "next/build.py").read_text(), re.M)
        want("site next/build.py VER (downloads page, banner)", m and m.group(1) == v, m and m.group(1))
        m = re.search(r'^CURRENT_1401 = "([0-9.]+)"', (site / "app/moth_upload.py").read_text(), re.M)
        want("site app/moth_upload.py CURRENT_1401", m and m.group(1) == v, m and m.group(1))
    print(f"{len(bad)} pin(s) wrong" if bad else f"every pin names {v}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
