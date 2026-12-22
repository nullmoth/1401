#!/usr/bin/env python3
"""Code signing on in two steps (nullmoth-setup.sh): the setup's real code, cut from the script, on fake configs,
install records, sysctl values and NVRAM.

  step 1  a driver install places NMTrust straight after Lilu and changes no setting: AMFIPass is still required and no
          boot argument or SIP value moves
  step 2  --code-signing on needs the running system's proof (NMTrust in place, list read, files let through), refuses
          beside another graphics driver that needs code signing off, takes the three arguments out (the driver's own
          and the user's, each recorded as such) and "off" puts back exactly those
  update  with code signing on, a driver update does not add the arguments again; when NMTrust is not in place on that
          start, it adds them again (the next start must have a desktop whatever NMTrust does)
Each group has a mutant that must fail."""
import os
import pathlib
import plistlib
import shutil
import subprocess
import tempfile
import unittest

SETUP = pathlib.Path(__file__).resolve().parents[1] / "Resources/nullmoth-setup.sh"
S = SETUP.read_text()
B = "7C436110-AB2A-4BBB-A880-FE41995C9F82"
AMFI = "amfi_get_out_of_my_way=0x1 amfi=0x80 ipc_control_port_options=0"


def cut(start, end, src=S):
    assert src.count(start) == 1, f"anchor moved: {start[:50]} ({src.count(start)})"
    i = src.index(start)
    return src[i:src.index(end, i)]


def kext(name, enabled=True):
    return {"Arch": "Any", "BundlePath": name, "Enabled": enabled, "ExecutablePath": f"Contents/MacOS/{name[:-5]}",
            "PlistPath": "Contents/Info.plist", "Comment": "", "MaxKernel": "", "MinKernel": ""}


HELPERS = cut("AMFI_ARGS=\"amfi_get_out_of_my_way=0x1", "ocrel_in() {")
BLOCK = cut('if [ -n "${CODESIGN:-}" ]; then', 'if [ -n "${EXPER:-}" ]; then')


def env(t, cfg, routed=2, hashes=17, allowed=900, nvargs="", osver="26.7.1", oclp=False):
    """The shell prelude: config helpers, a fake sysctl/nvram/sw_vers, the state folder."""
    nv = os.path.join(t, "nvram-boot-args")
    pathlib.Path(nv).write_text(nvargs)
    return (f'C="{cfg}"; B={B}; ST="{t}/st"; STATE="$ST/state"; mkdir -p "$ST"\n'
            'has() { plutil -extract "$1" raw -o - "$C" >/dev/null 2>&1; }\n'
            'get() { plutil -extract "$1" raw -o - "$C" 2>/dev/null; }\n'
            'stop() { echo "STOP $*"; exit 3; }\nnote() { echo "NOTE $*"; }\nok() { echo "OK $*"; }\ncleanup() { :; }\nro_why() { :; }\n'
            f'oclp_real_mac() {{ return {0 if oclp else 1}; }}\n'
            f'sysctl() {{ case "$2" in debug.nmtrust_routed) echo {routed};; debug.nmtrust_hashes) echo {hashes};; debug.nmtrust_allowed) echo {allowed};; *) return 1;; esac; }}\n'
            f'sw_vers() {{ echo {osver}; }}\n'
            f'nvram() {{ case "$1" in boot-args) printf "boot-args\\t%s\\n" "$(cat "{nv}")";; boot-args=*) printf "%s" "${{1#boot-args=}}" > "{nv}";; -d) : > "{nv}";; esac; }}\n'
            'nvram_boot_args() { if [ -n "$1" ]; then nvram boot-args="$1"; else nvram -d boot-args; fi; }\n')


def config(t, args, kexts=None):
    cfg = os.path.join(t, "config.plist")
    with open(cfg, "wb") as fh:
        plistlib.dump({"NVRAM": {"Add": {B: {"boot-args": args}}},
                       "Kernel": {"Add": kexts if kexts is not None else [kext("Lilu.kext"), kext("NMTrust.kext"), kext("AMFIPass.kext")]}}, fh)
    return cfg


def bash(script):
    return subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True, timeout=60)


def kexts_on(cfg):
    with open(cfg, "rb") as fh:
        return {k["BundlePath"]: k["Enabled"] for k in plistlib.load(fh)["Kernel"]["Add"]}


