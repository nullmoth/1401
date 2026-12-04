"""Chassis and battery for the hardware scan (Windows: Win32_SystemEnclosure and Win32_Battery, never the product name).

A failed or empty read is "unavailable" with the reason, never "desktop": a wrong "desktop" would hide laptop-only
notices. The section rides on the raw report like the Storage Drives section; policy does not branch on it yet.
"""
import json
import platform
import subprocess

PORTABLE = {8, 9, 10, 14, 30, 31, 32}      # Portable, Laptop, Notebook, Sub Notebook, Tablet, Convertible, Detachable
DESKTOP = {3, 4, 5, 6, 7, 15, 16, 24, 35}  # Desktop, Low Profile, Pizza Box, Mini Tower, Tower, Space-Saving, Lunch Box, Sealed-Case, Mini PC
ALL_IN_ONE = {13}


def _types(rows):
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        value = row.get("ChassisTypes")
        for t in (value if isinstance(value, list) else [value]):
            try:
                out.append(int(t))
            except (TypeError, ValueError):
                pass
    return out


def classify(types):
    if any(t in PORTABLE for t in types):
        return "laptop"
    if any(t in ALL_IN_ONE for t in types):
        return "all-in-one"
    if any(t in DESKTOP for t in types):
        return "desktop"
    return "other"


def section(enclosure_rows, battery_rows, enclosure_error=None, battery_error=None):
    """The Chassis report entry. Each half is measured, or unavailable with a reason."""
    out = {}
    types = _types(enclosure_rows)
    if enclosure_error:
        out["Chassis"] = {"status": "unavailable", "reason": str(enclosure_error)[:200]}
    elif not types:
        out["Chassis"] = {"status": "unavailable", "reason": "Win32_SystemEnclosure returned no chassis type"}
    else:
        out["Chassis"] = {"status": "measured", "Type": classify(types), "Chassis Types": sorted(set(types))}
    if battery_error:
        out["Battery"] = {"status": "unavailable", "reason": str(battery_error)[:200]}
    else:
        rows = [r for r in (battery_rows or []) if isinstance(r, dict)]
        entry = {"status": "measured", "Present": bool(rows)}
        if rows:
            try:
                entry["Design Capacity"] = int(rows[0].get("DesignCapacity") or 0)
            except (TypeError, ValueError):
                pass
            if rows[0].get("BatteryStatus") is not None:
                entry["Battery Status"] = rows[0]["BatteryStatus"]
        out["Battery"] = entry
    return out


def _query(cls, props):
    """(rows, error) for one CIM class through PowerShell; bounded by a timeout."""
    from . import usbwriter  # noqa: PLC0415
    cmd = [usbwriter.powershell(), "-NoProfile", "-NonInteractive", "-Command",
           "@(Get-CimInstance %s | Select-Object %s) | ConvertTo-Json -Compress" % (cls, props)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except Exception as e:  # noqa: BLE001 - recorded as the reason, never raised into the scan
        return None, "%s: %s" % (type(e).__name__, e)
    if p.returncode != 0:
        return None, "powershell exit %s" % p.returncode
    text = p.stdout.strip()
    if not text:
        return [], None
    try:
        data = json.loads(text)
    except ValueError as e:
        return None, "unreadable output: %s" % e
    return (data if isinstance(data, list) else [data]), None


def collect():
    """Windows only; elsewhere returns {} (the Mac report has its own battery and model lines)."""
    if platform.system() != "Windows":
        return {}
    enc, enc_err = _query("Win32_SystemEnclosure", "ChassisTypes")
    bat, bat_err = _query("Win32_Battery", "DesignCapacity,BatteryStatus")
    return section(enc, bat, enc_err, bat_err)
