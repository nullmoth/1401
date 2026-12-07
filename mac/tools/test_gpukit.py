#!/usr/bin/env python3
"""setup --gpukit (the older-card kits): the app, its page and setup agree on the four kits; the kit package is pinned by
SHA-256 and size; setup runs each kit's own build and installer by their real names; the Swift classifier sends each card
to the kit whose installer accepts it. Set GPU_KITS_TGZ=<built NullMoth GPU kits tar.gz> to check the pin against it and
that every script setup calls is inside."""
import hashlib
import os
import pathlib
import re
import subprocess
import sys
import tarfile

root = pathlib.Path(__file__).resolve().parents[1]
sh = (root / 'Resources/nullmoth-setup.sh').read_text()
swift = ''.join(f.read_text() for f in sorted((root / 'Sources').glob('*.swift')))
js = (root / 'Resources/app.js').read_text()
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += 0 if ok else 1


KITS = ['amdgcn', 'kepler', 'legacyrm', 'inteligpu']
blk = sh[sh.index('if [ -n "${GPUKIT:-}" ]; then'):]
blk = blk[:blk.index('\nfi\n')]
check('setup parses --gpukit', '--gpukit) GPUKIT=$2; shift;;' in sh)
check('setup accepts exactly the four kits', 'case "$GK" in amdgcn|kepler|legacyrm|inteligpu) ;;' in blk)
check('the app accepts exactly the four kits', '["amdgcn", "kepler", "legacyrm", "inteligpu"].contains(kit)' in swift)
check('the page names each kit', all(f'{k}:' in js for k in KITS))
pin = dict(re.findall(r'^  (GKURL|GKSHA|GKSIZE)=(\S+)$', blk, re.M))
check('the kit package is pinned: mirror URL named by its SHA-256, and a size',
      re.fullmatch(r'[0-9a-f]{64}', pin.get('GKSHA', '')) is not None and pin.get('GKURL', '').endswith('/mirror/' + pin.get('GKSHA', '-'))
      and pin.get('GKSIZE', '').isdigit(), pin)
check('setup checks size and SHA-256 before unpacking', blk.index('$GKSHA') < blk.index('tar -xzf'))
check('setup gives the kit build a pinned Python (no Command Line Tools): size and SHA-256 checked, before the build',
      'GKPY_SHA=' in blk and blk.index('$GKPY_SHA') < blk.index('export KIT_PY=') < blk.index('$GKB" --dest'))
# the kit lets its own drivers load: SIP and AMFI set in the OpenCore config, recorded, undone by "off" (run for real)
import plistlib, tempfile
def fn(name, src):
    m = re.search(r'^\s*' + name + r'\(\) \{.*?^\s*\}$', src, re.S | re.M) or re.search(r'^\s*' + name + r'\(\) \{[^\n]*\}$', src, re.M)
    return m.group(0) if m else ''
helpers = '\n'.join(fn(n, sh) for n in ('has', 'get', 'csr_of', 'csr_data')) + '\n' + fn('gk_efi_on', blk) + '\n' + fn('gk_efi_off', blk)
check('setup defines gk_efi_on / gk_efi_off and the config helpers', all(x in helpers for x in ('gk_efi_on()', 'gk_efi_off()', 'csr_of()', 'get()')))
check('"on" sets the EFI before the build and the installer, "off" undoes it before it ends',
      0 < blk.find('  gk_efi_on\n') < blk.find('/bin/bash "$GKD/kits/package/$GK/$GKB"') < blk.find('/bin/bash "$GKI" "$GKS"') and 0 < blk.find('    gk_efi_off\n') < blk.find('the $GK drivers were removed'))
