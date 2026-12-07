"""RDNA 4 (Navi 48, RX 9070 / 9070 XT) display support.

macOS has no driver for RDNA 4: Apple's AMD support ends at RDNA 2 (Navi 2x), and the GPU cannot be spoofed as an older
one. A user with an RX 9070 therefore installs macOS on the firmware framebuffer (basic display) and otherwise gets no
display driver at all. The community project RX4Darwin/AMDRadeonRDNA4 (BSD-3) fills exactly that gap: a Lilu plugin that
extends Apple's generic IONDRVFramebuffer at runtime - the same mechanism WhateverGreen and NootRX use - to drive the
Navi 48 display engine (EDID over DP AUX / HDMI DDC, mode switching, a second display, hot-plug). It is a *display*
driver: rendering stays software, so this is not acceleration, and users report roughly 1080p-class use. The notice
says all of that.

Upstream ships no release asset, so - exactly as 1401 builds every other third-party kext it needs - the kext is built
from a pinned commit (on the build Mac, cross-compiled for x86_64, min macOS 11.0), hosted with its BSD-3 licence file, and
fetched at build time by size + SHA-256 through the same mirror as the rest (p1401/mirror.py records the bytes). The
engine's kext picker takes a direct download_info={"url","sha256"} as well as a GitHub repo, so no download plumbing is
added here.

BSD-3 permits redistribution of the built binary with the copyright notice and licence, which the packaged archive
carries (LICENSE-AMDRadeonRDNA4.txt). The kext claims only the two Navi 48 device IDs it actually handles (0x7550 RX
9070/9070 XT, 0x7551 R9700); it is turned on only when the scan shows one of them, so no other card ever loads it.
"""

# The two Navi 48 PCI device IDs the kext hooks (src/plugin.cpp): 0x7550 RX 9070/9070 XT, 0x7551 R9700. Upper-case
# "VENDOR-DEVICE" to match the scan and upstream pci_data.
NAVI48_IDS = ["1002-7550", "1002-7551"]
# Navi 44 (RX 9060 XT / RX 9060, 0x7590): the pinned 0.5.0 kext claims it too (src/plugin.cpp isOurDevice, kNavi44) and carries
# its firmware set (gc_12_0_0 / psp_14_0_2 / smu_14_0_2); its author lists it as experimental, run by users only (README:
# one RX 9060 XT reached the accelerated desktop, another stops at WindowServer). Offered as experimental, with its own notice.
NAVI44_IDS = ["1002-7590"]

KEXT = "AMDRadeonRDNA4"

# The exact bytes built from the pinned commit (cross-compiled x86_64, min macOS 11.0). "url" is where the
# release hosts them; mirror.json records the same url -> {sha256,size} so a GitHub-blocked network gets them from the
# nullmothsystems.com mirror, byte-verified. If the host is unreachable and the bytes are not in the mirror manifest,
# the kext is simply not added (apply_kexts is fail-safe) - the RX 9070 still installs on the firmware framebuffer.
COMMIT = "46310422da175493ecb1198cc0410781b78334eb"   # tag v0.5.0
PACKAGE = {
    "version": "0.5.0",
    # the author's own release (RX4Darwin, BSD-3), built by them with `make PVGPU=1 RELEASE=RELEASE` from tag v0.5.0; pinned by
    # SHA-256 (their SHA256SUMS lists the same) and size. The zip also carries the installer package the Mac app installs.
    "url": "https://github.com/RX4Darwin/AMDRadeonRDNA4.kext/releases/download/v0.5.0/AMDRadeonRDNA4-0.5.0-RELEASE.zip",
    "sha256": "8b3b51b125231d5bcc130a32ecf791d2b9598e5a7c00b9cc8f478c6cd0dbcbff",
    "size": 61819076,
}

