"""AMD GPU family classification: turns a scanned GPU's PCI device ID into the macOS path 1401 will take for it.

The scan records each GPU as "Device ID": "VVVV-DDDD" (PCI vendor-device, upper hex) and "Subsystem ID". For AMD
(vendor 1002) the 16-bit device ID names the ASIC, and the ASIC decides whether macOS has a driver at all:

- Polaris, Vega, and every Navi 1x/2x card is driven by Apple's own AMD driver - full acceleration after install.
- Navi 3x (RDNA 3, RX 7000) and Navi 4x (RDNA 4, RX 9070/9060) have no Apple driver. macOS installs and runs on the
  firmware framebuffer (basic display, no acceleration); acceleration is only an opt-in/experimental route.
- AMD APU graphics (Vega or RDNA integrated in a Ryzen) have no Apple driver either; the community NootedRed kext
  covers the Vega ones, but its licence stops 1401 from bundling it (policy.EXCLUDED_KEXTS).
- Pre-Polaris GCN (Tahiti..Fiji) was dropped by modern macOS; those cards get an older macOS or basic display.

Every device-id range here is from the Linux amdgpu pci id tables (drivers/gpu/drm/amd/amdgpu + include/drm/drm_pciids),
cross-checked against the AMD device IDs seen in real field uploads (support-cycle): Polaris 67EF, Cape Verde
683F, Mars 6660, Navi 10 731F, Navi 14 7340, Navi 21 73BF, Navi 22 73DF, Navi 23 73EF/73FF, Navi 32 747E, Navi 33 7480,
Navi 48 7550, and APUs 15D8/1636/1638/164E/1681/15BF/150E/13C0. First matching range wins, so narrower ASIC ranges
that sit inside a wider one are listed first.

This module only classifies and explains; it changes no config. policy.py and nullmoth.py own the OpenCore side.
"""

# Path each family takes. The value is what the user is told they will get.
NATIVE = "full"                # Apple's own AMD driver: full acceleration.
NATIVE_UNPROVEN = "unproven"   # In Apple's era of cards but not on its supported list for this macOS; may be basic display.
SPOOF = "spoof"                # Apple's driver covers a sibling id; macOS 15 builds add a device-id spoof (see AMD_SPOOFS).
NATIVE_LEGACY = "legacy"       # Native only on an older macOS; basic display on 15/26.
RDNA3 = "rdna3"                # No Apple driver (RX 7000); basic display, opt-in test driver for acceleration.
RDNA4 = "rdna4"                # No Apple driver (RX 9070/9060); basic display, experimental community driver only.
APU_VEGA = "apu-vega"          # Ryzen Vega iGPU; NootedRed covers it but is not bundled; basic display otherwise.
APU_RDNA = "apu-rdna"          # Ryzen RDNA2/3 iGPU; no proven community driver; basic display.
UNKNOWN = "unknown"            # An AMD device ID no table here recognizes; basic display, ask the user to report it.

AMD_VENDOR = "1002"