B = '7C436110-AB2A-4BBB-A880-FE41995C9F82'
def run(cfg, *acts):
    with tempfile.TemporaryDirectory() as d:
        c = os.path.join(d, 'config.plist'); plistlib.dump(cfg, open(c, 'wb'))
        # the kexts OpenCore must load are fetched before the build (not part of gk_efi_on): the test places them
        for k in ('Lilu', 'AMFIPass'):
            os.makedirs(os.path.join(d, 'Kexts', k + '.kext', 'Contents'))
        script = ('B=' + B + '; C="$1"; GK=kepler; GKR="$2/rec"; GKK="$2/Kexts"; KT="$2/kt"; stop() { echo "STOP $*"; exit 1; }; ro_why() { :; }\n'
                  + 'AMFI_ARGS="amfi_get_out_of_my_way=0x1 amfi=0x80 ipc_control_port_options=0"\n' + helpers + '\n'
                  + '\n'.join(acts) + '\n')
        r = subprocess.run(['/bin/bash', '-c', script, 'x', c, d], capture_output=True, text=True, timeout=60)
        return r, plistlib.load(open(c, 'rb')), os.path.exists(os.path.join(d, 'rec')) or os.path.exists(os.path.join(d, 'rec.pending'))
def nv(cfg): return cfg['NVRAM']['Add'][B]
base = lambda csr, args, amfipass=False: {'NVRAM': {'Add': {B: {'csr-active-config': bytes.fromhex(csr), 'boot-args': args}}},
                                          'Kernel': {'Add': [{'BundlePath': 'AMFIPass.kext', 'Comment': '', 'Enabled': amfipass}]}}
r, c, rec = run(base('00000000', '-v keepme'), 'gk_efi_on')
kx = lambda cfg: [(k['BundlePath'], k['Enabled']) for k in cfg['Kernel']['Add']]
check('SIP on -> 0xA03, the three AMFI arguments added, the rest kept, recorded', r.returncode == 0 and nv(c)['csr-active-config'] == bytes.fromhex('030a0000')
      and nv(c)['boot-args'].split() == ['-v', 'keepme'] + ['amfi_get_out_of_my_way=0x1', 'amfi=0x80', 'ipc_control_port_options=0'] and rec, (r.stdout + r.stderr)[-200:] + str(nv(c)))
check('Lilu goes first and AMFIPass is switched on (both are needed with the arguments)',
      kx(c) == [('Lilu.kext', True), ('AMFIPass.kext', True)], str(kx(c)))
r, c, rec = run(base('00000000', '-v keepme'), 'gk_efi_on', 'gk_efi_off')
check('"off" puts SIP and boot-args back exactly', r.returncode == 0 and nv(c)['csr-active-config'] == bytes(4) and nv(c)['boot-args'] == '-v keepme' and not rec, str(nv(c)))
r, c, rec = run(base('030a0000', '-v', amfipass=True), 'gk_efi_on')
check('AMFIPass on without the arguments is not enough (measured 12-07): the arguments are still added',
      r.returncode == 0 and nv(c)['boot-args'].split() == ['-v'] + ['amfi_get_out_of_my_way=0x1', 'amfi=0x80', 'ipc_control_port_options=0'], str(nv(c)))
full = base('030a0000', '-v amfi_get_out_of_my_way=0x1 amfi=0x80 ipc_control_port_options=0', amfipass=True)
full['Kernel']['Add'].insert(0, {'BundlePath': 'Lilu.kext', 'Comment': '', 'Enabled': True})
r, c, rec = run(full, 'gk_efi_on')
check('negative: everything already there -> nothing changes', r.returncode == 0 and 'CHANGE' not in r.stdout
      and nv(c)['boot-args'] == '-v amfi_get_out_of_my_way=0x1 amfi=0x80 ipc_control_port_options=0' and kx(c) == [('Lilu.kext', True), ('AMFIPass.kext', True)], r.stdout + str(nv(c)))
r, c, rec = run(full, 'gk_efi_on', 'gk_efi_off')
check('"off" leaves arguments the kit did not add', nv(c)['boot-args'] == '-v amfi_get_out_of_my_way=0x1 amfi=0x80 ipc_control_port_options=0', str(nv(c)))
r, c, rec = run(base('00000000', '-v'), 'gk_efi_on', "plutil -replace NVRAM.Add.$B.csr-active-config -data AAAAAA== \"$C\"", 'gk_efi_off')
check('"off" leaves SIP alone when something else changed it since', nv(c)['csr-active-config'] == bytes(4) and r.returncode == 0, str(nv(c)))
builds = dict(re.findall(r'(amdgcn|kepler|legacyrm|inteligpu)\) GKB=([a-z_]+\.sh);;', blk))
check('setup knows each kit\'s build script', sorted(builds) == sorted(KITS), builds)

