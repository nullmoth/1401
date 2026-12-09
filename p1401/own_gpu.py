"""NullMoth's own experimental GPU drivers for cards Apple never supported, put into the EFI switched off.

They are OpenCore-loaded Lilu plugins, so like own_experimental.py's drivers they must be in the EFI before macOS can use
them: the build places the ones that match this PC's GPU in EFI/OC/Kexts with their Kernel > Add entries disabled, and
the user turns one on under Experimental drivers in the 1401 Mac app (which also sets the boot argument it waits for:
-nmrdna2igpu, -nmvegaapu, rdna3-bringup=1, -wex-rkl-readout; Navi2xEnabler needs none).
None has run on its card yet; turning one on runs its first test stage, whose report moves it forward.

  Navi2xEnabler   AMD Navi 22 / 24 (RX 6700 / 6600 / 6500 / 6400) on Apple's own RDNA 2 driver (driver repo docs/NAVI22-24.md)
  RDNA2iGPU       AMD RDNA 2 iGPUs (Rembrandt, Raphael, Granite Ridge, Mendocino) on Apple's RDNA 2 driver (docs/RDNA2-IGPU.md)
  NMVegaAPU       AMD Vega iGPUs (Raven, Picasso, Renoir, Cezanne, Lucienne, Barcelo) on Apple's Vega driver (docs/VEGA-APU.md)
  AMDRadeonRDNA3  AMD RDNA 3 (RX 7000) and RDNA 3 iGPUs: NullMoth's RDNA 3 port of RX4Darwin (docs/RDNA3.md, RDNA3-APU.md).
                  It keeps RX4Darwin's bundle identifier, so it is never placed beside RX4Darwin's own RDNA 4 kext.
  WhateverXe      Intel Rocket Lake (UHD 730 / 750): NullMoth's port of WhateverXe 0.8.7 with AppleIntelTGLCompat
                  (docs/ROCKET-LAKE.md). Not placed when the EFI already has a WhateverXe of its own.

All are built from the driver repository's kits and hosted as one package on NullMoth's mirror, pinned below. Any problem
(no network, a mismatching file) leaves the EFI as the engine wrote it, with a notice. macOS 15, 26 and 27 (MaxKernel 26):
the drivers patch or stand beside those releases' Apple drivers, which Liberator carries onto macOS 27 from the Mac's Tahoe;
each links into a macOS 27.2 kernel collection like on 26 (RDNA 3 and Rocket Lake load through OpenCore only, on both).
Navi2xEnabler, RDNA2iGPU and NMVegaAPU were built against Tahoe's AMD drivers and tell Lilu their lowest macOS is 26
(PluginConfiguration minKernel = Tahoe), so Lilu refuses them on macOS 15: they are not placed in a macOS 15 EFI and their
entries carry MinKernel 25.0.0. On 27, Lilu runs them past their highest version through Liberator's -lilubetaall."""
import hashlib
import io
import os
import plistlib
import shutil
import tempfile
import zipfile

from . import mirror

PACKAGE = {
    "version": "3.3",
    "url": "https://nullmothsystems.com/mirror/d3ccbf75ef2e52d1679eaa68132bb78547376ccfc8e9d875fa975a8de4d76e22",
    "sha256": "d3ccbf75ef2e52d1679eaa68132bb78547376ccfc8e9d875fa975a8de4d76e22",
    "size": 10415284,
}
COMMENT = "NullMoth experimental driver, off: turn it on in the 1401 Mac app (Experimental drivers)"
MAX_SIZE = 64 * 1024 * 1024


def _r(lo, hi):
    return tuple(range(lo, hi + 1))


