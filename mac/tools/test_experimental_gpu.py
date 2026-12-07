#!/usr/bin/env python3
"""setup --experimental knows the five experimental GPU drivers p1401/own_gpu.py places in the EFI: each id maps to its
kext(s), needs Lilu, has its first-test boot argument where the driver needs one, is in every loop of the section, and is
a checkbox in the panel. The mapping functions are run by bash exactly as setup.sh defines them."""
import pathlib
import re
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parents[1]
sh = (root / 'Resources/nullmoth-setup.sh').read_text()
html = (root / 'Resources/index.html').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += 0 if ok else 1


WANT = {   # id -> (kexts, boot arguments)
    'navi2x': ('Navi2xEnabler', ''),
    'rdna2i': ('RDNA2iGPU', '-nmrdna2igpu'),      # r2i.cpp: the kext stays inactive without it
    'vegaapu': ('NMVegaAPU', '-nmvegaapu'),       # LiluHooks.cpp: the router stays off without it
    'rdna3': ('AMDRadeonRDNA3', 'rdna3-bringup=1'),
    'rkl': ('WhateverXe AppleIntelTGLCompat', '-wex-rkl-readout'),
}
defs = []
for fn in ('xargs_of', 'xkext_of', 'xneeds_of'):
    m = re.search(r'^  ' + fn + r'\(\) \{.*?esac; \}$', sh, re.S | re.M)
    check(f'setup.sh defines {fn}', m is not None)
    if m:
        defs.append(m.group(0))
script = '\n'.join(defs) + '\nfor id in "$@"; do printf "%s|%s|%s|%s\\n" "$id" "$(xkext_of $id)" "$(xargs_of $id)" "$(xneeds_of $id)"; done\n'
out = subprocess.run(['/bin/bash', '-c', script, 'x', *WANT, 'nosuch'], capture_output=True, text=True, timeout=30).stdout
got = {line.split('|')[0]: line.split('|')[1:] for line in out.strip().splitlines()}
for i, (kexts, args) in WANT.items():
    check(f'{i}: kexts {kexts!r}, boot arguments {args!r}, needs Lilu', got.get(i) == [kexts, args, 'Lilu'], got.get(i))
check('negative: an unknown id maps to nothing', got.get('nosuch') == ['', '', ''], got.get('nosuch'))
# the loops over EFI drivers, boot arguments and the record (the knob-file loop lists environment features only)
sec = sh[sh.index('if [ -n "${EXPER:-}" ]'):]
loops = [l for l in re.findall(r'for id in ([a-z0-9 ]+); do', sec[:sec.index('\nfi\n')]) if 'hda' in l.split()]
check('the section has its three driver id loops', len(loops) == 3, loops)
for i in WANT:
    check(f'{i} is in every driver id loop of the section', all(i in l.split() for l in loops), loops)
    check(f'{i} is a checkbox in the panel', f'data-id="{i}"' in html)
swift = (root / 'Sources/Experimental.swift').read_text()
for i in WANT:
    check(f'{i} is in the app\'s list of accepted ids (Experimental.swift)', f'"{i}"' in swift)
own = (root.parent / 'p1401/own_gpu.py').read_text()
for kexts, _ in WANT.values():
    for k in kexts.split():
        check(f'{k} is a kext own_gpu.py places', f'"{k}"' in own)
# The EFI-driver loop itself, on a fake config: an enabled WhateverXe (every Tiger/Alder/Raptor Lake Mac has it for its
# Intel Xe graphics) must stay enabled when another feature is applied, and a driver this setup switched on goes off again.
import os, plistlib, tempfile
loop = sec[sec.index('  # what was switched on here before'):sec.index('  XNEWADDED=""')]
helpers = '\n'.join(defs) + '\n' + '\n'.join(re.search(r'^  ' + fn + r'\(\) \{.*$', sh, re.M).group(0) for fn in ('xcount', 'xidx', 'xon'))
def run_loop(want, had, kexts, src=None):
    with tempfile.TemporaryDirectory() as d:
        c = os.path.join(d, 'config.plist')
        with open(c, 'wb') as fh:
            plistlib.dump({'Kernel': {'Add': [{'BundlePath': k + '.kext', 'Enabled': on} for k, on in kexts]}}, fh)
        open(os.path.join(d, 'rec'), 'w').write(''.join(f'ON={i}\n' for i in had))
        script = (f'C="{c}"; BKC="{c}.bak"; cp "$C" "$BKC"; XREC="{d}/rec"; XKD="{d}/Kexts"; XSRC="{d}/src"; XWANT=",{",".join(want)},"\n'
                  'stop() { echo "STOP $*"; exit 3; }\n' + helpers + '\n' + (src or loop))
        r = subprocess.run(['/bin/bash', '-c', script], capture_output=True, text=True, timeout=60)
        with open(c, 'rb') as fh:
            return r, {k['BundlePath'][:-5]: k['Enabled'] for k in plistlib.load(fh)['Kernel']['Add']}
r, st = run_loop(['kbl'], [], [('Lilu', True), ('VirtualSMC', True), ('WhateverXe', True), ('NMKbdBacklight', False)])
check('applying another feature leaves an enabled WhateverXe on', r.returncode == 0 and st.get('WhateverXe') is True and st.get('NMKbdBacklight') is True, r.stdout + r.stderr + str(st))
r, st = run_loop([], ['rkl'], [('Lilu', True), ('WhateverXe', True), ('AppleIntelTGLCompat', True)])
check('a driver this setup switched on is switched off again', r.returncode == 0 and st == {'Lilu': True, 'WhateverXe': False, 'AppleIntelTGLCompat': False}, r.stdout + r.stderr + str(st))
mut = loop.replace('*) case "$XHAD" in *,$id,*) if', '*) case ",$id," in *,$id,*) if')
r, st = run_loop(['kbl'], [], [('Lilu', True), ('VirtualSMC', True), ('WhateverXe', True), ('NMKbdBacklight', False)], src=mut)
check('mutant: switching off by name alone takes WhateverXe away (the arm above catches it)', st.get('WhateverXe') is False, str(st))
sys.exit(1 if fails else 0)
