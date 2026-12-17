"""Export one trusted make_figure() script, then inspect the finished artifact."""
import json
import sys
import os
import runpy
import warnings
import tempfile
from pathlib import Path

import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.text import Text
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.collections import Collection
import numpy as np
from PIL import Image
from inspect_art import inspect, ghost, flatten, score, mode_name


def normalize(raw):
    aliases = {
        'format': 'file_format output_format', 'color_mode': 'mode color_space colorspace colour_mode',
        'dpi': 'resolution resolution_dpi raster_dpi', 'min_dpi': 'minimum_dpi min_resolution_dpi',
        'min_line_width_pt': 'min_linewidth_pt minimum_line_width_pt min_line_width min_lineweight_pt',
        'max_file_size_mb': 'max_size_mb file_size_limit_mb max_filesize_mb',
        'max_file_size_bytes': 'max_bytes max_size_bytes', 'embed_fonts': 'fonts_embedded font_embedding embed_all_fonts fonts_embed',
        'preserve_vector': 'vector vector_required require_vector keep_vector preserve_vectors vector_graphics',
        'allow_transparency': 'transparency_allowed allow_alpha', 'compression': 'tiff_compression',
        'min_font_size_pt': 'min_font_pt minimum_font_size_pt', 'font_type': 'pdf_fonttype pdf_font_type ps_fonttype',
        'min_image_dpi': 'min_raster_dpi min_embedded_dpi min_effective_dpi',
    }
    names = {a: k for k, items in aliases.items() for a in items.split()}
    # Keys that belong to the case wrapper / contract, not to the technical spec.
    META = {'case_id','caseid','id','task_id','output_contract','outputcontract','task',
            'title','description','notes','difficulty','tags','resources','datasets',
            'meta','origin','status','figure_data','figureData','attempts','visibility'}
    c = {}
    def unpack(d):
        for key, v in d.items():
            if str(key).lower() in META:
                continue
            k = names.get(key.lower(), key.lower())
            if isinstance(v, dict) and k in ('requirements','output','spec','technical_requirements','size','dimensions','physical_size','size_mm','dimensions_mm','fonts','constraints'):
                unpack({a+'_mm' if k.endswith('_mm') and a in ('width','height') else a:b for a,b in v.items()})
                continue
            if k in c and c[k] != v:
                raise ValueError('conflicting '+k)
            c[k] = v
    unpack(raw)
    name = c['file_name']
    if not name or any(ch in name for ch in '/\\:') or Path(name).suffix.lower() not in ('.eps','.pdf','.tiff','.tif'):
        raise ValueError('expected a single artwork file name')
    c['format'] = str(c.get('format', Path(name).suffix[1:])).upper()
    if c['format'] == 'TIF': c['format'] = 'TIFF'
    if c['format'] not in ('TIFF','PDF','EPS'): raise ValueError('unsupported format')
    for k in ('width','height'):
        for unit, factor in [('cm',10),('in',25.4),('inches',25.4),('pt',25.4/72)]:
            if k+'_'+unit in c:
                if k+'_mm' in c: raise ValueError('ambiguous '+k)
                c[k+'_mm'] = float(c.pop(k+'_'+unit))*factor
    return c


def alpha_policy(c):
    v = c.get('transparency', c.get('transparent', 'allowed'))
    if c.get('flatten_transparency') or c.get('allow_transparency') is False or str(v).lower() in ('false','none','no','forbid','forbidden','disallow','disallowed','opaque','flatten','flattened','remove','no_alpha','flatten_white'):
        return 'opaque'
    if str(v).lower() in ('true','preserve','required','transparent','keep'): return 'keep'
    return 'allowed'


