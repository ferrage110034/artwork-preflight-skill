"""Read exported files. Source-side diagnostics are kept separate from file evidence."""
import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageChops


def mode_name(x):
    key = str(x).upper().replace(' ', '')
    return {'L':'Grayscale','GRAY':'Grayscale','GREY':'Grayscale','GREYSCALE':'Grayscale','GRAYSCALE':'Grayscale','DEVICEGRAY':'Grayscale','DEVICERGB':'RGB','DEVICECMYK':'CMYK'}.get(key,key)


def ghost(src, dest, args):
    exe = shutil.which('gs') or shutil.which('gswin64c') or shutil.which('gswin32c')
    if not exe: raise RuntimeError('Ghostscript required for EPS or color/alpha conversion')
    run = subprocess.run([exe,'-dSAFER','-dBATCH','-dNOPAUSE','-q',*args,'-sOutputFile='+str(dest),'-f',str(src)],capture_output=True,timeout=120)
    if run.returncode or not dest.is_file():
        raise RuntimeError((run.stdout+run.stderr).decode(errors='replace')[-900:])


def pdf_lib():
    try: import pymupdf as fitz
    except ImportError: import fitz
    return fitz


def transparency(doc):
    for i in range(1,doc.xref_length()):
        s = doc.xref_object(i)
        if re.search(r'/SMask\s+(?!/None\b)\S|/Mask\s+(?:\[|\d)|/BM\s*/(?!Normal\b|Compatible\b)\w+',s): return True
    # Matplotlib emits /CA 0 for unpainted patch borders. Check painted objects.
    page = doc[0]
    for item in page.get_drawings():
        if any(item.get(k) is not None and item[k] < 1 for k in ('stroke_opacity','fill_opacity')):
            return True
    return any(span.get('opacity', 1) < 1 for span in page.get_texttrace())


def flatten(path):
    with pdf_lib().open(path) as doc: return transparency(doc)


def pixels(im):
    if im.mode=='RGBA':
        bg = Image.new('RGB',im.size,'white')
        bg.paste(im,mask=im.getchannel('A'))
        im = bg
    if im.mode!='RGB': im = im.convert('RGB')
    w,h = im.size
    bg = Image.new('RGB',im.size,im.getpixel((0,0)))
    delta = ImageChops.difference(im,bg)
    r,g,b = delta.split()
    ink = ImageChops.lighter(r,ImageChops.lighter(g,b)).point(lambda x: 255 if x>16 else 0)
    box = ink.getbbox()
    return {'render_px':[w,h], 'ink_bbox_px':box, 'nonblank':bool(box),'edge_contact':bool(box and (box[0]==0 or box[1]==0 or box[2]==w or box[3]==h))}


def tiff(path):
    with Image.open(path) as im:
        im.load()
        t = im.tag_v2
        factor = {2:1,3:2.54}.get(t.get(296))
        if not factor: raise ValueError('no physical resolution unit')
        dx,dy = [float(t[k])*factor for k in (282,283)]
        data = dict(format=im.format,width_px=im.width,height_px=im.height,dpi_x=dx,dpi_y=dy,
                    width_mm=im.width*25.4/dx,height_mm=im.height*25.4/dy,color_mode=mode_name(im.mode),
                    compression={1:'none',5:'lzw',7:'jpeg',8:'deflate',32946:'deflate',32773:'packbits'}.get(t[259],str(t[259])),
                    bits_per_sample=list(t[258]),compression_tag=t[259],pages=im.n_frames,vector=False,
                    transparency='A' in im.getbands() and im.getchannel('A').getextrema()[0]<255,alpha_channel='A' in im.getbands())
        return {**data,**pixels(im)}


