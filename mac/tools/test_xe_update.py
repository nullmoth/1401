#!/usr/bin/env python3
"""setup --xe on with an older WhateverXe loaded updates the kext to the pinned 0.8.7 before it installs the graphics
package made for 0.8.7 (most iGPU-only Xe Macs without Metal ran 0.6 to 0.8.0). The version parse is run by bash exactly as
setup.sh writes it, on kmutil showloaded --list-only lines."""
import pathlib
import re
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parents[1]
sh = (root / 'Resources/nullmoth-setup.sh').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += 0 if ok else 1


m = re.search(r'^\s+XLV=\$\(kmutil showloaded --list-only 2>/dev/null \| (sed .*?)\)$', sh, re.M)
check('setup reads the loaded WhateverXe version', m is not None)
if m:
    for line, want in (
            ('  182 0 0xffffff7f9ab4c000 0x6f000 0x6f000 org.b00t0x.WhateverXe (0.6.1) 1C2D3E4F-0000 <8 7 6 5>', '0.6.1'),
            ('  190 0 0xffffff7f9ab4c000 0x6f000 0x6f000 org.b00t0x.WhateverXe (0.8.7) 1C2D3E4F-0000 <8 7 6 5>', '0.8.7'),
            ('   77 0 0x1 0x1 0x1 as.vit9696.Lilu (1.7.3) ABCD <1>', ''),
            ('   78 0 0x1 0x1 0x1 org.b00t0x.WhateverXeGraphics (1.0) ABCD <1>', '')):
        got = subprocess.run(['/bin/bash', '-c', m.group(1)], input=line + '\n', capture_output=True, text=True).stdout.strip()
        check(f'version of {line.split()[5]} -> {want or "none"}', got == want, got)
xe = sh[sh.index('if [ -n "${XE:-}" ]; then'):]
xe = xe[:xe.index('\nfi\n')]
check('an older loaded WhateverXe is updated before the graphics package goes in',
      0 < xe.find('[ "$XLV" != 0.8.7 ]') < xe.find('installer -pkg "$KT/WhateverXe-Graphics.pkg"'))
check('the update uses the pinned, SHA-checked download', 'fetch_kext WhateverXe.kext "$KX"' in xe[xe.find('[ "$XLV" != 0.8.7 ]'):])
check('the update keeps the old kext and puts it back on failure', 'mv "$XOLD" "$KX/WhateverXe.kext"' in xe)
check('0.8.7 is the version setup pins', 'WhateverXe/releases/download/0.8.7/' in sh)
sys.exit(1 if fails else 0)
