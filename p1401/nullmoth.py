"""NullMoth NVIDIA driver support: lets 1401 build for a PC whose graphics card is a supported Turing-or-later NVIDIA card.

The engine underneath marks every NVIDIA card after Kepler unsupported, disables it, and refuses a machine that has no
other GPU ("You cannot install macOS without a supported GPU"). The NullMoth driver runs these cards on macOS 15 and
macOS 26, so:

1. `mark()` runs right after the engine's GPU check. A card in NVIDIA's own supported-GPU table for the firmware the
   driver ships (nvidia_gsp_ids.json, from open-gpu-kernel-modules 620.70.06) gets Compatibility = macOS 15 to 26.
   The engine's version picker then offers both, and the card is kept instead of disabled.
2. `apply()` runs in the policy pass: the boot-args and SIP/AMFI settings the driver was tested with.
3. The driver itself is installed after macOS by the 1401 Mac companion, from the package `stage()` puts on the stick.

Every number here is the tested configuration, not a guessed minimum. A smaller SIP value is untested.
"""
import json
import re
import os

HERE = os.path.dirname(os.path.abspath(__file__))
# (max, min) Darwin the driver is built for: macOS 15 Sequoia and macOS 26 Tahoe. Was 24 only, which left Tahoe off
# the engine's menu for every NVIDIA PC, so picking macOS 26 in 1401 2.0 failed the build (NM-RRSB2644).
SEQUOIA = ("25.99.99", "24.0.0")
# With the experimental older releases on (legacy.py): the kits reach down to 10.13 in the engine's own range; the
# releases below that are built as 10.13 and converted.
LEGACY = ("25.99.99", "17.0.0")
OURS = (SEQUOIA, LEGACY)
DEFAULT_DARWIN = "24"  # when the user did not pick: Sequoia, the release with the longest testing on the driver
# The working machine's OpenCore config before it was changed for dtrace (2026-): kexts, FS, NVRAM, recovery, root.
SIP_DRIVER = bytes.fromhex("430A0000")
# nvfb/nvaccel switch the framebuffer and accelerator on; nvfbheads=4 = the card's display heads; the smooth boot
# takeover is off on the tested machine. The two AMFI args let WindowServer load a GPU bundle Apple did not sign.
# ipc_control_port_options=0: with AMFI relaxed Firefox crashes at launch (10-10 chat); OCLP sets it for the same reason
BOOT_ARGS = ("nvfb=1", "nvaccel=1", "nvfbheads=4", "-nvkmsnosmooth", "amfi_get_out_of_my_way=0x1", "amfi=0x80",
             "ipc_control_port_options=0")
# Package published with the driver; the stick carries it so the Mac companion can install it offline.
PACKAGE = {"name": "nullmoth-nvidia-3.3.tar.gz",
           "url": "https://github.com/nullmoth/nvidia-macos-driver/releases/download/v3.3/nullmoth-nvidia-3.3.tar.gz",
           "sha256": "f974ad6260532405b7e941e1f291ff84fe2d55914edfddaf60c825b6a3221bca"}

# NVIDIA's own Linux driver package. The GPU firmware the driver needs is inside it, and the NullMoth package no longer
# carries that firmware (NVIDIA's licence): the Mac installer (package/fw_fetch.sh) reads it from this file. The stick
# carries a copy, checked against this SHA-256, so an install with no internet still works. Keep the name, URL and
# SHA-256 equal to the driver's package/fw_fetch.sh (mac/tools/test_firmware_run.py checks it).
FIRMWARE_RUN = {"name": "NVIDIA-Linux-x86_64-620.70.06.run",
                "url": "https://download.nvidia.com/XFree86/Linux-x86_64/620.70.06/NVIDIA-Linux-x86_64-620.70.06.run",
                "sha256": "29118e3abd08c07559bcca3d9c76238d039490af0362a2e5bcfcbe7204afd4b1"}

# When GitHub's download servers fail (11-08: every github.com release download returned 504 for hours while the API
# answered), the same file is fetched from the site's static copy of the release. The SHA-256 above is pinned in this
# build, so a mirror file that differs by one byte is refused exactly as a GitHub one would be.
MIRROR_BASE = "https://nullmothsystems.com/download/nvidia/"


def mirror_of(url):
    """The site's copy of a NullMoth driver release file, or None for any other URL."""
    import re  # noqa: PLC0415
    m = re.fullmatch(r"https://github\.com/nullmoth/nvidia-macos-driver/releases/download/(v[0-9]+(?:\.[0-9]+)*)/"
                     r"([A-Za-z0-9][A-Za-z0-9._-]*)", url or "")
    return MIRROR_BASE + m.group(1) + "/" + m.group(2) if m else None


with open(os.path.join(HERE, "nvidia_gsp_ids.json")) as _fh:
    TABLE = json.load(_fh)


def _pid(gpu):
    did = (gpu.get("Device ID") or "").upper()
    return did[5:] if did.startswith("10DE-") else ""


def supported(gpu):
    """A discrete NVIDIA card NVIDIA's firmware table lists. Laptops' switchable graphics are not handled."""
    return gpu.get("Manufacturer") == "NVIDIA" and gpu.get("Device Type") == "Discrete GPU" and _pid(gpu) in TABLE["ids"]


def cards(report):
    return {n: g for n, g in (report.get("GPU") or {}).items() if supported(g)}


def mark(report, legacy=False):
    """Gives each supported card macOS 15 compatibility (down to 10.13 with the experimental older releases on).
    Returns the names marked.
    A laptop with an unsupported integrated GPU is marked too. This permits building for its discrete GPU; it does not
    establish that the internal panel or external connectors are wired to that GPU. mux_help() describes that limitation."""
    hit = []
    for n, g in cards(report).items():
        g["Compatibility"] = LEGACY if legacy else SEQUOIA
        g.pop("OCLP Compatibility", None)
        g["Codename"] = g.get("Codename") if g.get("Codename") not in (None, "", "Unknown") else "NullMoth driver"
        hit.append(n)
    return hit


