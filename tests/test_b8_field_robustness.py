"""Beta 8 field robustness: the Apple image is downloaded to the PC before the stick is erased (and resumes there), a
network that answers big windows with nothing is met with smaller ones, the stick is health-tested before the erase, a
renumbered disk is found again, and a stick that drops off the bus for a few seconds is waited for. No network, no hardware."""
import email.message, hashlib, io, os, ssl, tempfile, unittest, urllib.error
from unittest.mock import patch, MagicMock

from p1401 import apple, rawdisk, usbwriter

CHUNKS = [os.urandom(3000), os.urandom(3000), os.urandom(3000), os.urandom(1234)]
IMAGE = b"".join(CHUNKS)
LIST = [(len(c), hashlib.sha256(c).digest()) for c in CHUNKS]
INFO = {"image_url": "http://oscdn.apple.com/x/BaseSystem.dmg", "image_token": "t", "chunklist_url": "http://oscdn.apple.com/x/BaseSystem.chunklist",
        "chunklist_token": "t", "product": "test", "name": "Test"}


class Stream(io.BytesIO):
    def __init__(self, data, drop_after=None, status=200, content_range=None):
        super().__init__(data); self.drop_after = drop_after; self.status = status
        self.headers = email.message.Message()
        if content_range: self.headers["Content-Range"] = content_range
    def read(self, n=-1):
        if self.drop_after is not None and self.tell() >= self.drop_after:
            return b""
        if self.drop_after is not None and n > 0:
            n = min(n, self.drop_after - self.tell())
        return super().read(n)


def server(cut_first_at=None, cut_every=None, empty_over=None):
    """A fake oscdn. cut_first_at: the first (unranged) stream stops there. cut_every: every stream stops after this many bytes.
    empty_over: a ranged request for more than this many bytes gets 206 and an empty body."""
    calls = []
    def asset(url, token, extra=None):
        rng = (extra or {}).get("Range")
        calls.append(rng)
        start, end = 0, len(IMAGE) - 1
        if rng:
            a, b = rng.split("=")[1].split("-")
            start = int(a); end = min(int(b), len(IMAGE) - 1) if b else end
            if empty_over is not None and end - start + 1 > empty_over:
                return Stream(b"", status=206, content_range=f"bytes {start}-{len(IMAGE)-1}/{len(IMAGE)}")
        cut = cut_every if cut_every is not None else (cut_first_at if not rng else None)
        return Stream(IMAGE[start:end + 1], drop_after=cut, status=206 if rng else 200,
                      content_range=f"bytes {start}-{end}/{len(IMAGE)}" if rng else None)
    return asset, calls


def patched(asset):
    return [patch.object(apple, "fetch_chunklist", lambda i: b"cl"), patch.object(apple, "parse_chunklist", lambda d: LIST),
            patch.object(apple, "_asset", asset), patch.object(apple.time, "sleep", lambda s: None)]


class Run:
    def __init__(self, asset): self.ps = patched(asset)
    def __enter__(self):
        for p in self.ps: p.start()
    def __exit__(self, *a):
        for p in self.ps: p.stop()


