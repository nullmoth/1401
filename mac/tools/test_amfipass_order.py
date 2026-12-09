#!/usr/bin/env python3
"""setup moves an AMFIPass.kext listed before Lilu.kext to straight after it (a Lilu plugin listed first never loads),
instead of stopping and asking the user to edit the config. Run by bash exactly as setup.sh defines it."""
import os
import pathlib
import plistlib
import subprocess
import sys
import tempfile

sh = (pathlib.Path(__file__).resolve().parents[1] / 'Resources/nullmoth-setup.sh').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += not ok


funcs = '\n'.join(l for l in sh.splitlines() if l.startswith(('get() ', 'kpos() ')))
detect = sh[sh.index('lp=$(kpos Lilu.kext); ap=$(kpos AMFIPass.kext)'):sh.index('NEEDAMFIPASS=')]
move = sh[sh.index('  if [ $AMFIMOVE = 1 ]; then'):]
move = move[:move.index('\n    fi\n  fi\n') + 12]


def run(order):
    with tempfile.TemporaryDirectory() as d:
        c = os.path.join(d, 'config.plist')
        with open(c, 'wb') as fh:
            plistlib.dump({'Kernel': {'Add': [{'BundlePath': k, 'Enabled': True} for k in order]}}, fh)
        r = subprocess.run(['/bin/bash', '-c', f'C="{c}"; fail=0\n{funcs}\n{detect}\n{move}\necho fail=$fail'],
                           capture_output=True, text=True, timeout=60)
        with open(c, 'rb') as fh:
            return r, [k['BundlePath'] for k in plistlib.load(fh)['Kernel']['Add']]


r, got = run(['AMFIPass.kext', 'VirtualSMC.kext', 'Lilu.kext', 'WhateverGreen.kext'])
check('AMFIPass before Lilu is moved to straight after Lilu', got == ['VirtualSMC.kext', 'Lilu.kext', 'AMFIPass.kext', 'WhateverGreen.kext']
      and 'move AMFIPass.kext below Lilu.kext' in r.stdout and 'fail=0' in r.stdout, r.stdout + r.stderr + str(got))
r, got = run(['Lilu.kext', 'AMFIPass.kext'])
check('negative: an order that is already right is left alone and announces nothing', got == ['Lilu.kext', 'AMFIPass.kext'] and 'CHANGE' not in r.stdout, r.stdout + str(got))
check('setup no longer stops on this order', 'move it below Lilu in the config' not in sh)
sys.exit(1 if fails else 0)
