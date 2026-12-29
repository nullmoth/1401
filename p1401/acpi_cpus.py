"""Processor devices the firmware declares but the MADT does not enable are hidden from macOS.

A Core Ultra HX laptop (Legion Y7000P 255HX, 1401 #141, #110) declares 29 ACPI0007 processor devices in the DSDT while
the MADT enables 20 CPUs. macOS builds its CPU list from the DSDT, so it waits for CPUs that never start and panics in
lck_ticket_lock <- thread_setrun <- timer (cpus=1 panics too: the scheduler still knows the others).

Repair: each ACPI0007 device whose _UID is not an enabled processor in the MADT gets its _HID changed to a string no
driver matches (XCPI0007, same length), with one ACPI > Patch per device limited to the DSDT. A device is named in the
patch with its own 4-character name, so the bytes are unique. It applies only when the DSDT declares more processors than
the MADT enables AND every enabled MADT processor has a device with that _UID, which shows the two tables number the
CPUs the same way; otherwise nothing is touched.
"""
import os
import plistlib
import re

from . import madt as madt_mod

RULE = "acpi-extra-processors"
HID = b"\x08_HID\x0dACPI0007\x00"
OFF = b"\x08_HID\x0dXCPI0007\x00"


def _int(d, i):
    b = d[i]
    if b in (0, 1):
        return b, i + 1
    if b == 0x0A:
        return d[i + 1], i + 2
    if b == 0x0B:
        return int.from_bytes(d[i + 1:i + 3], "little"), i + 3
    if b == 0x0C:
        return int.from_bytes(d[i + 1:i + 5], "little"), i + 5
    return None, i


def devices(dsdt):
    """[{'name', 'uid', 'find'}] for each Device whose first object is Name(_HID, "ACPI0007"); find = its name + that Name."""
    d, out, at = bytes(dsdt), [], 0
    while True:
        at = d.find(HID, at)
        if at < 0:
            return out
        name = d[at - 4:at]
        # 5B 82 <PkgLength (1 to 4 bytes)> <name> : the lead byte of the PkgLength says how many bytes it has
        k = next((k for k in (1, 2, 3, 4) if at - 4 - k - 2 >= 0 and d[at - 4 - k - 2:at - 4 - k] == b"\x5b\x82"
                  and (d[at - 4 - k] >> 6) + 1 == k), None)
        uid = None
        if k is not None:
            j = d.find(b"\x08_UID", at + len(HID), at + len(HID) + 24)
            if j >= 0:
                uid, _ = _int(d, j + 5)
        at += len(HID)
        if k is not None and uid is not None:
            out.append({"name": name, "uid": uid, "find": name + HID})


def enabled_uids(madt):
    ids = set()
    for t, e in madt_mod.entries(madt):
        if t == 0 and len(e) >= 8 and int.from_bytes(e[4:8], "little") & 1:
            ids.add(e[2])
        elif t == 9 and len(e) >= 16 and int.from_bytes(e[8:12], "little") & 1:
            ids.add(int.from_bytes(e[12:16], "little"))
    return ids


def plan(dsdt, madt):
    """The devices to hide: [] when the tables agree or cannot be matched up."""
    devs = devices(dsdt)
    on = enabled_uids(madt)
    have = {x["uid"] for x in devs}
    if not on or len(devs) <= len(on) or not on <= have:
        return []
    extra = [x for x in devs if x["uid"] not in on]
    return [x for x in extra if bytes(dsdt).count(x["find"]) == 1]