class CacheBeforeErase(unittest.TestCase):
    def test_a_cut_download_resumes_from_the_cache_at_the_last_verified_chunk(self):
        with tempfile.TemporaryDirectory() as cache:
            # first run: the network cuts every stream after 100 bytes and the resumes run out after chunk 2 is whole
            asset1, _ = server(cut_every=100)
            first_calls = []
            def asset_then_die(url, token, extra=None):
                first_calls.append(extra)
                if sum(1 for _ in first_calls) > 70:
                    raise apple.AppleError("network gone")
                return asset1(url, token, extra)
            with Run(asset_then_die), self.assertRaises(apple.AppleError):
                apple.download_to_cache(INFO, cache)
            meta = open(os.path.join(cache, apple.CACHE_META)).read()
            self.assertIn('"verified_bytes"', meta)
            kept = __import__("json").loads(meta)["verified_bytes"]
            self.assertIn(kept, (0, 3000, 6000, 9000))
            self.assertGreater(kept, 0, "nothing was kept, so nothing could resume")
            # second run: a healthy server; it must ask only for the bytes after the verified ones
            asset2, calls = server()
            with Run(asset2):
                out = apple.download_to_cache(INFO, cache)
            self.assertEqual(open(out["image"], "rb").read(), IMAGE)
            self.assertEqual(calls[0], f"bytes={kept}-", calls)
            self.assertFalse(os.path.exists(os.path.join(cache, apple.CACHE_META)))

    def test_a_cache_made_for_another_chunklist_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as cache:
            asset, _ = server()
            with Run(asset):
                apple.download_to_cache(INFO, cache)          # leaves the finished files
            img = os.path.join(cache, "BaseSystem.dmg")
            open(img + ".part", "wb").write(IMAGE[:3000])
            apple._save_cache_meta(cache, img, b"another chunklist", 3000)
            with patch.object(apple, "_asset", side_effect=AssertionError):
                self.assertEqual(apple._cache_resume_at(cache, img, b"cl", LIST), 0)

    def test_not_enough_free_space_stops_with_the_drive_named_before_any_download(self):
        with tempfile.TemporaryDirectory() as cache:
            asset, calls = server()
            with Run(asset), patch.object(apple.shutil, "disk_usage", lambda p: MagicMock(free=1000)):
                with self.assertRaises(apple.AppleError) as cm:
                    apple.download_to_cache(INFO, cache)
            self.assertIn("GB free on drive", str(cm.exception))
            self.assertEqual(calls, [])

    def write_rig(self, asset, erased):
        os.environ["NM_CACHE_DIR"] = self.cache
        patches = patched(asset) + [
            patch.object(usbwriter, "eligible", return_value=(True, [])),
            patch("p1401.validate.validate", return_value={"ok": True}),
            patch("builtins.print")]
        return patches

    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.cache = self._t.name
        self._old = os.environ.get("NM_CACHE_DIR"); os.environ.pop("NM_DIRECT_DOWNLOAD", None)
    def tearDown(self):
        if self._old is None: os.environ.pop("NM_CACHE_DIR", None)
        else: os.environ["NM_CACHE_DIR"] = self._old
        self._t.cleanup()

    def test_a_download_that_always_fails_never_erases_the_stick(self):
        asset, _ = server(cut_every=0)          # every stream ends at once: the resumes run out
        wiped = []
        ps = self.write_rig(asset, wiped) + [patch.object(rawdisk, "wipe_mbr_fat32", side_effect=lambda *a, **k: wiped.append(1)),
                                             patch.object(usbwriter, "_ps", return_value=""), patch.object(usbwriter, "_free_letter", return_value="Q")]
        for p in ps: p.start()
        try:
            with self.assertRaises(usbwriter.UsbError):
                usbwriter.write({"Number": 2, "Size": 16 * 2**30, "BusType": "USB", "SerialNumber": "1"}, "efi", dict(INFO))
        finally:
            for p in reversed(ps): p.stop()
        self.assertEqual(wiped, [], "the stick was erased although the image never arrived")

    def test_the_image_is_complete_on_the_pc_before_the_erase_and_the_cache_goes_after_success(self):
        asset, _ = server()
        seen = {}
        def erased(disk, efi, info, *a, **k):
            seen["local"] = info.get("local"); seen["bytes"] = open(info["image_path"], "rb").read() == IMAGE
            seen["cache"] = os.path.dirname(info["image_path"])
            return {"root": "Q:\\"}
        ps = self.write_rig(asset, []) + [patch.object(usbwriter, "_write_erased", side_effect=erased)]
        for p in ps: p.start()
        try:
            usbwriter.write({"Number": 2, "Size": 16 * 2**30, "BusType": "USB"}, "efi", dict(INFO))
        finally:
            for p in reversed(ps): p.stop()
        self.assertTrue(seen["local"]); self.assertTrue(seen["bytes"])
        self.assertFalse(os.path.exists(seen["cache"]), "the cache must be deleted after a successful write")

    def test_a_failed_write_keeps_the_cache_for_the_retry(self):
        asset, _ = server()
        ps = self.write_rig(asset, []) + [patch.object(usbwriter, "_write_erased", side_effect=usbwriter.UsbError("read back different"))]
        for p in ps: p.start()
        try:
            with self.assertRaises(usbwriter.UsbError):
                usbwriter.write({"Number": 2, "Size": 16 * 2**30, "BusType": "USB"}, "efi", dict(INFO))
        finally:
            for p in reversed(ps): p.stop()
        self.assertTrue(os.path.isfile(os.path.join(self.cache, "test", "BaseSystem.dmg")))

    def test_the_emergency_flag_keeps_the_old_streaming_path(self):
        os.environ["NM_DIRECT_DOWNLOAD"] = "1"
        try:
            info, cache = usbwriter.cache_first(dict(INFO))
        finally:
            os.environ.pop("NM_DIRECT_DOWNLOAD")
        self.assertIsNone(cache); self.assertFalse(info.get("local"))


