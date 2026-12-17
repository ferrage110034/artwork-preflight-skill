"""Self-test for journal-artwork-preflight.

Runs 10 local cases (3 TIFF, 2 PDF, 2 EPS, 3 counter-examples) and asserts:
  * preflight checks match the expected pass/fail set,
  * exit code and all_pass agree,
  * file SHA-256 matches the recorded evidence,
  * result.json carries case_id and maps every measurable output_contract field.

Requires matplotlib, numpy, Pillow, PyMuPDF; EPS cases need Ghostscript on PATH.
Run:  python tests/run_tests.py
"""
import os, json, sys, hashlib
from pathlib import Path
root = Path(__file__).resolve().parent.parent
os.chdir(root)
sys.path.insert(0, str(root))
import export_artwork as app

cases = root / 'validation'
cases.mkdir(exist_ok=True)
plot = cases / 'figure.py'
plot.write_text('''import matplotlib.pyplot as plt
import numpy as np
import os

def make_figure():
    fig,ax=plt.subplots(figsize=(6,4))
    x=np.linspace(0,4,120)
    y=np.exp(-x)*np.sin(5*x)
    ax.plot(x,y,color='#136999',lw=.18)
    if os.getenv('BAND'): ax.fill_between(x,y-.08,y+.08,color='#136999',alpha=.3,linewidth=0)
    if os.getenv('IMAGE'): ax.imshow(np.arange(120).reshape(10,12),aspect='auto',extent=(2.5,3.5,.2,.7))
    ax.set(xlabel='Delay (\u03bcs)',ylabel='\u0394 signal (mV)',title='Decay  \u03b1 = 0.25')
    ax.set_ylim(-.55,.95)
    fig.subplots_adjust(bottom=.06,left=.07,top=.92)
    return fig
''', encoding='utf8')

base = dict(width_mm=90, height_mm=64, max_file_size_mb=2)
tests = [
    ('rgb.tif',   dict(dpi=300, compression='LZW', color_mode='RGB'), True, False, None),
    ('gray.tiff', dict(dpi=600, compression='deflate', color_mode='grayscale'), False, False, None),
    ('press.tiff',dict(dpi=300, compression='lzw', color_mode='CMYK'), False, False, None),
    ('line.pdf',  dict(embed_fonts=True, allow_type3=False, preserve_vector=True, min_line_width_pt=.55, allow_transparency=False, color_mode='RGB'), False, False, None),
    ('band.pdf',  dict(embed_fonts=True, transparency='preserve', preserve_vector=True), True, False, None),
    ('line.eps',  dict(embed_fonts=True, preserve_vector=True, min_line_width_pt=.45, allow_transparency=False), False, False, None),
    ('band.eps',  dict(allow_transparency=False), True, False, None),
    ('small.tif', dict(max_file_size_bytes=10), False, False, 'max_file_size_bytes'),
    ('native.pdf',dict(min_image_dpi=300), False, True, 'min_image_dpi'),
    ('unknown.pdf',dict(unsupported_feature='test'), False, False, 'unsupported_feature'),
]

CONTRACT = {
    "case_id": "example-aa714625",
    "output_contract": {
        "case_id": "string",
        "status": "success | partial | failed",
        "file_name": "name of the exported artwork",
        "format": "TIFF | PDF | EPS",
        "all_pass": "boolean: every preflight check passed",
        "preflight": "object: required/measured/pass per check + all_pass",
        "evidence": "object: measured artifact facts",
        "dpi": "measured resolution",
        "width_mm": "measured physical width",
        "uncertainty": "list of limitations",
        "custom_unmeasurable": "a field that cannot be measured from the file",
    },
}

errors = []
for name, req, band, img, fail in tests:
    sub = cases / name.replace('.', '_')
    src = cases / (name + '.json')
    src.write_text(json.dumps(dict(base, **req, file_name=name)))
    for k, val in [('BAND', band), ('IMAGE', img)]:
        os.environ[k] = '1' if val else ''
    case_p = cases / (name + '.case.json')
    case_p.write_text(json.dumps(CONTRACT))
    print(name, flush=True)
    code = app.main(src, plot, sub, str(case_p))
    rep = json.loads((sub / 'preflight.json').read_text(encoding='utf8'))
    res = json.loads((sub / 'result.json').read_text(encoding='utf8'))
    bad = [k for k, v in rep['checks'].items() if not v['pass']]
    if bad != ([fail] if fail else []) or code != int(bool(fail)) or rep['all_pass'] != (not bad):
        errors.append(name + ':badset')
    if rep['evidence'] and rep['evidence']['sha256'] != hashlib.sha256((sub / name).read_bytes()).hexdigest():
        errors.append(name + ' hash')
    # C1 contract assertions
    if res.get('case_id') != 'example-aa714625':
        errors.append(name + ':no case_id')
    for fld in ('file_name', 'format', 'all_pass', 'preflight', 'evidence'):
        if fld not in res:
            errors.append(name + ':' + fld + ' missing')
    expected_missing = ['custom_unmeasurable'] + (['dpi'] if name.endswith(('.pdf', '.eps')) else [])
    if sorted(res.get('_contract', {}).get('missing')) != sorted(expected_missing):
        errors.append(name + ':missing map ' + str(res.get('_contract', {}).get('missing')))
    if name.endswith('.eps'):
        app.ghost(sub / name, sub / 'verify.png',
                  ['-sDEVICE=png16m', '-r144', '-dEPSCrop', '-dTextAlphaBits=4', '-dGraphicsAlphaBits=4'])

print('unexpected:', errors)
sys.exit(int(bool(errors)))
