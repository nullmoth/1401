"""What will and will not work on this PC, from the hardware scan, before anything is downloaded or built.

Returns a list of {part, outcome, why, fix}; outcome is one of
  works        a driver is in place for it
  needs-dongle macOS has no driver for the part in this PC; a USB adapter (or another card) covers it
  unsupported  no macOS driver and no adapter route (graphics)
  untested     a driver exists but is experimental or the model is unproven, or the build decides
The sentences are the ones the build notices already use (unsupported.py, netsupport.py, bootfix.bar_advice); this module
only reads the scan and sorts devices by the same ID tables the build uses, so the screen and the build notes cannot
disagree. python -m p1401.prebuild_report <scan.json>   prints the list as JSON.
"""
import json
import sys

from . import bootfix, netsupport, nullmoth, unsupported

OUTCOMES = ("works", "needs-dongle", "unsupported", "untested")


def tables_from_engine():
    """The ID sets of the engine's own tables (importable once the engine is on sys.path)."""
    from Scripts.datasets import pci_data  # noqa: PLC0415
    return {"wifi_native": set(pci_data.WirelessCardIDs) - set(netsupport.MEDIATEK_WIFI_IDS),
            "wifi_experimental": set(netsupport.MEDIATEK_WIFI_KEXT_IDS),
            "wifi_unsupported": set(netsupport.MEDIATEK_WIFI_IDS) - set(netsupport.MEDIATEK_WIFI_KEXT_IDS),
            "bluetooth": set(pci_data.BluetoothIDs), "ethernet": set(pci_data.EthernetIDs)}


def _split(text):
    """The first sentence says what is wrong, the rest what to do."""
    head, _, rest = (text or "").partition(". ")
    return head.rstrip(".") + ".", rest.strip()


def _row(part, outcome, why, fix=""):
    return {"part": part, "outcome": outcome, "why": why, "fix": fix}


def _devices(scan, section):
    out = scan.get(section) or []
    if isinstance(out, dict):   # the engine's own report keys devices by name
        out = [{"name": k, **v} for k, v in out.items() if isinstance(v, dict)]
    return [d for d in out if isinstance(d, dict)]


def _props(d):
    return {"Name": d.get("name", ""), "Device ID": d.get("Device ID", "")}


def build(scan, tables, macos="25"):
    rows = []
    for g in _devices(scan, "GPU"):
        name, label = g.get("name", "graphics"), f"{g.get('name', 'graphics')} ({g.get('Device ID', '?')})"
        part = f"Graphics: {name}"
        if nullmoth.supported(g):
            if nullmoth._pid(g) in nullmoth.TABLE["tested"]:
                why, outcome = "The NullMoth NVIDIA driver covers this card and this model has been tested.", "works"
            else:
                why, outcome = "The NullMoth NVIDIA driver covers this card; this exact model has not been tested yet.", "untested"
            fix = bootfix.bar_advice("nvrm-rebar = off\n") if g.get("Resizable BAR") == "Disabled" else ""
            rows.append(_row(part, outcome, why, fix))
        elif g.get("Manufacturer") == "NVIDIA" or str(g.get("Device ID", "")).upper().startswith("10DE"):
            why, fix = _split(unsupported._graphics(label, {}, macos, ""))
            rows.append(_row(part, "unsupported", why, fix))
        else:
            rows.append(_row(part, "untested", "The build picks the graphics driver for this adapter and lists it in the build notes.", ""))
    net = _devices(scan, "Network")
    status = netsupport.network_support({"Network": {i: _props(d) for i, d in enumerate(net)}},
                                        tables["wifi_native"], tables["wifi_experimental"], tables["bluetooth"],
                                        tables["ethernet"], tables["wifi_unsupported"])
    for d in net:
        did, props = d.get("Device ID", ""), _props(d)
        part, wifi = f"Network: {d.get('name', did)}", unsupported._is_wifi(d.get("name", ""), props)
        if did in tables["wifi_native"] or did in tables["ethernet"] and not wifi:
            rows.append(_row(part, "works", "macOS has a driver for it.", ""))
        elif did in tables["wifi_experimental"]:
            rows.append(_row(part, "untested", "Only an experimental driver exists for this Wi-Fi card; it may not work inside the installer.", ""))
        elif netsupport.virtual_nic_notice({"Network": {0: {"Device ID": did, "Subsystem ID": d.get("Subsystem ID", "")}}}):
            # a hypervisor's emulated Intel 82574L: the fix is the virtual machine's adapter type, not a USB adapter
            why, fix = _split(netsupport.virtual_nic_notice({"Network": {0: {"Device ID": did, "Subsystem ID": d.get("Subsystem ID", "")}}}))
            rows.append(_row(part, "needs-dongle", why, fix))
        else:
            why, fix = _split(unsupported._text("Network", d.get("name", did), props, status["wifi"] == "native"))
            rows.append(_row(part, "needs-dongle", why, fix))
    for d in _devices(scan, "Bluetooth"):
        did, part = d.get("Device ID", ""), f"Bluetooth: {d.get('name', d.get('Device ID', ''))}"
        if did in tables["bluetooth"]:
            rows.append(_row(part, "works", "macOS has a driver for it.", ""))
        else:
            why, fix = _split(unsupported._text("Bluetooth", d.get("name", did), _props(d), False))
            rows.append(_row(part, "needs-dongle", why, fix))
    if status["notice"]:
        why, fix = _split(status["notice"])
        rows.append(_row("Internet inside the macOS installer", "needs-dongle", why, fix))
    elif net:
        rows.append(_row("Internet inside the macOS installer", "works", "Ethernet or a native Wi-Fi card gives the installer internet.", ""))
    return rows


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: python -m p1401.prebuild_report <scan.json> [darwin]")
        return 2
    from . import engine  # noqa: PLC0415
    engine._load_engine()
    with open(argv[0], encoding="utf-8") as fh:
        scan = json.load(fh)
    print("PREBUILD " + json.dumps(build(scan, tables_from_engine(), argv[1] if len(argv) > 1 else "25")), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