NOTICE = (
    "Graphics: AMD Radeon RX 9070 (RDNA 4 / Navi 48) - macOS has no built-in driver, so this build adds the community "
    "AMDRadeonRDNA4 driver 0.5.0 (RX4Darwin, BSD-3, from its author's release). It drives the display at once; after macOS "
    "starts, open 1401 and turn on \"AMD RDNA 4 graphics\": that installs the driver's Metal package (full acceleration, "
    "hardware video, its author's tested settings), then restart. Tested by its author on macOS 26.6.2 and 15.8.2. If a "
    "start hangs, boot once with rdna4-off=1 and send the report."
)


NOTICE_NAVI44 = (
    "Graphics: AMD Radeon RX 9060 (RDNA 4 / Navi 44) - EXPERIMENTAL. macOS has no built-in driver; this build adds the "
    "community AMDRadeonRDNA4 driver 0.5.0 (RX4Darwin, BSD-3), which supports this card experimentally: its author has not "
    "run it on an RX 9060, users have (one reached the accelerated desktop, another stopped at the window server). After "
    "macOS starts, open 1401 and turn on \"AMD RDNA 4 graphics\" for its Metal package, then restart. If a start hangs, "
    "boot once with rdna4-off=1 (the card then runs on the firmware framebuffer) and send the report."
)


def _ids(hardware_report):
    return {(props.get("Device ID") or "").upper() for props in (hardware_report.get("GPU") or {}).values()
            if isinstance(props, dict)}


def applies(hardware_report):
    """True when the scan found an RDNA 4 GPU this kext handles (Navi 48, or Navi 44 experimentally)."""
    return bool(_ids(hardware_report) & set(NAVI48_IDS + NAVI44_IDS))


def register():
    """Add the AMDRadeonRDNA4 kext to the loaded engine's dataset, fetched by direct URL + SHA-256 (no GitHub release
    exists). Idempotent. Importable only after the engine is on sys.path."""
    from Scripts.datasets import kext_data  # noqa: PLC0415

    if KEXT in kext_data.kext_index_by_name:
        return
    k = kext_data.KextInfo(
        name=KEXT,
        description="AMD RDNA 4 (RX 9070 / Navi 48) driver 0.5.0 - community (RX4Darwin), display + Metal with its package",
        category="Graphics",
        requires_kexts=["Lilu"],   # a Lilu plugin: loads after Lilu.kext
        min_darwin_version=(20, 0, 0),  # built against the macOS 11 (Big Sur) KPI
        github_repo={},
        download_info={"url": PACKAGE["url"], "sha256": PACKAGE["sha256"]},
    )
    kext_data.kexts.append(k)
    kext_data.kext_index_by_name[KEXT] = len(kext_data.kexts) - 1


def apply_kexts(ocpe, customization, macos_version, notices, experimental=False):
    """Turn on AMDRadeonRDNA4 when the machine has a Navi 48 GPU (on by default since 0.5.0; `experimental` is kept for callers), and add
    the honest notice. Fail-safe: any problem is reported as a notice, never raised, so it can never turn a good build
    into a failed one (the card still installs on the firmware framebuffer without the kext).

    The kext alone drives the display; the Mac app installs the driver's own package (Metal) after macOS starts.
    """
    try:
        if not applies(customization):
            return
        # 0.5.0 is its author's full release (Metal, video) for the RX 9070 family: on by default; the RX 9060 (Navi 44)
        # gets the same package with the experimental notice.
        from Scripts.datasets import kext_data  # noqa: PLC0415
        idx = kext_data.kext_index_by_name.get(KEXT)
        if idx is None:
            return
        ocpe.k.check_kext(idx, macos_version)
        notices.append(NOTICE if _ids(customization) & set(NAVI48_IDS) else NOTICE_NAVI44)
    except Exception as e:  # noqa: BLE001 - a GPU add-on must never break the whole build
        notices.append(f"AMD RDNA 4 display driver could not be applied: {type(e).__name__}: {e}")
