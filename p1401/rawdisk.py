"""Erases a USB stick the way Rufus does, without diskpart: lock + dismount every volume on the disk, zero the partition
tables at both ends, write a fresh MBR layout with one bootable FAT32 partition through the disk driver, refresh.
diskpart clean can fail on a stick that Windows still has mounted ("Access is denied", "volume not valid", "device is not ready",
hung retries) because Windows still held the stick's mounted volume. Locking the volumes first is what makes this reliable."""
import ctypes
import hashlib
import os
import struct
import time
from ctypes import wintypes

GENERIC_RW = 0x80000000 | 0x40000000
SHARE_RW = 0x1 | 0x2
OPEN_EXISTING = 3
FSCTL_LOCK_VOLUME = 0x90018
FSCTL_DISMOUNT_VOLUME = 0x90020
IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS = 0x560000
IOCTL_DISK_DELETE_DRIVE_LAYOUT = 0x7C100
IOCTL_DISK_SET_DISK_ATTRIBUTES = 0x7C0F4
DISK_ATTRIBUTE_OFFLINE = 0x1
IOCTL_DISK_CREATE_DISK = 0x7C058
IOCTL_DISK_SET_DRIVE_LAYOUT_EX = 0x7C054
IOCTL_DISK_UPDATE_PROPERTIES = 0x70140
MiB = 1 << 20
FAT32_LBA = 0x0C


class DiskError(RuntimeError):
    pass


def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k.FindFirstVolumeW.restype = wintypes.HANDLE
    k.FindFirstVolumeW.argtypes = [wintypes.LPWSTR, wintypes.DWORD]
    # without argtypes ctypes passes a 64-bit HANDLE as a C int -> "OverflowError: int too long to convert"
    k.FindNextVolumeW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD]
    k.FindVolumeClose.argtypes = [wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, ctypes.c_void_p, wintypes.DWORD]
    k.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    return k


def _open(k, path):
    h = k.CreateFileW(path, GENERIC_RW, SHARE_RW, None, OPEN_EXISTING, 0, None)
    if h in (None, wintypes.HANDLE(-1).value):
        raise DiskError(f"cannot open {path} (Windows error {ctypes.get_last_error()})")
    return h


def _ioctl(k, h, code, inbuf=b"", outsize=0):
    out = ctypes.create_string_buffer(outsize) if outsize else None
    ib = ctypes.create_string_buffer(inbuf, len(inbuf)) if inbuf else None
    n = wintypes.DWORD(0)
    ok = k.DeviceIoControl(h, code, ib, len(inbuf), out, outsize, ctypes.byref(n), None)
    return bool(ok), (out.raw[:n.value] if out else b""), ctypes.get_last_error()


def _volumes_on(k, disk):
    """Volume GUID paths whose extents sit on PhysicalDrive<disk> (lettered or not)."""
    found, buf = [], ctypes.create_unicode_buffer(260)
    hf = k.FindFirstVolumeW(buf, 260)
    if hf in (None, wintypes.HANDLE(-1).value):
        return found
    try:
        while True:
            name = buf.value.rstrip("\\")
            h = k.CreateFileW(name, 0, SHARE_RW, None, OPEN_EXISTING, 0, None)
            if h not in (None, wintypes.HANDLE(-1).value):
                ok, out, _ = _ioctl(k, h, IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS, outsize=1024)
                k.CloseHandle(h)
                if ok and len(out) >= 32:
                    count = struct.unpack_from("<I", out, 0)[0]
                    if any(struct.unpack_from("<I", out, 8 + 24 * i)[0] == disk for i in range(count)):
                        found.append(name)
            if not k.FindNextVolumeW(hf, buf, 260):
                break
    finally:
        k.FindVolumeClose(hf)
    return found