def apply(acpi_dir, out_dir):
    def read(*names):
        p = next((os.path.join(acpi_dir, f) for f in sorted(os.listdir(acpi_dir)) if f.upper() in names), None)
        return open(p, "rb").read(8 * 1024 * 1024) if p else None
    dsdt, madt = read("DSDT.AML"), read("APIC.AML", "MADT.AML")
    if not dsdt or not madt or dsdt[:4] != b"DSDT":
        return []
    try:
        hide = plan(dsdt, madt)
    except (madt_mod.Unsupported, IndexError):
        return []
    if not hide:
        return []
    cfgp = os.path.join(out_dir, "EFI", "OC", "config.plist")
    with open(cfgp, "rb") as fh:
        cfg = plistlib.load(fh)
    patches = cfg.setdefault("ACPI", {}).setdefault("Patch", [])
    for x in hide:
        find = x["find"]
        if any(p.get("Find") == find and p.get("TableSignature") == b"DSDT" for p in patches):
            continue
        patches.append({"Base": "", "BaseSkip": 0, "Comment": f"Hide processor {x['name'].decode()} (UID {x['uid']}): not enabled in the MADT",
                        "Count": 1, "Enabled": True, "Find": find, "Limit": 0, "Mask": b"", "OemTableId": dsdt[16:24],
                        "Replace": x["name"] + OFF, "ReplaceMask": b"", "Skip": 0, "TableLength": 0, "TableSignature": b"DSDT"})
    tmp = cfgp + ".tmp"
    with open(tmp, "wb") as fh:
        plistlib.dump(cfg, fh)
    os.replace(tmp, cfgp)
    return [{"rule": RULE, "before": f"{len(devices(dsdt))} processor devices, {len(enabled_uids(madt))} enabled in the MADT",
             "after": f"{len(hide)} device(s) hidden", "why": "macOS waits for processors that never start and panics in the scheduler"}]


# --- B550 / A520: processors macOS can see (1401 #168) -------------------------------------------------------------
# Those boards declare their CPUs only as ACPI0007 devices (\_SB.PLTF.C000 and on), which macOS does not use as
# processors, and the boot hangs. The upstream builder's SSDT-PLUG-ALT redeclared them, but it is turned off on every
# AMD machine (policy.py, amd-ssdt-plug-off: its 64 Intel-era processors and Intel power flag hung AM5 boards, #21).
# This table is the narrow replacement Dortania's guide names for these two chipsets: one legacy Processor object per
# CPU the MADT enables, nothing else, visible to macOS only (_STA answers 0 to any other OS). Built from this PC's own
# tables, so the count is right. Layout as in OpenCore's SSDT-PLUG-ALT sample, without its Intel-only _DSM.
AMD_RULE = "amd-b550-a520-processors"
AMD_TABLE = "SSDT-CPUR.aml"
AMD_CHIPSETS = ("B550", "A520")


def _pkg(op, body):
    from .dsdt_pass1 import _encode_pkglen   # noqa: PLC0415
    return op + _encode_pkglen(len(body)) + body


def _aml_int(v):
    return b"\x00" if v == 0 else b"\x01" if v == 1 else b"\x0a" + bytes([v]) if v < 0x100 else b"\x0b" + v.to_bytes(2, "little")


def amd_processor_table(uids, dsdt):
    """SSDT bytes declaring one Processor object per uid under \\_SB.PLTF, or None when no free name prefix exists."""
    prefix = next((p for p in (b"PR", b"CP", b"PX") if not any(p + b"%02X" % i in dsdt for i in range(len(uids)))), None)
    if prefix is None or any(u > 0xFF for u in uids):
        return None
    path = b"\\\x2e_SB_PLTF"                                        # \_SB.PLTF (dual name path from the root)
    osi = b"_OSI\x0dDarwin\x00"
    sta = _pkg(b"\x14", b"_STA\x00" + _pkg(b"\xa0", osi + b"\xa4\x0a\x0f") + _pkg(b"\xa1", b"\xa4\x00"))
    procs = b"".join(_pkg(b"\x5b\x83", prefix + b"%02X" % i + bytes([u]) + (0x810).to_bytes(4, "little") + b"\x06"
                          + b"\x08_HID\x0dACPI0007\x00" + b"\x08_UID" + _aml_int(u) + sta) for i, u in enumerate(uids))
    body = b"\x15" + path + b"\x06\x00" + _pkg(b"\x10", path + procs)   # External (\_SB.PLTF, DeviceObj); Scope (...)
    t = bytearray(b"SSDT" + (36 + len(body)).to_bytes(4, "little") + b"\x02\x00" + b"NULLMT" + b"CPUR    "
                  + (0x3000).to_bytes(4, "little") + b"NMTH" + (1).to_bytes(4, "little") + body)
    t[9] = (-sum(t)) & 0xFF
    return bytes(t)