MUX_HELP = (
    "Laptop display note: the hardware report places the built-in screen on {igpu}. NVIDIA support does not add a "
    "driver for that integrated GPU or reroute the screen to {card}. Firmware output may appear during boot, but "
    "it does not establish that the installer or accelerated desktop will work on this panel.\n\n"
    "A panel or external display needs a connection wired to the NVIDIA GPU for its display driver to use it. "
    "Check the exact model's connector wiring and whether a hardware MUX provides a Discrete GPU mode. "
    "Some laptops have no MUX; a config change cannot create one. If a supported Discrete GPU mode is available, "
    "enable it, restart Windows, then run Check this PC and Build again (a scan taken before the switch still shows the "
    "old wiring). Without a MUX, a monitor on a port wired to the NVIDIA GPU works; the built-in screen stays dark "
    "in macOS.")


BASIC = "basic display (no acceleration)"
BASIC_NOTE = (
    "Basic display: {name} has no macOS driver (NVIDIA GTX 10 and older, AMD RX 7000, Intel Arc). macOS runs on the "
    "screen the card's firmware sets up: the desktop, the installer and everyday apps work, but there is no graphics "
    "acceleration - games, 3D and apps that require Metal will not run, the resolution is the one the firmware picked, "
    "and only the monitor that shows the BIOS screen lights up. A supported card (AMD RX 6000 or older, or an NVIDIA "
    "RTX through the NullMoth driver) gives the full desktop.")


def basic_display(report):
    """A PC whose every GPU is unsupported: keeps the card that drives a monitor (else the first discrete card) for
    macOS 15 so the build continues on the firmware's framebuffer instead of stopping. Nothing in macOS 15 claims these
    cards, so the screen the firmware lit stays lit (the same path the installer already uses for every NVIDIA card).
    62 builds stopped on 'without a supported GPU' through 1.1 (10-09). Returns the name kept, or None."""
    gpus = report.get("GPU") or {}
    if not gpus or any(g.get("Compatibility") not in (None, (None, None)) for g in gpus.values()):
        return None
    shown = {m.get("Connected GPU") for m in (report.get("Monitor") or {}).values()}
    name = next((n for n in gpus if n in shown), None) or next(
        (n for n, g in gpus.items() if g.get("Device Type") == "Discrete GPU"), None) or next(iter(gpus))
    g = gpus[name]
    g["Compatibility"] = SEQUOIA
    g.pop("OCLP Compatibility", None)
    g["Codename"] = BASIC
    return name


def mux_help(report):
    """The build note for a laptop whose built-in panel runs on another GPU (Optimus mode), or None.
    (10-07: five uploaded logs in one night were RTX 4060/5060/5070 Ti laptops in Optimus mode.)"""
    mons = list((report.get("Monitor") or {}).values())
    for n, g in cards(report).items():
        panel = [m for m in mons if m.get("Connector Type") == "Internal" and m.get("Connected GPU", n) != n]
        if panel:
            integrated = (report.get("GPU") or {}).get(panel[0].get("Connected GPU"), {})
            compatibility = integrated.get("Compatibility")
            if compatibility and any(compatibility):
                continue
            return MUX_HELP.format(igpu=panel[0].get("Connected GPU") or "integrated GPU", card=n)
    return None


def tested(report):
    return [n for n, g in cards(report).items() if _pid(g) in TABLE["tested"]]


def gpu_disabled(name, gpu, disabled_devices):
    """Match upstream's exact disabled-device labels without conflating identical PCI IDs."""
    labels = {name, "GPU: " + name}
    device_type = gpu.get("Device Type")
    if device_type:
        labels.add(str(device_type) + ": " + name)
    return any(label in disabled_devices for label in labels)


def apply(cfg, result, change, legacy_target=0):
    """Policy-pass rule. cfg = the loaded config.plist dict; change(rule, before, after, why) records it.
    Returns True when the driver settings were applied (the SIP rule then must not lower them again).
    legacy_target: the Darwin major of an experimental older release; its kit starts the display driver only."""
    gpus = (result.hardware or {}).get("GPU", {})
    live = [n for n, g in gpus.items() if supported(g) and g.get("Compatibility") in OURS and not gpu_disabled(n, g, result.disabled_devices)]
    if not live:
        return False
    nv = cfg["NVRAM"]["Add"].setdefault("7C436110-AB2A-4BBB-A880-FE41995C9F82", {})
    args = (nv.get("boot-args") or "").split()
    add = [a for a in BOOT_ARGS if a not in args]
    if legacy_target:
        from . import legacy  # noqa: PLC0415
        legacy.driver_args(cfg, change)
    elif add:
        nv["boot-args"] = " ".join(args + add)
        change("nullmoth-boot-args", "", " ".join(add), f"NullMoth driver for {', '.join(live)}: framebuffer, accelerator, AMFI")
    weg_boot_screen(cfg, nv, change)
    if nv.get("csr-active-config") != SIP_DRIVER:
        change("nullmoth-sip", (nv.get("csr-active-config") or b"").hex(), SIP_DRIVER.hex(),
               "the SIP value the NullMoth driver was tested with (its kexts are not Apple-signed)")
        nv["csr-active-config"] = SIP_DRIVER
    laptop_gpu_awake(cfg, result, live, change)
    delete = cfg["NVRAM"].setdefault("Delete", {}).setdefault("7C436110-AB2A-4BBB-A880-FE41995C9F82", [])
    # not boot-args (): deleting it replaced the flags of a machine already running macOS. SIP is safe to reassert.
    for k in ("csr-active-config",):
        if k not in delete:
            delete.append(k)
    return True



