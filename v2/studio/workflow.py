"""WF01 adapters. Browser input never includes a graph or filesystem path."""
import io, math, re, secrets
from PIL import Image
import core as c

VERSION='2.0.0-rc2'
BUILD='studio-rc2-daily-v1'
SOURCES=('daily.py','core.py','workflow.py','jobs.py','server.py','app.js','index.html','style.css','Open Studio.cmd')
def code_hashes():
    return {name:c.sha(c.safe(c.APP/name)) for name in SOURCES+('pipeline.py','library.py','session.py','studio.js','comparison.py')} | {
        name:c.sha(c.safe(c.HOME/name)) for name in ('character.json','editor.py','editor.js','editor.css','comic.py','comic.js','comic.css')}

import pipeline
STARTUP_HASHES=code_hashes()
ALLOWED=set('CheckpointLoaderSimple LoraLoader LoraLoaderModelOnly CLIPTextEncode EmptyLatentImage KSampler VAEEncode VAEDecode ImageScale RepeatLatentBatch VHS_LoadImagesPath SaveImageWebsocket'.split())
check=c.check

def defaults(items):
    g=c.read(c.TEMPLATE)
    def role(k):
        return next((x['name'] for x in items if x['role']==k and not x['issue']),'')
    l=role('identity')
    return dict(mode='txt',checkpoint=role('illustrious'),loras=[dict(name=l,model=.8,clip=0)] if l else [],
                positive=g['2']['inputs']['text'].replace('single braid on her own left, black hair ribbon',
                    'single braid and large black satin hair ribbon on her own left'),
                negative=g['3']['inputs']['text'],seed=2026121201,random=False,width=832,height=1216,
                steps=28,cfg=5,sampler='euler',scheduler='normal',batch=1,denoise=1,source='')

def source(h):
    check(type(h)==str and re.fullmatch('[a-f0-9]{64}',h),'请先上传原图')
    return c.safe(c.WORK/'sources'/h/'original.png')

def png(raw,size=None):
    check(0<len(raw)<=24*1024**2,'只接受 24 MiB 以内的 PNG')
    with Image.open(io.BytesIO(raw)) as im:
        check(im.format=='PNG' and not im.is_animated and im.mode in ('RGB','RGBA','L','P')
              and 64<=min(im.size) and max(im.size)<=4096,'仅支持 64–4096 像素的静态 PNG')
        check(size is None or im.size==size,'回传尺寸不符')
        im.verify()
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        return im.size[::-1] if im.getexif().get(274) in (5,6,7,8) else im.size

def geometry(q,size):
    w,h=size
    target=[q['width'],q['height']]
    mismatch=w*target[1]!=h*target[0]
    check(not mismatch or q.get('center_crop') is True or q.get('pad') is True,
          f'原图 {w} × {h} 与目标比例不同。请调整尺寸或明确选择等比居中裁切。')
    return dict(source=[w,h],target=target,method=('pad' if q.get('pad') else 'center') if mismatch else
                ('identity' if target==[w,h] else 'proportional'))

def allow_source(h):
    frozen=c.V1/'stages/wf04/frozen.json'
    check(c.sha(frozen)=='87c644c8e53e92b7ff456657229e60f1765c1dd22e318bc756399b96a5678a50','WF04 清单变化')
    protected=set(c.resources().values())|{m['source_sha256'] for m in c.read(frozen)['targets']}
    check(h not in protected|pipeline.protected(),'禁止使用冻结母版、登记参考或 WF04 专项输入')

def upload(raw):
    size=png(raw)
    h=c.digest(raw)
    allow_source(h)
    p=source(h)
    if not p.exists():
        c.write(p,raw)
    check(c.sha(p)==h,'上传文件摘要不一致')
    return dict(hash=h,size=size)

def validate(q,items):
    check(type(q)==dict and set(q)-pipeline.OPTIONS==set(defaults([])),'参数不完整或包含未知字段')
    check('center_crop' not in q or (q['mode']=='img' and q['center_crop'] is True),'裁切设置无效')
    check(q['mode'] in ('txt','img') and type(q['random'])==bool,'模式错误')
    check(all(type(q[k])==str and len(q[k])<=6000 for k in ('positive','negative','sampler','scheduler'))
          and q['positive'].strip(),'请填写正向提示词，每栏最多 6000 字符')
    for k,a,b in [('width',256,1536),('height',256,1536),('batch',1,4),('steps',1,80),('seed',0,2**53-1)]:
        check(type(q[k])==int and a<=q[k]<=b,k+' 超出范围')
    check(q['width']%8==q['height']%8==0 and q['width']*q['height']*q['batch']<=4194304,'尺寸需为 8 的倍数，批次总像素上限 4194304')
    def number(x,a,b):
        check(type(x) in (float,int) and math.isfinite(x) and a<=x<=b,'强度、CFG 或降噪数值越界')
    number(q['cfg'],.1,30)
    number(q['denoise'],.01,1)
    if q['mode']=='txt':
        check(q['source']=='' and q['denoise']==1,'文生图不得携带输入或改变降噪')
    else:
        source(q['source'])
    def select(kind,name):
        rows=[m for m in items if m['kind']==kind and m['name']==name]
        check(len(rows)==1,'模型不存在或路径歧义，请重扫')
        m=rows[0]
        check(not m['issue'] and m['sha256']!=c.OLD,m['issue'] or '禁用旧 LoRA')
        return m
    models=[select('checkpoints',q['checkpoint'])]
    check(type(q['loras'])==list and len(q['loras'])<=6,'最多叠加 6 个 LoRA')
    for l in q['loras']:
        check(type(l)==dict and set(l)=={'name','model','clip'},'LoRA 参数不完整')
        m=select('loras',l['name'])
        check(m['arch']==models[0]['arch'],'LoRA 与底模架构不兼容')
        check(m['sha256'] not in {r['sha256'] for r in models},'LoRA 重复')
        number(l['model'],-2,2)
        number(l['clip'],-2,2)
        check(m['clip'] or l['clip']==0,'此 LoRA 没有 CLIP 权重')
        models.append(m)
    return pipeline.validate(q,models,select,number)