class WindowLadder(unittest.TestCase):
    def test_a_network_that_answers_big_windows_with_nothing_gets_smaller_windows(self):
        # WAS: the window stayed at WINDOW and 20 empty connections in a row ended the download. Here windows over 600 bytes
        # are answered 206 with no body; 500-byte windows pass. WINDOW is 2000, so the ladder is 2000, 500, 125.
        asset, calls = server(cut_first_at=1000, empty_over=600)
        with Run(asset), patch.object(apple, "WINDOW", 2000), tempfile.TemporaryDirectory() as d:
            out = apple.download(INFO, d)
            self.assertEqual(open(out["image"], "rb").read(), IMAGE)
        sizes = {int(c.split("=")[1].split("-")[1]) - int(c.split("=")[1].split("-")[0]) + 1 for c in calls if c and not c.endswith("-")}
        self.assertIn(500, sizes, sizes)

    def test_negative_control_a_server_that_gives_nothing_at_any_size_still_stops(self):
        asset, _ = server(cut_first_at=1000, empty_over=0)
        with Run(asset), patch.object(apple, "WINDOW", 2000), tempfile.TemporaryDirectory() as d:
            with self.assertRaises(apple.AppleError) as cm:
                apple.download(INFO, d)
        self.assertIn("delivered no data", str(cm.exception))

    def test_a_corrupted_response_is_still_caught_on_a_small_window(self):
        bad = bytearray(IMAGE); bad[10] ^= 0xFF
        def asset(url, token, extra=None):
            rng = (extra or {}).get("Range")
            if not rng:
                return Stream(bytes(bad), drop_after=10)
            a, b = rng.split("=")[1].split("-"); a = int(a); b = min(int(b), len(IMAGE) - 1)
            return Stream(bytes(bad)[a:b + 1], status=206, content_range=f"bytes {a}-{b}/{len(IMAGE)}")
        with Run(asset), tempfile.TemporaryDirectory() as d:
            with self.assertRaises(apple.AppleError) as cm:
                apple.download(INFO, d)
        self.assertIn("fails Apple's hash twice", str(cm.exception))
        self.assertIn("network changed the data", str(cm.exception))   # A3-4: names the cause and the downloaded-image route
        self.assertIn("recovery image I downloaded", str(cm.exception))


class RepairFromTheCache(unittest.TestCase):
    def test_a_part_that_reads_back_wrong_is_rewritten_from_the_pc_copy_without_the_network(self):
        with tempfile.TemporaryDirectory() as t:
            good = os.path.join(t, "cache"); os.makedirs(good)
            open(os.path.join(good, "BaseSystem.dmg"), "wb").write(IMAGE)
            stick = os.path.join(t, "stick.dmg"); data = bytearray(IMAGE); data[4000] ^= 0xFF; open(stick, "wb").write(bytes(data))
            info = {"local": True, "image_path": os.path.join(good, "BaseSystem.dmg")}
            with patch.object(apple, "_resume", side_effect=AssertionError("went to the network")):
                still = apple.repair_written(info, stick, LIST, [2], read=lambda p: iter([open(p, "rb").read()]))
            self.assertEqual(still, [])
            self.assertEqual(open(stick, "rb").read(), IMAGE)


class TlsReason(unittest.TestCase):
    def test_the_exact_tls_reason_is_in_the_stop_line(self):
        err = urllib.error.URLError(ssl.SSLError(8, "[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol"))
        err.reason.reason = "UNEXPECTED_EOF_WHILE_READING"
        with patch.object(apple.urllib.request, "urlopen", side_effect=err), patch.object(apple.time, "sleep", lambda s: None):
            with self.assertRaises(apple.AppleError) as cm:
                apple._open("https://example.invalid/x", {}, sleep=lambda s: None)
        self.assertIn("[TLS cut: UNEXPECTED_EOF_WHILE_READING]", str(cm.exception))