def weg_boot_screen(cfg, nv, change):
    """WhateverGreen copies the boot screen on the first framebuffer start from an address it saved at boot, unless
    gfxrst=4. macOS can free that mapping before the NVIDIA display opens, and the Mac then panics in
    IOFramebuffer::postOpen (a laptop whose boot screen is on the Intel GPU). gfxrst=4 turns the copy off; the driver
    draws its own start-up screen. A gfxrst already in the config is left as it is."""
    kexts = (cfg.get("Kernel") or {}).get("Add") or []
    if not any(str(k.get("BundlePath", "")).split("/")[-1] == "WhateverGreen.kext" and k.get("Enabled") for k in kexts):
        return
    args = (nv.get("boot-args") or "").split()
    if any(a.startswith("gfxrst=") for a in args):
        return
    nv["boot-args"] = " ".join(args + ["gfxrst=4"])
    change("nullmoth-weg-gfxrst", "", "gfxrst=4",
           "WhateverGreen's boot screen copy can panic the Mac when the NVIDIA display opens; gfxrst=4 turns it off")


def laptop_gpu_awake(cfg, result, live, change):
    """Laptops: the GPU's PCI path gets acpi-wake-type = 1 in DeviceProperties. Without it the laptop's ACPI powers the
    discrete GPU down in macOS and the driver's bring-up fails (RmInitAdapter); with it, users with an RTX 4060 Laptop
    (i7-13620H), RTX 3050 and RTX 4050 laptops in Discrete/dGPU mode reached a Metal desktop (user reports, 2026-10-08,
    several independent reports of the same manual step). Desktop cards are left alone."""
    hw = result.hardware or {}
    if (hw.get("Motherboard") or {}).get("Platform") != "Laptop":
        return
    gpus = hw.get("GPU") or {}
    add = cfg.setdefault("DeviceProperties", {}).setdefault("Add", {})
    for name in live:
        path = (gpus.get(name) or {}).get("PCI Path") or ""
        if not re.fullmatch(r"PciRoot\(0x[0-9A-Fa-f]+\)(/Pci\(0x[0-9A-Fa-f]+,0x[0-9A-Fa-f]+\))+", path):
            continue
        props = add.setdefault(path, {})
        if props.get("acpi-wake-type") != 1:
            change("nullmoth-laptop-gpu-awake", str(props.get("acpi-wake-type", "")), "1",
                   f"{name}: keeps the laptop's discrete GPU powered for the NullMoth driver (acpi-wake-type)")
            props["acpi-wake-type"] = 1

def stage(usb_root, cache_dir, fetch=None):
    """Puts the driver package on the stick under NullMoth/. Verifies SHA-256 before and after copying; a mismatch
    raises and leaves nothing behind. fetch(url, path) downloads; None = the package must already be in cache_dir."""
    import hashlib  # noqa: PLC0415
    import shutil  # noqa: PLC0415

    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        return h.hexdigest()

    src = os.path.join(cache_dir, PACKAGE["name"])
    if not os.path.exists(src) or sha(src) != PACKAGE["sha256"]:
        if fetch is None:
            raise RuntimeError(f"driver package missing or wrong in {cache_dir}")
        try:
            fetch(PACKAGE["url"], src + ".part")
        except Exception as e:  # GitHub unreachable or failing: the same file from the site, checked the same way
            mirror = mirror_of(PACKAGE["url"])
            if not mirror:
                raise
            print(f"(GitHub download failed: {e}; trying the NullMoth mirror)", flush=True)
            if os.path.exists(src + ".part"):
                os.remove(src + ".part")
            fetch(mirror, src + ".part")
        if sha(src + ".part") != PACKAGE["sha256"]:
            os.remove(src + ".part")
            raise RuntimeError("driver package download does not match its SHA-256 - not written to the stick")
        os.replace(src + ".part", src)
    d = os.path.join(usb_root, "NullMoth")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, PACKAGE["name"])
    # The source was just checked against its SHA-256, so a copy that reads back wrong is the stick. Copied once more
    # first, like an EFI file (24fdc83); a second mismatch stops with the stick advice (1.15 write logs 10-14).
    for attempt in range(2):
        shutil.copyfile(src, dst + ".part")
        if sha(dst + ".part") == PACKAGE["sha256"]:
            break
        os.remove(dst + ".part")
        if attempt:
            raise RuntimeError("the driver package read back different from the stick after two copies")
        print("(the driver package read back wrong from the stick; copying it again)", flush=True)
    os.replace(dst + ".part", dst)
    with open(os.path.join(d, "README.txt"), "w") as fh:
        fh.write("NullMoth NVIDIA driver for macOS 15 and macOS 26.\n"
                 "After macOS finishes installing, the 1401 Mac companion installs this package.\n"
                 "By hand: tar -xzf " + PACKAGE["name"] + " && cd pkgroot && sudo ./install.sh\n")
    return dst


def stage_firmware(usb_root, cache_dir, fetch=None):
    """Puts NVIDIA's driver package (the source of the GPU firmware) on the stick next to the driver package, so the Mac
    installer needs no internet. Checked against its SHA-256 after the download and again after the copy. Returns the
    path on the stick, or None with a plain message when it could not be done: the Mac installer then downloads it
    itself, and without internet it stops before changing anything. A wrong file is never written to the stick."""
    import hashlib  # noqa: PLC0415
    import shutil  # noqa: PLC0415

    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        return h.hexdigest()

    src = os.path.join(cache_dir, FIRMWARE_RUN["name"])
    try:
        if not os.path.exists(src) or sha(src) != FIRMWARE_RUN["sha256"]:
            if fetch is None:
                raise RuntimeError(f"{FIRMWARE_RUN['name']} is not in {cache_dir}")
            if os.path.exists(src + ".part"):
                os.remove(src + ".part")
            fetch(FIRMWARE_RUN["url"], src + ".part")
            if sha(src + ".part") != FIRMWARE_RUN["sha256"]:
                os.remove(src + ".part")
                raise RuntimeError("the download does not match NVIDIA's published SHA-256")
            os.replace(src + ".part", src)
        d = os.path.join(usb_root, "NullMoth")
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, FIRMWARE_RUN["name"])
        for attempt in range(2):
            shutil.copyfile(src, dst + ".part")
            if sha(dst + ".part") == FIRMWARE_RUN["sha256"]:
                break
            os.remove(dst + ".part")
            if attempt:
                raise RuntimeError("the file read back different from the stick after two copies")
        os.replace(dst + ".part", dst)
        return dst
    except (OSError, RuntimeError) as e:
        for leftover in (src + ".part",):
            if os.path.exists(leftover):
                os.remove(leftover)
        print("NOTE: could not put NVIDIA's driver package (the GPU firmware source) on the stick: " + str(e)[:200] + ". "
              "The Mac installer will download it (about 550 MB) and needs internet for that step.", flush=True)
        return None