# (lo, hi, family label, path). Inclusive 16-bit device-id ranges, narrowest first.
_RANGES = (
    # --- Pre-Polaris GCN: dropped by modern macOS (Bonaire is listed before Mars: its range sits inside Mars's) ---
    (0x6640, 0x665F, "Bonaire (GCN 2)", NATIVE_LEGACY),
    (0x6600, 0x6667, "Mars / Oland / Hainan (GCN 1)", NATIVE_LEGACY),
    (0x6780, 0x679F, "Tahiti (GCN 1)", NATIVE_LEGACY),
    (0x6800, 0x681F, "Pitcairn (GCN 1)", NATIVE_LEGACY),
    (0x6820, 0x684F, "Cape Verde (GCN 1)", NATIVE_LEGACY),
    (0x67A0, 0x67BF, "Hawaii (GCN 2)", NATIVE_LEGACY),
    (0x6900, 0x693F, "Tonga / Iceland (GCN 3)", NATIVE_LEGACY),
    (0x7300, 0x730F, "Fiji (GCN 3)", NATIVE_LEGACY),
    # --- Polaris / Vega: native on current macOS ---
    (0x66A0, 0x66AF, "Vega 20 - Radeon VII (GCN 5)", NATIVE),
    (0x67C0, 0x67DF, "Polaris 10/20/30 - RX 470-590", NATIVE),
    (0x67E0, 0x67FF, "Polaris 11/21 - RX 460-560", NATIVE),
    # Lexa 699F sits inside a wider native range below; it needs a spoof, so it is listed first.
    (0x699F, 0x699F, "Lexa (Polaris 12) - RX 540/550", SPOOF),
    (0x6FDF, 0x6FDF, "Polaris 20 - RX 580 2048SP", NATIVE_UNPROVEN),
    # The rest of Lexa (6980-699E: Radeon 540, Pro WX 2100 6995, WX 3100 6985, E9171 6987) is not matched by Apple's driver
    # either; Dortania lists them as spoof-required with no id named, so they are not promised acceleration.
    (0x6980, 0x699F, "Polaris 12 - RX 540-550", NATIVE_UNPROVEN),
    (0x6860, 0x687F, "Vega 10 - RX Vega 56/64", NATIVE),
    (0x69A0, 0x69AF, "Vega 12 - Pro Vega 16/20", NATIVE),
    # --- Navi 1x / 2x (RDNA 1/2): native ---
    (0x7310, 0x731F, "Navi 10 - RX 5600/5700", NATIVE),
    (0x7340, 0x734F, "Navi 14 - RX 5300/5500", NATIVE),
    (0x7360, 0x736F, "Navi 12 - Pro 5600M", NATIVE),
    (0x73A0, 0x73BF, "Navi 21 - RX 6800/6900", NATIVE),
    (0x73C0, 0x73DF, "Navi 22 - RX 6700", NATIVE_UNPROVEN),
    (0x73E0, 0x73FF, "Navi 23 - RX 6600/6650", NATIVE),
    (0x7420, 0x743F, "Navi 24 - RX 6400/6500", NATIVE_UNPROVEN),
    # --- Navi 3x (RDNA 3): no Apple driver ---
    (0x7448, 0x745F, "Navi 31 - RX 7900", RDNA3),
    (0x7470, 0x747F, "Navi 32 - RX 7700/7800", RDNA3),
    (0x7480, 0x749F, "Navi 33 - RX 7600", RDNA3),
    # --- Navi 4x (RDNA 4): no Apple driver; experimental community only ---
    (0x7550, 0x756F, "Navi 48 - RX 9070", RDNA4),
    (0x7590, 0x75AF, "Navi 44 - RX 9060", RDNA4),
)

# APU integrated graphics (scattered device IDs, not contiguous). NootedRed (ChefKiss) covers the Vega ones; its
# RDNA2/3 iGPU support is partial or unproven in the field (users report no acceleration), so those stay basic display.
_APUS = {
    0x15DD: ("Raven Ridge (Vega iGPU)", APU_VEGA),
    0x15D8: ("Picasso / Raven2 (Vega iGPU)", APU_VEGA),
    0x15E7: ("Barcelo (Vega iGPU)", APU_VEGA),
    0x1636: ("Renoir (Vega iGPU)", APU_VEGA),
    0x164C: ("Lucienne (Vega iGPU)", APU_VEGA),
    0x1638: ("Cezanne (Vega iGPU)", APU_VEGA),
    0x163F: ("Van Gogh (RDNA 2 iGPU)", APU_RDNA),
    0x1506: ("Mendocino (RDNA 2 iGPU)", APU_RDNA),
    0x1681: ("Rembrandt (RDNA 2 iGPU)", APU_RDNA),
    0x164E: ("Raphael (RDNA 2 iGPU)", APU_RDNA),
    0x13C0: ("Granite Ridge (RDNA 2 iGPU)", APU_RDNA),
    0x15BF: ("Phoenix / Hawk Point (RDNA 3 iGPU)", APU_RDNA),
    0x15C8: ("Phoenix 2 (RDNA 3 iGPU)", APU_RDNA),
    0x150E: ("Strix Point (RDNA 3.5 iGPU)", APU_RDNA),
    0x1586: ("Strix Halo (RDNA 3.5 iGPU)", APU_RDNA),
    0x1900: ("Phoenix / Hawk Point (RDNA 3 iGPU)", APU_RDNA),
}

