"""NVIDIA cards older than Turing: a plain "not supported" notice that says what happens instead.

The NullMoth driver needs a Turing (GTX 16 / RTX 20) or newer card, which is every NVIDIA device id from 1E00 up
(the same rule the Mac installer uses). Everything below that is Fermi, Kepler, Maxwell, Pascal or Volta: macOS
installs and runs on the firmware framebuffer, so the desktop and apps work with no graphics acceleration.
For Kepler on macOS 15/26 the notice also points at the OpenCore Legacy Patcher project's community patch set; it is
not ours and we do not install it. This module only classifies and explains; it changes no configuration.

Every notice starts with "Graphics:" so the Windows app's support-notice filter shows it before the build.
"""

NVIDIA_VENDOR = "10DE"
FIRST_SUPPORTED = 0x1E00

# (lo, hi, family label). Inclusive device-id ranges. Kepler is the only family with a named community route.
_KEPLER = ((0x0FC0, 0x0FFF), (0x1000, 0x103F), (0x1180, 0x11FF), (0x1280, 0x12BF))
_FAMILIES = (
    (0x1340, 0x13FF, "Maxwell"),
    (0x1400, 0x17FF, "Maxwell"),
    (0x15F0, 0x15FF, "Pascal"),
    (0x1B00, 0x1D7F, "Pascal"),
    (0x1D80, 0x1DFF, "Volta"),
)

OCLP_URL = "https://github.com/lzhoang2801/OpenCore-Legacy-Patcher"

_BASE = ("Graphics: {name} ({family}) is not supported by the NullMoth driver (it needs a Turing / RTX 20 or newer "
         "card). macOS installs and runs on the firmware framebuffer: the desktop and apps work, with no graphics "
         "acceleration.")
_KEPLER_NOTE = (" On macOS 15 or 26 the OpenCore Legacy Patcher project has a community Kepler patch set; it is not "
                "ours and we do not install it (" + OCLP_URL + ").")


def device_id(gpu):
    """The 16-bit device id of an NVIDIA GPU entry, or None when it is not NVIDIA or the id is unreadable."""
    did = (gpu.get("Device ID") or "").upper()
    ven, _, dev = did.partition("-")
    if ven != NVIDIA_VENDOR:
        return None
    try:
        return int(dev, 16)
    except ValueError:
        return None


def family(dev):
    """Family label for a pre-Turing device id, or None for Turing and newer."""
    if dev is None or dev >= FIRST_SUPPORTED:
        return None
    if any(lo <= dev <= hi for lo, hi in _KEPLER):
        return "Kepler"
    for lo, hi, label in _FAMILIES:
        if lo <= dev <= hi:
            return label
    return "older than Turing"


def note(name, gpu):
    """The build notice for one pre-Turing NVIDIA GPU, or None (not NVIDIA, or Turing and newer)."""
    dev = device_id(gpu)
    fam = family(dev)
    if fam is None:
        return None
    text = _BASE.format(name=name, family=fam)
    if fam == "Kepler":
        text += _KEPLER_NOTE
    return text


def notes(report):
    out = []
    for name, gpu in (report.get("GPU") or {}).items():
        if isinstance(gpu, dict):
            n = note(name, gpu)
            if n:
                out.append(n)
    return out
