"""Plain-language notice for a PC whose analog audio is not an ordinary HD Audio controller.

Many newer laptops route speakers and the headphone jack through Intel Smart Sound (the DSP, "SOF mode"), or through
the AMD audio coprocessor (ACP), instead of a class-0403 HD Audio controller. macOS has no driver for either, so
there may be no sound from the built-in speakers. The words are "may not work": the scan sees the controller id, not
the BIOS setting that can change it. Notices start with "Sound:" so the Windows app's support-notice filter shows
them before the build. This module only classifies and explains; it changes no configuration.
"""

# AMD audio coprocessor (ACP) PCI ids. The Raven/Renoir/Rembrandt/Phoenix ACP ids below are from AMD's Linux sound
# drivers; a field scan has not confirmed each of them, hence "may not work" in the wording.
AMD_ACP_IDS = ("1022-15E2", "1022-15E4", "1022-15E5", "1022-15E6")

_TIP = ("Use a USB audio adapter, HDMI or DisplayPort audio, or Bluetooth headphones, or look for an HD Audio "
        "option in the BIOS.")
_SST = ("Sound: {name} is Intel Smart Sound (DSP) audio, which macOS has no driver for, so the built-in speakers and "
        "headphone jack may not work. " + _TIP)
_ACP = ("Sound: {name} is the AMD audio coprocessor, which macOS has no driver for, so the built-in speakers and "
        "headphone jack may not work. " + _TIP)


def _dev(props):
    return str(props.get("Device ID") or "").upper()


def _works(props, sst_ids):
    """True for an audio device macOS can drive: USB audio, or a PCI/HDA controller that is not DSP/ACP mode and not
    the graphics card's HDMI/DisplayPort audio."""
    if "USB" in str(props.get("Bus Type") or "").upper():
        return True
    dev = _dev(props)
    if not dev or dev.startswith("10DE") or dev in sst_ids or dev in AMD_ACP_IDS:
        return False
    return True


def notes(report, sst_ids=()):
    """One notice per DSP/ACP audio device, only when the PC has no other audio device macOS can drive."""
    sst = {s.upper() for s in sst_ids}
    sound = {n: p for n, p in (report.get("Sound") or {}).items() if isinstance(p, dict)}
    if any(_works(p, sst) for p in sound.values()):
        return []
    out = []
    for name, props in sound.items():
        if _dev(props) in sst:
            out.append(_SST.format(name=name))
        elif _dev(props) in AMD_ACP_IDS:
            out.append(_ACP.format(name=name))
    return out


def intel_sst_ids():
    """Upstream's list of Intel Smart Sound device ids, or () when the engine's datasets are not importable."""
    try:
        from Scripts.datasets import pci_data  # noqa: PLC0415 - importable once the engine is loaded
    except ImportError:
        return ()
    return tuple(getattr(pci_data, "IntelSSTIDs", ()))