# ---- A2-1: the stick is tested before it is erased ---------------------------------------------------------------------
GiB, MiB = 1 << 30, 1 << 20


class FakeStick:
    """A raw device. real_bytes < reported size wraps writes (a counterfeit-size stick); fail_after stops answering; error
    makes every write fail with that Windows error (write-protected)."""
    def __init__(self, real_bytes=None, fail_after=None, error=0):
        self.real, self.fail_after, self.error, self.blocks, self.written = real_bytes, fail_after, error, {}, 0
    def write_at(self, off, data):
        if self.error: return self.error
        if self.fail_after is not None and self.written >= self.fail_after: return 1117
        self.written += len(data)
        self.blocks[off % self.real if self.real else off] = data
        return 0
    def read_at(self, off, n): return 0, self.blocks.get(off % self.real if self.real else off, b"")
    def flush(self): return 0
    def reopen(self): return self


def probe(stick, size=16 * GiB):
    said = []
    rawdisk.health_probe(stick, size, 16 * GiB, "General UDisk 15 GiB", said.append)
    return said


class StickHealth(unittest.TestCase):
    def test_an_honest_stick_passes_and_says_so(self):
        said = probe(FakeStick())
        self.assertTrue(said[0].startswith("OK stick health: 16 blocks across 16.0 GiB kept"), said)

    def test_a_counterfeit_size_stick_is_refused_with_its_name(self):
        # POSITIVE CONTROL: this arm must fire, or "honest passes" above proves nothing
        with self.assertRaises(rawdisk.HealthError) as cm:
            probe(FakeStick(real_bytes=1 * GiB))
        self.assertIn("General UDisk 15 GiB", str(cm.exception)); self.assertIn("counterfeit size", str(cm.exception))

    def test_a_stick_that_stops_answering_is_refused(self):
        with self.assertRaises(rawdisk.HealthError) as cm:
            probe(FakeStick(fail_after=5 * MiB))
        self.assertIn("stopped answering", str(cm.exception))

    def test_a_write_protected_stick_is_refused(self):
        with self.assertRaises(rawdisk.HealthError) as cm:
            probe(FakeStick(error=19))
        self.assertIn("write-protected or failing", str(cm.exception))

    def test_a_stick_not_ready_right_after_the_layout_drop_passes_once_recovered(self):
        # 3.2/3.3 field (313 stops, every brand): error 21 / 433 / 5 on the first test block, a good stick turned away
        for code in (21, 433, 5):
            s = FakeStick(); s.flaky, s.heals = code, []
            real = s.write_at
            def write_at(off, data, s=s, real=real):
                if s.flaky: return s.flaky
                return real(off, data)
            def recover(err, attempt, s=s):
                s.heals.append((err, attempt)); s.flaky = 0; return True
            s.write_at, s.recover = write_at, recover
            said = probe(s)
            self.assertTrue(said[-1].startswith("OK stick health"), (code, said)); self.assertEqual(s.heals, [(code, 1)])

    def test_control_a_stick_that_stays_unready_is_still_refused_after_the_retries(self):
        s = FakeStick(error=21); s.tries = []
        s.recover = lambda err, attempt: s.tries.append(attempt) or True
        with self.assertRaises(rawdisk.HealthError) as cm:
            probe(s)
        self.assertIn("stopped answering", str(cm.exception)); self.assertEqual(s.tries, list(range(1, rawdisk.RECOVER_TRIES + 1)))

    def test_control_without_recover_the_first_refusal_stops_as_before(self):
        with self.assertRaises(rawdisk.HealthError):
            probe(FakeStick(error=21))

    def test_the_offsets_reach_the_end_of_the_stick_and_skip_the_first_mib(self):
        o = rawdisk.health_offsets(16 * GiB)
        self.assertEqual(len(o), 16); self.assertGreaterEqual(min(o), MiB); self.assertEqual(max(o), 16 * GiB - 4 * MiB)

    def test_a_failed_probe_means_nothing_was_erased_and_no_diskpart_fallback_runs(self):
        # the probe's text contains "(Windows error 5)": the raw-refused fallback must NOT mistake it for a refused erase
        parts = []
        with patch("p1401.validate.validate", return_value={"ok": True}), patch.object(usbwriter, "_ps", return_value=""), \
             patch.object(usbwriter, "_free_letter", return_value="Q"), \
             patch.object(rawdisk, "wipe_mbr_fat32", side_effect=rawdisk.HealthError("x is write-protected or failing (Windows error 5). It was not erased.")), \
             patch.object(usbwriter, "_diskpart", side_effect=parts.append), patch.object(usbwriter, "release"), \
             patch.object(usbwriter, "current_number", return_value=2), patch("builtins.print"):
            with self.assertRaises(usbwriter.UsbError) as cm:
                usbwriter.write({"Number": 2, "Size": 16 * GiB, "BusType": "USB", "SerialNumber": "1"}, "efi", {})
        self.assertEqual(parts, []); self.assertIn("not erased", str(cm.exception))

    def test_the_probe_runs_before_the_first_erasing_write(self):
        order = []
        k = type("K", (), {"CloseHandle": lambda *a: None})()
        with patch.object(rawdisk, "_k32", lambda: k), patch.object(rawdisk, "_volumes_on", lambda k, d: []), \
             patch.object(rawdisk, "_open", lambda k, p: 7), patch.object(rawdisk, "_ioctl", lambda *a, **kw: (True, b"", 0)), \
             patch.object(rawdisk, "_write_at", lambda *a: order.append("erase") or 0), \
             patch.object(rawdisk, "run_health", lambda *a, **kw: order.append("health")):
            rawdisk.wipe_mbr_fat32(3, 16 * GiB, 1 * GiB, say=lambda m: None)
        self.assertEqual(order[0], "health"); self.assertIn("erase", order)

    def test_the_emergency_flag_skips_the_probe_and_says_so(self):
        said = []
        os.environ["NM_SKIP_HEALTH"] = "1"
        try:
            rawdisk.run_health(None, 3, 7, 16 * GiB, 16 * GiB, "s", said.append)
        finally:
            os.environ.pop("NM_SKIP_HEALTH")
        self.assertIn("skipped", said[0])