# The community RDNA 4 projects, named so the notice can point users at them. Both are source-only (no release asset to
# pin) and the authors report roughly 1080p, so 1401 does not bundle or auto-install either one.
RDNA4_COMMUNITY = ("RX4Darwin/AMDRadeonRDNA4 (BSD-3)", "Almosst-DEV/Cobalt64 (MIT)")


# Cards whose own id Apple's driver does not match but that run on it when the PCI device-id is changed to a sibling's.
# Source: Dortania GPU-Buyers-Guide, modern-gpus/amd-gpu.md (written for macOS 15): Lexa RX 540/550 (699F) "Spoof to RX 550
# (Baffin)" (67FF, the Baffin RX 550 row). The RX 6650 XT (73EF), which the guide also lists, is deliberately not here: ten
# field machines report Metal with it on macOS 15 without a spoof, and a working card is never changed. Add it back
# (target 73FF) only from a report that shows Metal missing. The page also lists 6981, 6985,
# 6987 and 6995 as spoof-required but names the target only as a card ("WX 4100"), so those four are not here.
# The Lexa spoof is applied on macOS 15 (Darwin 24) and macOS 26 (Darwin 25): macOS 26.7.1's Polaris code still holds every
# Lexa path (its ASIC caps table lists 6980-6987/6995/6997/699F, Polaris12 SMC and MC firmware); one macOS 26 report showing
# Metal with it is still wanted (GPU-G4 step 4).
# RX 6950 XT (73A5) runs as the RX 6900 XT (73BF) on OpenCore (Wikibooks Hackintosh/Graphics; MacRumors 2396040).
# Every other id of a chip Apple accelerates runs on Apple's driver as that chip's accelerated sibling: the same silicon,
# only the PCI id differs. Ids per chip from Linux amdgpu (amdgpu_drv.c: SIENNA_CICHLID, DIMGREY_CAVEFISH, NAVI12, NAVI10,
# POLARIS10, POLARIS12); targets from APPLE_ACCEL_IDS. Lexa (Polaris 12) is a different die from its Baffin target, so its
# spoof runs on macOS 15 and 26 only (Dortania's guide, then the macOS 26 binaries); a same-die spoof runs on every macOS that has Apple's AMD driver.
SAME_DIE_SPOOFS = {
    0x73A0: 0x73BF, 0x73A1: 0x73BF, 0x73A5: 0x73BF, 0x73A8: 0x73BF, 0x73A9: 0x73BF, 0x73AC: 0x73BF, 0x73AD: 0x73BF,
    0x73AE: 0x73BF, 0x73AF: 0x73BF,                                   # Navi 21 -> RX 6800/6900 XT
    0x73E1: 0x73FF, 0x73E2: 0x73FF, 0x73E8: 0x73FF, 0x73E9: 0x73FF, 0x73EA: 0x73FF, 0x73EB: 0x73FF, 0x73EC: 0x73FF,
    0x73ED: 0x73FF,                                                   # Navi 23 -> RX 6600 XT
    0x7362: 0x7360,                                                   # Navi 12 -> Radeon Pro 5600M
    0x731E: 0x731F,                                                   # Navi 10 -> RX 5700 XT
    # Not 6FDF (RX 580 2048SP): an OpenCore spoof to 67DF loads the driver with NO acceleration (InsanelyMac 356702,
    # TechPowerUp); only a VBIOS flash works, which 1401 never does. It stays unproven.
}
CROSS_DIE_SPOOFS = {d: 0x67FF for d in (0x6980, 0x6981, 0x6985, 0x6986, 0x6987, 0x6995, 0x6997, 0x699F)}  # Lexa -> Baffin RX 550
AMD_SPOOFS = {**SAME_DIE_SPOOFS, **CROSS_DIE_SPOOFS}

