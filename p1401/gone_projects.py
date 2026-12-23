"""A driver whose GitHub project was removed must not stop a build.

The engine asks GitHub for the newest release of every selected driver that has no fixed download. When the project
is gone the answer is HTTP 404 (or 410), and that one answer used to end the whole build with "Dependency request to
github.com returned HTTP 404", naming neither the driver nor the project. Four projects were removed in one week
(two Realtek card-reader drivers, a Realtek USB Wi-Fi driver, a Realtek Bluetooth firmware loader) and 125 people
could not build startup files for PCs that only wanted, say, an SD card reader.

So, for a project that is gone:
- a pinned copy is used when PINNED below names one (the exact file, by SHA-256);
- a driver macOS cannot start without (Lilu, VirtualSMC) stops the build, and the message names it;
- any other driver is left out, with a notice saying which part of the PC it was for.
A lookup that fails for another reason (no network, GitHub's request limit) still stops the build, as before, and
the message now names the project that was being looked up.
"""
import re

from .downloads import DownloadError

_GONE = re.compile(r"returned HTTP (404|410)\b")
_state = {"gone": {}, "pinned": [], "dropped": [], "notes": []}


def reset():
    _state.update(gone={}, pinned=[], dropped=[], notes=[])


MIRROR = "https://nullmothsystems.com/mirror/"

# The drivers of the projects removed from GitHub in December 2026, each as one exact file. The two card-reader
# drivers come from their author's own project (the removed ones were copies of it). The other two projects are gone
# with no other home, so their last release is fetched from NullMoth's mirror, with its source beside it there.
PINNED = {
    "RealtekCardReader": {
        "id": "v0.9.8", "sha256": "46c8bccdb1fad730b3dfd06ac1b0b986df04c3b0b5a83bd9505d7c8c927026e1",
        "url": "https://github.com/0xFireWolf/RealtekCardReader/releases/download/v0.9.8/RealtekCardReader_0.9.8_380819f_RELEASE.zip"},
    "RealtekCardReaderFriend": {
        "id": "v1.0.5", "sha256": "a9916a0d68de8ceaa7bcad7d3911f7966fe2b3e514e535279cfc6f8694906c10",
        "url": "https://github.com/0xFireWolf/RealtekCardReaderFriend/releases/download/v1.0.5/RealtekCardReaderFriend_1.0.5_fd3ac4b_RELEASE.zip"},
    "Feixiao": {
        "id": "v1.0.1", "sha256": "3c18571aa0038487ba713574db0afccaf310763e0be46e9f9aafa00e2f36d982",
        "url": MIRROR + "3c18571aa0038487ba713574db0afccaf310763e0be46e9f9aafa00e2f36d982"},
    "RealtekBluetoothFirmware": {
        "id": "v1.0.2", "sha256": "d9fc23d9c8d942720d93e687cfff863aee1198a821ca4f089c8d2eae9cab0c61",
        "url": MIRROR + "d9fc23d9c8d942720d93e687cfff863aee1198a821ca4f089c8d2eae9cab0c61"},
}


# A driver whose one fixed download is gone and that nobody else publishes: Bitbucket deleted RehabMan's downloads
# (HTTP 410), and 51 people in nine days could not build because of it. It is left out before the engine asks for it.
DEAD_LINKS = {
    "NullEthernet": ("Apple ID: this PC has no built-in network port macOS can use, and macOS signs in to iCloud and the App "
                     "Store only with one. A small driver, NullEthernet, gives macOS one, but its only download was removed "
                     "by its host, so these startup files were made without it. macOS installs and runs; if signing in "
                     "fails, add NullEthernet yourself from https://github.com/RehabMan/os-x-null-ethernet."),
}


def drop_dead_links(kexts):
    """Switches off every selected driver in DEAD_LINKS, before the engine builds its download list."""
    for kext in kexts:
        if kext.checked and kext.name in DEAD_LINKS and DEAD_LINKS[kext.name] not in _state["notes"]:
            kext.checked = False
            _state["notes"].append(DEAD_LINKS[kext.name])
            print(f"{kext.name}: its only download was removed by its host; building without it.")


def _pinned_product(name):
    """The exact download for `name` when its project is gone, or None."""
    row = PINNED.get(name)
    return dict(row) if row else None


def _has_product(kext, products):
    """True when the engine will find a download for this kext: under its own name (some carry a suffix for the macOS
    version), under its project's name (a release that holds several kexts is one product), or under the name the
    engine maps it to (gathering_files.gather_bootloader_kexts: UTBDefault is in USBToolBox, the Ath3kBT injectors are
    in Ath3kBT)."""
    repo = kext.github_repo["repo"]
    mapped = "USBToolBox" if kext.name == "UTBDefault" else "Ath3kBT" if kext.name.startswith("Ath3kBT") else kext.name
    return any(p == repo or p == mapped or p.startswith(kext.name) for p in products)