# driver -> kexts it places (in load order), the "VENDOR-DEVICE" ids it is for, what it is. All need Lilu.
DRIVERS = {
    "Navi2xEnabler": (("Navi2xEnabler",), ("1002",) + tuple(f"{d:04X}" for d in (
        0x73C0, 0x73C1, 0x73C3, 0x73DA, 0x73DB, 0x73DC, 0x73DD, 0x73DE, 0x73DF,
        0x7420, 0x7421, 0x7422, 0x7423, 0x7424, 0x743F)), "AMD Navi 22 / 24 on Apple's RDNA 2 driver"),
    "RDNA2iGPU": (("RDNA2iGPU",), ("1002", "1681", "164E", "13C0", "1506"), "AMD RDNA 2 integrated graphics"),
    "NMVegaAPU": (("NMVegaAPU",), ("1002", "15DD", "15D8", "15E7", "1636", "1638", "164C"), "AMD Vega integrated graphics"),
    "AMDRadeonRDNA3": (("AMDRadeonRDNA3",), ("1002",) + tuple(f"{d:04X}" for d in
        _r(0x7448, 0x745F) + _r(0x7470, 0x747F) + _r(0x7480, 0x749F)
        + (0x15BF, 0x15C8, 0x1900, 0x1901, 0x150E, 0x1586, 0x1114, 0x1902)), "AMD RDNA 3 (RX 7000 and RDNA 3 iGPUs)"),
    "WhateverXe": (("WhateverXe", "AppleIntelTGLCompat"), ("8086", "4C80", "4C8A", "4C8B", "4C8C", "4C90", "4C9A"),
                   "Intel Rocket Lake graphics"),
}
TAHOE_ONLY = {"Navi2xEnabler", "RDNA2iGPU", "NMVegaAPU"}    # Lilu minKernel = Tahoe in their kern_start.cpp
RDNA4_IDS = {"1002-7550", "1002-7551", "1002-7590"}   # amd_rdna4.py's cards: RX4Darwin's own kext, same identifier


def _ids(customization):
    return {(g.get("Device ID") or "").upper() for g in ((customization or {}).get("GPU") or {}).values() if isinstance(g, dict)}


def _before_tahoe(macos):
    """macOS 15 or older, from the builder's version (a Darwin "24.0.0" or a product "15"); unknown -> False."""
    try:
        return int(str(macos).split(".")[0]) < 25
    except (TypeError, ValueError):
        return False


def keep_cards(disabled, macos=None):
    """The engine switches off a GPU macOS has no driver for: a discrete card is powered off by an SSDT
    (SSDT-Disable_GPU_<dev>) and an integrated one gets disable-gpu, so a driver placed for it would find no card. A GPU one
    of these drivers is for (and that Lilu will run it on, see TAHOE_ONLY) is kept on, the way panel_guard keeps a laptop
    panel's GPU on; nothing else matches it until the user turns the driver on, so it idles as it would with no driver.
    -> (the disabled set without those cards, their "VENDOR-DEVICE" ids)."""
    ours = {f"{v}-{d}" for n, (_, (v, *devs), _) in DRIVERS.items()
            if not (n in TAHOE_ONLY and _before_tahoe(macos)) for d in devs}
    left, kept = {}, set()
    for key, props in (disabled or {}).items():
        did = str(props.get("Device ID") or "").upper() if isinstance(props, dict) else ""
        if "GPU" in str(key) and did in ours:      # the engine's own test for a GPU entry (acpi_guru, config_prodigy)
            kept.add(did)
        else:
            left[key] = props
    return left, kept


def wanted(customization, kdir, macos=None, kept=()):
    """The drivers whose card this PC has, that the EFI can take (Lilu present, no clashing kext of the same name) and
    that Lilu will run on the macOS being built for."""
    have = lambda k: os.path.isdir(os.path.join(kdir, k + ".kext"))  # noqa: E731
    ids = _ids(customization) | set(kept)
    out = []
    for name, (kexts, (vendor, *devs), _) in DRIVERS.items():
        if not ids & {f"{vendor}-{d}" for d in devs} or not have("Lilu") or any(have(k) for k in kexts):
            continue
        if name in TAHOE_ONLY and _before_tahoe(macos):
            continue
        if name == "AMDRadeonRDNA3" and (ids & RDNA4_IDS or have("AMDRadeonRDNA4")):
            continue
        out.append(name)
    return out