def system_profile(report):
    """What the Mac side's per-system rules need from Windows (macOS only sees the SMBIOS model 1401 set): the real board,
    chipset and form factor, the CPU, and every GPU with its PCI id and Resizable BAR state. Field names are the
    hardware report's own (Motherboard.Name/Chipset/Platform, CPU.Manufacturer/Processor Name/Codename, GPU.*)."""
    mb, cpu = report.get("Motherboard") or {}, report.get("CPU") or {}
    gpus = [{"name": n, "vendor": g.get("Manufacturer"), "id": g.get("Device ID"), "type": g.get("Device Type"),
             "rebar": g.get("Resizable BAR")} for n, g in (report.get("GPU") or {}).items() if isinstance(g, dict)]
    return {"board": mb.get("Name"), "chipset": mb.get("Chipset"), "platform": mb.get("Platform"),
            "cpu_vendor": (cpu.get("Manufacturer") or "").lower() or None, "cpu": cpu.get("Processor Name"),
            "cpu_codename": cpu.get("Codename"), "gpus": gpus}


RELEASE_API = "https://api.github.com/repos/nullmoth/nvidia-macos-driver/releases/latest"
# Two or three parts: the driver and Mac app are named 3.2, 3.3 since 2.4, and a three-part-only pattern found no driver
# in any of those releases ("the latest release has no driver package"), so Update driver failed on every one.
_PKG_RE = re.compile(r"^nullmoth-nvidia-(\d+\.\d+(?:\.\d+)?)\.tar\.gz$")
_MAC_RE = re.compile(r"^1401-Mac-(\d+\.\d+(?:\.\d+)?)\.zip$")


def _vkey(v):
    k = tuple(int(x) for x in v.split("."))
    return k + (0,) * (3 - len(k)) if len(k) < 3 else k


def latest_release(get_json, get_text):
    """The newest driver release: {"driver": (name, url, sha256), "mac": (name, url, sha256) or None}. Hashes come from
    the SHA256SUMS.txt published in the same release; a package it does not list is refused."""
    rel = get_json(RELEASE_API)
    assets = {a.get("name"): a.get("browser_download_url") for a in rel.get("assets", []) if isinstance(a, dict)}
    sums_url = assets.get("SHA256SUMS.txt")
    if not sums_url:
        raise RuntimeError("the latest driver release has no SHA256SUMS.txt")
    sums = {}
    for line in get_text(sums_url).splitlines():
        f = line.split()
        if len(f) >= 2 and re.fullmatch(r"[0-9a-fA-F]{64}", f[0]):
            sums[f[-1]] = f[0].lower()
    out = {"driver": None, "mac": None}
    for name, url in assets.items():
        for key, rx in (("driver", _PKG_RE), ("mac", _MAC_RE)):
            m = rx.match(name or "")
            if m and url and url.startswith("https://") and name in sums:
                if out[key] is None or _vkey(m.group(1)) > _vkey(rx.match(out[key][0]).group(1)):
                    out[key] = (name, url, sums[name])
    if out["driver"] is None:
        raise RuntimeError("the latest release has no driver package listed in SHA256SUMS.txt")
    out["sigs"] = {n: u for n, u in assets.items() if n and n.endswith(".sig") and u and u.startswith("https://")}
    return out


def _signed(path, name, sig_url, fetch, key, product, version):
    """Raises unless `path` carries a valid NullMoth release signature (release_sig.py). A SHA-256 from the release's own
    SHA256SUMS.txt proves only that the release agrees with itself; these files run as root on a Mac (the driver
    package) or as administrator here (the 1401 app), so whoever could replace a release's files must not be able to
    replace what 1401 installs."""
    # The bound signature (.bsig, beside the .sig) names the product and version: the version the release page claims
    # is believed only when the release key signed it for these exact bytes (the Mac app's verifyBound, same format).
    from . import release_sig  # noqa: PLC0415
    if not sig_url or not sig_url.endswith(".sig"):
        raise RuntimeError(f"{name} is not signed by NullMoth (the release has no {name}.sig) - nothing was changed")
    bsig_url = sig_url[:-len(".sig")] + ".bsig"
    try:
        fetch(bsig_url, path + ".bsig")
        with open(path + ".bsig", encoding="ascii", errors="replace") as fh:
            sig = fh.read(4096)
    except Exception as e:  # noqa: BLE001 - no bound signature is a refusal, said plainly
        raise RuntimeError(f"{name} has no bound NullMoth signature ({name}.bsig: {type(e).__name__}) - nothing was changed") from e
    finally:
        try:
            os.remove(path + ".bsig")
        except OSError:
            pass
    if not release_sig.verify_bound_file(path, product, version, sig, key or release_sig.PUBLIC_KEY):
        raise RuntimeError(f"{name}'s signature is not NullMoth's for {product} {version} - nothing was changed")