def pdf(path):
    with pdf_lib().open(path) as doc:
        if not doc.is_pdf or not len(doc): raise ValueError('not a PDF')
        p = doc[0]
        pix = p.get_pixmap(matrix=pdf_lib().Matrix(2,2),alpha=False)
        im = Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        paths = p.get_drawings()
        strokes = [float(d['width']) for d in paths if d['type'] in ('s','fs') and d.get('width') is not None]
        fonts = []
        for x,ext,typ,name,*_ in p.get_fonts(full=True):
            try: embedded = bool(x and doc.extract_font(x)[3])
            except Exception: embedded = False
            fonts.append(dict(name=name,type=typ,extension=ext,embedded=embedded))
        text = p.get_texttrace()
        sizes = [v['size'] for v in text if v['chars'] and v['size']>0]
        images = []
        for item in p.get_image_info():
            a,b,c,d,_,_ = item['transform']
            dx,dy = (a*a+b*b)**.5,(c*c+d*d)**.5
            if dx and dy:
                images.append(dict(pixels=[item['width'],item['height']],mode=item['cs-name'],dpi=round(72*min(item['width']/dx,item['height']/dy),3)))
        spaces = {mode_name(i['mode']) for i in images}
        for line in p.read_contents().splitlines():
            for op in re.findall(rb'(?<!\S)(rg|RG|k|K|g|G)(?!\S)',line):
                spaces.add({b'rg':'RGB',b'k':'CMYK',b'g':'Grayscale'}[op.lower()])
        chroma = spaces-{'Grayscale'}
        mode = next(iter(chroma)) if len(chroma)==1 else ('mixed' if chroma else 'Grayscale' if spaces else None)
        return dict(format='PDF',pages=len(doc),width_mm=p.rect.width*25.4/72,height_mm=p.rect.height*25.4/72,
                    color_mode=mode,color_spaces=sorted(spaces),fonts=fonts,embed_fonts=bool(fonts) and all(f['embedded'] for f in fonts),
                    min_font_size_pt=min(sizes,default=None),min_line_width_pt=min(strokes,default=None),stroke_count=len(strokes),
                    text_runs=len(sizes),vector=bool(strokes or sizes or len(paths)>1),images=images,
                    transparency=transparency(doc),**pixels(im))


def eps(path):
    raw = path.read_bytes()
    if not raw.startswith(b'%!PS-Adobe-') or b'EPSF-' not in raw[:100]: raise ValueError('not EPS')
    boxes = {}
    for key in ('BoundingBox','HiResBoundingBox'):
        m = re.findall(rb'(?m)^%%'+key.encode()+rb':\s*([\d+. -]+)\s*$',raw)
        if m: boxes[key] = list(map(float,m[-1].split()))
    l,b,r,t = boxes.get('HiResBoundingBox') or boxes['BoundingBox']
    with tempfile.TemporaryDirectory() as tmp:
        png,probe = Path(tmp)/'render.png',Path(tmp)/'analysis.pdf'
        ghost(path,png,['-dEPSCrop','-sDEVICE=png16m','-r144','-dTextAlphaBits=4','-dGraphicsAlphaBits=4'])
        with Image.open(png) as im: view = pixels(im)
        ghost(path,probe,['-dEPSCrop','-sDEVICE=pdfwrite','-dAutoRotatePages=/None','-dEmbedAllFonts=true','-dDownsampleColorImages=false','-dDownsampleGrayImages=false'])
        data = pdf(probe)
    types = sorted(set(int(v) for v in re.findall(rb'/FontType\s+(\d+)\s+def',raw)))
    # Matplotlib's Type 42 prolog can inline the font without DSC wrappers.
    programs = re.findall(rb'/FontType\s+42\s+def\b(.*?)\bdefinefont\b',raw,re.S)
    resources = []
    for program in programs:
        name = re.search(rb'/FontName\s+/([^\s]+)',program)
        if name and re.search(rb'/sfnts\s*\[\s*<[\da-fA-F\s]{64,}',program):
            resources.append(name[1])
    data.update(format='EPS',width_mm=(r-l)*25.4/72,height_mm=(t-b)*25.4/72,boxes=boxes,transparency=False,
                eps_font_types=types,eps_font_resources=[s.decode('latin1') for s in resources],
                embed_fonts=bool(resources and types and b'%%DocumentNeededResources: font' not in raw),
                measurement='EPS DSC + Ghostscript png16m render; drawing and image metrics from pdfwrite replay',**view)
    return data