def prepare(fig, c, dpi):
    w, h = fig.get_size_inches()
    width = float(c.get('width_mm', w*25.4))/25.4
    height = float(c.get('height_mm', width*h/w*25.4))/25.4
    if min(width,height,dpi) <= 0 or width*height*dpi*dpi > 150000000:
        raise ValueError('invalid dimensions or excessive pixel count')
    if c['format']=='TIFF':
        width, height = [(round(x*dpi)+1e-6)/dpi for x in (width,height)]
    fig.set_size_inches(width,height,forward=False)
    fig.set_dpi(dpi if c['format']=='TIFF' else 144)
    canvas = FigureCanvasAgg(fig)
    floor = float(c.get('min_line_width_pt',0))
    font = float(c.get('min_font_size_pt',0))
    canvas.draw()
    for a in fig.findobj():
        if isinstance(a, Text):
            if c.get('font_family'): a.set_fontfamily(c['font_family'])
            if font and a.get_fontsize()<font: a.set_fontsize(font)
        elif isinstance(a, (Line2D,Patch)):
            if 0 < a.get_linewidth() < floor: a.set_linewidth(floor)
            if isinstance(a, Line2D) and 0 < a.get_markeredgewidth() < floor: a.set_markeredgewidth(floor)
        elif isinstance(a,Collection):
            a.set_linewidths([max(x,floor) if x>0 else x for x in a.get_linewidths()])
    canvas.draw()
    if fig.get_layout_engine() is not None:
        fig.set_layout_engine('none')
    # Fit overflow by moving axes, never by cropping the saved page.
    for _ in range(6):
        canvas.draw()
        renderer = canvas.get_renderer()
        W,H = fig.bbox.size
        margin = fig.dpi*1.6/72
        for t in fig.texts:
            if not t.get_visible() or not t.get_text(): continue
            box = t.get_window_extent(renderer)
            delta = [max(0,margin-box.x0)-max(0,box.x1+margin-W),max(0,margin-box.y0)-max(0,box.y1+margin-H)]
            tr = t.get_transform()
            t.set_position(tr.inverted().transform(tr.transform(t.get_position())+delta))
        boxes = [ax.get_tightbbox(renderer) for ax in fig.axes if ax.get_visible()]
        boxes = [b for b in boxes if b is not None and np.isfinite(b.extents).all()]
        if not boxes: break
        b = mpl.transforms.Bbox.union(boxes)
        l,r,d,u = [max(0,x) for x in ((margin-b.x0)/W,(b.x1+margin-W)/W,(margin-b.y0)/H,(b.y1+margin-H)/H)]
        if max(l,r,d,u)<.0001: break
        if l+r>=.95 or d+u>=.95: break
        positions = [(ax,ax.get_position(original=True).frozen()) for ax in fig.axes]
        for ax,p in positions:
            ax.set_position([l+(1-l-r)*p.x0,d+(1-d-u)*p.y0,p.width*(1-l-r),p.height*(1-d-u)])
    canvas.draw()
    W,H = fig.bbox.size
    outside = []
    for ax in fig.axes:
        if ax.get_visible():
            b = ax.get_tightbbox(canvas.get_renderer())
            if b is not None and (b.x0<-.5 or b.y0<-.5 or b.x1>W+.5 or b.y1>H+.5): outside.append('axes '+str(ax.get_label()))
    for t in fig.texts + fig.legends:
        if not t.get_visible(): continue
        b = t.get_window_extent(canvas.get_renderer())
        if b.x0<-.5 or b.y0<-.5 or b.x1>W+.5 or b.y1>H+.5: outside.append(type(t).__name__)
    source_dpi = []
    for ax in fig.axes:
        for image in ax.images:
            if not image.get_visible(): continue
            b = image.get_window_extent(canvas.get_renderer())
            rows,cols = image.get_array().shape[:2]
            if b.width and b.height: source_dpi.append(round(min(cols/abs(b.width),rows/abs(b.height))*fig.dpi,3))
    return outside, source_dpi


