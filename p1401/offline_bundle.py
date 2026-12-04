"""An offline bundle: every file a build downloads, saved once on a connected PC and replayed on a PC with no network.

Record: run the normal build online with NM_RECORD_BUNDLE=<folder>. Every download and every fetched page goes through the
engine's two fetch functions; each result is saved in the folder with its SHA-256 and listed in manifest.json.
Replay: build with NM_OFFLINE_BUNDLE=<folder>. The same two functions then answer from the folder only, check each file's
SHA-256 against the manifest (and against the hash the build expects), and raise OfflineMissing naming the URL for anything
the bundle lacks. Nothing is ever fetched in replay mode, and nothing is skipped quietly.
The macOS recovery image is part of it (kind "recovery": the image and its chunklist, each with a SHA-256, and the pair is
checked against Apple's signed chunklist when it is added and again when it is restored into the PC's recovery cache).
Usage: python -m p1401.offline_bundle verify <folder>
       python -m p1401.offline_bundle pack <folder> <zip>       (one file to carry; verified first)
       python -m p1401.offline_bundle unpack <zip> <folder>     (verified after unpacking)
       python -m p1401.offline_bundle prepare <folder>     (downloads the statically pinned files with sha checks)
"""
import hashlib
import json
import os
import plistlib
import shutil
import sys

MANIFEST = "manifest.json"


class OfflineMissing(RuntimeError):
    pass


class BundleError(RuntimeError):
    pass


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Bundle:
    def __init__(self, folder):
        self.folder = folder
        self.items = {}
        path = os.path.join(folder, MANIFEST)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                self.items = json.load(f).get("items", {})

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        tmp = os.path.join(self.folder, MANIFEST + ".part")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "items": self.items}, f, indent=1, sort_keys=True)
        os.replace(tmp, os.path.join(self.folder, MANIFEST))

    def _name(self, url):
        return hashlib.sha256(url.encode()).hexdigest()[:16] + "-" + (os.path.basename(url.split("?")[0]) or "page")[:60]

    def add_file(self, url, path, expect_sha=None):
        got = _sha(path)
        if expect_sha and got.lower() != expect_sha.lower():
            raise BundleError(f"{url}: downloaded file has SHA-256 {got}, expected {expect_sha}")
        name = self._name(url)
        os.makedirs(self.folder, exist_ok=True)
        shutil.copyfile(path, os.path.join(self.folder, name))
        self.items[url] = {"file": name, "sha256": got, "kind": "file"}
        self.save()

    def add_content(self, url, kind, value):
        if kind == "json":
            data = json.dumps(value).encode()
        elif kind == "plist":
            data = plistlib.dumps(value)
        else:
            kind, data = "text", str(value).encode("utf-8")
        name = self._name(url)
        os.makedirs(self.folder, exist_ok=True)
        with open(os.path.join(self.folder, name), "wb") as f:
            f.write(data)
        self.items[url] = {"file": name, "sha256": hashlib.sha256(data).hexdigest(), "kind": kind}
        self.save()

    def _entry(self, url, kind):
        e = self.items.get(url)
        if not e:
            raise OfflineMissing(f"offline bundle {self.folder} has no copy of {url}; record the bundle again on a connected PC")
        if e.get("kind") == "recovery":
            for f in e["files"]:
                fp = os.path.join(self.folder, f["file"])
                if not os.path.isfile(fp):
                    raise OfflineMissing(f"offline bundle {self.folder} lists {url} but the file {f['file']} is gone")
                if _sha(fp) != f["sha256"]:
                    raise BundleError(f"offline bundle file {f['file']} ({url}) does not match its recorded SHA-256; it is damaged")
            return e, None
        path = os.path.join(self.folder, e["file"])
        if not os.path.isfile(path):
            raise OfflineMissing(f"offline bundle {self.folder} lists {url} but the file {e['file']} is gone")
        if _sha(path) != e["sha256"]:
            raise BundleError(f"offline bundle file {e['file']} ({url}) does not match its recorded SHA-256; it is damaged")
        return e, path

    def get_file(self, url, dest, expect_sha=None):
        e, path = self._entry(url, "file")
        if expect_sha and e["sha256"].lower() != expect_sha.lower():
            raise BundleError(f"{url}: the bundle holds SHA-256 {e['sha256']}, the build expects {expect_sha}")
        shutil.copyfile(path, dest)
        return True

    def get_content(self, url, kind):
        e, path = self._entry(url, kind)
        with open(path, "rb") as f:
            data = f.read()
        if e["kind"] == "json":
            return json.loads(data)
        if e["kind"] == "plist":
            return plistlib.loads(data)
        return data.decode("utf-8")

    def add_recovery(self, product, folder):
        """Copies a finished recovery download (image + chunklist) in. Refused unless the pair is complete and readable."""
        from . import apple  # noqa: PLC0415
        info = apple.local_image(folder)
        if not info or info.get("problem"):
            raise BundleError("the recovery image cannot go into the bundle: " + ((info or {}).get("problem") or f"none found in {folder}"))
        sub = os.path.join("recovery", product)
        os.makedirs(os.path.join(self.folder, sub), exist_ok=True)
        files = []
        for src in (info["image_path"], info["chunklist_path"]):
            name = os.path.basename(src)
            shutil.copyfile(src, os.path.join(self.folder, sub, name))
            files.append({"file": (sub + "/" + name).replace(os.sep, "/"), "sha256": _sha(src)})
        self.items["recovery:" + product] = {"kind": "recovery", "files": files}
        self.save()

    def restore_recovery(self, product, dest_folder):
        """Puts the bundled pair where usbwriter.cache_first keeps its download, then checks it as a downloaded one is."""
        from . import apple  # noqa: PLC0415
        e, _ = self._entry("recovery:" + product, "recovery")
        os.makedirs(dest_folder, exist_ok=True)
        for f in e["files"]:
            shutil.copyfile(os.path.join(self.folder, f["file"]), os.path.join(dest_folder, os.path.basename(f["file"])))
        info = apple.local_image(dest_folder)
        if not info or info.get("problem"):
            raise BundleError("the bundled recovery image is not usable: " + ((info or {}).get("problem") or "no image found"))
        return info

    def verify(self):
        """Problems found, empty when the bundle is whole."""
        bad = []
        if not self.items:
            bad.append("the bundle lists no files")
        for url in sorted(self.items):
            try:
                self._entry(url, None)
            except (OfflineMissing, BundleError) as e:
                bad.append(str(e))
        return bad