def compile_graph(q,models):
    g=c.read(c.TEMPLATE)
    def node(kind,**inputs):
        return dict(class_type=kind,inputs=inputs)
    def find(kind):
        return next(k for k,v in g.items() if v['class_type']==kind)
    ck=find('CheckpointLoaderSimple')
    g[ck]['inputs']['ckpt_name']=q['checkpoint']
    sampler=g[find('KSampler')]['inputs']
    del g[find('LoraLoaderModelOnly')]
    model,clip=[ck,0],[ck,1]
    for i,l in enumerate(q['loras']):
        key=str(20+i)
        args=dict(model=model,lora_name=l['name'],strength_model=l['model'])
        if models[i+1]['clip']:
            g[key]=node('LoraLoader',**args,clip=clip,strength_clip=l['clip'])
            clip=[key,1]
        else:
            g[key]=node('LoraLoaderModelOnly',**args)
        model=[key,0]
    for role in ('positive','negative'):
        g[sampler[role][0]]['inputs'].update(text=q[role],clip=clip)
    sampler.update(model=model,seed=q['seed'],steps=q['steps'],cfg=q['cfg'],denoise=q['denoise'],
                   sampler_name=q['sampler'],scheduler=q['scheduler'])
    size=dict(width=q['width'],height=q['height'])
    latent=find('EmptyLatentImage')
    if q['mode']=='txt':
        g[latent]['inputs'].update(**size,batch_size=q['batch'])
    else:
        g['10']=node('VHS_LoadImagesPath',directory=source(q['source']).parent.as_posix(),
                     image_load_cap=1,skip_first_images=0,select_every_nth=1)
        g['11']=node('ImageScale',image=['10',0],upscale_method='lanczos',
                     crop='center' if q.get('center_crop') else 'disabled',**size)
        g[latent]=node('VAEEncode',pixels=['11',0],vae=[ck,2])
        if q['batch']>1:
            g['12']=node('RepeatLatentBatch',samples=[latent,0],amount=q['batch'])
            sampler['latent_image']=['12',0]
    output=find('SaveImage')
    g[output]=node('SaveImageWebsocket',images=g[output]['inputs']['images'])
    return pipeline.extend(g,q,node,sampler,clip)

def schema(g):
    names={v['class_type'] for v in g.values()}
    check(names<=ALLOWED|pipeline.ALLOWED and sum(v['class_type']=='SaveImageWebsocket' for v in g.values())==1,'节点不允许')
    spec={k:c.get('/object_info/'+k)[k] for k in names}
    for v in g.values():
        desc=spec[v['class_type']]['input']
        fields={**desc['required'],**desc.get('optional',{})}
        check(desc['required'].keys()<=v['inputs'].keys()<=fields.keys(),'节点字段不匹配 '+v['class_type'])
        for k,x in v['inputs'].items():
            field=fields[k]
            kind=field[0]
            opts=field[1] if len(field)>1 else {}
            if type(x)==list:
                check(spec[g[x[0]]['class_type']]['output'][x[1]]==kind,'连线类型错误 '+k)
            elif type(kind)==list or kind=='COMBO':
                check(x in (kind if type(kind)==list else opts['options']),'节点枚举不允许 '+k)
            elif kind in ('FLOAT','INT'):
                check(type(x) in (int,float) and (kind!='INT' or type(x)==int)
                      and opts.get('min',x)<=x<=opts.get('max',x),'数值不匹配 '+k)
            elif kind=='BOOLEAN':
                check(type(x)==bool,'布尔类型不匹配')
            else:
                check(kind=='STRING' and type(x)==str,'不支持的输入 '+k)
    return sorted(names)

def prepare(q,items):
    models=validate(q,items)
    check(code_hashes()==STARTUP_HASHES,'工作台代码发生变化，需重新载入服务后预检')
    st=c.instance()
    paths=c.folders()
    masters=c.resources()
    resize=None
    if q['source']:
        p=source(q['source'])
        allow_source(q['source'])
        check(list(p.parent.iterdir())==[p] and c.sha(p)==q['source'],'原图或目录发生变化')
        resize=geometry(q,png(p.read_bytes()))
    media=pipeline.verify(q)
    graph=compile_graph(q,models)
    classes=schema(graph)
    for m in models:
        p=c.Path(m['path'])
        check(find_current(paths,m)==[p] and c.sha(p)==m['sha256'],'模型文件变化，请重扫')
    plan=dict(version=VERSION,build=BUILD,code=STARTUP_HASHES,media=media,geometry=resize,settings=q,models=models,masters=masters,workflow=graph,
              dependencies={str(p):h for p,h in c.PINS.items()})
    return dict(plan=plan,signature=c.digest(c.canonical(plan)),stats=st,classes=classes,gate=c.gate())

def find_current(paths,m):
    return c.find_files(paths,m['kind'],m['name'])

if __name__=='__main__':
    items=c.read(c.WORK/'registry.json')['items']
    print(prepare(defaults(items),items)['classes'])