# ---- A2-2: a renumbered disk is found again --------------------------------------------------------------------------
STICK = {"Number": 5, "UniqueId": "USBSTOR\\ABC", "Size": 16 * GiB, "FriendlyName": "SanDisk Ultra", "BusType": "USB"}


class Renumbered(unittest.TestCase):
    def test_the_stick_that_shows_up_on_the_second_listing_is_found(self):
        lists = [[], [{**STICK, "Number": 7}]]
        found = usbwriter.find_stick_again(("USBSTOR\\ABC", str(16 * GiB), "SanDisk Ultra"), list_fn=lambda: lists.pop(0), sleep=lambda s: None)
        self.assertEqual(found["Number"], 7)

    def test_two_identical_twins_are_never_guessed_between(self):
        twin = {**STICK, "UniqueId": "", "Number": 6}
        found = usbwriter.find_stick_again(("", str(16 * GiB), "SanDisk Ultra"), list_fn=lambda: [{**twin}, {**twin, "Number": 8}], sleep=lambda s: None)
        self.assertIsNone(found)

    def test_cli_continues_on_the_found_number_and_runs_the_checks_on_it(self):
        listing = [{**STICK, "Number": 7, "IsOffline": False}]
        ident = ["--stick-id", "USBSTOR\\ABC", "--stick-size", str(16 * GiB), "--stick-name", "SanDisk Ultra"]
        calls = []
        with patch.object(usbwriter, "list_disks", side_effect=[[{"Number": 0, "BusType": "SATA"}], [{"Number": 0, "BusType": "SATA"}], listing]), \
             patch.object(usbwriter, "refind", wraps=usbwriter.refind), patch.object(usbwriter.time, "sleep", lambda s: None), \
             patch.object(usbwriter, "eligible", side_effect=lambda d, a=False: calls.append(d["Number"]) or (False, ["stop here"])), \
             patch("builtins.print") as out:
            rc = usbwriter.cli_write(["5", "efi", "24"] + ident)
        text = " ".join(str(c.args[0]) for c in out.call_args_list if c.args)
        self.assertEqual(rc, 1); self.assertEqual(calls, [7])
        self.assertIn("the stick is disk 7 now (it was disk 5 when it was picked)", text)

    def test_a_stick_held_offline_only_by_san_policy_is_brought_online_once(self):
        offline = {**STICK, "IsOffline": True, "OfflineReason": 1}
        ran = []
        got = usbwriter.repair_offline(offline, ps=lambda s: ran.append(s) or "", list_fn=lambda: [{**STICK, "IsOffline": False}])
        self.assertEqual(len(ran), 1); self.assertIn("Set-Disk -Number 5 -IsOffline $false", ran[0]); self.assertFalse(got["IsOffline"])

    def test_other_offline_reasons_are_left_to_the_stop(self):
        ran = []
        got = usbwriter.repair_offline({**STICK, "IsOffline": True, "OfflineReason": 6}, ps=lambda s: ran.append(s))
        self.assertEqual(ran, []); self.assertTrue(got["IsOffline"])