def install(cls, mode, folder):
    """Wraps a ResourceFetcher class. mode 'record' calls the original and saves the result; mode 'replay' never calls it."""
    b = Bundle(folder)
    orig_dl, orig_fetch = cls.download_and_save_file, cls.fetch_and_parse_content
    if mode == "record":
        def dl(self, url, dest, sha256_hash=None):
            ok = orig_dl(self, url, dest, sha256_hash)
            if ok:
                b.add_file(url, dest, sha256_hash)
            return ok

        def fetch(self, url, content_type=None):
            got = orig_fetch(self, url, content_type)
            if got is not None:
                b.add_content(url, content_type, got)
            return got
    elif mode == "replay":
        def dl(self, url, dest, sha256_hash=None):
            return b.get_file(url, dest, sha256_hash)

        def fetch(self, url, content_type=None):
            return b.get_content(url, content_type)
    else:
        raise ValueError(mode)
    cls.download_and_save_file, cls.fetch_and_parse_content = dl, fetch
    return b


def install_from_env(cls, env=None):
    env = os.environ if env is None else env
    rec, rep = env.get("NM_RECORD_BUNDLE"), env.get("NM_OFFLINE_BUNDLE")
    if rec and rep:
        raise BundleError("NM_RECORD_BUNDLE and NM_OFFLINE_BUNDLE are both set; use one")
    if rep:
        problems = Bundle(rep).verify()
        if problems:
            raise BundleError("the offline bundle is not usable: " + "; ".join(problems[:3]))
        return install(cls, "replay", rep)
    if rec:
        return install(cls, "record", rec)
    return None


def prepare(items, folder, fetch):
    """Downloads each (url, sha256) with fetch(url) -> bytes and checks the hash before it is kept."""
    b = Bundle(folder)
    os.makedirs(folder, exist_ok=True)
    for url, sha in items:
        data = fetch(url)
        if data is None:
            raise BundleError(f"could not download {url}")
        tmp = os.path.join(folder, "download.part")
        with open(tmp, "wb") as f:
            f.write(data)
        try:
            b.add_file(url, tmp, sha)
        finally:
            os.remove(tmp)
    return b


def pack(folder, dest):
    """One zip of a verified bundle (stored, not compressed: the recovery image does not compress)."""
    import zipfile  # noqa: PLC0415
    problems = Bundle(folder).verify()
    if problems:
        raise BundleError("not packing a bundle that does not verify: " + "; ".join(problems[:3]))
    tmp = dest + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            for root, dirs, files in os.walk(folder):
                dirs.sort()
                for n in sorted(files):
                    p = os.path.join(root, n)
                    z.write(p, os.path.relpath(p, folder).replace(os.sep, "/"))
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return dest


def unpack(zip_path, folder):
    """Unpacks into a folder that is empty or absent, refusing any entry that leaves it, then verifies the result."""
    import zipfile  # noqa: PLC0415
    if os.path.isdir(folder) and os.listdir(folder):
        raise BundleError(f"{folder} is not empty; unpack into a new folder")
    root = os.path.abspath(folder)
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            target = os.path.abspath(os.path.join(root, n))
            if os.path.commonpath([root, target]) != root:
                raise BundleError(f"the bundle zip has an entry outside its folder: {n}")
        z.extractall(root)
    problems = Bundle(folder).verify()
    if problems:
        shutil.rmtree(folder, ignore_errors=True)
        raise BundleError("the unpacked bundle does not verify: " + "; ".join(problems[:3]))
    return Bundle(folder)


def pinned_items():
    from . import kernel_patches  # noqa: PLC0415
    return [(kernel_patches.AMD_PINNED_URL, kernel_patches.AMD_PINNED_SHA256)]


def main(argv):
    if argv and argv[0] in ("pack", "unpack") and len(argv) == 3:
        try:
            (pack if argv[0] == "pack" else unpack)(argv[1], argv[2])
        except (BundleError, OSError) as e:
            print("BUNDLE " + json.dumps({"ok": False, "problems": [str(e)]}))
            return 1
        print("BUNDLE " + json.dumps({"ok": True}))
        return 0
    if len(argv) != 2 or argv[0] not in ("verify", "prepare"):
        print(__doc__.split("Usage:")[1].strip())
        return 2
    if argv[0] == "verify":
        problems = Bundle(argv[1]).verify()
        print("BUNDLE " + json.dumps({"ok": not problems, "problems": problems}))
        return 1 if problems else 0
    import urllib.request  # noqa: PLC0415

    def get(url):
        with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 - https URLs pinned in code
            return r.read()
    try:
        b = prepare(pinned_items(), argv[1], get)
    except (BundleError, OSError) as e:
        print("BUNDLE " + json.dumps({"ok": False, "problems": [str(e)]}))
        return 1
    print("BUNDLE " + json.dumps({"ok": True, "files": len(b.items)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