# the Swift classifier, run as written: one card per kit, plus cards no kit is for
cls = re.search(r'static func gpuKit\(vendor: String, device: String\) -> String \{.*?\n    \}\n', swift, re.S)
ids = re.search(r'static let intelLegacyIds: Set<String> = \[.*?\]', swift, re.S)
check('the app has the classifier and the Intel id list', cls is not None and ids is not None)
if cls and ids:
    prog = ('func gpuKit(vendor: String, device: String) -> String {' + cls.group(0).split('{', 1)[1] + '\n'
            + ids.group(0).replace('static let', 'let') + '\n'
            + 'for (v, d) in [("1002","6798"),("1002","67B1"),("1002","7300"),("10DE","1184"),("10DE","1001"),("10DE","1C82"),'
              '("10DE","1B80"),("8086","0166"),("8086","0412"),("8086","1616"),("1002","67DF"),("1002","73BF"),("10DE","2684"),'
              '("8086","9A49"),("8086","0102")] { print(v + "-" + d + "=" + gpuKit(vendor: v, device: d)) }\n').replace('intelLegacyIds', 'intelLegacyIds')
    f = pathlib.Path(os.environ.get('TMPDIR', '/tmp')) / 'gpukit_cls.swift'
    f.write_text(prog)
    r = subprocess.run(['xcrun', 'swift', str(f)], capture_output=True, text=True, timeout=300)
    got = dict(l.split('=') for l in r.stdout.split() if '=' in l)
    want = {'1002-6798': 'amdgcn', '1002-67B1': 'amdgcn', '1002-7300': 'amdgcn', '10DE-1184': 'kepler', '10DE-1001': 'kepler',
            '10DE-1C82': 'legacyrm', '10DE-1B80': 'legacyrm', '8086-0166': 'inteligpu', '8086-0412': 'inteligpu',
            '8086-1616': 'inteligpu', '1002-67DF': '', '1002-73BF': '', '10DE-2684': '', '8086-9A49': '', '8086-0102': ''}
    for k, v in want.items():
        check(f'{k} -> {v or "no kit"}', got.get(k) == v, got.get(k, r.stderr[-200:]))

tgz = os.environ.get('GPU_KITS_TGZ')
if tgz:
    data = pathlib.Path(tgz).read_bytes()
    check('the pin matches the built kit package', (hashlib.sha256(data).hexdigest(), str(len(data))) == (pin.get('GKSHA'), pin.get('GKSIZE')))
    names = set(tarfile.open(tgz).getnames())
    for k, b in builds.items():
        check(f'the package has {k}\'s build and installer', {f'package/{k}/{b}', f'package/{k}/install-{k}.sh'} <= names)
    check('the package has the Maxwell / Pascal bridge', 'package/legacyrm/NVRMLegacy.kext/Contents/MacOS/NVRMLegacy' in names)
r, c, rec = run(base('00000000', '-v keepme'), 'gk_efi_on', 'gk_efi_on', 'gk_efi_off')
check('a second "on" keeps the first run\'s record: "off" still puts everything back', r.returncode == 0
      and nv(c)['csr-active-config'] == bytes(4) and nv(c)['boot-args'] == '-v keepme' and not rec, str(nv(c)))
check('the EFI step and the SIP restart come before the build (a Mac with SIP on is told to restart first)',
      0 < blk.find('  gk_efi_on\n') < blk.find("Filesystem Protections: enabled") < blk.find('step "Building the $GK drivers'))
check('the record is the app\'s "kit is on" file only after the installer ran',
      blk.find('mv -f "$GKR.pending" "$GKR"') > blk.find('/bin/bash "$GKI" "$GKS"') > 0)
sys.exit(1 if fails else 0)