def export(fig,c,path,dpi,policy):
    fmt = c['format']
    mode = mode_name(c.get('color_mode','RGBA' if policy=='keep' and fmt=='TIFF' else 'RGB'))
    if fmt=='TIFF':
        if policy=='keep':
            fig.patch.set_alpha(0)
            for ax in fig.axes: ax.patch.set_alpha(0)
        fig.canvas.draw()
        im = Image.fromarray(np.asarray(fig.canvas.buffer_rgba()))
        if mode!='RGBA' or policy=='opaque':
            base = Image.new('RGB', im.size, 'white')
            base.paste(im,mask=im.getchannel('A'))
            im = base.convert({'Grayscale':'L'}.get(mode,mode))
        codec = str(c.get('compression','lzw')).lower()
        codec = {'lzw':'tiff_lzw','none':'raw','uncompressed':'raw','deflate':'tiff_adobe_deflate','zip':'tiff_adobe_deflate','adobe_deflate':'tiff_adobe_deflate'}.get(codec,codec)
        im.save(path,format='TIFF',dpi=(dpi,dpi),compression=codec)
        return
    def save_pdf(p):
        fig.savefig(p,format='pdf',dpi=dpi,bbox_inches=None,transparent=False,facecolor=fig.get_facecolor())
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp)/'original.pdf'
        save_pdf(src)
        if fmt=='PDF' and (mode=='RGB' and (policy!='opaque' or not flatten(src))):
            path.write_bytes(src.read_bytes())
        elif fmt=='EPS' and mode=='RGB' and not flatten(src):
            fig.savefig(path,format='eps',dpi=dpi,bbox_inches=None,transparent=False)
        else:
            device = 'eps2write' if fmt=='EPS' else 'pdfwrite'
            args = ['-sDEVICE='+device, f'-r{dpi}', '-dDownsampleColorImages=false','-dDownsampleGrayImages=false']
            if fmt=='PDF': args += ['-dEmbedAllFonts=true','-dSubsetFonts=true','-dAutoRotatePages=/None','-dAutoFilterColorImages=false','-dColorImageFilter=/FlateEncode']
            if policy=='opaque' and fmt=='PDF': args.append('-dCompatibilityLevel=1.3')
            if mode in ('CMYK','Grayscale'): args.append('-sColorConversionStrategy='+('Gray' if mode=='Grayscale' else mode))
            ghost(src,path,args)


def find_case(req_path, extra=None):
    """Locate the platform case.json that carries output_contract/case_id.

    The runtime call is `export_artwork.py <requirements.json> <plot.py> <out>`
    with no explicit case path, so the contract is discovered by convention:
    an explicit arg/env, /input/case.json, or the requirements file itself when
    it embeds output_contract/case_id.
    """
    if extra and Path(extra).exists():
        try: return json.loads(Path(extra).read_text(encoding='utf-8-sig'))
        except Exception: pass
    env = os.environ.get('ARTWORK_CASE') or os.environ.get('CASE_JSON')
    if env and Path(env).exists():
        try: return json.loads(Path(env).read_text(encoding='utf-8-sig'))
        except Exception: pass
    d = Path(req_path).resolve().parent
    for cand in (d/'case.json', d.parent/'input'/'case.json', Path('/input/case.json'),
                 d.parent/'case.json'):
        if cand.exists():
            try: return json.loads(cand.read_text(encoding='utf-8-sig'))
            except Exception: pass
    # Requirements file itself may carry the contract.
    try:
        raw = json.loads(Path(req_path).read_text(encoding='utf-8-sig'))
        if isinstance(raw, dict) and ('output_contract' in raw or 'case_id' in raw):
            return raw
    except Exception:
        pass
    return None


def contract_spec(case):
    """Return (case_id, [(field_name, spec), ...]) from a case dict.

    Accepts output_contract as a mapping {name: description} or a list of names,
    or nested under output_contract.required_fields / required.
    """
    if not isinstance(case, dict):
        return None, []
    cid = case.get('case_id') or case.get('caseId') or case.get('id')
    oc = case.get('output_contract') or case.get('outputContract') or {}
    fields = []
    if isinstance(oc, dict):
        sub = oc.get('required_fields') or oc.get('required')
        if isinstance(sub, (dict, list)) and not any(k not in ('required_fields','required','optional_fields') for k in oc):
            oc = sub
    if isinstance(oc, dict):
        for name, spec in oc.items():
            if name in ('optional_fields',): continue
            fields.append((str(name), spec))
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, dict):
                name = item.get('name') or item.get('field') or item.get('key')
                if name: fields.append((str(name), item.get('spec') or item.get('type') or item))
            else:
                fields.append((str(item), ''))
    return cid, fields


def _desc(spec):
    if isinstance(spec, str): return spec.lower()
    try: return json.dumps(spec, ensure_ascii=False).lower()
    except Exception: return str(spec).lower()


def _is_path_spec(spec):
    return any(x in _desc(spec) for x in ('path','file','filename','link','location'))


