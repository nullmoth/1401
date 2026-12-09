#!/usr/bin/env python3
"""The first-login report says whether screen recording and streaming get a hardware video encoder. A GTX 1650 user on
macOS 26 had recording and streaming lag; the log showed the driver's encoders not registered, so macOS encoded on the
CPU. The line names, per codec, a hardware encoder and its name, or "software only", or "none"."""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
fails = 0


def arm(name, ok, detail=""):
    global fails
    fails += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f" ({str(detail).strip()[-400:]})"))


harness_src = (ROOT / "tools/test_reached_desktop.py").read_text()
stubs = harness_src[harness_src.index("harness = r'''") + len("harness = r'''"):harness_src.index("// (a) no consent")]
checks = r'''
let avc: UInt32 = 0x61766331, hvc: UInt32 = 0x68766331
let hw: [[String: Any]] = [
    ["CodecType": NSNumber(value: avc), "EncoderName": "Apple H.264 (SW)", "IsHardwareAccelerated": false],
    ["CodecType": NSNumber(value: avc), "EncoderName": "NVENC - H.264 - (NVIDIA GeForce GTX 1650)", "IsHardwareAccelerated": true],
    ["CodecType": NSNumber(value: hvc), "EncoderName": "Apple HEVC (SW)", "IsHardwareAccelerated": false],
]
let sw: [[String: Any]] = [["CodecType": NSNumber(value: avc), "EncoderName": "Apple H.264 (SW)", "IsHardwareAccelerated": false]]
print("hw=" + ReachedDesktop.videoEncodeLine(encoders: hw))
print("sw=" + ReachedDesktop.videoEncodeLine(encoders: sw))
print("empty=" + ReachedDesktop.videoEncodeLine(encoders: []))
print("live=" + ReachedDesktop.videoEncodeLine())
let pciRefused = "+-o GFX0@0  <class IOPCIDevice>\n    {\n      \"vendor-id\" = <de100000>\n      \"class-code\" = <00000300>\n      \"nvrm-probe\" = \"refused: NVIDIA's RM does not support this device\"\n    }\n"
let pciNone = "+-o GFX0@0  <class IOPCIDevice>\n    {\n      \"vendor-id\" = <de100000>\n      \"class-code\" = <00000300>\n    }\n+-o HDAU@0,1  <class IOPCIDevice>\n    {\n      \"vendor-id\" = <de100000>\n      \"class-code\" = <00030400>\n    }\n"
print("probe_refused=" + ReachedDesktop.nvrmProbeLine(pci: pciRefused))
print("probe_none=" + ReachedDesktop.nvrmProbeLine(pci: pciNone))
print("probe_empty=" + ReachedDesktop.nvrmProbeLine(pci: ""))
func plistText(_ o: Any) -> String { String(data: try! PropertyListSerialization.data(fromPropertyList: o, format: .xml, options: 0), encoding: .utf8)! }
let hdaPci = plistText([["class-code": Data([0x00, 0x03, 0x04, 0x00]), "vendor-id": Data([0xde, 0x10, 0, 0]), "device-id": Data([0xeb, 0x1a, 0, 0])]])
let nmx2 = plistText([["IOAudioDeviceModelID": "NMXAudioDevice:NVIDIA (0x00ad) (HDMI/DP 8ch)"], ["IOAudioDeviceModelID": "NMXAudioDevice:NVIDIA (0x00ad) (HDMI/DP 8ch)"]])
print("aud_nmx=" + ReachedDesktop.audioHardwareLine(pci: hdaPci, codecs: "", nmx: nmx2))
let nvrmPartial = "+-o NVRM  <class NVRM, id 0x100000100, registered>\n    {\n      \"nvrm-display\" = \"heads 0x1 accel 4 agdc 0 k5 -99 iop 1\"\n    }\n"
print("disp_partial=" + ReachedDesktop.nvrmDisplayLine(nvrm: nvrmPartial))
print("disp_absent=" + ReachedDesktop.nvrmDisplayLine(nvrm: ""))
print("aud_none=" + ReachedDesktop.audioHardwareLine(pci: hdaPci, codecs: "", nmx: ""))
'''
with tempfile.TemporaryDirectory() as home:
    d = pathlib.Path(home)
    (d / "main.swift").write_text(stubs + checks)
    c = subprocess.run(["xcrun", "swiftc", "-Onone", str(ROOT / "Sources/ReachedDesktop.swift"), str(ROOT / "Sources/Net.swift"), str(d / "main.swift"),
                        "-o", str(d / "t")], capture_output=True, text=True, timeout=600)
    out = subprocess.run([str(d / "t")], capture_output=True, text=True, timeout=60,
                         env={"HOME": str(d), "PATH": "/usr/bin:/bin"}).stdout if c.returncode == 0 else c.stderr
vals = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
arm("a hardware encoder is named, the software one is not",
    vals.get("hw") == "video encode: H.264 hardware (NVENC - H.264 - (NVIDIA GeForce GTX 1650)); HEVC software only", out)
arm("only software encoders read software only, a missing codec reads none",
    vals.get("sw") == "video encode: H.264 software only; HEVC none", out)
arm("no encoders at all read none for both", vals.get("empty") == "video encode: H.264 none; HEVC none", out)
arm("the live call on this Mac returns a video encode line (VideoToolbox found at run time)",
    vals.get("live", "").startswith("video encode: H.264 ") and "unknown" not in vals.get("live", ""), out)
arm("NVRM probe: a card's recorded verdict is printed", vals.get("probe_refused") == "NVRM probe: card 1 refused: NVIDIA's RM does not support this device", out)
arm("NVRM probe: a card with no verdict reads never offered; the card's HDMI audio function is not counted",
    vals.get("probe_none") == "NVRM probe: card 1 no verdict (never offered to NVRM, or an NVRM older than 3.3)", out)
arm("NVRM probe: no NVIDIA display device at all says so", vals.get("probe_empty") == "NVRM probe: no NVIDIA display device", out)
arm("audio: NMXAudio's codec outputs count as attached codecs (10,546 working reports read none before)",
    vals.get("aud_nmx") == "audio hardware: HDA 10DE:1AEB (no layout-id); codecs NMXAudio NVIDIA (0x00ad) x2", out)
arm("audio: no codec from either driver still reads none attached", vals.get("aud_none") == "audio hardware: HDA 10DE:1AEB (no layout-id); codecs none attached", out)
arm("NVRM display: the bring-up result is printed", vals.get("disp_partial") == "NVRM display: heads 0x1 accel 4 agdc 0 k5 -99 iop 1", out)
arm("NVRM display: no NVRM reads a dash", vals.get("disp_absent") == "NVRM display: -", out)
rd = (ROOT / "Sources/ReachedDesktop.swift").read_text()
arm("the summary reads it after the Metal device is created (the plugin registers its encoders then)",
    rd.index("let metal = MTLCreateSystemDefaultDevice()") < rd.index("s += videoEncodeLine()"))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
