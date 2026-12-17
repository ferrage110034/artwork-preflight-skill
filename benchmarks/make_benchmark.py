"""Benchmark: baseline `savefig` vs this Skill on the same artwork.

Reproducible comparison for the 'gain verifiability' evidence. It is a local,
self-contained check — NOT a hidden-case or platform score.

For one synthetic figure it records, per approach, the checkpoints that a
reviewer cares about:
  * is the physical size set to the spec (not the source figsize)?
  * is dpi / colour / compression actually read back from the file?
  * is there a per-check preflight with required/measured/pass?
  * is result.json filled per output_contract with case_id?

Run:  python benchmarks/make_benchmark.py
Writes benchmarks/benchmark.json and prints a summary.
"""
import json
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
os.chdir(root)
sys.path.insert(0, str(root))

REQ = {
    "case_id": "bench-artwork",
    "file_name": "bench.tiff",
    "format": "TIFF",
    "width_mm": 90,
    "height_mm": 64,
    "dpi": 300,
    "color_mode": "RGB",
    "compression": "lzw",
    "max_file_size_mb": 2,
    "output_contract": {
        "case_id": "string",
        "status": "success | partial | failed",
        "file_name": "string",
        "format": "string",
        "all_pass": "boolean",
        "preflight": "object",
        "dpi": "measured dpi",
        "width_mm": "measured width",
    },
}

PLOT = '''import matplotlib.pyplot as plt
import numpy as np
def make_figure():
    fig,ax=plt.subplots(figsize=(6,4))
    x=np.linspace(0,4,120); y=np.exp(-x)*np.sin(5*x)
    ax.plot(x,y,color='#136999',lw=.5)
    ax.set(xlabel='x',ylabel='y',title='bench')
    return fig
'''


def baseline(outdir):
    """基础做法：直接 savefig，不设定物理尺寸、不回读、不产 preflight、不按契约。"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import runpy
    work = Path(outdir); work.mkdir(parents=True, exist_ok=True)
    plot = work / 'plot.py'; plot.write_text(PLOT, encoding='utf8')
    fig = runpy.run_path(str(plot))['make_figure']()
    f = work / 'bench.tiff'
    fig.savefig(f, dpi=300, format='TIFF')  # raw; keeps source figsize (6x4in)
    sys.path.insert(0, str(root))
    from inspect_art import inspect
    det = inspect(f, 'TIFF')
    # What the baseline *fails* to do:
    return {
        "approach": "baseline: raw plt.savefig",
        "sets_physical_size_from_spec": abs(det['width_mm'] - 90) <= 0.5,  # 6in=152mm -> False
        "reads_back_dpi": False,           # not done by baseline
        "reads_back_color": False,
        "reads_back_compression": False,
        "has_preflight": False,
        "result_follows_contract": False,
        "measured_width_mm": round(det['width_mm'], 2),
        "measured_dpi": det['dpi_x'],
        "measured_color": det['color_mode'],
        "measured_compression": det['compression'],
    }


def skill(outdir):
    """本 Skill：设定物理尺寸、回读实测、产 preflight、按契约填 result。"""
    import export_artwork as app
    work = Path(outdir); work.mkdir(parents=True, exist_ok=True)
    req = work / 'req.json'; req.write_text(json.dumps(REQ))
    plot = work / 'plot.py'; plot.write_text(PLOT, encoding='utf8')
    app.main(req, plot, work, str(req))  # req embeds output_contract+case_id
    rep = json.loads((work / 'preflight.json').read_text(encoding='utf8'))
    res = json.loads((work / 'result.json').read_text(encoding='utf8'))
    det = rep['evidence']
    return {
        "approach": "this skill",
        "sets_physical_size_from_spec": abs(det['width_mm'] - 90) <= 0.5,
        "reads_back_dpi": rep['checks'].get('dpi', {}).get('pass') is not None,
        "reads_back_color": rep['checks'].get('color_mode', {}).get('pass') is not None,
        "reads_back_compression": rep['checks'].get('compression', {}).get('pass') is not None,
        "has_preflight": isinstance(rep.get('checks'), dict) and ('all_pass' in rep),
        "result_follows_contract": (res.get('case_id') == 'bench-artwork'
                                    and all(k in res for k in REQ['output_contract'])),
        "measured_width_mm": round(det['width_mm'], 2),
        "measured_dpi": det['dpi_x'],
        "measured_color": det['color_mode'],
        "measured_compression": det['compression'],
        "preflight_checks": len(rep['checks']),
        "contract_missing": res.get('_contract', {}).get('missing'),
    }


def main():
    bdir = root / 'benchmarks' / '_run'
    try:
        b = baseline(bdir / 'baseline')
        s = skill(bdir / 'skill')
    finally:
        import matplotlib.pyplot as plt
        plt.close('all')
    result = {
        "note": "Local reproducible comparison of the same artwork; not a hidden-case or platform score.",
        "spec": {k: REQ[k] for k in ('width_mm', 'height_mm', 'dpi', 'color_mode', 'compression', 'format')},
        "baseline": b,
        "skill": s,
        "checkpoints_won_by_skill": [
            k for k in ("sets_physical_size_from_spec", "reads_back_dpi", "reads_back_color",
                        "reads_back_compression", "has_preflight", "result_follows_contract")
            if s.get(k) and not b.get(k)
        ],
    }
    (root / 'benchmarks' / 'benchmark.json').write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