def bootargs(cfg):
    with open(cfg, "rb") as fh:
        return plistlib.load(fh)["NVRAM"]["Add"][B]["boot-args"]


class Step2(unittest.TestCase):
    def run_(self, verb, args=f"-v nvfb=1 {AMFI}", owned=f"nvfb=1 {AMFI}", block=None, pre="", **kw):
        t = tempfile.mkdtemp()
        cfg = config(t, args, kw.pop("kexts", None))
        e = env(t, cfg, nvargs=args, **kw)
        script = (e + f'printf "ADDED_ARGS=%q\\nOLD_CSR=0\\n" "{owned}" > "$STATE"\n' + HELPERS + pre + f'CODESIGN={verb}\n' + (block or BLOCK))
        r = bash(script)
        rec = os.path.join(t, "st/codesign")
        state = pathlib.Path(t, "st/state").read_text() if os.path.exists(os.path.join(t, "st/state")) else ""
        return r.returncode, r.stdout + r.stderr, cfg, (pathlib.Path(rec).read_text() if os.path.exists(rec) else None), state, t

    def test_on_with_proof_takes_the_three_arguments_out_and_records_them(self):
        rc, out, cfg, rec, state, t = self.run_("on")
        self.assertEqual(rc, 0, out)
        self.assertEqual(bootargs(cfg), "-v nvfb=1")
        self.assertEqual(sorted(rec.split()), sorted(["ARG=" + a for a in AMFI.split()] + ["AMFIPASS=off"]))
        # AMFIPass goes off with the arguments (with it loaded, code signing would be on in name only); NMTrust stays
        self.assertEqual(kexts_on(cfg), {"Lilu.kext": True, "NMTrust.kext": True, "AMFIPass.kext": False})
        self.assertIn("ADDED_ARGS=nvfb=1", state)
        self.assertEqual(pathlib.Path(t, "nvram-boot-args").read_text(), "-v nvfb=1")
        self.assertIn("RESULT ok", out)

    def test_the_users_own_arguments_are_recorded_as_theirs(self):
        rc, out, cfg, rec, state, _ = self.run_("on", owned="nvfb=1 amfi=0x80")
        self.assertEqual(rc, 0, out)
        self.assertEqual(bootargs(cfg), "-v nvfb=1")
        self.assertIn("ARG=amfi=0x80", rec)
        self.assertIn("USERARG=amfi_get_out_of_my_way=0x1", rec)
        self.assertIn("USERARG=ipc_control_port_options=0", rec)

    def test_amfipass_stays_on_a_mac_patched_by_opencore_legacy_patcher(self):
        rc, out, cfg, rec, _, _ = self.run_("on", oclp=True)
        self.assertEqual(rc, 0, out)
        self.assertEqual(kexts_on(cfg)["AMFIPass.kext"], True)
        self.assertNotIn("AMFIPASS=off", rec)
        self.assertIn("AMFIPass stays on", out)

    def patched_root(self):
        root = tempfile.mkdtemp()
        f = pathlib.Path(root, "System/Library/PrivateFrameworks/IO80211.framework/Versions/A/IO80211")
        f.parent.mkdir(parents=True); f.write_bytes(b"\xcf\xfa\xed\xfe")
        return f'CS_ROOT="{root}"\n'

    def test_root_patched_wifi_without_amfipass_refuses(self):
        # driver #726: Broadcom Wi-Fi root-patched on macOS 26, "Switch code signing on", then a panic at the Apple logo
        # ("IO80211 ... not valid for use in process: mapping process is a platform binary, but mapped file is not")
        rc, out, cfg, rec, _, _ = self.run_("on", pre=self.patched_root(), kexts=[kext("Lilu.kext"), kext("NMTrust.kext")])
        self.assertNotEqual(rc, 0, out)
        self.assertIn("system files are patched", out)
        self.assertEqual(bootargs(cfg), f"-v nvfb=1 {AMFI}")
        self.assertIsNone(rec)

    def test_root_patched_wifi_keeps_amfipass_on(self):
        rc, out, cfg, rec, _, _ = self.run_("on", pre=self.patched_root())
        self.assertEqual(rc, 0, out)
        self.assertEqual(kexts_on(cfg)["AMFIPass.kext"], True)
        self.assertNotIn("AMFIPASS=off", rec)
        self.assertIn("IO80211", out)

    def test_control_an_unpatched_system_without_amfipass_goes_through(self):
        rc, out, cfg, rec, _, _ = self.run_("on", pre=f'CS_ROOT="{tempfile.mkdtemp()}"\n', kexts=[kext("Lilu.kext"), kext("NMTrust.kext")])
        self.assertEqual(rc, 0, out)
        self.assertEqual(bootargs(cfg), "-v nvfb=1")

    def test_negative_control_no_proof_changes_nothing(self):
        for kw in ({"routed": 1}, {"hashes": 0}, {"allowed": 0}, {"routed": 0, "hashes": 0, "allowed": 0}):
            rc, out, cfg, rec, _, _ = self.run_("on", **kw)
            self.assertEqual(rc, 3, out)
            self.assertIn("has not shown that it works", out)
            self.assertEqual(bootargs(cfg), f"-v nvfb=1 {AMFI}")
            self.assertIsNone(rec)

    def test_without_nmtrust_in_the_efi_it_refuses(self):
        rc, out, cfg, rec, _, _ = self.run_("on", kexts=[kext("Lilu.kext"), kext("NMTrust.kext", False)])
        self.assertEqual(rc, 3, out)
        self.assertIn("does not load NMTrust yet", out)
        self.assertEqual(bootargs(cfg), f"-v nvfb=1 {AMFI}")

    def test_macos_15_is_refused(self):
        rc, out, cfg, _, _, _ = self.run_("on", osver="15.7.3")
        self.assertEqual(rc, 3, out)
        self.assertIn("for macOS 26 so far", out)

    def test_another_graphics_driver_refuses(self):
        # ".pending" = a kit whose OpenCore half is applied and waits for its restart
        for name in ("gpukit-kepler-efi", "gpukit-kepler-efi.pending", "xe-state", "rdna4-state"):
            rc, out, cfg, rec, _, _ = self.run_("on", pre=f'touch "$ST/{name}"\n')
            self.assertEqual(rc, 3, out)
            self.assertIn("still needs code signing off", out)
            self.assertEqual(bootargs(cfg), f"-v nvfb=1 {AMFI}")

    def test_another_macos_with_the_driver_refuses(self):
        t2 = tempfile.mkdtemp()
        os.makedirs(os.path.join(t2, "Old macOS - Data/Library/Extensions/NVRM.kext"))
        m = BLOCK.replace("for v in /Volumes/*; do", f'for v in "{t2}"/*; do')
        self.assertNotEqual(m, BLOCK)
        rc, out, cfg, rec, _, _ = self.run_("on", block=m)
        self.assertEqual(rc, 3, out)
        self.assertIn("another macOS on this Mac (Old macOS - Data)", out)
        self.assertEqual(bootargs(cfg), f"-v nvfb=1 {AMFI}")
        shutil.rmtree(os.path.join(t2, "Old macOS - Data"))
        rc, out, cfg, rec, _, _ = self.run_("on", block=m)      # negative control: no such volume, it goes through
        self.assertEqual(rc, 0, out)

    def test_the_running_systems_own_link_in_volumes_is_not_another_macos(self):
        # /Volumes always holds "<startup volume's name> -> /"; with the driver installed that link shows NVRM.kext
        t2 = tempfile.mkdtemp(); root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "Library/Extensions/NVRM.kext"))
        os.symlink(root, os.path.join(t2, "Macintosh HD"))
        m = BLOCK.replace("for v in /Volumes/*; do", f'for v in "{t2}"/*; do')
        rc, out, cfg, rec, _, _ = self.run_("on", block=m)
        self.assertEqual(rc, 0, out)
        self.assertEqual(bootargs(cfg), "-v nvfb=1")
        # mutant: without the link test every Mac with the driver is refused (what shipped in the first version)
        mm = m.replace('if [ -L "$v" ] || [ "$v" -ef / ]; then continue; fi', "")
        self.assertNotEqual(mm, m)
        rc, out, cfg, rec, _, _ = self.run_("on", block=mm)
        self.assertEqual(rc, 3, out)
        self.assertIn("another macOS on this Mac (Macintosh HD)", out)

    def test_another_code_signing_argument_of_the_users_stops_on(self):
        for extra in ("amfi=0xff", "amfi_get_out_of_my_way=1", "cs_enforcement_disable=1"):
            args = f"-v nvfb=1 {AMFI} {extra}"
            rc, out, cfg, rec, _, _ = self.run_("on", args=args)
            self.assertEqual(rc, 3, out)
            self.assertIn(f"another code-signing setting ({extra})", out)
            self.assertEqual(bootargs(cfg), args)
            self.assertIsNone(rec)

    def test_off_puts_back_exactly_what_on_took(self):
        t = tempfile.mkdtemp()
        cfg = config(t, f"-v nvfb=1 {AMFI}")
        e = env(t, cfg, nvargs=f"-v nvfb=1 {AMFI}")
        r = bash(e + 'printf "ADDED_ARGS=%q\\n" "nvfb=1 amfi=0x80" > "$STATE"\n' + HELPERS
                 + "( CODESIGN=on\n" + BLOCK + ")\n( CODESIGN=off\n" + BLOCK + ")\n. \"$STATE\"; echo \"OWNED [$ADDED_ARGS]\"; ls \"$ST\"\n")
        out = r.stdout + r.stderr
        self.assertEqual(sorted(bootargs(cfg).split()), sorted(f"-v nvfb=1 {AMFI}".split()), out)
        self.assertEqual(kexts_on(cfg)["AMFIPass.kext"], True, out)      # back on: the arguments alone do not load the driver
        self.assertIn("OWNED [nvfb=1 amfi=0x80]", out)          # the user's two are not made the driver's
        self.assertNotIn("codesign\n", out.split("OWNED")[1])  # the record is gone

    def test_off_without_a_record_changes_nothing(self):
        rc, out, cfg, rec, _, _ = self.run_("off", args="-v nvfb=1", owned="nvfb=1")
        self.assertEqual(rc, 0, out)
        self.assertIn("nothing to put back", out)
        self.assertEqual(bootargs(cfg), "-v nvfb=1")

    def test_mutant_without_the_proof_check_switches_on_blind(self):
        m = BLOCK.replace("      nmtrust_proven || stop", "      : || stop")
        rc, out, cfg, rec, _, _ = self.run_("on", block=m, routed=0, hashes=0, allowed=0)
        self.assertEqual(bootargs(cfg), "-v nvfb=1")            # the mutant does what the real code must not