def _lock_volume(k, h, tries=40, after_dismount=20, sleep=time.sleep):
    """Exclusive lock on an open volume handle. Rufus retries the lock first (Explorer and indexers let go within
    seconds). If something still holds the volume - a write failure seen on 11 machines in one day with an Explorer
    window, an antivirus scan or a previous step's open file on the stick - Rufus forces a dismount, which invalidates
    every other open handle on the volume, and locks again. The stick is about to be erased, so nothing those handles
    could still write is kept anyway."""
    for _ in range(tries):
        if _ioctl(k, h, FSCTL_LOCK_VOLUME)[0]:
            return True
        sleep(0.25)
    _ioctl(k, h, FSCTL_DISMOUNT_VOLUME)
    for _ in range(after_dismount):
        if _ioctl(k, h, FSCTL_LOCK_VOLUME)[0]:
            return True
        sleep(0.25)
    return False

def _disk_offline(k, d, offline):
    """SET_DISK_ATTRIBUTES (40 bytes: Version, Persist, Attributes, AttributesMask): not persisted across reboots."""
    return _ioctl(k, d, IOCTL_DISK_SET_DISK_ATTRIBUTES,
                  struct.pack("<I?3xQQ16x", 40, False, DISK_ATTRIBUTE_OFFLINE if offline else 0, DISK_ATTRIBUTE_OFFLINE))[0]


WRITE_HELP = {  # what the user can do, per Windows error from the raw write
    433: "The stick disconnected while it was being written: use a USB port on the back of the PC (not a hub or front "
         "panel) and try again.",
    0: "This stick refuses direct writes even with nothing else using it. Use another USB stick (16 GB or more, a "
       "known brand) - some sticks report a size they do not have or are read-only by design.",
}


def failure_line(err, off, length, disk_size, sector=None, offline=None, via_volume=None):
    """One line that says where a raw write failed (Windows error, byte offset as a share of the disk, size, and what the
    caller knows), for the stop message and the write log. SD cards in USB readers (SDXC, 1401 #18, error 5) differ from
    sticks in exactly these facts: a reader that reports 512-byte sectors on a card with 4096-byte allocation units, a
    write protect switch, or a write at the very end of the disk. 'sector' and 'offline' are None when not known."""
    where = "start" if off == 0 else "end" if disk_size and off + length >= disk_size - (2 << 20) else "middle"
    pct = f"{100.0 * off / disk_size:.2f}%" if disk_size else "?"
    aligned = (off % sector == 0 and length % sector == 0) if sector else None
    return (f"raw write failed: Windows error {err}, {length} bytes at offset {off} ({where} of the disk, {pct}), disk {disk_size} bytes, "
            f"sector {sector if sector else 'unknown'}, aligned {aligned if aligned is not None else 'unknown'}, "
            f"offline {offline if offline is not None else 'unknown'}, through volume {via_volume if via_volume is not None else 'unknown'}")


def _sector_size(k, h):
    """Bytes per sector from IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, or None."""
    ok, out, _ = _ioctl(k, h, 0x000700A0, b"", 64)   # IOCTL_DISK_GET_DRIVE_GEOMETRY_EX: DISK_GEOMETRY.BytesPerSector at byte 20
    return struct.unpack_from("<I", out, 20)[0] if ok and len(out) >= 24 else None


def _write_at(k, h, off, data):
    """Writes data at byte offset off. 0 = written, else the Windows error (the seek is checked: a failed seek used to
    send the write to the wrong place)."""
    if not k.SetFilePointerEx(h, off, None, 0):
        return ctypes.get_last_error() or -1
    n = wintypes.DWORD(0)
    buf = ctypes.create_string_buffer(data, len(data))
    if not k.WriteFile(h, buf, len(data), ctypes.byref(n), None) or n.value != len(data):
        return ctypes.get_last_error() or -1
    return 0


class HealthError(DiskError):
    """The stick failed the pre-erase health probe. The text names the stick and the cause."""


HEALTH_BLOCKS = 16
RECOVER_TRIES = 4
HEALTH_BLOCK = MiB