def settle(kexts, products):
    """After the lookups: give each selected driver of a gone project its pinned copy, or leave it out. One project's
    release often holds several kexts (BrcmPatchRAM, the SMC sensors, USBToolBox with its map): they are settled
    together, because the engine fetches that release once, under the project's name."""
    gone = _state["gone"]
    by_repo = {}
    for kext in kexts:
        if kext.checked and kext.github_repo and not kext.download_info and kext.github_repo["repo"] in gone:
            by_repo.setdefault(kext.github_repo["repo"], []).append(kext)
    for repo, group in by_repo.items():
        project = gone[repo]
        if all(_has_product(k, products) for k in group):
            continue
        pinned = _pinned_product(repo)
        named = [(k, _pinned_product(k.name)) for k in group]
        if pinned is None:
            pinned = next((got for _, got in named if got), None)
        if pinned:
            products.setdefault(repo, pinned)        # the engine looks a kext up by its project when its own name is absent
            for k, got in named:
                if got:
                    products.setdefault(k.name, got)
            if all(_has_product(k, products) for k in group):
                for k in group:
                    _state["pinned"].append((k.name, project))
                print(f"{', '.join(k.name for k in group)}: {project} is no longer on GitHub; using the copy 1401 has pinned.")
                continue
        for kext in group:
            if _has_product(kext, products):
                _state["pinned"].append((kext.name, project))
            elif kext.required:
                raise DownloadError(f"{kext.name} is needed to start macOS, and its project ({project}) is no longer on GitHub, so no "
                              "startup files were made. A newer 1401 is needed; send this report so it gets fixed.")
            else:
                kext.checked = False
                _state["dropped"].append((kext.name, project, kext.description))
                print(f"{kext.name}: {project} is no longer on GitHub; building without it.")
    names = {name for name, _, _ in _state["dropped"]}
    changed = True
    while changed:   # a driver that needs a left-out driver cannot load either
        changed = False
        for kext in kexts:
            needs = [n for n in (kext.requires_kexts or []) if n in names]
            if kext.checked and needs and kext.name not in names:
                kext.checked = False
                names.add(kext.name)
                _state["dropped"].append((kext.name, f"it needs {needs[0]}", kext.description))
                print(f"{kext.name}: left out because it needs {needs[0]}.")
                changed = True


def _project_page_gone(gatherer, owner, repo):
    """True when https://github.com/<owner>/<repo> itself answers 404 or 410. Any other outcome (it loads, the network
    fails, GitHub limits the request) is not proof the project was removed."""
    try:
        gatherer.fetcher.fetch_and_parse_content(f"https://github.com/{owner}/{repo}", None)
    except DownloadError as error:
        return bool(_GONE.search(str(error)))
    except Exception:  # noqa: BLE001 - only a 404 or 410 on the project's page is proof
        return False
    return False


def install(gathering_cls):
    """Wraps the engine's own release lookup. Installed last, so every retry of the lookup has run before a project counts as gone."""
    if getattr(gathering_cls, "_1401_gone_projects", False):
        return
    original = gathering_cls.fetch_latest_products_info

    def fetch_latest_products_info(self, kexts):
        lookup = self.github.get_latest_release

        def get_latest_release(owner, repo):
            try:
                return lookup(owner, repo)
            except DownloadError as error:
                # A 404 inside the lookup is not yet a removed project: a project with no release, or a change in
                # GitHub's page that hides the tag, makes the engine ask for ".../expanded_assets/None", which also
                # answers 404. Only a project whose own page is gone counts; anything else stops the build as before.
                if _GONE.search(str(error)) and _project_page_gone(self, owner, repo):
                    _state["gone"][repo] = f"{owner}/{repo}"
                    return {}
                raise DownloadError(f"{error} This happened while looking up the newest release of {owner}/{repo}.") from None

        drop_dead_links(kexts)
        self.github.get_latest_release = get_latest_release
        try:
            products = original(self, kexts)
        finally:
            self.github.get_latest_release = lookup
        settle(kexts, products)
        return products

    gathering_cls.fetch_latest_products_info = fetch_latest_products_info
    gathering_cls._1401_gone_projects = True


def notices():
    """One line per driver the build went on without, for the app's list of notices."""
    out = list(_state["notes"])
    for name, why, what in _state["dropped"]:
        if why.startswith("it needs "):
            out.append(f"Drivers: {name} was left out because {why}, which could not be downloaded.")
        else:
            out.append(f"Drivers: {name} could not be downloaded because its project ({why}) was removed from GitHub, so "
                       f"these startup files were made without it. What it is for: {what.rstrip('.')}. macOS installs and "
                       "runs without it; that one part of the PC will not work until a newer 1401 has another source.")
    return out