class Update(unittest.TestCase):
    STEP = cut("CSON=0; CSDROP=0\n# A Mac whose user switched code signing on (step 2) keeps it through a driver update", 'EDITS=(); ADDED=""; REMOVED=""')

    def run_(self, record=True, trust=1, routed=2, step=None):
        t = tempfile.mkdtemp()
        cfg = config(t, "-v")
        script = (env(t, cfg, routed=routed) + HELPERS + f'TRUST={trust}; WANT_ARGS="nvfb=1 nvaccel=1 {AMFI}"\n'
                  + ('printf "ARG=amfi=0x80\\n" > "$CSREC"\n' if record else "") + (step or self.STEP)
                  + '\necho "WANT [$WANT_ARGS] REC $([ -f "$CSREC" ] && echo yes || echo no) CSON=$CSON DROP=$CSDROP"\n')
        r = bash(script)
        return r.stdout + r.stderr

    def test_code_signing_on_survives_a_driver_update(self):
        self.assertIn("WANT [nvfb=1 nvaccel=1] REC yes CSON=1 DROP=0", self.run_())

    def test_negative_control_without_the_record_the_arguments_are_wanted(self):
        self.assertIn(f"WANT [nvfb=1 nvaccel=1 {AMFI}] REC no CSON=0", self.run_(record=False))

    def test_nmtrust_not_in_place_puts_the_arguments_back(self):
        for kw in ({"routed": 0}, {"routed": 1}, {"trust": 0}):
            out = self.run_(**kw)
            # the record is only marked to go: it is deleted when the install has gone through, so a preview or an
            # install that stops leaves the Mac able to switch off and to heal itself
            self.assertIn(f"WANT [nvfb=1 nvaccel=1 {AMFI}] REC yes CSON=0 DROP=1", out)
            self.assertIn("switched off again", out)

    def test_mutant_ignoring_nmtrust_keeps_a_dead_setting(self):
        m = self.STEP.replace('[ "$(nmtrust_n routed)" = 2 ]', "true")
        self.assertIn("REC yes", self.run_(routed=0, step=m))


