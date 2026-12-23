"""Four Wi-Fi support files the engine takes from OpenCore Legacy Patcher, each as one exact file.

The engine's list points at OpenCore Legacy Patcher's `main` branch by file name. When that project publishes a new
version of a file, the old name is deleted from `main` and the link answers HTTP 404: every build that selects the file
then stops at "Could not download ...". In December 2026 that happened to all four below (legacy Broadcom and Atheros
Wi-Fi on macOS 15 and 26, and the IOSkywalkFamily downgrade they need).

So each is fetched from one fixed commit of that project, where a file can never be renamed, and checked against its
SHA-256. These are Apple's own drivers as OpenCore Legacy Patcher redistributes them: NullMoth does not host copies,
so they are fetched from that project and nowhere else.
"""

COMMIT = "feef30bf3738f018cdb28cd1cb1188e6ea9910a4"
BASE = f"https://github.com/dortania/OpenCore-Legacy-Patcher/raw/{COMMIT}/payloads/Kexts/Wifi/"

# name -> (file at that commit, SHA-256, the engine's download id for it)
PINS = {
    "IOSkywalkFamily": ("IOSkywalkFamily-v1.2.0.zip", "1e12b7ef42f55b39ea54ada97b46331220668b2c48a28656e9875c5145fe2479", 926584761),
    "IO80211FamilyLegacy": ("IO80211FamilyLegacy-v1.0.0.zip", "e681dcc76a2cd2cea4b0ad5f27a3c816055fde3cdccd890dd10a3e2c84e96d93", 817294638),
    "AirPortBrcmNIC-Tahoe": ("AirPortBrcmNIC-Tahoe-v1.0.0.zip", "04edd7127ce096f5de9f8112af6d06744f27e5bc659e3d6516408755cb9af032", 590725096),
    # v1.0.0 is in no commit that still answers; v1.0.1 is the same driver's next build, so it gets its own id
    "AirPortAtheros40-Tahoe": ("AirPortAtheros40-Tahoe-v1.0.1.zip", "16db83ffc3bf142c8cb74cb2f5e9e087195b214a5551a4fb6efe00b48de6f2f5", 716307762),
}


def register():
    """Points the engine's entries at the fixed files. Safe to call more than once."""
    from Scripts.datasets import kext_data  # noqa: PLC0415
    done = []
    for kext in kext_data.kexts:
        pin = PINS.get(kext.name)
        if pin:
            kext.download_info = {"id": pin[2], "url": BASE + pin[0], "sha256": pin[1]}
            done.append(kext.name)
    return done