def update(dirs, rel, fetch, sigkey=None):
    """Puts the newest driver package (and 1401 Mac app) from `rel` into every folder in `dirs` (the app's NullMoth
    folder, then any 1401 stick's NullMoth folder), verified by SHA-256, and removes older copies there - the stick
    writer takes the first package it finds. Downloads once, into dirs[0]. Returns the lines to show."""
    import hashlib  # noqa: PLC0415
    import shutil  # noqa: PLC0415

    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        return h.hexdigest()

    lines = []
    for key, rx in (("driver", _PKG_RE), ("mac", _MAC_RE)):
        item = rel.get(key)
        if not item:
            continue
        name, url, want = item
        m = rx.match(name)
        if not m:
            raise RuntimeError(f"{name} is not a {key} package name - nothing was replaced")
        product, version = {"driver": "nullmoth-nvidia", "mac": "1401-mac"}[key], m.group(1)
        os.makedirs(dirs[0], exist_ok=True)
        src = os.path.join(dirs[0], name)
        sig_url = (rel.get("sigs") or {}).get(name + ".sig")
        if not (os.path.exists(src) and sha(src) == want):
            fetch(url, src + ".part")
            if sha(src + ".part") != want:
                os.remove(src + ".part")
                raise RuntimeError(f"{name} does not match the SHA-256 published with it - nothing was replaced")
            try:
                _signed(src + ".part", name, sig_url, fetch, sigkey, product, version)
            except RuntimeError:
                os.remove(src + ".part")
                raise
            os.replace(src + ".part", src)
            lines.append(f"downloaded {name}")
        else:
            _signed(src, name, sig_url, fetch, sigkey, product, version)
        for d in dirs:
            os.makedirs(d, exist_ok=True)
            dst = os.path.join(d, name)
            if d != dirs[0] and not (os.path.exists(dst) and sha(dst) == want):
                shutil.copyfile(src, dst + ".part")
                if sha(dst + ".part") != want:
                    os.remove(dst + ".part")
                    raise RuntimeError(f"{name} changed while copying to {d}")
                os.replace(dst + ".part", dst)
                lines.append(f"{name} -> {d}")
            for old in os.listdir(d):
                if old != name and rx.match(old):
                    os.remove(os.path.join(d, old))
                    lines.append(f"removed older {old} from {d}")
    return lines


WIN_RELEASE_API = "https://api.github.com/repos/nullmoth/1401/releases/latest"
_WIN_RE = re.compile(r"^1401-Windows-(\d+\.\d+\.\d+)\.zip$")


def latest_windows(get_json, get_text):
    """The newest 1401 Windows app: (version, name, url, sha256, signature url or None) from the 1401 release, hashed by
    its SHA256SUMS.txt; app_update() refuses it without a signature."""
    rel = get_json(WIN_RELEASE_API)
    assets = {a.get("name"): a.get("browser_download_url") for a in rel.get("assets", []) if isinstance(a, dict)}
    if not assets.get("SHA256SUMS.txt"):
        raise RuntimeError("the latest 1401 release has no SHA256SUMS.txt")
    sums = {}
    for line in get_text(assets["SHA256SUMS.txt"]).splitlines():
        f = line.split()
        if len(f) >= 2 and re.fullmatch(r"[0-9a-fA-F]{64}", f[0]):
            sums[f[-1]] = f[0].lower()
    best = None
    for name, url in assets.items():
        m = _WIN_RE.match(name or "")
        if m and url and url.startswith("https://") and name in sums and (best is None or _vkey(m.group(1)) > _vkey(best[0])):
            sig = assets.get(name + ".sig")
            best = (m.group(1), name, url, sums[name], sig if sig and sig.startswith("https://") else None)
    if best is None:
        raise RuntimeError("the latest 1401 release has no Windows app listed in SHA256SUMS.txt")
    return best


