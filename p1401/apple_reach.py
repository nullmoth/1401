"""Can this network reach Apple's macOS download? Asked when the make-USB step opens, before a stick is chosen.

The same small check the writer runs before it erases (Apple's session, the signed chunklist, the first bytes of the
image), run early so a network that refuses Apple is known while nothing is at stake. When the recovery image is refused
or cut and the release has Apple's full installer, the answer offers that route (it comes from other Apple hosts and is
checked against Apple's own hashes). One JSON line is printed after "REACH ": state, text, offer_full_installer.

    python -m p1401.apple_reach <darwin major 24|25|...>
"""
import json
import sys
import urllib.error

# Apple's full installer is fetched here for macOS 15 (Darwin 24) and 26 (Darwin 25) only
FULL_INSTALLER_DARWIN = (24, 25)

REFUSED_TEXT = ("Apple's recovery server refused this network. Nothing on this PC or the stick was changed. Apple's full "
                "installer comes from different Apple servers and may work here.")
CUT_TEXT = ("This network keeps cutting the connection to Apple's recovery server. Nothing on this PC or the stick was "
            "changed. Apple's full installer comes from different Apple servers and may work here.")
OTHER_TEXT = "Apple's download could not be checked just now (%s). The stick is not touched; you can still try to write it."


def classify(text):
    """'refused' for an HTTP answer that says no (400/403/405/406), 'cut' for a connection or TLS cut, else 'other'."""
    t = text or ""
    if any(f"HTTP Error {c}" in t for c in (400, 403, 405, 406)) or "APPLE-REFUSED" in t:
        return "refused"
    if any(k in t for k in ("UNEXPECTED_EOF", "SSL", "WinError", "ConnectionReset", "Connection reset", "timed out",
                            "TimeoutError", "RemoteDisconnected", "Bad Gateway", "HTTP Error 50", "stream ended")):
        return "cut"
    return "other"


def check(darwin, image_info=None, preflight=None):
    """The answer for the window: {"state", "text", "offer_full_installer"}. The two Apple calls are injectable for tests."""
    from . import apple  # noqa: PLC0415
    image_info = image_info or apple.image_info
    preflight = preflight or apple.preflight
    try:
        preflight(image_info(int(darwin)))
    except Exception as e:  # noqa: BLE001 - whatever stopped it is classified, never raised into the window
        state = classify(f"{type(e).__name__}: {e}")
        offer = state in ("refused", "cut") and int(darwin) in FULL_INSTALLER_DARWIN
        text = {"refused": REFUSED_TEXT, "cut": CUT_TEXT}.get(state) or (OTHER_TEXT % type(e).__name__)
        if state in ("refused", "cut") and not offer:
            text = text.split(" Apple's full installer")[0]
        return {"state": state, "text": text, "offer_full_installer": offer}
    return {"state": "ok", "text": "Apple's download server is reachable from this network.", "offer_full_installer": False}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or not argv[0].isdigit():
        print("usage: python -m p1401.apple_reach <darwin major>")
        return 2
    print("REACH " + json.dumps(check(int(argv[0]))), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