# GCN 1-3: Apple's macOS 12 drivers (rebuilt for macOS 26 by the driver repo's GCN kit, docs/AMD-GCN.md) list only the ids
# Macs shipped. Every other Linux amdgpu id of the same chip (amdgpu_drv.c: TAHITI, PITCAIRN, VERDE, BONAIRE, HAWAII,
# TONGA) runs as the listed sibling. Applied on macOS 15 and 26 (Darwin 24/25), where the kit is built, and 27 (Darwin 26),
# where Liberator carries the macOS 26 set over (install-apple.sh).
# Oland / Hainan / Mars are not here: no Mac shipped those chips, so Apple's drivers have no sibling for them.
GCN_SPOOFS = {
    **{d: 0x6798 for d in (0x6784, 0x6788, 0x678A, 0x6791, 0x6792, 0x6799, 0x679B, 0x679F)},     # Tahiti -> HD 7970
    **{d: 0x6810 for d in (0x6809, 0x6811, 0x6816, 0x6817)},                                      # Pitcairn -> R9 270X
    0x6802: 0x6800,                                                                               # Pitcairn mobile -> 7970M
    **{d: 0x683F for d in (0x6822, 0x6824, 0x6826, 0x6828, 0x6829, 0x682A, 0x682C, 0x682E,
                           0x6830, 0x6831, 0x6837, 0x6838)},                                      # Cape Verde -> HD 7750
    **{d: 0x665C for d in (0x6649, 0x6658, 0x665F)},                                              # Bonaire -> HD 7790
    **{d: 0x67B0 for d in (0x67A0, 0x67A1, 0x67A2, 0x67A8, 0x67A9, 0x67AA, 0x67B1, 0x67B8, 0x67B9,
                           0x67BA, 0x67BE)},                                                      # Hawaii -> R9 290X
    **{d: 0x6939 for d in (0x6928, 0x6929, 0x692B, 0x692F)},                                      # Tonga -> R9 285
}


def spoof_plan(gpus, darwin=None):
    """[(name, gpu, old_id, new_id)] for the cards that get the AMD_SPOOFS device-id, or [] when none may.
    A card is left alone when: it has no PCI path or is not on a PCI bus; the scan has an NVIDIA GPU (the card that drives
    the display is not known, and a spoof on the other card could change what loads for it); or the scan already holds a real
    card with the id the spoof would write (a genuine 73FF or 67FF next to the spoofed card must never be touched or
    confused with it). darwin=None skips the macOS check (the build notice does not know the target yet); a given darwin
    other than 24 or 25 (macOS 15 or 26) returns [] for a cross-die (Lexa) spoof."""
    gpus = {n: g for n, g in (gpus or {}).items() if isinstance(g, dict)}
    if darwin is not None and darwin[0] not in (24, 25, 26):
        return []                  # macOS 15, 26, and 27 with the Liberator kit carry Apple's AMD driver; nothing else does
    if any((g.get("Device ID") or "").upper().startswith("10DE-") for g in gpus.values()):
        return []
    real = {device_id(g) for g in gpus.values() if (g.get("Device ID") or "").upper().startswith("1002-")}
    out = []
    for name, g in gpus.items():
        if not g.get("PCI Path") or not str(g.get("Bus Type", "PCI")).startswith("PCI"):
            continue
        if not (g.get("Device ID") or "").upper().startswith("1002-"):
            continue
        old = device_id(g)
        new = AMD_SPOOFS.get(old)
        if new is None and darwin is not None and darwin[0] in (24, 25, 26):
            new = GCN_SPOOFS.get(old)   # where the GCN kit runs: macOS 15 and 26, and 27 (Liberator carries the set over)
        if new is not None and old in CROSS_DIE_SPOOFS and darwin is not None and darwin[0] not in (24, 25):
            new = None             # a cross-die spoof is applied on macOS 15 (field-proven) and 26 (same Polaris code, offline-checked)
        if new is None or new in real:
            continue
        out.append((name, g, old, new))
    return out


def device_id(gpu):
    """The 16-bit AMD device ID as an int, or None if this GPU is not an AMD (vendor 1002) device."""
    did = (gpu.get("Device ID") or "").upper()
    if not did.startswith(AMD_VENDOR + "-"):
        return None
    try:
        return int(did.split("-", 1)[1], 16)
    except (ValueError, IndexError):
        return None


