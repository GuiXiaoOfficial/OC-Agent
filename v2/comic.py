"""V2 page editor. Adapted from workflow/v1.1/production_pilot/book.py.
Keep content/layout, layer triples, order, mask split, immutable saves and proof checks.
Avoid importing pilot.model (process-wide chdir) or any legacy server.
"""
import base64
import io
import re
import subprocess
import threading
import uuid
import zipfile
from functools import lru_cache
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps
import core as c

check = c.check
ROOT = c.OUT.parent / 'studio_v2_comics'
SAMPLES = c.V1 / 'production_pilot/assets'
PIN = '0c272130ce2248f50bc3eb136a152569382dfc23b58456de7686635cd005c656'
OLD = {'pilot': 'workflow_v11_pilot', 'manual': 'workflow_v11_studio_manual_audit', 'f1': 'workflow_v11_studio'}
PUBPY = c.Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
OLD_ID = r'[0-9]{4}_[0-9]{6}_[a-f0-9]{6}'
ID = r'[a-f0-9]{32}'
MIME = {'page.png':'image/png', 'page.pdf':'application/pdf', 'page.cbz':'application/vnd.comicbook+zip'}
LOCK = threading.Lock()
SIZE = (1320, 1900)


def verified(path, sha):
    raw = c.safe(path).read_bytes()
    check(c.digest(raw) == sha, '漫画记录摘要不匹配 ' + path.name)
    return raw


def checked(path, sha):
    import json
    return json.loads(verified(path, sha))


def record(key):
    check(isinstance(key,str), '版本编号无效')
    if re.fullmatch(ID, key):
        return c.safe(ROOT / 'projects' / key)
    origin, _, stamp = key.partition('-')
    check(origin in OLD and re.fullmatch(OLD_ID, stamp), '旧版编号无效')
    return c.safe(c.OUT.parent / OLD[origin] / 'projects' / stamp)


def reopen(key):
    folder = record(key)
    meta = c.read(c.safe(folder/'saved.json'))
    check(meta['id'] == folder.name, '存档编号不符')
    hashes = meta['sha']
    page = checked(folder/'content.json', hashes['content.json'])
    page['layout'] = checked(folder/'layout.json', hashes['layout.json'])
    verified(folder/'preview.png', hashes['preview.png'])
    return dict(page=page, legacy='-' in key, key=key, at=meta['at'], draft=meta.get('draft', True),
                assets=meta.get('assets', {}), parent=meta.get('parent',''))


def listing():
    roots = [('', ROOT / 'projects')] + [(k+'-', c.OUT.parent/v/'projects') for k,v in OLD.items()]
    items, issues = [], []
    for prefix, root in roots:
        for d in c.safe(root).glob('*'):
            if not d.is_dir():
                continue
            key = prefix+d.name
            try:
                folder = record(key)
                meta = c.read(c.safe(folder/'saved.json'))
                page = checked(folder/'content.json', meta['sha']['content.json'])
                items.append(dict(key=key, title=page['title'], at=meta['at'], legacy=bool(prefix)))
            except (KeyError, TypeError, ValueError, OSError) as exc:
                issues.append(key+' '+str(exc))
    return dict(items=sorted(items,key=lambda v:v['at'],reverse=True), issues=issues)


@lru_cache(4)
def split_sample(k):
    # V1.1 layers(): same three disjoint visible areas. Do not synthesize occluded pixels.
    src = checked(SAMPLES/'catalog.json', PIN)[k]
    def load(p, h, mode):
        return Image.open(io.BytesIO(verified(p,h))).convert(mode)
    art = load(c.ROOT/src['path'],src['sha'],'RGBA')
    coat = load(SAMPLES/(k+'.png'),src['mask'],'L').point(lambda x:255 if x else 0)
    body = load(SAMPLES/(k+'_body.png'),src['body'],'L').point(lambda x:255 if x else 0)
    parts, result = [], Image.new('RGBA',art.size)
    for mask in (ImageOps.invert(body),ImageChops.subtract(body,coat),coat):
        layer = Image.new('RGBA',art.size)
        layer.paste(art,mask=mask)
        result.alpha_composite(layer)
        parts.append(layer)
    check(result.tobytes()==art.tobytes(), '书店分层还原失败')
    return parts, src


def resolve(key, n, assets):
    match = re.fullmatch(r'bookshop-([1-4])-([012])',key)
    if match:
        check(n==int(match[2]), '书店分层编号不符')
        layers, src = split_sample(match[1])
        assets[key] = dict(sha256=src['sha'], mask=src['mask'], body=src['body'], review='pending')
        return layers[n]
    import library
    import workflow
    raw = library.image(key)
    sha = c.digest(raw)
    workflow.allow_source(sha)
    info = library.meta(key)
    check(info['hash']==sha,'素材与审核记录不匹配')
    review = info['review']
    check(review != 'rejected', '请先替换已驳回的素材')
    assets[key] = dict(sha256=sha, review=review)
    with Image.open(io.BytesIO(raw)) as im:
        check(im.format=='PNG' and not im.is_animated and max(im.size)<=4096,'漫画只支持 4096 像素以内的静态 PNG')
        return ImageOps.exif_transpose(im).convert('RGBA')