# ---- A2-3: a stick that drops off the bus for a few seconds is waited for ------------------------------------------------
class DropsOffTheBus(unittest.TestCase):
    def test_a_write_that_fails_with_invalid_argument_waits_and_finishes(self):
        with tempfile.TemporaryDirectory() as t:
            path = os.path.join(t, "x.part")
            fh = open(path, "wb"); fh.write(b"abc"); fh.flush()
            class Flaky:
                def __init__(self, real): self.real, self.fails = real, 8
                def write(self, b):
                    if self.fails:
                        self.fails -= 1; raise OSError(22, "Invalid argument")
                    return self.real.write(b)
                def close(self): pass
            naps = []
            apple_back = {"n": 0}
            def back():
                apple_back["n"] += 1
                return apple_back["n"] > 3          # the stick is gone for three polls, then answers again
            with patch.object(apple, "STICK_BACK", back):
                out = apple._write_settled(Flaky(fh), path, 3, b"def", sleep=naps.append)
            out.close() if hasattr(out, "close") else None
            fh.close()   # Windows will not delete a folder that holds an open file
            with open(path, "rb") as f:
                self.assertEqual(f.read(), b"abcdef")
            self.assertGreaterEqual(sum(naps), 6)

    def test_a_stick_that_never_returns_stops_within_the_bound_and_names_the_stick(self):
        with tempfile.TemporaryDirectory() as t:
            path = os.path.join(t, "x.part"); open(path, "wb").close()
            class Dead:
                def write(self, b): raise OSError(22, "Invalid argument")
                def close(self): pass
            naps = []
            with patch.object(apple, "STICK_BACK", lambda: False), patch.object(apple, "STICK_NAME", "SanDisk Ultra 15 GiB"):
                with self.assertRaises(apple.AppleError) as cm:
                    apple._write_settled(Dead(), path, 0, b"x", sleep=naps.append)
            self.assertIn("SanDisk Ultra 15 GiB", str(cm.exception)); self.assertLessEqual(sum(naps), apple.STICK_WAIT + 2)

    def test_an_ordinary_write_error_still_uses_the_fixed_retries(self):
        class Full:
            def write(self, b): raise OSError(28, "No space left")
            def close(self): pass
        naps = []
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "never-made.part")        # reopen fails every time, as on a stick that lost its file
            with self.assertRaises(OSError):
                apple._write_settled(Full(), p, 0, b"x", sleep=naps.append)
        self.assertLessEqual(naps.count(2), 5)    # five short retries, never the 60 s stick wait (thirty 2 s polls)


if __name__ == "__main__":
    unittest.main()