# Device ids Apple's Metal accelerators match (IOPCIMatch of AMDRadeonX4000, AMDRadeonX5000 and AMDRadeonX6000 in macOS 26.7.1).
# A card inside a "native" range but missing here gets no acceleration from Apple: 73A0/73AE/73AF and 7362 have only
# Apple's framebuffer (display, no Metal), 73A5 (RX 6950 XT) has neither. Only these ids, and ids field reports prove,
# are promised full acceleration.
APPLE_ACCEL_IDS = frozenset((
    0x67C0, 0x67C1, 0x67C2, 0x67C4, 0x67C7, 0x67C8, 0x67C9, 0x67CA, 0x67CC, 0x67CF, 0x67D0, 0x67DF,
    0x67E0, 0x67E1, 0x67E3, 0x67E7, 0x67E8, 0x67E9, 0x67EB, 0x67EF, 0x67FF,
    0x66A0, 0x66A1, 0x66A2, 0x66A3, 0x66A7, 0x66AF, 0x6860, 0x6861, 0x6862, 0x6863, 0x6864, 0x6867, 0x6868,
    0x6869, 0x686A, 0x686B, 0x686C, 0x686D, 0x686E, 0x686F, 0x687F, 0x69A0, 0x69A1, 0x69A2, 0x69A3, 0x69AF,
    0x7310, 0x7312, 0x7318, 0x7319, 0x731A, 0x731B, 0x731F, 0x7340, 0x7341, 0x7343, 0x7347, 0x734F, 0x7360,
    0x73A2, 0x73A3, 0x73AB, 0x73BF, 0x73E0, 0x73E3, 0x73FF))
# Not in Apple's lists, yet field reports show Metal: RX 6650 XT (73EF), ten machines on macOS 15 without a spoof.
FIELD_PROVEN_IDS = frozenset((0x73EF,))


def classify(gpu):
    """Return (family_label, path) for an AMD GPU, or None when it is not an AMD GPU.

    An AMD device ID that no table recognizes returns (label, UNKNOWN) rather than None, so an unclassified card is
    reported (basic display) instead of silently treated as having a driver. A '0000' placeholder ID from a card the
    scan could not read (report.py) is UNKNOWN too."""
    dev = device_id(gpu)
    if dev is None:
        return None
    if dev in _APUS:
        return _APUS[dev]
    for lo, hi, label, path in _RANGES:
        if lo <= dev <= hi:
            if dev in AMD_SPOOFS:
                return label, SPOOF
            if path == NATIVE and dev not in APPLE_ACCEL_IDS and dev not in FIELD_PROVEN_IDS:
                return label, (SPOOF if dev in AMD_SPOOFS else NATIVE_UNPROVEN)
            return label, path
    return ("AMD GPU %04X" % dev, UNKNOWN)


# User-facing notice per path. Each starts with "Graphics:" so the Windows app's support-notice filter shows it before
# the build (MainForm.IsSupportNotice). {name} is the scan's name for the card, {family} the label from classify().
_NOTE = {
    NATIVE: "Graphics: {name} ({family}) is supported by Apple's own AMD driver - full acceleration after macOS installs.",
    NATIVE_LEGACY: ("Graphics: {name} ({family}) is an older AMD card; current macOS (15/26) dropped its driver. "
                    "Choose an older macOS for acceleration, or it runs on the firmware framebuffer: the desktop and "
                    "apps work, but with no graphics acceleration and at the resolution the firmware picked. On macOS 15 or 26, "
                    "NullMoth's experimental GCN kit rebuilds Apple's own macOS 12 driver for this card on your Mac "
                    "(driver repo, docs/AMD-GCN.md); it is not yet proven on a real card, so send the report after trying it."),
    RDNA3: ("Graphics: {name} ({family}) has no Apple driver. macOS installs and runs on the firmware framebuffer "
            "(basic display: desktop and apps work, no acceleration, firmware resolution). Acceleration is available "
            "only through the opt-in NullMoth test driver, which is experimental and unproven on this card. A second "
            "experimental RDNA 3 driver (driver repo, docs/RDNA3.md) is in bring-up and stays read-only until started for "
            "testing; testers with an RX 7000 card are wanted."),
    RDNA4: ("Graphics: {name} ({family}) has no Apple driver. macOS installs and runs on the firmware framebuffer "
            "(basic display: desktop and apps work, no acceleration). The experimental community RDNA 4 drivers (" +
            ", ".join(RDNA4_COMMUNITY) + ") currently cover only the RX 9070 (Navi 48), not this card; full "
            "acceleration is not yet available for any RDNA 4 GPU."),
    APU_VEGA: ("Graphics: {name} ({family}) AMD integrated graphics has no Apple driver. macOS installs on the "
               "firmware framebuffer (basic display). The community NootedRed kext supports this iGPU, but its licence "
               "stops 1401 from bundling or downloading it; it is the author's project (github.com/ChefKissInc/NootedRed), "
               "and you can download and install it yourself for acceleration. NullMoth's own experimental route for this "
               "iGPU (driver repo, docs/VEGA-APU.md) runs Apple's Vega driver on it for Metal; it is not yet proven on a "
               "real APU, so testers are wanted."),
    APU_RDNA: ("Graphics: {name} ({family}) AMD integrated graphics has no Apple driver and no proven community driver "
               "(NootedRed does not reliably accelerate RDNA iGPUs). macOS installs on the firmware framebuffer "
               "(basic display: desktop and apps work, no acceleration). NullMoth's experimental RDNA 2 iGPU bring-up kit "
               "(driver repo, docs/RDNA2-IGPU.md) runs Apple's own RDNA 2 driver on Rembrandt, Raphael and Granite Ridge; it is "
               "not yet proven on a real APU, so testers are wanted. Until then a discrete supported GPU gives acceleration.{extra}"),
    NATIVE_UNPROVEN: ("Graphics: {name} ({family}) is not on Apple's supported list for this macOS; it may run with "
                      "basic display only. If it shows no Metal after the first start, send the report."
                      "{extra}"),
    SPOOF: ("Graphics: {name} ({family}) needs a different device id before Apple's AMD driver attaches: 1401 gives it the "
            "id of a card Apple's driver accelerates, so it runs with full acceleration (for Lexa RX 540/550 cards only on a "
            "macOS 15 or macOS 26 build). If the screen stays on basic display after the first start, send the report."),
    UNKNOWN: ("Graphics: {name} ({family}) is an AMD card not yet in 1401's family table. macOS installs on the "
              "firmware framebuffer (basic display). Please report this device ID so it can be classified."),
}