def _unpack(data, workdir):
    if len(data) != PACKAGE["size"] or hashlib.sha256(data).hexdigest() != PACKAGE["sha256"]:
        raise ValueError("the package does not match its pinned SHA-256")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if any(n.startswith("/") or ".." in n.split("/") for n in z.namelist()):
            raise ValueError("the package holds a path outside itself")
        if sum(i.file_size for i in z.infolist()) > MAX_SIZE:
            raise ValueError("the package unpacks larger than expected")
        z.extractall(workdir)
    sums = {}
    with open(os.path.join(workdir, "SHA256SUMS"), encoding="utf-8") as fh:
        for line in fh:
            digest, _, name = line.strip().partition("  ")
            sums[name] = digest
    out = {}
    for kexts, _, _ in DRIVERS.values():
        for k in kexts:
            kext = os.path.join(workdir, "Kexts", k + ".kext")
            exe = os.path.join(kext, "Contents", "MacOS", k)
            if not os.path.isfile(exe) or os.path.islink(kext) or not os.path.isfile(os.path.join(kext, "Contents", "Info.plist")):
                raise ValueError(f"the package has no {k}.kext")
            with open(exe, "rb") as fh:
                if hashlib.sha256(fh.read()).hexdigest() != sums.get(k + ".kext"):
                    raise ValueError(f"{k}.kext does not match the package's SHA256SUMS")
            out[k] = kext
    return out


def entry(kext):
    return {"Arch": "x86_64", "BundlePath": kext + ".kext", "Comment": COMMENT, "Enabled": False,
            "ExecutablePath": f"Contents/MacOS/{kext}", "MaxKernel": "26.99.99", "MinKernel": "25.0.0" if any(kext in DRIVERS[n][0] for n in TAHOE_ONLY) else "24.0.0",
            "PlistPath": "Contents/Info.plist"}


def place(out_dir, notices, customization, fetch=mirror.fetch, macos=None, kept=()):
    """Put the matching GPU drivers into out_dir's EFI, each switched off. -> the driver names placed."""
    oc = os.path.join(out_dir, "EFI", "OC")
    kdir, cfg_path = os.path.join(oc, "Kexts"), os.path.join(oc, "config.plist")
    names = wanted(customization, kdir, macos, kept)
    if not names or not os.path.isfile(cfg_path):
        return []
    kexts = [k for n in names for k in DRIVERS[n][0]]
    try:
        with open(cfg_path, "rb") as fh:
            cfg = plistlib.load(fh)
        add = cfg["Kernel"]["Add"]
        listed = {str(k.get("BundlePath", "")).split("/")[-1] for k in add}
        if any(k + ".kext" in listed for k in kexts):
            return []
        data = mirror.body(fetch(PACKAGE["url"]))
        with tempfile.TemporaryDirectory() as tmp:
            ours = _unpack(data, tmp)
            staged = os.path.join(kdir, ".nullmoth-experimental-gpu")
            shutil.rmtree(staged, ignore_errors=True)
            os.makedirs(staged)
            for k in kexts:      # every copy first: a failure part-way leaves no half-placed driver
                shutil.copytree(ours[k], os.path.join(staged, k + ".kext"), symlinks=True)
            for k in kexts:
                os.replace(os.path.join(staged, k + ".kext"), os.path.join(kdir, k + ".kext"))
            shutil.rmtree(staged, ignore_errors=True)
        try:
            add.extend(entry(k) for k in kexts)      # after Lilu and everything else they depend on
            tmp_cfg = cfg_path + ".nullmoth-new"
            with open(tmp_cfg, "wb") as fh:
                plistlib.dump(cfg, fh, sort_keys=False)
            os.replace(tmp_cfg, cfg_path)
        except Exception:
            for k in kexts:      # a driver folder without its entry would fail validation: take them out again
                shutil.rmtree(os.path.join(kdir, k + ".kext"), ignore_errors=True)
            raise
    except Exception as e:  # noqa: BLE001 - an optional driver must never break a build
        notices.append(f"Experimental GPU drivers were not added to this EFI ({type(e).__name__}: {e}); the build is otherwise complete.")
        return []
    notices.append("Experimental GPU driver placed in the EFI, switched off: "
                   + "; ".join(f"{n} ({DRIVERS[n][2]})" for n in names)
                   + ". It has not run on this card yet: turn it on in the 1401 Mac app under Experimental drivers once "
                     "macOS is running, restart, and send the report.")
    return names
