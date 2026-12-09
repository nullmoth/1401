#!/usr/bin/env python3
"""The community-driver panels: the Intel Xe panel and the AMD RDNA 4 panel show only on a Mac whose scan has a GPU they
drive. Before this, nothing ever showed the Xe panel (index.html marks it hidden). Runs the production render()."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1])
node = shutil.which('node')
if not node:
    raise SystemExit('Node.js is required for web view regression tests')
fixture = r'''
const fs = require('fs'), vm = require('vm');
const elements = new Map();
function element(id) {
  if (!elements.has(id)) elements.set(id, {textContent:'', innerHTML:'', disabled:false, hidden:false, value:'auto',
    options:[], dataset:{}, classList:{toggle(){}}, insertAdjacentHTML(_w, t){this.innerHTML += t;}, querySelectorAll(){return [];},
    closest(){ return element(id + '#p'); }});
  return elements.get(id);
}
const context = {document:{getElementById:element, querySelectorAll(){return [];}},
  window:{webkit:{messageHandlers:{nm:{postMessage(){}}}}}, setTimeout};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), context);
const out = {};
const base = {version:'3.3', kexts:0, metal:[], files:false, major:26, macos:'26.7.1', arch:'x86_64', translated:false,
  opencore:'1.0.8', packages:[], hwModel:'MacPro7,1', gpuHiding:[], hiddenNvidia:[]};
for (const [name, gpus, major, extra] of [
    ['rdna4', [{name:'AMD Radeon RX 9070 XT', vendor:'1002', device:'7550', rdna4:true, xe:false, supported:false}]],
    ['xe', [{name:'Intel Iris Xe', vendor:'8086', device:'9A49', xe:true, rdna4:false, supported:false}]],
    ['nvidia', [{name:'RTX 5060', vendor:'10DE', device:'2D05', supported:true, tested:true}]],
    ['navi22', [{name:'AMD Radeon RX 6700 XT', vendor:'1002', device:'73DF', supported:false}]],
    ['rkl', [{name:'Intel UHD 750', vendor:'8086', device:'4C8A', xe:false, supported:false}]],
    ['gcn26', [{name:'AMD Radeon R9 280X', vendor:'1002', device:'6798', gpukit:'amdgcn', supported:false}]],
    ['kepler15', [{name:'NVIDIA GTX 770', vendor:'10DE', device:'1184', gpukit:'kepler', supported:false}], 15],
    ['gcnoclp', [{name:'AMD FirePro D300', vendor:'1002', device:'6810', gpukit:'amdgcn', supported:false}], 26, {metal:['AMD FirePro D300', 'AMD FirePro D300']}],
    ['gcnoclpnv', [{name:'AMD FirePro D300', vendor:'1002', device:'6810', gpukit:'amdgcn', supported:false}], 26, {metal:['NVIDIA GeForce RTX 5060']}],
    ['gcnkiton', [{name:'AMD Radeon R9 280X', vendor:'1002', device:'6798', gpukit:'amdgcn', supported:false}], 26, {metal:['AMD Radeon R9 280X'], gpukitsOn:['amdgcn']}],
    ['rplnone', [{name:'Intel UHD 770', vendor:'8086', device:'A780', xe:true, supported:false}], 0, {xeLoaded:''}],
    ['rplold', [{name:'Intel UHD 770', vendor:'8086', device:'A780', xe:true, supported:false}], 0, {xeLoaded:'0.6.1'}],
    ['rplnopkg', [{name:'Intel UHD 770', vendor:'8086', device:'A780', xe:true, supported:false}], 0, {xeLoaded:'0.8.7', xePkg:false}],
    ['rplmetal', [{name:'Intel UHD 770', vendor:'8086', device:'A780', xe:true, supported:false}], 0, {xeLoaded:'0.8.7', xePkg:true, metal:['Intel(R) UHD Graphics 770']}],
    ['rplrtx', [{name:'Intel UHD 770', vendor:'8086', device:'A780', xe:true}, {name:'RTX 4070', vendor:'10DE', device:'2786', supported:true}], 0, {xeLoaded:''}]]) {
  elements.clear();
  try { context.render(Object.assign({}, base, {gpus}, major ? {major} : {}, extra || {})); } catch (e) { out[name + '_error'] = String(e); }
  out[name] = {xe: element('xecard').hidden, rdna4: element('rdna4card').hidden,
    xb: element('xebanner').hidden, xbt: element('xebannertext').textContent,
    gk: element('gpukitcard').hidden, gkname: element('gkname').textContent,
    exp: Object.fromEntries(['navi2x','rdna2i','vegaapu','rdna3','rkl'].map((i) => [i, element('exp-' + i + '#p').hidden]))};
}
console.log(JSON.stringify(out));
'''
fails = 0


def check(name, ok, detail=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name + (f' ({detail})' if detail else ''))
    fails += 0 if ok else 1


with tempfile.TemporaryDirectory() as d:
    f = pathlib.Path(d) / 'fixture.js'
    f.write_text(fixture)
    r = subprocess.run([node, str(f), str(root / 'Resources/app.js')], capture_output=True, text=True, timeout=60)
    if r.returncode:
        print('FAIL the fixture ran (' + r.stderr.strip()[-400:] + ')')
        sys.exit(1)
    out = json.loads(r.stdout.strip().splitlines()[-1])

check('an RX 9070 shows the RDNA 4 panel', out['rdna4']['rdna4'] is False, out['rdna4'])
check('... and not the Xe panel', out['rdna4']['xe'] is True)
check('an Intel Xe GPU shows the Xe panel', out['xe']['xe'] is False, out['xe'])
check('... and not the RDNA 4 panel', out['xe']['rdna4'] is True)
check('control: an NVIDIA-only Mac shows neither', out['nvidia']['xe'] is True and out['nvidia']['rdna4'] is True, out['nvidia'])
check('an RX 6700 XT shows only the Navi 22/24 experimental driver',
      out['navi22']['exp'] == {'navi2x': False, 'rdna2i': True, 'vegaapu': True, 'rdna3': True, 'rkl': True}, out['navi22'])
check('a Rocket Lake iGPU shows only the Rocket Lake experimental driver',
      out['rkl']['exp'] == {'navi2x': True, 'rdna2i': True, 'vegaapu': True, 'rdna3': True, 'rkl': False}, out['rkl'])
check('control: an NVIDIA-only Mac shows no experimental GPU driver', all(out['nvidia']['exp'].values()), out['nvidia'])
check('a GCN card on macOS 26 offers its older-card kit', out['gcn26']['gk'] is False and 'AMD GCN 1-3' in out['gcn26']['gkname'], out['gcn26'])
check('a Kepler card on macOS 15 is not offered the Kepler kit (it is for macOS 26)', out['kepler15']['gk'] is True, out['kepler15'])
check('control: an RTX card is offered no older-card kit', out['nvidia']['gk'] is True, out['nvidia'])
check('a card OpenCore Legacy Patcher already drives (its own Metal device, e.g. a Mac Pro D300) is offered no kit',
      out['gcnoclp']['gk'] is True, out['gcnoclp'])
check('  only a Metal device of the card\'s own make counts (an NVIDIA one does not hide the AMD kit)', out['gcnoclpnv']['gk'] is False, out['gcnoclpnv'])
check('  the kit\'s own card stays when the kit is what gives the Metal device (so it can be turned off)', out['gcnkiton']['gk'] is False, out['gcnkiton'])
check('an iGPU-only Xe Mac without WhateverXe is told to turn it on', out['rplnone']['xb'] is False and 'Turn on Intel Xe' in out['rplnone']['xbt'], out['rplnone'])
check('... with an old WhateverXe it is told the update comes first', out['rplold']['xb'] is False and '0.6.1' in out['rplold']['xbt'] and 'updates WhateverXe' in out['rplold']['xbt'], out['rplold'])
check('... with 0.8.7 but no graphics package it is told to install the package', out['rplnopkg']['xb'] is False and 'graphics package' in out['rplnopkg']['xbt'], out['rplnopkg'])
check('control: Metal already on the Intel GPU, no banner', out['rplmetal']['xb'] is True, out['rplmetal'])
check('control: an Xe iGPU beside an NVIDIA card gets no banner', out['rplrtx']['xb'] is True, out['rplrtx'])
check('no render threw', not any(k.endswith('_error') for k in out), [k for k in out if k.endswith('_error')])
import re as _re
_xe = _re.search(r'static let xeIds: Set<String> = \[([^\]]*)\]', ''.join(f.read_text() for f in sorted((root / 'Sources').glob('*.swift'))))
check("the Xe panel's ids hold no Rocket Lake id (its WhateverXe would replace NullMoth's Rocket Lake port)",
      _xe is not None and not _re.search(r'"4C[89][0-9A-F]"', _xe.group(1)), 'xeIds not found' if _xe is None else '')
check('index.html has both panels', all(('id="%s"' % i) in (root / 'Resources/index.html').read_text() for i in ('xecard', 'rdna4card')))
print(f'{fails} failed')
sys.exit(1 if fails else 0)