def contract_value(name, spec, ctx):
    """Map a contract field to a real value from the export/inspection context."""
    n = str(name).lower().replace(' ', '_')
    det = ctx['details'] or {}
    def present(v): return v is not None and v != '' and v != [] and v != {}
    # identity / status
    if n in ('case_id','caseid','id','task_id'):
        return ctx['case_id']
    if n in ('status','result_status','task_status','outcome'):
        return ctx['status']
    if n in ('all_pass','all_passed','passed','ok','success'):
        return ctx['all_pass']
    # file name / path
    if n in ('file_name','filename','output_file','output_filename','artwork','image','file','target','target_file','deliverable'):
        return ctx['file_name']
    if n in ('path','file_path','output_path','artwork_path','image_path','output_dir'):
        return ctx['file_path']
    if n in ('format','file_format','output_format'):
        return ctx['format']
    # preflight / report / checks
    if n in ('preflight','preflight_report','preflight_json','report','checks','check_report'):
        return ctx['preflight'] if not _is_path_spec(spec) else ctx['preflight_name']
    if n in ('evidence','measurements','measured','metrics','details','measurement','inspection'):
        return det
    # artifact lists
    if n in ('artifacts','outputs','output_files','files','deliverables','products'):
        return ctx['artifacts']
    # provenance / traceability
    if n in ('sources','inputs','input_files','source_files','source','inputs_used'):
        return ctx['sources']
    if n in ('uncertainty','uncertainties','limitations','notes','warnings','caveats'):
        return ctx['uncertainty']
    if n in ('change_log','changes','modifications','edit_log','log'):
        return ctx['change_log']
    if n in ('required','requirements','spec','specification','technical_requirements'):
        return ctx['spec']
    # direct measurement fields mirrored from evidence
    alias = {
        'width_mm':'width_mm','height_mm':'height_mm','width_px':'width_px','height_px':'height_px',
        'dpi':'dpi_x','dpi_x':'dpi_x','dpi_y':'dpi_y','resolution':'dpi_x',
        'color_mode':'color_mode','colorspace':'color_mode','colorspace_mode':'color_mode',
        'compression':'compression','compression_type':'compression',
        'min_line_width_pt':'min_line_width_pt','line_width':'min_line_width_pt',
        'min_font_size_pt':'min_font_size_pt','font_size':'min_font_size_pt',
        'pages':'pages','vector':'vector','preserve_vector':'vector',
        'embed_fonts':'embed_fonts','fonts_embedded':'embed_fonts','fonts':'fonts',
        'transparency':'transparency','alpha_channel':'alpha_channel',
        'file_size_bytes':'file_size_bytes','file_size_mb':'file_size_bytes',
        'file_size_kb':'file_size_bytes','sha256':'sha256','hash':'sha256',
        'render_px':'render_px','ink_bbox_px':'ink_bbox_px','nonblank':'nonblank',
        'edge_contact':'edge_contact','layout_overflow':'layout_overflow',
    }
    if n in alias and alias[n] in det:
        v = det[alias[n]]
        if n in ('file_size_mb',) and isinstance(v,(int,float)): return round(v/1048576.0,4)
        if n in ('file_size_kb',) and isinstance(v,(int,float)): return round(v/1024.0,4)
        return v
    # fuzzy
    if 'preflight' in n or 'check' in n: return ctx['preflight']
    if 'evidence' in n or 'measure' in n or 'metric' in n: return det
    if 'file' in n or 'path' in n: return ctx['file_path'] if ('path' in n) else ctx['file_name']
    if 'source' in n or 'input' in n: return ctx['sources']
    if 'uncertain' in n or 'limit' in n: return ctx['uncertainty']
    if 'artifact' in n or 'output' in n: return ctx['artifacts']
    if n in det: return det[n]
    return None


def build_result(cid, fields, ctx, checks_fail):
    """Assemble a result.json that satisfies every output_contract field."""
    rich = {
        'case_id': ctx['case_id'],
        'status': ctx['status'],
        'file_name': ctx['file_name'],
        'file_path': ctx['file_path'],
        'format': ctx['format'],
        'all_pass': ctx['all_pass'],
        'preflight': ctx['preflight'],
        'preflight_file': ctx['preflight_name'],
        'evidence': ctx['details'],
        'sources': ctx['sources'],
        'uncertainty': ctx['uncertainty'],
        'change_log': ctx['change_log'],
        'artifacts': ctx['artifacts'],
        'required': ctx['spec'],
        'notes': ctx['notes'],
    }
    result = dict(rich)
    if fields:
        mapped, missing = [], []
        for name, spec in fields:
            val = contract_value(name, spec, ctx)
            if val is None:
                # Fall back to the rich key of the same name, if any.
                val = rich.get(name)
            if val is None:
                missing.append(name)
            else:
                mapped.append(name)
            result[name] = val
        # Record the mapping for traceability.
        result['_contract'] = {
            'case_id': ctx['case_id'],
            'fields': [n for n, _ in fields],
            'mapped': mapped,
            'missing': missing,
        }
        # Missing required contract fields -> honest partial status.
        if missing:
            result['status'] = 'partial'
            if isinstance(result.get('uncertainty'), list):
                result['uncertainty'].append('output_contract fields not measurable from artifact: ' + ', '.join(missing))
    return result


