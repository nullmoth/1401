"""Name the programs that may be holding the USB stick open, for the "another program is using the stick" stop.

handle.exe is not shipped, so this lists processes whose executable sits on the stick's drive letter (a program started
from the stick, or an installer run off it). It cannot see an Explorer window or an antivirus scan, so an empty answer
adds nothing to the message. Windows only; every failure returns no names, never an error.
"""
import subprocess
import re

MAX_NAMES = 8


def _script(volume_path):
    # The volume GUID path is passed as a single-quoted PowerShell string; a quote in it would end that string, so it is
    # refused rather than escaped (a real volume path holds only a GUID in braces).
    return ("$v = Get-Volume -UniqueId '%s' -ErrorAction Stop; if (-not $v.DriveLetter) { exit 0 }; "
            "$p = ($v.DriveLetter + ':\\*'); "
            "Get-Process | Where-Object { $_.Path -like $p } | Select-Object -ExpandProperty ProcessName -Unique" % volume_path)


_VOLUME = re.compile(r"^\\\\\?\\Volume\{[0-9A-Fa-f-]{36}\}\\?$")


def holder_names(volume_path, run=subprocess.run, powershell="powershell.exe"):
    """Process names running from the stick's drive letter, or [] when unknown."""
    if not _VOLUME.match(volume_path or ""):
        return []
    try:
        p = run([powershell, "-NoProfile", "-NonInteractive", "-Command", _script(volume_path)],
                capture_output=True, text=True, timeout=15)
        if p.returncode != 0:
            return []
        names = []
        for line in (p.stdout or "").splitlines():
            line = line.strip()
            if line and re.fullmatch(r"[\w .+-]{1,64}", line) and line not in names:
                names.append(line)
        return names[:MAX_NAMES]
    except Exception:  # noqa: BLE001 - an optional hint; the stop message stands without it
        return []


def describe(names):
    """The sentence to append to the stop, or '' when no program is named."""
    if not names:
        return ""
    return " Programs running from the stick: " + ", ".join(names) + ". Close them first."