def health_offsets(limit):
    """Where the probe writes: 16 block offsets (1 MiB each) inside [0, limit), never the first MiB, always the last
    4 MiB, and every power-of-two GiB below that. A stick that reports more capacity than it has wraps or drops writes
    past its real end, so the offsets must reach the end, not only the start."""
    limit = (limit // MiB) * MiB
    last = limit - 4 * MiB
    if last < MiB:
        return [MiB] if limit >= 2 * MiB else []
    picks = {last}
    gib = 1 << 30
    while gib < last:
        picks.add(gib)
        gib <<= 1
    step = max((last - MiB) // (HEALTH_BLOCKS), MiB)
    pos = MiB
    while len(picks) < HEALTH_BLOCKS and pos < last:
        picks.add((pos // MiB) * MiB)
        pos += step
    out = sorted(picks)
    return out if len(out) <= HEALTH_BLOCKS else out[:HEALTH_BLOCKS - 1] + [last]


def _health_block(offset, run_id):
    seed = hashlib.sha256(offset.to_bytes(8, "little") + run_id).digest()
    return seed * (HEALTH_BLOCK // len(seed))


def health_probe(dev, size, part_size, stick, say=print, run_id=None):
    """Writes a position-tagged 1 MiB block at 16 offsets across min(size, part_size), then reads every block back.
    dev needs write_at(off, data) -> 0 or a Windows error, read_at(off, n) -> (0 or error, bytes), flush() -> 0 or error,
    reopen() -> a device for the read pass. Raises HealthError (naming the stick) on the first sign of a counterfeit,
    write-protected or unresponsive stick; says one OK line when every block was kept."""
    run_id = run_id or os.urandom(16)
    offs = health_offsets(min(int(size), int(part_size)))
    if not offs:
        raise HealthError(f"{stick} is too small to test")
    def stopped(err):
        return err in (1117, 433, 1167, 21, 1460, 121)

    # 3.2 and 3.3 stopped 313 stick writes here, on every brand: Windows error 21 "not ready" (232), 5 "access denied"
    # (88) and 433 "no such device" (73), right after the partition table was dropped while Windows rebuilt the disk.
    # The erase after the probe always had a way through that moment (offline the disk, write again); the probe had
    # none, so it called good sticks broken. Now each refused block goes through the device's recover() first (wait,
    # open the disk again, or offline it as the erase does), and only a stick that still refuses is turned away.
    def tried(fn, device):
        err = fn()
        for attempt in range(1, RECOVER_TRIES + 1):
            recover = getattr(device, "recover", None)
            if not err or recover is None or not recover(err, attempt):
                break
            err = fn()
        return err

    for off in offs:
        err = tried(lambda off=off: dev.write_at(off, _health_block(off, run_id)), dev)
        if err:
            if stopped(err):
                raise HealthError(f"{stick} stopped answering while its health was tested (Windows error {err}). Plug it into "
                                  f"a port on the back of the PC, or use another USB stick. It was not erased.")
            raise HealthError(f"{stick} is write-protected or failing: a test write at {off // MiB} MiB was refused (Windows "
                              f"error {err}). Check for a lock switch, or use another USB stick. It was not erased.")
    err = dev.flush()
    if err and stopped(err):
        raise HealthError(f"{stick} stopped answering while its health was tested (Windows error {err}). It was not erased.")
    rd = dev.reopen()
    try:
        for off in offs:
            res = {}
            def read(off=off):
                res["e"], res["d"] = rd.read_at(off, HEALTH_BLOCK)
                return res["e"]
            tried(read, rd)
            err, got = res["e"], res["d"]
            if err:
                if stopped(err):
                    raise HealthError(f"{stick} stopped answering while its health was tested (Windows error {err}). It was not erased.")
                raise HealthError(f"{stick} is write-protected or failing: a test read at {off // MiB} MiB failed (Windows error "
                                  f"{err}). It was not erased.")
            if got != _health_block(off, run_id):
                raise HealthError(f"{stick} does not keep what is written to it (counterfeit size): the test block at "
                                  f"{off // MiB} MiB read back different. It reports {int(size) / (1 << 30):.0f} GiB but cannot "
                                  f"hold that much. Use a different USB stick, from a brand you know. It was not erased.")
    finally:
        getattr(rd, "close", lambda: None)()
    say(f"OK stick health: {len(offs)} blocks across {min(int(size), int(part_size)) / (1 << 30):.1f} GiB kept")


class _Win32Dev:
    """The probe's view of a physical drive handle."""
    def __init__(self, k, disk, handle, own=False):
        self.k, self.disk, self.h, self.own = k, int(disk), handle, own

    def write_at(self, off, data):
        return _write_at(self.k, self.h, off, data)

    def read_at(self, off, n):
        k = self.k
        if not k.SetFilePointerEx(self.h, off, None, 0):
            return (ctypes.get_last_error() or -1), b""
        buf = ctypes.create_string_buffer(n)
        got = wintypes.DWORD(0)
        k.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        if not k.ReadFile(self.h, buf, n, ctypes.byref(got), None):
            return (ctypes.get_last_error() or -1), b""
        return 0, buf.raw[:got.value]

    def flush(self):
        return 0 if self.k.FlushFileBuffers(self.h) else (ctypes.get_last_error() or -1)

    def reopen(self):
        # a new handle, so the read pass does not come from this handle's buffers
        self.flush()
        return _Win32Dev(self.k, self.disk, _open(self.k, rf"\\.\PhysicalDrive{self.disk}"), own=True)

    def recover(self, err, attempt):
        """The read pass's own handle: a stick that was not ready gets a moment and a fresh handle. True = try again."""
        if err not in (21, 433, 1167, 1117, 121, 1460):
            return False
        time.sleep(min(attempt, 3))
        try:
            h = _open(self.k, rf"\\.\PhysicalDrive{self.disk}")
        except DiskError:
            return True          # still gone: the next attempt waits longer
        if self.own:
            self.k.CloseHandle(self.h)
        self.h, self.own = h, True
        return True

    def close(self):
        if self.own:
            self.k.CloseHandle(self.h)


def run_health(k, disk, handle, size, part_size, stick, say, recover=None):
    """Runs the probe on an open handle unless NM_SKIP_HEALTH=1; the handle is the one the erase is about to use.
    recover(dev, err, attempt) is the erase's own way through a refused write (wait, open again, offline the disk)."""
    if os.environ.get("NM_SKIP_HEALTH") == "1":
        say("(stick health test skipped: NM_SKIP_HEALTH=1)")
        return
    dev = _Win32Dev(k, disk, handle)
    if recover is not None:
        dev.recover = lambda err, attempt: recover(dev, err, attempt)
    health_probe(dev, size, part_size, stick, say)


def wipe_mbr_fat32(disk, size, part_size, say=print, stick="the USB stick", probe_span=None):
    """disk = PhysicalDrive number, size = disk bytes. Leaves one empty MBR partition (type 0x0C, active) of part_size bytes."""
    k = _k32()
    held = []
    offline = None
    try:
        for v in _volumes_on(k, disk):
            try:
                h = _open(k, v)
            except DiskError as e:
                # A 2.0.2 write log: "cannot open \\?\Volume{...} (Windows error 2)". The volume was listed and was gone a
                # moment later (Windows remounting the stick). A volume that no longer exists holds nothing to lock.
                if "Windows error 2" not in str(e):
                    raise
                say(f"(a volume on the stick went away before it was locked: {v}; nothing to lock)")
                continue
            held.append(h)
            if not _lock_volume(k, h):
                # Still held after the lock retries and a forced dismount (18 machines on 1.1-1.2: Explorer, antivirus,
                # a sync client). Taking the whole disk offline closes every volume handle Windows has on it, and raw
                # writes to an offline disk are allowed (diskpart clean does the same). Online again in finally.
                offline = _open(k, rf"\\.\PhysicalDrive{int(disk)}")
                if not _disk_offline(k, offline, True):
                    from . import stick_holders  # noqa: PLC0415 - an optional hint
                    raise DiskError(f"another program is using the stick ({v}); close Explorer windows on it and try again."
                                    + stick_holders.describe(stick_holders.holder_names(v)))
                say("OK another program held the stick; took it offline to free it")
                break
            _ioctl(k, h, FSCTL_DISMOUNT_VOLUME)
        say(f"OK locked {len(held)} volume(s) on the stick")
        d = offline or _open(k, rf"\\.\PhysicalDrive{int(disk)}")
        if d is not offline:
            held.append(d)
        # Rufus order: drop the partition table first, so no volume covers the sectors written next (Windows refuses
        # raw writes inside a mounted volume: error 5, and error 1 on some USB bridges - 34 uploads through 1.2.0).
        _ioctl(k, d, IOCTL_DISK_DELETE_DRIVE_LAYOUT)
        _ioctl(k, d, IOCTL_DISK_UPDATE_PROPERTIES)
        # Health test while nothing is mounted over the sectors: this is the last point before the stick is changed, so a
        # counterfeit or failing stick is refused here. The erase that follows overwrites everything the probe wrote.
        def heal(dev, err, attempt):
            # the erase's answers to a refused write, for the probe's writes: an access refusal offlines the disk (which
            # closes every handle Windows has on it), a stick that was not ready gets a moment and a fresh handle
            nonlocal d, offline
            time.sleep(min(attempt, 3))
            if err in (5, 1, 19) and offline is None:
                h = _open(k, rf"\\.\PhysicalDrive{int(disk)}")
                if not _disk_offline(k, h, True):
                    k.CloseHandle(h)
                    return False
                offline = d = dev.h = h
                say("OK Windows refused the test write; took the stick offline and tested again")
                return True
            if err in (21, 433, 1167, 1117, 121, 1460):
                try:
                    h = _open(k, rf"\\.\PhysicalDrive{int(disk)}")
                except DiskError:
                    return True      # still gone: the next attempt waits longer
                held.append(h)
                d = dev.h = h
                say("(the stick was not ready right after its partition table was dropped; opened it again)")
                return True
            return False
        run_health(k, disk, d, size, probe_span or part_size, stick, say, heal)
        zero = bytes(MiB)
        for off in (0, (size // MiB - 1) * MiB):  # both ends: MBR/GPT header and the GPT backup
            err = _write_at(k, d, off, zero)
            if err and offline is None:
                # still refused: offline the disk (closes every handle Windows has on it) and write once more
                offline = _open(k, rf"\\.\PhysicalDrive{int(disk)}")
                if _disk_offline(k, offline, True):
                    say("OK Windows refused the write; took the stick offline and wrote again")
                    d = offline
                    err = _write_at(k, d, off, zero)
            if err:
                line = failure_line(err, off, len(zero), size, _sector_size(k, d), offline is not None, len(held))
                say(line)
                raise DiskError(f"could not write to the stick (Windows error {err}). " + WRITE_HELP.get(err, WRITE_HELP[0]) + " [" + line + "]")
        sig = struct.unpack("<I", os.urandom(4))[0] or 1
        ok, _, err = _ioctl(k, d, IOCTL_DISK_CREATE_DISK, struct.pack("<II16x", 0, sig))
        if not ok:
            raise DiskError(f"could not create a new partition table (Windows error {err})")
        start = MiB
        length = min(part_size, (size // MiB - 2) * MiB)
        layout = struct.pack("<IIII32x", 0, 4, sig, 0)
        entry1 = struct.pack("<I4xqqIBB2xBBBxI16s88x", 0, start, length, 1, 1, 0, FAT32_LBA, 1, 1, start // 512, bytes(16))
        empty = struct.pack("<I4xqqIBB2x112x", 0, 0, 0, 0, 1, 0)
        ok, _, err = _ioctl(k, d, IOCTL_DISK_SET_DRIVE_LAYOUT_EX, layout + entry1 + empty * 3)
        if not ok:
            raise DiskError(f"could not write the partition (Windows error {err})")
        _ioctl(k, d, IOCTL_DISK_UPDATE_PROPERTIES)
        say("OK erased the stick and made one FAT32 partition")
    finally:
        if offline:
            _disk_offline(k, offline, False)
            k.CloseHandle(offline)
        for h in reversed(held):
            k.CloseHandle(h)