def integer(x, a, b):
    check(type(x) is int and a<=x<=b, f'版面数值范围为 {a} 至 {b}')


def validate(page):
    check(type(page) is dict and set(page)=={'title','content','layout'},'项目字段不符')
    title = page['title']
    check(type(title) is str and 1<=len(title.strip()) and len(title)<=18 and title.isprintable(),'标题为 1 至 18 字')
    content, layout = page['content'], page['layout']
    check(type(content) is list and type(layout) is list and 1<=len(content)==len(layout)<=8,'支持 1 至 8 格')
    for e,g in zip(content,layout):
        check(type(e) is dict and set(e)=={'art','line'} and type(e['art']) is list and len(e['art'])==3
              and all(type(v) is str and (not v or re.fullmatch(ID+'-[0-3]|bookshop-[1-4]-'+str(i),v))
                      for i,v in enumerate(e['art'])),'画格素材不符')
        check(type(e['line']) is str and len(e['line'])<=64 and e['line'].isprintable(),'单格对白最多 64 字，不含换行')
        check(type(g) is dict and set(g)=={'x','y','w','h','order','layers','zoom'},'画格布局不符')
        integer(g['w'],200,1204)
        integer(g['h'],220,1657)
        integer(g['x'],0,1204-g['w'])
        integer(g['y'],0,1657-g['h'])
        check(type(g['order']) is list and all(type(n) is int for n in g['order']) and sorted(g['order'])==[0,1,2,3],'图层次序不符')
        check(type(g['zoom']) is list and len(g['zoom'])==3 and type(g['layers']) is list and len(g['layers'])==4,'图层数量不符')
        for pct in g['zoom']:
            integer(pct,25,250)
        for z in g['layers']:
            check(type(z) is list and len(z)==3 and type(z[0]) is bool,'图层设置不符')
            integer(z[1],-1204,1204)
            integer(z[2],-1657,1657)


@lru_cache(64)
def font(n,bold=False):
    return ImageFont.truetype('C:/Windows/Fonts/msyh'+('bd' if bold else '')+'.ttc',n)


def caption(line, w, h):
    for size in range(32,17,-2):
        face=font(size)
        rows=['']
        for ch in line:
            if face.getlength(rows[-1]+ch)>w-48:
                rows.append('')
            rows[-1]+=ch
        if len(rows)*(size+10)+32<=h*.44:
            break
    else:
        raise ValueError('对白过长，请缩短文字或扩大画格')
    extent = len(rows)*(size+10)+32
    layer=Image.new('RGBA',(w,extent),'#fffdf7')
    draw=ImageDraw.Draw(layer)
    draw.line((0,0,w,0),fill='#27433f',width=2)
    for i,row in enumerate(rows):
        draw.text((24,16+(size+10)*(i+.5)),row,font=face,anchor='lm',fill='#203b39')
    return layer


def render(page):
    validate(page)
    paper=Image.new('RGB',SIZE,'#f7f3e9')
    dr=ImageDraw.Draw(paper)
    assets={}
    dr.text((58,63),page['title'],font=font(51,True),anchor='lm',fill='#203b39')
    dr.line((58,127,1261,127),fill='#9b8265',width=2)
    for e,g in zip(page['content'],page['layout']):
        w,h=g['w'],g['h']
        x,y=58+g['x'],159+g['y']
        tile=Image.new('RGBA',(w,h),'#e3ded3')
        txt=caption(e['line'],w,h) if e['line'] and g['layers'][3][0] else None
        ah=h-(txt.height if txt else 0)
        for n in g['order']:
            show,dx,dy=g['layers'][n]
            if n==3:
                if txt:
                    tile.alpha_composite(txt,(dx,dy+ah))
                continue
            key=e['art'][n]
            if key:
                art=resolve(key,n,assets)
                if show:
                    # Equal scale on both axes, centered cover with explicit pan/zoom.
                    scale=max(w/art.width,ah/art.height)*g['zoom'][n]/100
                    ox=(w-art.width*scale)/2+dx
                    oy=(ah-art.height*scale)/2+dy
                    layer=art.transform((w,ah),Image.Transform.AFFINE,
                            (1/scale,0,-ox/scale,0,1/scale,-oy/scale),Image.Resampling.BICUBIC)
                    tile.alpha_composite(layer)
        paper.paste(tile,(x,y))
        dr.rectangle((x,y,x+w-1,y+h-1),outline='#284240',width=3)
    draft=not assets or any(a['review']!='approved' for a in assets.values())
    dr.text((1261,72),'DRAFT    /    01' if draft else '01',font=font(21,True),anchor='rm',fill='#836241')
    dr.text((58,1858),'草稿 · 素材待审' if draft else '单页短篇',font=font(21),anchor='lm',fill='#516a67')
    dr.text((1262,1858),'01',font=font(21,True),anchor='rm',fill='#516a67')
    return paper,assets,draft