def app_update(current, work, rel, fetch, sigkey=None):
    """'Update 1401': None when `current` is the newest, else the folder holding the verified new 1401 (with 1401.exe).
    The zip must match its published SHA-256 and every entry must stay inside the folder it unpacks to (no ../ paths)."""
    import hashlib  # noqa: PLC0415
    import shutil  # noqa: PLC0415
    import zipfile  # noqa: PLC0415
    version, name, url, want = rel[:4]
    sig_url = rel[4] if len(rel) > 4 else None
    if _vkey(version) <= _vkey(current):
        return None
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    z = os.path.join(work, name)
    fetch(url, z + ".part")
    h = hashlib.sha256()
    with open(z + ".part", "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    if h.hexdigest() != want:
        os.remove(z + ".part")
        raise RuntimeError(f"{name} does not match the SHA-256 published with it - nothing was changed")
    try:
        _signed(z + ".part", name, sig_url, fetch, sigkey, "1401-windows", version)
    except RuntimeError:
        os.remove(z + ".part")
        raise
    os.replace(z + ".part", z)
    out = os.path.realpath(os.path.join(work, "unpacked"))
    with zipfile.ZipFile(z) as zf:
        for m in zf.namelist():
            if not os.path.realpath(os.path.join(out, m)).startswith(out + os.sep):
                raise RuntimeError(f"{name} has an entry outside its folder ({m}) - refused")
        zf.extractall(out)
    app = os.path.join(out, "1401")
    if not os.path.isfile(os.path.join(app, "1401.exe")):
        raise RuntimeError(f"{name} does not hold 1401\\1401.exe - refused")
    return app


def selftest():
    res = []

    def arm(name, cond, shown):
        res.append(bool(cond))
        print(("ok   " if cond else "FAIL ") + name + f"  [{shown}]")

    rtx = {"Manufacturer": "NVIDIA", "Device Type": "Discrete GPU", "Device ID": "10DE-2D05", "Codename": "Unknown"}
    gtx = {"Manufacturer": "NVIDIA", "Device Type": "Discrete GPU", "Device ID": "10DE-1B80", "Codename": "Pascal"}
    rep = {"GPU": {"RTX 5060": dict(rtx), "GTX 1080": dict(gtx)}}
    hit = mark(rep)
    arm("a GeForce RTX 5060 (10de:2d05) is marked macOS 15", hit == ["RTX 5060"] and rep["GPU"]["RTX 5060"]["Compatibility"] == SEQUOIA, hit)
    arm("a GTX 1080 (Pascal, no GSP) is NOT marked", "Compatibility" not in rep["GPU"]["GTX 1080"], rep["GPU"]["GTX 1080"])
    arm("an RTX 3090 (10de:2204) is in NVIDIA's table", supported(dict(rtx, **{"Device ID": "10DE-2204"})), TABLE["ids"].get("2204"))
    coverage = all(supported(dict(rtx, **{"Device ID": "10DE-" + pid})) for pid in TABLE["ids"])
    arm("all 251 display-card IDs (NVIDIA 620.70.06) are accepted across GTX, RTX, Quadro, workstation and Spark families", len(TABLE["ids"]) == 251 and coverage, len(TABLE["ids"]))
    arm("the two cards 620.70.06 adds (RTX PRO 5500 Blackwell 2BBD, RTX Spark N1X 2E13) are accepted",
        all(supported(dict(rtx, **{"Device ID": "10DE-" + pid})) for pid in ("2BBD", "2E13")), [TABLE["ids"].get(p) for p in ("2BBD", "2E13")])
    arm("an AMD card with the same product id is NOT marked", not supported(dict(rtx, Manufacturer="AMD")), "AMD")
    lap = {"GPU": {"RTX": dict(rtx), "iGPU": {"Manufacturer": "Intel", "Device Type": "Integrated GPU"}},
           "Monitor": {"panel": {"Connector Type": "Internal", "Connected GPU": "iGPU"}}}
    arm("a laptop whose panel is on the iGPU is still marked (no more refusal at Build)", mark(lap) == ["RTX"], lap["GPU"]["RTX"].get("Compatibility"))
    note = mux_help(lap) or ""
    arm("that laptop gets the built-in-screen note naming its iGPU and the MUX switch", "iGPU" in note and "MUX" in note, note[:60])
    arm("a desktop gets no laptop note", mux_help(rep) is None, mux_help(rep))
    arm("only the 5060 counts as tested", tested(rep) == ["RTX 5060"], tested(rep))

    class R:
        hardware, disabled_devices = rep, {}
    cfg = {"NVRAM": {"Add": {"7C436110-AB2A-4BBB-A880-FE41995C9F82": {"boot-args": "-v", "csr-active-config": bytes(4)}}}}
    ch = []
    on = apply(cfg, R, lambda *a: ch.append(a))
    nv = cfg["NVRAM"]["Add"]["7C436110-AB2A-4BBB-A880-FE41995C9F82"]
    arm("the driver boot-args are added after the existing ones", on and nv["boot-args"].startswith("-v nvfb=1 nvaccel=1"), nv["boot-args"])
    arm("SIP is set to the tested value and recorded", nv["csr-active-config"] == SIP_DRIVER and any(c[0] == "nullmoth-sip" for c in ch), nv["csr-active-config"].hex())
    dl = set(cfg["NVRAM"]["Delete"]["7C436110-AB2A-4BBB-A880-FE41995C9F82"])
    arm("an installed system's boot-args are never deleted; SIP is reasserted", "boot-args" not in dl and "csr-active-config" in dl, sorted(dl))
    ch.clear()
    apply(cfg, R, lambda *a: ch.append(a))
    arm("a second pass changes nothing", ch == [], ch)

    class D:
        hardware, disabled_devices = rep, {"RTX 5060": {}}
    cfg2 = {"NVRAM": {"Add": {}}}
    arm("a disabled card gets no driver settings", apply(cfg2, D, lambda *a: None) is False and not cfg2["NVRAM"]["Add"], cfg2)

    import tempfile  # noqa: PLC0415
    t = tempfile.mkdtemp(prefix="1401-nm-")
    cache, usb = os.path.join(t, "cache"), os.path.join(t, "usb")
    os.makedirs(cache)
    open(os.path.join(cache, PACKAGE["name"]), "wb").write(b"not the package")
    try:
        stage(usb, cache, fetch=lambda u, p: open(p, "wb").write(b"also wrong"))
        bad = "staged"
    except RuntimeError as e:
        bad = str(e)
    arm("a package whose SHA-256 is wrong never reaches the stick", "SHA-256" in bad and not os.path.exists(os.path.join(usb, "NullMoth", PACKAGE["name"])), bad)
    import shutil  # noqa: PLC0415
    shutil.rmtree(t, ignore_errors=True)
    t490 = os.path.join(HERE, "..", "tests", "corpus", "cache", "thinkpad-t490s", "Report.json")
    if os.path.exists(t490):
        with open(t490) as fh:
            sp = system_profile(json.load(fh))
        arm("the stick's system profile carries the real board, chipset, form factor, CPU and GPUs",
            sp["board"] == "LENOVO 20NXS1U203" and sp["chipset"] == "Cannon Point-LP" and sp["platform"] == "Laptop"
            and sp["cpu_vendor"] == "intel" and sp["gpus"] and sp["gpus"][0]["id"], (sp["board"], sp["chipset"], sp["cpu_vendor"]))
    # --- Update driver (newest release, verified by its own SHA256SUMS.txt) - no network: fake release + fetch
    import hashlib  # noqa: PLC0415
    import tempfile  # noqa: PLC0415
    import base64  # noqa: PLC0415
    from . import release_sig  # noqa: PLC0415
    seed = hashlib.sha256(b"1401 selftest key, never a release key").digest()
    tkey = release_sig.sign(b"", seed)[1]
    tsig = lambda b: base64.b64encode(release_sig.sign(b, seed)[0])  # noqa: E731
    # the bound signature (.bsig) the updater requires: the product, version and SHA-256 signed together
    tbsig = lambda b, prod, ver: base64.b64encode(release_sig.sign(  # noqa: E731
        release_sig.bound_message(prod, ver, hashlib.sha256(b).hexdigest()), seed)[0])
    blob = {"https://x/nullmoth-nvidia-1.0.7.tar.gz": b"driver 1.0.7", "https://x/1401-Mac-1.0.10.zip": b"mac 1.0.10"}
    hx = {k.rsplit("/", 1)[1]: hashlib.sha256(v).hexdigest() for k, v in blob.items()}
    blob.update({k + ".sig": tsig(v) for k, v in list(blob.items())})
    blob["https://x/nullmoth-nvidia-1.0.7.tar.gz.bsig"] = tbsig(b"driver 1.0.7", "nullmoth-nvidia", "1.0.7")
    blob["https://x/1401-Mac-1.0.10.zip.bsig"] = tbsig(b"mac 1.0.10", "1401-mac", "1.0.10")
    sums = "".join(f"{h}  {n}\n" for n, h in hx.items())
    api = {"assets": [{"name": n, "browser_download_url": "https://x/" + n} for n in hx] +
           [{"name": n + ".sig", "browser_download_url": "https://x/" + n + ".sig"} for n in hx] +
           [{"name": "nullmoth-nvidia-9.9.9.tar.gz", "browser_download_url": "https://x/unlisted"},
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/sums"}]}
    rel = latest_release(lambda u: api, lambda u: sums)
    arm("the newest release's driver and Mac app are picked, each with its published SHA-256",
        rel["driver"][0] == "nullmoth-nvidia-1.0.7.tar.gz" and rel["mac"][0] == "1401-Mac-1.0.10.zip"
        and rel["driver"][2] == hx["nullmoth-nvidia-1.0.7.tar.gz"], (rel["driver"][0], rel["mac"] and rel["mac"][0]))
    arm("a package missing from SHA256SUMS.txt is never picked", "9.9.9" not in rel["driver"][0], rel["driver"][0])
    two = {"assets": [{"name": n, "browser_download_url": "https://x/" + n} for n in
                      ("nullmoth-nvidia-3.3.tar.gz", "nullmoth-nvidia-3.2.5.tar.gz", "1401-Mac-3.3.zip", "SHA256SUMS.txt")]}
    two_sums = "".join(f"{'a' * 64}  {n}\n" for n in ("nullmoth-nvidia-3.3.tar.gz", "nullmoth-nvidia-3.2.5.tar.gz", "1401-Mac-3.3.zip"))
    r2 = latest_release(lambda u: two, lambda u: two_sums)
    arm("a release named with two parts (3.3) is found and is newer than 3.2.5",
        r2["driver"][0] == "nullmoth-nvidia-3.3.tar.gz" and r2["mac"][0] == "1401-Mac-3.3.zip", (r2["driver"][0], r2["mac"]))
    app, stick = tempfile.mkdtemp(prefix="1401-selftest-"), tempfile.mkdtemp(prefix="1401-selftest-")
    for d in (app, stick):
        open(os.path.join(d, "nullmoth-nvidia-1.0.6.tar.gz"), "wb").write(b"old")
        open(os.path.join(d, "1401-Mac-1.0.9.zip"), "wb").write(b"old")
    got = []
    lines = update([app, stick], rel, lambda u, p: (got.append(u), open(p, "wb").write(blob[u])), sigkey=tkey)
    got = [u for u in got if not u.endswith((".sig", ".bsig"))]
    arm("Update driver downloads each file once, puts both in the app folder and on the stick, removes the old copies",
        len(got) == 2 and sorted(os.listdir(app)) == sorted(os.listdir(stick)) == ["1401-Mac-1.0.10.zip", "nullmoth-nvidia-1.0.7.tar.gz"],
        (len(got), sorted(os.listdir(stick))))
    bad = tempfile.mkdtemp(prefix="1401-selftest-")
    open(os.path.join(bad, "nullmoth-nvidia-1.0.6.tar.gz"), "wb").write(b"old")
    try:
        update([bad], {"driver": rel["driver"], "mac": None, "sigs": rel["sigs"]},
               lambda u, p: open(p, "wb").write(b"tampered"), sigkey=tkey)
        refused = False
    except RuntimeError:
        refused = True
    arm("a download that does not match its published SHA-256 is refused and the old package stays",
        refused and os.listdir(bad) == ["nullmoth-nvidia-1.0.6.tar.gz"], os.listdir(bad))
    # the release's own SHA256SUMS.txt is not enough: an unsigned package, or one signed by another key, is refused
    for label, r3, k3 in (("an unsigned package", {"driver": rel["driver"], "mac": None, "sigs": {}}, tkey),
                          ("a package signed by another key", rel, release_sig.sign(b"", b"\x01" * 32)[1])):
        nd = tempfile.mkdtemp(prefix="1401-selftest-")
        try:
            update([nd], {"driver": r3["driver"], "mac": None, "sigs": r3["sigs"]}, lambda u, p: open(p, "wb").write(blob[u]), sigkey=k3)
            refused = False
        except RuntimeError:
            refused = True
        arm(f"{label} is refused and nothing is placed", refused and os.listdir(nd) == [], os.listdir(nd))
        shutil.rmtree(nd, ignore_errors=True)
    # --- Update 1401 (the Windows app itself)
    import io  # noqa: PLC0415
    import zipfile  # noqa: PLC0415

    def mkzip(entries):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as zf:
            for n, d in entries.items():
                zf.writestr(n, d)
        return b.getvalue()
    good = mkzip({"1401/1401.exe": b"exe", "1401/engine/x.py": b"x"})
    wapi = {"assets": [{"name": "1401-Windows-1.14.0.zip", "browser_download_url": "https://x/w"},
                       {"name": "1401-Windows-1.14.0.zip.sig", "browser_download_url": "https://x/w.sig"},
                       {"name": "1401-Windows-9.0.0.zip", "browser_download_url": "https://x/unlisted"},
                       {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/s"}]}
    wsums = hashlib.sha256(good).hexdigest() + "  1401-Windows-1.14.0.zip\n"
    wrel = latest_windows(lambda u: wapi, lambda u: wsums)
    arm("the newest Windows app listed in SHA256SUMS.txt is picked (an unlisted 9.0.0 is not)", wrel[0] == "1.14.0", wrel[:2])
    wt = tempfile.mkdtemp(prefix="1401-selftest-")
    arm("the same version is not an update", app_update("1.14.0", os.path.join(wt, "a"), wrel, None) is None, "1.14.0")
    arm("startup check: 1.1.0 is outdated against 1.14.2, 1.14.2 and 1.15.0 are not",
        outdated("1.1.0", "1.14.2") and outdated("1.13.0", "1.14.2") and not outdated("1.14.2", "1.14.2")
        and not outdated("1.15.0", "1.14.2"), "1.1.0 / 1.13.0 vs 1.14.2")
    wsig = lambda u, b: tbsig(b, "1401-windows", "1.14.0") if u.endswith(".bsig") else tsig(b) if u.endswith(".sig") else b  # noqa: E731
    wfetch = lambda u, p, b=good: open(p, "wb").write(wsig(u, b))  # noqa: E731
    got = app_update("1.13.0", os.path.join(wt, "b"), wrel, wfetch, sigkey=tkey)
    arm("a newer, verified app unpacks to a folder holding 1401.exe", got and os.path.isfile(os.path.join(got, "1401.exe")), got)
    for label, blob in (("a tampered download", b"tampered"), ("a zip with a ../ entry",
                        mkzip({"1401/1401.exe": b"e", "../evil.txt": b"x"}))):
        r2 = (wrel[0], wrel[1], wrel[2], hashlib.sha256(blob).hexdigest(), wrel[4]) if blob != b"tampered" else wrel
        try:
            app_update("1.13.0", os.path.join(wt, "c"), r2,
                       lambda u, p, b=blob: open(p, "wb").write(wsig(u, b)), sigkey=tkey)
            ok_ = False
        except RuntimeError:
            ok_ = True
        arm(f"{label} is refused", ok_ and not os.path.exists(os.path.join(wt, "evil.txt")), label)
    for label, r4, f4 in (("an unsigned Windows app", wrel[:4] + (None,), lambda u, p: open(p, "wb").write(good)),
                          ("a Windows app whose signature is for other bytes", wrel,
                           lambda u, p: open(p, "wb").write(wsig(u, b"other") if u.endswith("sig") else good))):
        try:
            app_update("1.13.0", os.path.join(wt, "d"), r4, f4, sigkey=tkey)
            ok_ = False
        except RuntimeError:
            ok_ = True
        arm(f"{label} is refused and not unpacked", ok_ and not os.path.exists(os.path.join(wt, "d", "unpacked")), label)
    shutil.rmtree(wt, ignore_errors=True)
    print(f"{sum(res)}/{len(res)} passed")
    return 0 if all(res) else 1


def _cli_update(dirs):
    """python -m p1401.nullmoth update <app NullMoth dir> [<stick root>/NullMoth ...]: newest driver + Mac app."""
    import shutil  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    from p1401 import tls  # noqa: PLC0415
    tls.install()

    def get(url):
        rq = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "1401"})
        with urllib.request.urlopen(rq, timeout=60) as r:
            return r.read()

    def fetch(url, path):
        rq = urllib.request.Request(url, headers={"User-Agent": "1401"})
        with urllib.request.urlopen(rq, timeout=120) as r, open(path, "wb") as fh:
            shutil.copyfileobj(r, fh, 1 << 20)

    try:
        rel = latest_release(lambda u: json.loads(get(u)), lambda u: get(u).decode("utf-8", "replace"))
        print(f"newest driver: {rel['driver'][0]}" + (f", Mac app: {rel['mac'][0]}" if rel["mac"] else ""))
        for line in update(dirs, rel, fetch):
            print(line)
        print("RESULT ok")
        return 0
    except Exception as e:  # noqa: BLE001 - the reason is what the user sees
        print(f"RESULT stop: {e}")
        return 1


def outdated(current, latest):
    """True when `latest` is newer than `current`: the startup check (10-12: 61% of a day's failed writes came from
    1401 versions whose bugs were already fixed, 1401 1.1.0 alone 59 of 170)."""
    return _vkey(latest) > _vkey(current)


def _cli_appcheck(current):
    """python -m p1401.nullmoth appcheck <this app's version>: RESULT newer <v> / uptodate <v> / unknown <reason>.
    Only reads the release; downloads nothing. "unknown" (offline, GitHub's rate limit) never blocks anyone."""
    import urllib.request  # noqa: PLC0415
    from p1401 import tls  # noqa: PLC0415
    tls.install()

    def get(url):
        rq = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "1401"})
        with urllib.request.urlopen(rq, timeout=15) as r:
            return r.read()
    try:
        rel = latest_windows(lambda u: json.loads(get(u)), lambda u: get(u).decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001
        print(f"RESULT unknown {type(e).__name__}")
        return 0
    print(f"RESULT {'newer' if outdated(current, rel[0]) else 'uptodate'} {rel[0]}")
    return 0


def _cli_appupdate(current, work):
    """python -m p1401.nullmoth appupdate <this app's version> <work dir>: RESULT uptodate / ready <v> <dir> / stop."""
    import shutil  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    from p1401 import tls  # noqa: PLC0415
    tls.install()

    def get(url):
        rq = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "1401"})
        with urllib.request.urlopen(rq, timeout=60) as r:
            return r.read()

    def fetch(url, path):
        rq = urllib.request.Request(url, headers={"User-Agent": "1401"})
        with urllib.request.urlopen(rq, timeout=300) as r, open(path, "wb") as fh:
            shutil.copyfileobj(r, fh, 1 << 20)

    try:
        rel = latest_windows(lambda u: json.loads(get(u)), lambda u: get(u).decode("utf-8", "replace"))
        app = app_update(current, work, rel, fetch)
        print(f"RESULT uptodate {rel[0]}" if app is None else f"RESULT ready {rel[0]} {app}")
        return 0
    except Exception as e:  # noqa: BLE001 - the reason is what the user sees
        print(f"RESULT stop: {e}")
        return 1


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 4 and sys.argv[1] == "appupdate":
        raise SystemExit(_cli_appupdate(sys.argv[2], sys.argv[3]))
    if len(sys.argv) == 3 and sys.argv[1] == "appcheck":
        raise SystemExit(_cli_appcheck(sys.argv[2]))
    if len(sys.argv) > 2 and sys.argv[1] == "update":
        raise SystemExit(_cli_update(sys.argv[2:]))
    raise SystemExit(selftest())
