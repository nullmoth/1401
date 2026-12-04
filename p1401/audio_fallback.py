"""macOS 15: a PC whose HD Audio codec the upstream builder gave no audio kext falls back to NMXAudio.

The upstream builder selects AppleALC only for a codec in its layout table. A PC with a codec outside that table
ends up with no audio driver at all. NMXAudio (the NullMoth HD Audio driver) matches any HD Audio controller and is
switched on by the boot-arg nmxaudio=1 on macOS 15 (on 26 and later it is on by default). The boot-arg is written
only when no AppleALC / VoodooHDA is enabled: with an AppleALC layout also present, both would bind the controller.
The NMXAudio package itself is installed by the Mac app after macOS (see the audio-driver work, AUD-A1); this module
only decides and writes the boot-arg.
"""
from . import audio_notice

BOOT = "7C436110-AB2A-4BBB-A880-FE41995C9F82"
ARG = "nmxaudio=1"
AUDIO_KEXTS = ("AppleALC.kext", "VoodooHDA.kext")
SEQUOIA_DARWIN = 24


def wants_fallback(hardware, enabled_kexts, darwin_major, sst_ids=()):
    """True on macOS 15 when the PC has an HD Audio codec macOS can use but no audio kext is enabled."""
    if darwin_major != SEQUOIA_DARWIN:
        return False
    if any(k in enabled_kexts for k in AUDIO_KEXTS):
        return False
    sst = {s.upper() for s in sst_ids}
    for props in ((hardware or {}).get("Sound") or {}).values():
        if not isinstance(props, dict):
            continue
        dev = str(props.get("Device ID") or "").upper()
        if "USB" in str(props.get("Bus Type") or "").upper() or not dev or dev.startswith("10DE"):
            continue   # USB audio needs no driver; the graphics card's HDMI audio is not the analog codec
        if dev in sst or dev in audio_notice.AMD_ACP_IDS:
            continue   # DSP / ACP audio is not an HD Audio controller NMXAudio can drive
        return True
    return False


def apply(cfg, hardware, enabled_kexts, darwin_major, change):
    """Policy-pass rule. Adds nmxaudio=1 to boot-args when wants_fallback; returns True when it did."""
    if not wants_fallback(hardware, enabled_kexts, darwin_major, audio_notice.intel_sst_ids()):
        return False
    nv = cfg["NVRAM"]["Add"].setdefault(BOOT, {})
    args = (nv.get("boot-args") or "").split()
    if any(a.startswith("nmxaudio=") for a in args):
        return False   # an explicit choice (nmxaudio=0 turns it off) is left as it is
    nv["boot-args"] = " ".join(args + [ARG])
    change("nmxaudio-fallback", "", ARG,
           "no AppleALC layout for this PC's audio codec on macOS 15; the NullMoth HD Audio driver is the fallback")
    return True