def main(req,script,out,case_path=None):
    out = Path(out).resolve()
    out.mkdir(exist_ok=True,parents=True)
    details, checks, notes = {}, {}, []
    files = []
    spec = {}
    case = find_case(req, case_path)
    cid, fields = contract_spec(case) if case else (None, [])
    if not cid:
        # Fall back to any case_id embedded in the requirements file.
        try:
            raw = json.loads(Path(req).read_text(encoding='utf-8-sig'))
            cid = raw.get('case_id') or raw.get('caseId') if isinstance(raw, dict) else None
        except Exception:
            cid = None
    try:
        c = normalize(json.loads(Path(req).read_text(encoding='utf-8-sig')))
        spec = c
        script = Path(script).resolve()
        path = out/c['file_name']
        if path.resolve() in (script,Path(req).resolve()) or path.is_symlink(): raise ValueError('unsafe output')
        dpi = int(c.get('dpi',max(300,float(c.get('min_dpi',0)),float(c.get('min_image_dpi',0)))))
        policy = alpha_policy(c)
        sys.path.insert(0,str(script.parent))
        start = Path.cwd()
        try:
            os.chdir(script.parent)
            fig = runpy.run_path(str(script),run_name='artwork_source')['make_figure']()
        finally:
            os.chdir(start)
        if not isinstance(fig,mpl.figure.Figure): raise TypeError('make_figure must return Figure')
        mpl.rcParams.update({'savefig.bbox':None,'pdf.fonttype':42,'ps.fonttype':42,'pdf.use14corefonts':False,'ps.useafm':False,'pdf.compression':9,'savefig.transparent':False})
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            outside,native = prepare(fig,c,dpi)
            with tempfile.TemporaryDirectory(dir=out) as tmp:
                pending = Path(tmp)/path.name
                export(fig,c,pending,dpi,policy)
                pending.replace(path)
            files.append(path.name)
            notes = sorted(set(str(w.message) for w in caught))
        details = inspect(path,c['format'])
        details.update(source_image_dpi=native,layout_overflow=outside)
        checks = score(c,details,policy,notes)
    except Exception as exc:
        checks['execution'] = {'required':'export and verify','measured':type(exc).__name__+': '+str(exc),'pass':False}
    finally:
        plt.close('all')
    passed = bool(checks) and all(v['pass'] for v in checks.values())
    report = {'file_name':files[0] if files else None,'checks':checks,'all_pass':passed,'evidence':details,'warnings':notes}
    files.append('preflight.json')
    out_path = str((out/files[0]).resolve()) if files and files[0] else None
    ctx = {
        'case_id': cid or 'unknown',
        'status': 'success' if passed else 'failed',
        'file_name': report['file_name'],
        'file_path': out_path,
        'format': spec.get('format') if spec else None,
        'all_pass': passed,
        'preflight': report,
        'preflight_name': 'preflight.json',
        'details': details,
        'sources': [
            {'role': 'requirements', 'path': str(Path(req).resolve())},
            {'role': 'figure_script', 'path': str(Path(script).resolve()) if 'script' in dir() else None},
        ],
        'uncertainty': [
            'Automatic checks are artifact-derived; visual completeness must be confirmed by rendering the file.',
            'No external layout/print software compatibility was run or claimed.',
        ] + ([f'automatic warning: {w}' for w in notes] if notes else []),
        'change_log': [
            {'action': 'export', 'file': report['file_name'], 'format': spec.get('format') if spec else None},
        ],
        'artifacts': files,
        'spec': spec,
        'notes': notes,
    }
    result = build_result(cid, fields, ctx, [k for k,v in checks.items() if not v['pass']])
    for name, obj in [('preflight.json',report),('result.json',result)]:
        (out/name).write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False,default=float)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in checks.items() if not v['pass']} or result))
    return 0 if passed else 1


if __name__=='__main__':
    if len(sys.argv) not in (4,5): raise SystemExit('export_artwork.py requirements.json plot.py output_dir [case.json]')
    sys.exit(main(*sys.argv[1:]))
