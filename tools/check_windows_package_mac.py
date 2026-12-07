#!/usr/bin/env python3
"""check_windows_package_mac.py --stage <dir> --repo <repo> --cache <dir> --output <evidence.json>

The Windows package checked on a Mac, for releases built without a Windows machine. It runs every part of
tools/check_windows_package.py that does not need Windows itself, with this Mac's Python on the packaged engine, and
names in the evidence what it could not run:
  - the packaged runtime is byte-for-byte the pinned python.org build and wheels (checked against their downloads)
  - 1401.exe is an x64 Windows program whose file and product version are the release's (read from its version resource)
  - the packaged engine imports, its dependency mirror manifest is sound, and the regression suite passes against it
  - the USB and NVIDIA policy self-checks pass, and the public planning fixture plans with the packaged engine
Not run here (needs Windows): starting 1401.exe, the Windows-only imports (wmi, win32api), the native capture worker.
"""
import argparse, contextlib, hashlib, importlib, io, json, os, platform, struct, subprocess, sys, unittest, zipfile
from pathlib import Path

NOT_RUN = ["1401.exe startup and its --verify-package self-check", "imports of wmi and win32api (Windows only)",
           "the native capture worker (tools/check_capture_native.py)", "the packaged python.exe itself"]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def pe_versions(path):
    """FileVersion and ProductVersion strings, and the machine, from a PE file (no Windows API)."""
    data = Path(path).read_bytes()
    if data[:2] != b"MZ":
        raise RuntimeError("1401.exe is not a Windows program")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise RuntimeError("1401.exe has no PE header")
    machine = struct.unpack_from("<H", data, pe + 4)[0]
    out = {"machine": {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(machine, hex(machine))}
    opt = pe + 24
    dd = opt + (112 if struct.unpack_from("<H", data, opt)[0] == 0x20B else 96)
    out["dotnet"] = struct.unpack_from("<II", data, dd + 14 * 8)[1] > 0      # a CLR header: a .NET program
    for key in ("FileVersion", "ProductVersion", "Assembly Version"):
        k = (key + "\0").encode("utf-16-le")
        i = data.find(k)
        if i < 0:
            continue
        j = i + len(k)
        while j % 4:                       # the value starts on a 32-bit boundary after the key
            j += 1
        end = data.find(b"\0\0", j)
        while end > 0 and (end - j) % 2:
            end = data.find(b"\0\0", end + 1)
        out[key] = data[j:end].decode("utf-16-le", "replace").strip("\0")
    return out


def main():
    ap = argparse.ArgumentParser()
    for a in ("--stage", "--repo", "--cache", "--output"):
        ap.add_argument(a, required=True)
    args = ap.parse_args()
    if platform.system() == "Windows":
        raise SystemExit("on Windows run tools/check_windows_package.py")
    root = Path(args.stage).resolve() / "1401"
    repo, cache = Path(args.repo).resolve(), Path(args.cache).resolve()
    app = root / "engine/app"
    inputs = json.loads((repo / "windows/release-inputs.json").read_text())
    expected = (repo / "windows/App/App.csproj").read_text().split("<Version>")[1].split("</Version>")[0]
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.dont_write_bytecode = True
    os.environ["OPENCORE_TEST_ZIP"] = str(cache / "fixtures/OpenCore-1.0.8-RELEASE.zip")
    result = {"ok": False, "checked_on": "macOS " + platform.mac_ver()[0], "not_run_without_windows": NOT_RUN,
              "scope": "Windows package checked on a Mac: runtime pins, executable version, packaged engine imports, regression "
                       "tests and one public planning fixture; no Windows execution, disk writes or GPU qualification."}
    step = "packaged runtime against its pinned downloads"
    try:
        rt = inputs["runtime"]
        embed = cache / "runtime" / Path(rt["python_url"]).name
        if sha(embed) != rt["python_sha256"]:
            raise RuntimeError("the cached python.org build is not the pinned one")
        pydir = root / "engine/python"
        with zipfile.ZipFile(embed) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                p = pydir / info.filename
                if info.filename.endswith("._pth"):
                    # windows_release.py install_runtime writes the search path itself: exactly this, nothing else
                    tag = info.filename[:-len("._pth")]
                    if p.read_text() != tag + ".zip\n.\nLib\\site-packages\n..\\app\nimport site\n":
                        raise RuntimeError(f"engine/python/{info.filename} is not the search path the packager writes")
                    continue
                if not p.is_file() or hashlib.sha256(z.read(info)).hexdigest() != sha(p):
                    raise RuntimeError(f"engine/python/{info.filename} differs from the pinned python.org build")
        found = {}
        for meta in pydir.rglob("*.dist-info/METADATA"):
            fields = dict(l.split(": ", 1) for l in meta.read_text(errors="replace").splitlines()[:20] if ": " in l)
            found[fields.get("Name", "")] = fields.get("Version", "")
        want = inputs["runtime_packages"]
        if {k: found.get(k) for k in want} != want:
            raise RuntimeError(f"packaged wheels {found} differ from the pinned {want}")
        result["runtime"] = {"python": rt["python"], "packages": want, "matches_pins": True}

        step = "1401.exe version resource"
        pe = pe_versions(root / "1401.exe")
        result["exe"] = pe
        # App.csproj builds .NET Framework 4.8 for any CPU (Prefer32Bit false): a PE32 header marked x86 with a CLR header,
        # which Windows runs as a 64-bit process. The 3.2 executable has the same header.
        if not pe.get("dotnet") or pe.get("machine") != "x86" or pe.get("FileVersion") != expected + ".0" \
                or not (pe.get("ProductVersion") or "").startswith(expected):
            raise RuntimeError(f"1401.exe is {pe}, expected a .NET any-CPU program, version {expected}.0")

        step = "packaged engine imports"
        sys.path.insert(0, str(app))
        modules = ["p1401.engine", "p1401.acpi_diagnostics", "p1401.dependency_cache", "p1401.downloads", "p1401.kernel_patches",
                   "p1401.report", "p1401.hwcapture", "p1401.machine_handoff", "p1401.cpunative", "p1401.peripheral_caps",
                   "p1401.panel_guard", "p1401.mirror", "p1401.bootfix", "p1401.efidoctor", "p1401.diagnose"]
        imported = []
        for name in modules:
            m = importlib.import_module(name)
            imported.append(Path(m.__file__).resolve().relative_to(app.resolve()).as_posix())
        from p1401 import mirror
        if not mirror.entries() or mirror.problem():
            raise RuntimeError("the packaged dependency mirror manifest is missing or malformed: " + str(mirror.problem()))
        result["packaged_module_imports"] = imported

        step = "regression tests against the packaged engine"
        suite = unittest.defaultTestLoader.discover(str(repo / "tests"), pattern="test_*.py", top_level_dir=str(repo))
        log = io.StringIO()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            checks = unittest.TextTestRunner(stream=log, verbosity=1).run(suite)
        for name, module in list(sys.modules.items()):
            if name == "p1401" or name.startswith("p1401."):
                f = getattr(module, "__file__", None)
                if f and not Path(f).resolve().is_relative_to(app.resolve()):
                    raise RuntimeError("regression imports left the packaged application")
        skipped = [[t.id(), str(r)[:200]] for t, r in checks.skipped]
        result["regression_tests"] = {"run": checks.testsRun, "failures": len(checks.failures), "errors": len(checks.errors),
                                      "skipped": len(skipped), "skipped_tests": skipped}
        if not checks.wasSuccessful():
            first = (checks.failures + checks.errors)[0]
            raise RuntimeError(f"regression tests failed: {first[0].id()}: {first[1].strip().splitlines()[-1][:200]}")

        step = "USB and NVIDIA policy self-checks"
        from p1401 import usbwriter, nullmoth
        with contextlib.redirect_stdout(io.StringIO()):
            usb_ok = usbwriter.selftest()
            policy_ok = nullmoth.selftest() == 0
        result["usb_policy_checks"] = {"passed": usb_ok, "writes_executed": False}
        result["nvidia_policy_and_update_checks"] = {"passed": policy_ok, "hardware_qualification": False}
        if not usb_ok or not policy_ok:
            raise RuntimeError("USB or NVIDIA policy self-checks failed")

        step = "public planning fixture with the packaged engine"
        fixture = cache / "fixtures" / inputs["fixture_slug"]
        # The package carries a macOS ACPI disassembler for OpCore-Simplify (iasl-stable); unpacking drops its execute
        # bit, which Windows never needs. It is made executable for this run only and its mode is put back after.
        iasl = app / "upstream/OpCore-Simplify/Scripts/iasl-stable"
        mode = iasl.stat().st_mode if iasl.is_file() else None
        if mode is not None:
            os.chmod(iasl, mode | 0o100)
        try:
            planned = subprocess.run([sys.executable, "-B", "-m", "p1401", "plan", str(fixture / "Report.json"), str(fixture / "ACPI"), "--json"],
                                     cwd=app, capture_output=True, encoding="utf-8", timeout=300)
        finally:
            if mode is not None:
                os.chmod(iasl, mode)
        plan = json.loads(planned.stdout)
        result["planning_fixture"] = {"slug": inputs["fixture_slug"], "ok": plan.get("ok"), "macos_version": plan.get("macos_version"),
                                      "smbios": plan.get("smbios"), "kexts": plan.get("kexts"), "full_efi_build_executed": False}
        if planned.returncode != 0 or plan.get("ok") is not True:
            raise RuntimeError("the packaged engine did not plan the public fixture")

        result["version"] = expected
        result["candidate_files"] = {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob("*")) if p.is_file()}
        result["ok"] = True
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"[:600]
        result["failed_step"] = step
        Path(args.output).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        raise SystemExit(f"Windows package check (Mac) failed at {step}: {error}")
    Path(args.output).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("Windows package checked on a Mac; not run without Windows: " + "; ".join(NOT_RUN))


if __name__ == "__main__":
    main()