def inspect(path,fmt):
    data = {'TIFF':tiff,'PDF':pdf,'EPS':eps}[fmt](path)
    data.update(file_name=path.name,file_size_bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    return data


def score(c,m,policy,notes):
    checks = {}
    def add(key,req,value,ok):
        checks[key] = {'required':req,'measured':value,'pass':bool(ok)}
    def minimum(key,value):
        add(key,c[key],value,value is not None and value+1e-4>=float(c[key]))
    def codec(x):
        return {'tiff_lzw':'lzw','raw':'none','uncompressed':'none','tiff_adobe_deflate':'deflate','adobe_deflate':'deflate','zip':'deflate'}.get(str(x).lower(),str(x).lower())
    raster = m['format']=='TIFF'
    for k in ('file_name','format'): add(k,c[k],m[k],m[k]==c[k])
    ext = Path(m['file_name']).suffix.upper()[1:]
    add('extension',m['format'],ext,ext==m['format'] or (ext=='TIF' and raster))
    add('readable',True,m['pages']==1 and m['nonblank'],m['pages']==1 and m['nonblank'])
    add('layout_overflow',[],m['layout_overflow'],not m['layout_overflow'])
    add('edge_contact',False,m['edge_contact'],not m['edge_contact'])
    glyphs = [w for w in notes if 'glyph' in w.lower() and 'missing' in w.lower()]
    add('missing_glyph_warnings',[],glyphs,not glyphs)
    for k in ('width_mm','height_mm'):
        if k in c:
            tol = float(c.get('tolerance_mm',max(.01,12.7/min(m['dpi_x'],m['dpi_y'])+.0001) if raster else .02))
            add(k,c[k],m[k],abs(m[k]-float(c[k]))<=tol)
    for k in ('width_px','height_px','compression','color_mode'):
        if k not in c: continue
        norm = {'color_mode':mode_name,'compression':codec}.get(k,lambda x:x)
        add(k,c[k],m.get(k),norm(c[k])==norm(m.get(k)))
    for k,unit in [('max_file_size_mb',1048576),('max_file_size_kb',1024),('max_file_size_bytes',1)]:
        if k in c: add(k,c[k],m['file_size_bytes']/unit,m['file_size_bytes']<=float(c[k])*unit)
    for k in ('min_font_size_pt','min_line_width_pt'):
        if k in c: minimum(k,m.get(k))
    for k in ('embed_fonts','preserve_vector'):
        if k in c:
            v = m.get('vector' if k=='preserve_vector' else k)
            add(k,c[k],v,c[k] is False or (str(c[k]).lower() in ('true','yes','required','embed','all','embedded') and v is True))
    if 'font_family' in c:
        names = [f['name'] for f in m.get('fonts',[])]
        add('font_family',c['font_family'],names,bool(names) and all(c['font_family'].replace(' ','').lower() in n.lower() for n in names))
    if 'font_type' in c or 'allow_type3' in c:
        types = m.get('eps_font_types',[f['type'] for f in m.get('fonts',[])])
        if 'font_type' in c:
            req = str(c['font_type']).lower().replace(' ','')
            ok = [str(t).lower()==req or (req in ('42','type42','truetype') and t in ('Type0','TrueType','CIDFontType2',42)) for t in types]
            add('font_type',c['font_type'],types,bool(ok) and all(ok))
        if 'allow_type3' in c: add('allow_type3',c['allow_type3'],types,c['allow_type3'] or (bool(types) and not any(t in ('Type3',3) for t in types)))
    for key in ('allow_transparency','transparency','flatten_transparency','transparent'):
        if key not in c: continue
        v = m['transparency']
        ok = not v if policy=='opaque' else v if policy=='keep' else str(c[key]).lower() in ('allowed','allow','optional','true','false')
        add(key,c[key],v,ok)
    if m['format']=='EPS': add('opaque_eps',True,not m['transparency'],not m['transparency'])
    for k in ('dpi','min_dpi','min_image_dpi'):
        if k not in c: continue
        if raster and k!='min_image_dpi':
            x,y = m['dpi_x'],m['dpi_y']
            ok = max(abs(x-float(c[k])),abs(y-float(c[k])))<=.01 if k=='dpi' else min(x,y)+.01>=float(c[k])
            add(k,c[k],x if x==y else [x,y],ok)
        else:
            values = [i['dpi'] for i in m.get('images',[])]
            if k=='min_image_dpi': values += m['source_image_dpi']
            if values: minimum(k,min(values))
            else: add(k,c[k],None,not raster and m['vector'] and not m['source_image_dpi'])
    for k in c.keys()-checks.keys()-{'tolerance_mm'}: add(k,c[k],None,False)
    return checks