def encode(image,fmt):
    f=io.BytesIO()
    image.save(f,fmt,quality=92)
    return f.getvalue()


def save(page,parent):
    if parent:
        check(not reopen(parent)['legacy'],'旧项目只读')
    image,assets,draft=render(page)
    d=record(uuid.uuid4().hex)
    d.mkdir(parents=True,exist_ok=False)
    c.save(d/'content.json',dict(title=page['title'],content=page['content']))
    c.save(d/'layout.json',page['layout'])
    c.write(d/'preview.png',encode(image,'PNG'))
    c.save(d/'saved.json',dict(at=c.now(),schema=2,id=d.name,parent=parent,assets=assets,draft=draft,
              sha={n:c.sha(d/n) for n in ('content.json','layout.json','preview.png')}))
    return reopen(d.name)


# V1.1 publish.py with a byte stream instead of a path. Fixed local interpreter,
# no shell, no page text on the command line and no change to the engine's Python.
PUBLISH = """
import sys,io
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from PIL import Image,ImageStat,ImageChops
import pypdfium2 as pdf
src = sys.stdin.buffer.read()
out = io.BytesIO()
page = canvas.Canvas(out,pagesize=(594,855))
page.setTitle('Studio / 01')
page.drawImage(ImageReader(io.BytesIO(src)),0,0,width=594,height=855)
page.showPage()
page.save()
data = out.getvalue()
doc = pdf.PdfDocument(data)
if len(doc)!=1:
    raise ValueError('page count')
sheet = doc[0]
bitmap = sheet.render(scale=160/72)
img = bitmap.to_pil().convert('RGB')
original = Image.open(io.BytesIO(src)).convert('RGB')
if img.size!=original.size or max(ImageStat.Stat(ImageChops.difference(original,img)).mean)>=5:
    raise ValueError('page mismatch')
sys.stdout.buffer.write(data)
"""


def publish(png):
    check(PUBPY.is_file(),'缺少配套 PDF 出版环境，项目仍可打开')
    p=subprocess.run([str(PUBPY),'-IB','-c',PUBLISH],input=png,capture_output=True,
                     timeout=45,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    check(p.returncode==0 and p.stdout.startswith(b'%PDF-'),'PDF 排版或 PDFium 渲染校验失败，请检查 ReportLab 和 PDFium')
    return p.stdout


def export(key):
    item=reopen(key)
    check(not item['legacy'],'旧项目只读')
    page,assets,draft=render(item['page'])
    check(assets==item['assets'] and draft==item['draft'],'素材版本或审核状态变化，请重新保存项目')
    png=encode(page,'PNG')
    check(c.sha(c.safe(record(key)/'preview.png'))==c.digest(png),'预览与当前渲染不一致，请另存新版本')
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('001.png',png)
    with zipfile.ZipFile(archive) as z:
        check(z.testzip() is None and z.read('001.png')==png,'CBZ 校验失败')
    data={'page.png':png,'page.cbz':archive.getvalue(),'page.pdf':publish(png)}
    d=c.safe(ROOT/'exports'/uuid.uuid4().hex)
    d.mkdir(parents=True,exist_ok=False)
    for n,b in data.items():
        c.write(d/n,b)
        verified(d/n,c.digest(b))
    receipt=dict(at=c.now(),key=d.name,saved=key,draft=draft,size=SIZE,cbz_png=True,
                 pdf='PDFium 160 dpi, one page, mean channel error <5',
                 sha={n:c.digest(b) for n,b in data.items()})
    c.save(d/'result.json',receipt)
    return receipt


def dispatch(route,q):
    with LOCK:
        if route=='comic-list':
            return listing()
        if route=='comic-open':
            return reopen(q['key'])
        if route=='comic-preview':
            page,_,draft=render(q['page'])
            page.thumbnail((858,1235),Image.Resampling.LANCZOS)
            return dict(jpeg=base64.b64encode(encode(page,'JPEG')).decode('ascii'),draft=draft)
        if route=='comic-save':
            return save(q['page'],q.get('parent',''))
        if route=='comic-export':
            return export(q['key'])
        raise ValueError('漫画操作不存在')


def file(path):
    match=re.fullmatch(r'/comic-file/([^/]+)/(preview\.png|page\.png|page\.pdf|page\.cbz)',path)
    check(match,'漫画文件请求无效')
    key,name=match.groups()
    if name=='preview.png':
        d=record(key)
        return verified(d/name,c.read(c.safe(d/'saved.json'))['sha'][name]),'image/png'
    check(re.fullmatch(ID,key),'导出编号无效')
    folder=c.safe(ROOT/'exports'/key)
    meta=c.read(c.safe(folder/'result.json'))
    check(key==meta['key'],'导出编号有误')
    return verified(folder/name,meta['sha'][name]),MIME[name]