# ---- A2-4 and the remaining A2-2 / A2-3 texts -----------------------------------------------------------------------------
class DiskpartTexts(unittest.TestCase):
    def test_each_known_diskpart_code_says_what_to_do_and_that_nothing_was_erased(self):
        for code, word in ((0x80070013, "write-protected"), (0x80070015, "not ready"), (0x80070020, "Another program"),
                           (0x80070057, "64 GB"), (0x8007045D, "I/O error")):
            text = usbwriter._diskpart_failure(code - (1 << 32), "out")   # diskpart exits with the signed value
            self.assertIn(word, text); self.assertIn("nothing was erased", text); self.assertNotIn("(diskpart exit", text)

    def test_an_unknown_code_keeps_its_number_and_output(self):
        self.assertTrue(usbwriter._diskpart_failure(7, "boom").startswith("Windows could not erase the stick (diskpart exit 7)"))

    def test_access_denied_after_the_retry_releases_the_stick_again(self):
        class P:  # a diskpart that is denied twice and then works
            def __init__(self): self.codes = [E, E, 0]
        E = usbwriter.E_ACCESSDENIED
        codes = [E, E, 0]
        def run(*a, **k):
            c = codes.pop(0)
            return type("R", (), {"returncode": c, "stdout": "", "stderr": ""})()
        released = []
        with patch.object(usbwriter.subprocess, "run", run), patch.object(usbwriter.time, "sleep", lambda s: None), \
             patch.object(usbwriter, "release", released.append):
            usbwriter._diskpart("select disk 4\nclean\n")
        self.assertEqual(released, [4, 4])

    def test_the_holder_of_the_stick_is_named(self):
        note = usbwriter.holder_note(3, ps=lambda s: "SyncClient\nbackupd\n")
        self.assertIn("backupd", note); self.assertIn("SyncClient", note)
        self.assertEqual(usbwriter.holder_note(3, ps=lambda s: ""), "")

    def test_another_program_using_the_stick_gets_the_holder_in_the_stop(self):
        with patch("p1401.validate.validate", return_value={"ok": True}), patch.object(usbwriter, "_ps", return_value=""), \
             patch.object(usbwriter, "_free_letter", return_value="Q"), \
             patch.object(rawdisk, "wipe_mbr_fat32", side_effect=rawdisk.DiskError("another program is using the stick (v); close it")), \
             patch.object(usbwriter, "holder_note", return_value=" Programs running from the stick: backupd."), patch("builtins.print"):
            with self.assertRaises(rawdisk.DiskError) as cm:
                usbwriter.write({"Number": 2, "Size": 16 * GiB, "BusType": "USB", "SerialNumber": "1"}, "efi", {})
        self.assertIn("backupd", str(cm.exception))


# ---- A2-4 from the field census (diskpart exit codes in 169,281 reports) -----------------------------------------------------
class FieldCensusTexts(unittest.TestCase):
    """Each case is an anonymised line shape taken from the reports: the exit value is diskpart's own, the message is its own."""
    CASES = [
        (2147942487, "The disk you specified is not valid.\nThere is no disk selected.", "new disk number"),          # 30 of 46
        (2147942487, "DiskPart has encountered an error: The parameter is incorrect.", "64 GB or less"),              # 5
        (2147943517, "DiskPart has encountered an error: The request could not be performed because of an I/O device error.", "I/O error"),   # 14
        (2147942450, "DiskPart has encountered an error: The request is not supported.", "does not support being erased"),   # 10
        (2147755353, "The specified disk is not convertible. CDROMs and DVDs cannot be converted.", "CD/DVD-style"),     # 9
        (2147942421, "DiskPart has encountered an error: The device is not ready.", "not ready"),                       # 7
        (2147755026, "Virtual Disk Service error:\nThere is no media in the device.", "no media"),                       # 6
        (2147755023, "Virtual Disk Service error:\nThere is not enough usable space for this operation.", "too small"),   # 4
        (2147755013, "Virtual Disk Service error:\nThe object is not found.", "object not found"),                      # 4
        (2147942521, "The semaphore timeout period has expired.", "slow or failing"),                                   # 2
        (2147755091, "The system's information about the object may not be up to date.", "out of date"),                # 2
        (2147755048, "The media is write protected.", "write-protected"),                                               # 2
        (2147755350, "The service's cache has become corrupt.", "Restart the PC"),                                      # 2
        (2147944126, "RPC", "RPC"),                                                                                     # 1
        (3221225477, "DiskPart has encountered an error: Access is denied.\nSee the System Event Log.", "access denied"),   # 4
    ]

    def test_every_code_in_the_census_ends_in_text_that_says_what_to_do(self):
        for code, output, word in self.CASES:
            text = usbwriter._diskpart_failure(code - (1 << 32), output)   # diskpart exits with the signed 32-bit value
            self.assertIn(word, text, (hex(code), text[:80]))
            self.assertNotIn("(diskpart exit ", text, hex(code))
            self.assertIn(output.split("\n")[0], text)                  # diskpart's own words are kept

    def test_an_unlisted_code_still_keeps_its_number(self):
        self.assertIn("(diskpart exit 2147999999)", usbwriter._diskpart_failure(2147999999, "x"))

    def test_powershell_silent_exits_get_advice(self):
        self.assertIn("antivirus", usbwriter.powershell_exit_advice(0xFFFFFFFF))
        self.assertIn("crashed", usbwriter.powershell_exit_advice(0xC0000005))
        self.assertIn("Controlled folder access", usbwriter.powershell_exit_advice(5))
        self.assertEqual(usbwriter.powershell_exit_advice(2), "")