class BootHeal(unittest.TestCase):
    """The recover job that runs as root at every start (written by the install): with code signing on and NMTrust not
    in place it switches code signing off through the saved setup and restarts once."""
    BODY = cut("cat > \"$ST/nullmoth-recover.sh\" <<'RS'\n", "\nRS\n").split("\n", 1)[1]

    def run_(self, record, routed, off_works=True, hashes=16, safe=0):
        t = tempfile.mkdtemp()
        lib = os.path.join(t, "Library/NullMoth")
        os.makedirs(lib)
        if record:
            pathlib.Path(lib, "codesign").write_text("ARG=amfi=0x80\n")
        fake = os.path.join(t, "bin")
        os.makedirs(fake)
        def tool(name, body):
            p = os.path.join(fake, name)
            pathlib.Path(p).write_text("#!/bin/sh\n" + body + "\n")
            os.chmod(p, 0o755)
        tool("sysctl", f'case "$2" in debug.nmtrust_routed) echo {routed};; debug.nmtrust_hashes) echo {hashes};; kern.safeboot) echo {safe};; esac')
        tool("nvram", "exit 1")                                   # no removal flag
        tool("shutdown", f'echo RESTART >> "{t}/log"')
        tool("sleep", "exit 0")
        tool("date", "echo now")
        setup = os.path.join(lib, "nullmoth-setup.sh")
        pathlib.Path(setup).write_text(f'echo "SETUP $*" >> "{t}/log"\n' + (f'rm -f "{lib}/codesign"\n' if off_works else ""))
        body = self.BODY.replace("/Library/NullMoth", lib).replace("PATH=/usr/bin:/bin:/usr/sbin:/sbin", f"PATH={fake}:/bin:/usr/bin").replace("/sbin/shutdown", "shutdown")
        r = subprocess.run(["/bin/bash", "-c", body], capture_output=True, text=True, timeout=30)
        log = pathlib.Path(t, "log").read_text() if os.path.exists(os.path.join(t, "log")) else ""
        return r.returncode, log

    def test_code_signing_on_without_nmtrust_is_switched_off_and_restarts_once(self):
        rc, log = self.run_(record=True, routed=0)
        self.assertIn("SETUP --code-signing off --via boot-heal", log)
        self.assertEqual(log.count("RESTART"), 1)

    def test_negative_control_nmtrust_in_place_does_nothing(self):
        rc, log = self.run_(record=True, routed=2)
        self.assertEqual(log, "")

    def test_negative_control_code_signing_never_switched_on_does_nothing(self):
        rc, log = self.run_(record=False, routed=0)
        self.assertEqual(log, "")

    def test_nmtrust_in_place_with_an_empty_list_is_switched_off_too(self):
        rc, log = self.run_(record=True, routed=2, hashes=0)
        self.assertIn("SETUP --code-signing off --via boot-heal", log)
        self.assertEqual(log.count("RESTART"), 1)

    def test_a_safe_mode_start_is_left_alone(self):
        rc, log = self.run_(record=True, routed=0, safe=1)
        self.assertEqual(log, "")

    def test_no_restart_when_switching_off_did_not_work(self):
        rc, log = self.run_(record=True, routed=0, off_works=False)
        self.assertIn("SETUP --code-signing off", log)
        self.assertNotIn("RESTART", log)                          # the record is still there: restarting would repeat forever