def _has_device(dsdt, name):
    """True when the table declares Device (name): 5B 82 <PkgLength of 1 to 4 bytes> <name>."""
    d, at = bytes(dsdt), 0
    while (at := d.find(name, at)) >= 0:
        if any(at - k - 2 >= 0 and d[at - k - 2:at - k] == b"\x5b\x82" and (d[at - k] >> 6) + 1 == k for k in (1, 2, 3, 4)):
            return True
        at += len(name)
    return False


def amd_plan(dsdt, madt, hardware):
    """The enabled processor UIDs to declare, or [] when this is not an AMD B550/A520 board with \\_SB.PLTF.Cxxx devices."""
    cpu, board = (hardware or {}).get("CPU") or {}, (hardware or {}).get("Motherboard") or {}
    if "AMD" not in str(cpu.get("Manufacturer", "")) or str(board.get("Chipset", "")).upper() not in AMD_CHIPSETS:
        return []
    if not _has_device(dsdt, b"PLTF"):
        return []
    on = enabled_uids(madt)
    devs = [x for x in devices(dsdt) if re.fullmatch(rb"C[0-9A-F]{3}", x["name"])]
    return sorted({x["uid"] for x in devs if x["uid"] in on})


def builder_cpu_table(path):
    """True for the upstream builder's own SSDT-PLUG-ALT (OEM ZPSS, table CpuPlugA): made from this PC's DSDT, it declares
    the board's ACPI0007 processor devices as Processor objects. AM5, B550 and AMD laptops hang after "CoreAnalyticsHub
    start completed" without it (1401 #162 #176 #178 #197 #206 #226); the static Intel template (#21) is not this table."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(24)
    except OSError:
        return False
    return head[:4] == b"SSDT" and head[10:16].rstrip(b"\0 ") == b"ZPSS" and head[16:24] == b"CpuPlugA"


def apply_amd(acpi_dir, out_dir, hardware):
    cfgp = os.path.join(out_dir, "EFI", "OC", "config.plist")
    try:
        with open(cfgp, "rb") as fh:
            present = plistlib.load(fh).get("ACPI", {}).get("Add", [])
    except (OSError, ValueError, plistlib.InvalidFileException):
        present = []
    # the builder's per-machine table already declares these processors; a second table would declare each one twice
    if any(isinstance(e, dict) and e.get("Enabled") and builder_cpu_table(
            os.path.join(out_dir, "EFI", "OC", "ACPI", os.path.basename(str(e.get("Path") or "")))) for e in present):
        return []

    def read(*names):
        p = next((os.path.join(acpi_dir, f) for f in sorted(os.listdir(acpi_dir)) if f.upper() in names), None)
        return open(p, "rb").read(8 * 1024 * 1024) if p else None
    dsdt, madt = read("DSDT.AML"), read("APIC.AML", "MADT.AML")
    if not dsdt or not madt or dsdt[:4] != b"DSDT":
        return []
    try:
        uids = amd_plan(dsdt, madt, hardware)
    except (madt_mod.Unsupported, IndexError):
        return []
    table = amd_processor_table(uids, dsdt) if uids else None
    if not table:
        return []
    acpi_out = os.path.join(out_dir, "EFI", "OC", "ACPI")
    os.makedirs(acpi_out, exist_ok=True)
    tmp = os.path.join(acpi_out, AMD_TABLE + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(table)
    os.replace(tmp, os.path.join(acpi_out, AMD_TABLE))
    with open(cfgp, "rb") as fh:
        cfg = plistlib.load(fh)
    add = cfg.setdefault("ACPI", {}).setdefault("Add", [])
    if not any(isinstance(e, dict) and e.get("Path") == AMD_TABLE for e in add):
        add.append({"Comment": "Processors macOS can see on B550/A520 boards (only the CPUs the MADT enables)",
                    "Enabled": True, "Path": AMD_TABLE})
    tmp = cfgp + ".tmp"
    with open(tmp, "wb") as fh:
        plistlib.dump(cfg, fh)
    os.replace(tmp, cfgp)
    return [{"rule": AMD_RULE, "before": "processors declared only as ACPI0007 devices under \\_SB.PLTF",
             "after": f"{AMD_TABLE}: {len(uids)} Processor objects (macOS only)",
             "why": "a B550/A520 board's processors are invisible to macOS without them and the boot hangs (1401 #168)"}]