class FullInstaller(unittest.TestCase):
    def test_the_health_test_covers_the_whole_stick_when_the_full_installer_is_written(self):
        spans = []
        k = type("K", (), {"CloseHandle": lambda *a: None})()
        with patch.object(rawdisk, "_k32", lambda: k), patch.object(rawdisk, "_volumes_on", lambda k, d: []), \
             patch.object(rawdisk, "_open", lambda k, p: 7), patch.object(rawdisk, "_ioctl", lambda *a, **kw: (True, b"", 0)), \
             patch.object(rawdisk, "_write_at", lambda *a: 0), \
             patch.object(rawdisk, "run_health", lambda k, d, h, size, span, stick, say, recover=None: spans.append(span)):
            rawdisk.wipe_mbr_fat32(3, 32 * GiB, 2 * GiB, say=lambda m: None, probe_span=32 * GiB)
            rawdisk.wipe_mbr_fat32(3, 32 * GiB, 2 * GiB, say=lambda m: None)
        self.assertEqual(spans, [32 * GiB, 2 * GiB])

    def test_a_package_copy_that_loses_the_stick_for_a_moment_resumes_instead_of_restarting(self):
        from p1401 import fullinstaller
        with tempfile.TemporaryDirectory() as t:
            src = os.path.join(t, "pkg"); data = os.urandom(3 * fullinstaller.COPY_BLOCK + 99); open(src, "wb").write(data)
            dst = os.path.join(t, "out")
            real_open = open; state = {"n": 0}
            class Dropping:
                def __init__(self, fh): self.fh = fh
                def __enter__(self): self.fh.__enter__(); return self
                def __exit__(self, *a): return self.fh.__exit__(*a)
                def write(self, b):
                    state["n"] += 1
                    if state["n"] == 2:
                        raise OSError(22, "Invalid argument")
                    return self.fh.write(b)
                def __getattr__(self, n): return getattr(self.fh, n)
            def opener(path, mode="r", *a, **k):
                fh = real_open(path, mode, *a, **k)
                return Dropping(fh) if path.endswith(".part") and "w" in mode else fh
            waited = []
            with patch("builtins.open", opener):
                fullinstaller._copy_file(src, dst, wait=lambda: waited.append(1))
            self.assertEqual(real_open(dst, "rb").read(), data); self.assertEqual(waited, [1])


class StreamCensus(unittest.TestCase):
    def test_the_census_reads_a_trail_and_leaks_nothing_identifying(self):
        import importlib.util, pathlib
        spec = importlib.util.spec_from_file_location("census", pathlib.Path(__file__).resolve().parents[1] / "tools/field_stream_census.py")
        census = importlib.util.module_from_spec(spec); spec.loader.exec_module(census)
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, "2026-11-20"))
            open(os.path.join(t, "2026-11-20", "NM-TESTTEST.txt"), "w").write(
                "1401 3.0.0+abc local write-final report\\nstream ended (after 12 resumed connections, 20 in a row\\n"
                "Last connections: 27s connection at 0 gave 1048576 B, then AppleError; "
                "729s connection at 1048576 gave 0 B, then AppleError [status 206; Content-Length=524288]; "
                "790s connection at 1048576 gave 524288 B, then AppleError\\n")
            out = census.scan(t)
        self.assertEqual(out["logs"], 1)
        self.assertEqual(dict(out["first stream length before the cut"]), {"exactly 1 MiB": 1})
        self.assertIn("empty answers were 206 with a body promised (server-side empty window)", out["pattern"])
        self.assertNotIn("NM-TESTTEST", str(out))
