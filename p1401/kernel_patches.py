"""Do not produce an EFI when a selected kernel patch set is unavailable, and fetch the AMD patch list only from the
pinned commit, checked against its SHA-256.

The engine fetched AMD_Vanilla's patches.plist from the head of master, so a build could change under the same 1401
version. The pin is laobamac/AMD_Vanilla commit a174cca8 (2026-03-30): it carries the macOS 26 fixes of AMD-OSX/AMD_Vanilla
PR 212 (merged 2025-06-27) and PR 215 (the Darwin 25.4 TSC panic, still open upstream; this commit has it). Its patch
list has no entry for Darwin 27 (every kernel entry has MaxKernel 25.99.99); AMD on macOS 27 stays untested."""
import gzip
import hashlib
import plistlib
import zlib

from .downloads import DownloadError

AMD_MASTER_URL = "https://raw.githubusercontent.com/laobamac/AMD_Vanilla/refs/heads/master/patches.plist"
AMD_PINNED_URL = ("https://raw.githubusercontent.com/laobamac/AMD_Vanilla/"
                  "a174cca80efe2377fde3b902666c70863ea66454/patches.plist")
AMD_PINNED_SHA256 = "dc147342ba068f8221783b43ca5d233587167e4907ae523d83146e5451bf3298"


def fetch_pinned(fetcher, url, sha256, name):
    """The plist at a pinned URL, only when its bytes have the recorded SHA-256."""
    response = fetcher._make_request(url, timeout=30)
    if not response or response.getcode() != 200:
        raise DownloadError(f'{name} could not be downloaded from its pinned version. '
                            'Rebuild after the dependency is available; the EFI was not completed.')
    data = response.read()
    # The fetcher asks for "gzip, deflate" and hands back the body as sent; GitHub answers the raw file gzipped, so the
    # pin was checked against compressed bytes and failed on every network (#212 #214 #216 #218). The pin is of the file.
    info = response.info() if hasattr(response, "info") else None
    encoding = ((info.get("Content-Encoding") if info is not None else "") or "").lower()
    try:
        if "gzip" in encoding or data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        elif "deflate" in encoding:
            try:
                data = zlib.decompress(data)
            except zlib.error:
                data = zlib.decompress(data, -15)
    except (OSError, EOFError, zlib.error):
        raise DownloadError(f'{name} arrived compressed and could not be unpacked; it was not used. Rebuild.') from None
    if hashlib.sha256(data).hexdigest() != sha256:
        raise DownloadError(f'{name} does not match the checked version 1401 pins (SHA-256 differs); it was not used. '
                            'Rebuild on another network.')
    return plistlib.loads(data)


def harden(gathering_class):
    if getattr(gathering_class, '_1401_required_patches', False):
        return

    def get_kernel_patches(self, patches_name, patches_url):
        try:
            if patches_url == AMD_MASTER_URL:
                response = fetch_pinned(self.fetcher, AMD_PINNED_URL, AMD_PINNED_SHA256, patches_name)
            else:
                response = self.fetcher.fetch_and_parse_content(patches_url, 'plist')
            patches = response['Kernel']['Patch']
        except DownloadError:
            raise
        except (TypeError, KeyError, ValueError) as error:
            raise DownloadError(f'{patches_name} did not contain a valid kernel patch list. '
                                'Rebuild after the dependency is available; the EFI was not completed.') from error
        if not isinstance(patches, list) or not patches or not all(isinstance(p, dict) for p in patches):
            raise DownloadError(f'{patches_name} returned an empty or invalid kernel patch list. '
                                'Rebuild after the dependency is available; the EFI was not completed.')
        return patches

    gathering_class.get_kernel_patches = get_kernel_patches
    gathering_class._1401_required_patches = True