def note(name, gpu):
    """The build notice for one AMD GPU named `name`, or None if it is not AMD."""
    c = classify(gpu)
    if c is None:
        return None
    family, path = c
    extra = ""
    if path == NATIVE_UNPROVEN and (0x73C0 <= (device_id(gpu) or 0) <= 0x73DF or 0x7420 <= (device_id(gpu) or 0) <= 0x743F):
        # Navi 22 / 24: NullMoth's experimental enabler lets Apple's own RDNA 2 driver run the chip (driver repo, package/navi2x)
        extra = (" On macOS 26, NullMoth's experimental Navi 22/24 enabler (driver repo, docs/NAVI22-24.md) lets Apple's own "
                 "RDNA 2 driver run this card; it is not yet proven on a real card, so send the report after trying it.")
        if 0x73C0 <= (device_id(gpu) or 0) <= 0x73DF:
            extra += " A community driver, NootRX, also exists for this card; its licence stops us from bundling it."
    if path == APU_RDNA and (device_id(gpu) or 0) in (0x164E, 0x13C0):
        # Raphael and Granite Ridge carry only 2 compute units: valid and slow, not unsupported (ROUTE-IGPU-NEXTGEN R5)
        extra = " This chip has only 2 graphics compute units, so graphics will stay light even when acceleration arrives."
    if path == RDNA4 and 0x7590 <= (device_id(gpu) or 0) <= 0x75AF:
        # Navi 44 (RX 9060): the RDNA 4 community kext's author lists it as not handled, so no driver we know of covers it.
        return (f"Graphics: {name} ({family}) has no Apple driver and no community driver we know of covers it (the "
                "RDNA 4 community drivers handle only the RX 9070, Navi 48). macOS installs and runs on the firmware "
                "framebuffer (basic display: desktop and apps work, no acceleration).")
    return _NOTE[path].format(name=name, family=family, extra=extra)


def notes(report, skip_ids=()):
    """Every AMD GPU's build notice, in scan order. Non-AMD GPUs are skipped, and so is any GPU whose device ID is in
    skip_ids (upper-case "VENDOR-DEVICE") - used for cards another pass describes in full, e.g. the Navi 48 cards the
    RDNA 4 display-driver pass covers, so they are not announced twice."""
    skip = {s.upper() for s in skip_ids}
    out = []
    for name, gpu in (report.get("GPU") or {}).items():
        if not isinstance(gpu, dict):
            continue
        if (gpu.get("Device ID") or "").upper() in skip:
            continue
        n = note(name, gpu)
        if n:
            out.append(n)
    return out