class Step1Kexts(unittest.TestCase):
    STEP = cut("# AMFIPass (a Lilu plugin) is what lets WindowServer", "# IntelBTPatcher can panic bluetoothd")
    APPLY = cut("  for k in \"${ADDK[@]+\"${ADDK[@]}\"}\"; do", "  if [ ${#DELADD[@]} -gt 0 ]; then")
    HELP = cut("# Kexts the driver's OpenCore setup needs", "booted_part() {")

    def run_(self, kexts, folders, trust=1, installed=False, pre=""):
        t = tempfile.mkdtemp()
        oc = os.path.join(t, "EFI/OC")
        for f in folders:
            os.makedirs(os.path.join(oc, "Kexts", f))
        tk = os.path.join(t, "pkg/NMTrust.kext")
        os.makedirs(os.path.join(tk, "Contents/MacOS"))
        pathlib.Path(tk, "Contents/MacOS/NMTrust").write_bytes(b"\xcf\xfa\xed\xfe trust")
        pathlib.Path(tk, "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.nullmoth.NMTrust"}))
        if installed:
            shutil.copytree(tk, os.path.join(oc, "Kexts/NMTrust.kext"))
        cfg = os.path.join(oc, "config.plist")
        with open(cfg, "wb") as fh:
            plistlib.dump({"Kernel": {"Add": kexts}}, fh)
        script = (f'C="{cfg}"; EDITS=(); KT=""; TRUST={trust}; TRUSTK="{tk}"\n'
                  'has() { plutil -extract "$1" raw -o - "$C" >/dev/null 2>&1; }\nget() { plutil -extract "$1" raw -o - "$C" 2>/dev/null; }\n'
                  'stop() { echo "STOP $*"; exit 3; }\n' + pre + self.HELP + self.STEP
                  + '\necho "NEEDTRUST $NEEDTRUST NEEDAMFIPASS $NEEDAMFIPASS"\nfail=0\n' + self.APPLY + '  echo "FAIL $fail"\n')
        r = subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, PATH="/usr/bin:/bin:/usr/sbin:/sbin"))
        with open(cfg, "rb") as fh:
            add = plistlib.load(fh)["Kernel"]["Add"]
        return r.returncode, r.stdout + r.stderr, [(k["BundlePath"], k["Enabled"]) for k in add], oc

    def test_nmtrust_goes_straight_after_lilu_and_nothing_else_moves(self):
        rc, out, add, oc = self.run_([kext("Lilu.kext"), kext("WhateverGreen.kext"), kext("AMFIPass.kext")],
                                     ("Lilu.kext", "WhateverGreen.kext", "AMFIPass.kext"))
        self.assertEqual(rc, 0, out)
        self.assertEqual(add, [("Lilu.kext", True), ("NMTrust.kext", True), ("WhateverGreen.kext", True), ("AMFIPass.kext", True)], out)
        self.assertTrue(os.path.isfile(os.path.join(oc, "Kexts/NMTrust.kext/Contents/MacOS/NMTrust")))
        self.assertIn("NEEDAMFIPASS 0", out)

    def test_amfipass_is_still_required_in_step_1(self):
        rc, out, add, _ = self.run_([kext("Lilu.kext"), kext("AMFIPass.kext", False)], ("Lilu.kext", "AMFIPass.kext"))
        self.assertEqual(rc, 0, out)
        self.assertIn("turn AMFIPass.kext on", out)

    def test_negative_control_identical_nmtrust_on_changes_nothing(self):
        rc, out, add, _ = self.run_([kext("Lilu.kext"), kext("NMTrust.kext"), kext("AMFIPass.kext")], ("Lilu.kext", "AMFIPass.kext"), installed=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("NEEDTRUST 0", out)
        self.assertNotIn("CHANGE", out)

    def test_with_code_signing_on_a_driver_update_leaves_amfipass_off(self):
        rc, out, add, _ = self.run_([kext("Lilu.kext"), kext("NMTrust.kext"), kext("AMFIPass.kext", False)], ("Lilu.kext", "AMFIPass.kext"),
                                    installed=True, pre='CSON=1; CSREC="$(dirname "$C")/codesign"; echo AMFIPASS=off > "$CSREC"\n')
        self.assertEqual(rc, 0, out)
        self.assertNotIn("AMFIPass", out)
        self.assertIn(("AMFIPass.kext", False), add)

    def test_a_package_without_nmtrust_adds_nothing(self):
        rc, out, add, _ = self.run_([kext("Lilu.kext"), kext("AMFIPass.kext")], ("Lilu.kext", "AMFIPass.kext"), trust=0)
        self.assertEqual(rc, 0, out)
        self.assertNotIn(("NMTrust.kext", True), add)


class NoSettingMoves(unittest.TestCase):
    def test_step_1_leaves_boot_arguments_and_sip_as_3_2(self):
        # the install path's own lines: the three arguments are still in WANT_ARGS and SIP is still 0x0A43
        self.assertEqual(S.count('WANT_ARGS="nvfb=1 nvaccel=1 nvfbheads=4 -nvkmsnosmooth amfi_get_out_of_my_way=0x1 amfi=0x80 ipc_control_port_options=0"'), 1)
        self.assertEqual(S.count("SIP_BITS=$((0x0A43))"), 1)
        self.assertNotIn("0x0201", S)
        self.assertEqual(S.count("for k in Lilu.kext AMFIPass.kext; do"), 3)   # the driver's step, the kit's fetch and the kit's entries


if __name__ == "__main__":
    unittest.main()
