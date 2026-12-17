"""Compose registered V1.1 subgraphs. No caller-supplied paths or nodes."""
import io
from PIL import Image,ImageOps
import core as c

check=c.check
OPTIONS=set('center_crop pad parent edit ip pose finish test'.split())
ALLOWED=set('IPAdapterModelLoader CLIPVisionLoader PrepImageForClipVision IPAdapterAdvanced ControlNetLoader ControlNetApplyAdvanced ImageToMask SetLatentNoiseMask UltimateSDUpscaleNoUpscale ToBasicPipe MaskDetailerPipe'.split())
REF=c.ROOT/'manifests/references.v1.json'
PINS={
    REF:'22ff638595a104ec9a9545a1607f37fca738342282bbf6330a84450019dbd869',
    c.ROOT/'logs/phase4/authorization.json':'a4f5d2f54344a99952dd37879c0be35a34735cf4f655296a4ecfc96b0520ed46',
    c.C/'custom_nodes/ComfyUI-VideoHelperSuite/videohelpersuite/utils.py':'e43b3df369c54c579531d4693ea5ce997c6cbd8619c52ec2b39468a9c3d22c4d'}
TEMPLATES={
    'identity_with_reference':'099e211ff0ac03a1863327156942b464dc250a18ff139910200f14a9abfd1f3d',
    'pose_detected':'7bc386070a16672bb7218f79ad5af4e67950ac7811992271998d5b02015927b8',
    'eyes_and_tips_full_source_latent':'d2bef0b09f8a7ab9793b7f805a7110a1f6ebe698f35c90e4e7a57a0f499c743d',
    'upscale_lanczos_tiled_redraw':'f231173c6b17c8e6990f12003cb8366618715fdab302f75b455d025a25a72f94',
    'face_mask_detail_only':'427c4033569395d0fac23ade0a241d28b5ee0e1af09ee9e766d2599662f1b129'}
def template(name):
    return c.V1/'api'/(name+'.expected.api.json')
c.PINS.update(PINS)
c.PINS.update({template(k):v for k,v in TEMPLATES.items()})
POSES=['f344a5d2b8d50e6726c3b7d35ce8e80dd81e2963378baaa5dee6495ad401d2fd',
       '5d71354b139c8e2ee21357bfb319c9e854c6e2f8dacc70989c89f967e61e60a1']
def protected():
    check(c.sha(REF)==PINS[REF],'参考登记变更')
    return ({r['sha256'] for r in c.read(REF)['references']} |
            {r['sha256'] for r in c.read(c.LEGACY)['masters']} |
            {r['sha256'].lower() for r in c.read(c.MANIFEST)})

def references():
    c.resources()
    ref=c.read(c.VISUAL)['reference']
    return {ref['sha256']:c.safe(c.ROOT/ref['file'])}

def locate(h):
    import workflow as wf
    if h in protected():
        check(h in references(),'未批准的参考')
        return references()[h]
    if h in POSES:
        p=c.safe(c.V1/'media'/h[:24]/'input.png')
    else:
        wf.allow_source(h)
        p=wf.source(h)
    check(list(p.parent.iterdir())==[p] and c.sha(p)==h,'输入目录或摘要变化')
    wf.png(p.read_bytes())
    return p

def validate(q,models,select,number):
    for flag in ('test','pad'):
        check(flag not in q or q[flag] is True,'参数类型错误')
    check('pad' not in q or (q['mode']=='img' and not q.get('center_crop')),'补边与裁切不可同时启用')
    if 'parent' in q:
        check(q['mode']=='img' and type(q['parent'])==str and q['parent'],'父图需要图片输入')
    if 'edit' in q:
        check(q['mode']=='img' and q['batch']==1 and not q.get('pad') and not q.get('center_crop'),'局部模式仅允许原尺寸单张')
    if 'finish' in q:
        check(q['mode']=='img' and q['batch']==1 and ((q['finish']=='tile' and 'edit' not in q)
              or (q['finish']=='detail' and 'edit' in q)),'分块需单张图生图，Detailer 需单张蒙版')
    for key in ('ip','pose'):
        if key not in q: continue
        x=q[key]
        fields={'hash','model','weight','start','end'}|({'vision'} if key=='ip' else set())
        check(type(x)==dict and set(x)==fields and type(x['hash'])==str,'参考配置不完整')
        number(x['weight'],.01,1.5)
        for k in ['start','end']:number(x[k],0,1)
        check(x['start']<x['end'] and models[0]['arch']=='SDXL','区间须递增，且仅支持 SDXL')
        for field,kind in ([('model','ipadapter'),('vision','clip_vision')] if key=='ip' else [('model','controlnet')]):
            m=select(kind,x[field])
            check(m['role']==kind and m['sha256']==c.read(c.DEPS)['models'][kind]['sha256'],'仅支持已登记的兼容组件')
            models.append(m)
    return models

def verify(q):
    import library,editor
    out={}
    if q.get('source'):
        library.parent(dict(q,parent=q.get('parent','')))
        if q.get('parent') and library.meta(q['parent'])['session']:
            check(q.get('test'),'研发素材请在本次会话中续作')
    for k in ('ip','pose'):
        if k not in q:continue
        h=q[k]['hash']
        if h in protected():
            check(k=='ip' and h in references() and q.get('test'),'仅开放本轮 V0.2 面部参考测试，不可使用旧版或未映射素材')
            out['origin']=c.read(c.VISUAL)['reference']
        p=locate(h)
        with Image.open(p) as im:
            if k=='pose':
                check(im.width*q['height']==im.height*q['width'],'姿态图须与目标等比例，请勿拉伸骨架')
            out[k]=dict(path=str(p),sha256=h,size=list(im.size))
    if 'edit' in q:
        out['mask']=editor.mask(q)[2]
        check(out['mask']['size']==[q['width'],q['height']],'局部编辑须保留原尺寸')
    return out

def encode(im):
    b=io.BytesIO()
    im.save(b,'PNG')
    return b.getvalue()

def extend(g,q,node,s,clip):
    import workflow as wf,editor
    def load(h):
        p=locate(h)
        return node('VHS_LoadImagesPath',directory=p.parent.as_posix(),image_load_cap=1,
                    skip_first_images=sorted(p.parent.iterdir()).index(p),select_every_nth=1)
    if q.get('pad'):
        im=editor._open(q['source']).convert('RGB')
        padded=ImageOps.pad(im,(q['width'],q['height']),method=Image.Resampling.LANCZOS,color='#808080')
        g['10']=load(wf.upload(encode(padded))['hash'])
    if 'ip' in q:
        x=q['ip']
        ref=c.read(template('identity_with_reference'))
        g['30']=load(x['hash'])
        g['31']=node('IPAdapterModelLoader',ipadapter_file=x['model'])
        g['32']=node('CLIPVisionLoader',clip_name=x['vision'])
        g['33']=ref['12']
        g['33']['inputs']['image']=['30',0]
        g['34']=ref['13']
        g['34']['inputs'].update(model=s['model'],ipadapter=['31',0],clip_vision=['32',0],image=['33',0],
                                 weight=x['weight'],start_at=x['start'],end_at=x['end'])
        s['model']=['34',0]
    if 'pose' in q:
        x=q['pose']
        g['40']=load(x['hash'])
        g['41']=node('ControlNetLoader',control_net_name=x['model'])
        g['42']=c.read(template('pose_detected'))['11']
        g['42']['inputs'].update(positive=s['positive'],negative=s['negative'],control_net=['41',0],image=['40',0],
                                 strength=x['weight'],start_percent=x['start'],end_percent=x['end'])
        s.update(positive=['42',0],negative=['42',1])
    if 'edit' in q:
        noise=editor.mask(q)[1]
        g['50']=load(wf.upload(encode(noise.convert('RGB')))['hash'])
        g['51']=node('ImageToMask',image=['50',0],channel='red')
        g['52']=node('SetLatentNoiseMask',samples=s['latent_image'],mask=['51',0])
        s['latent_image']=['52',0]
    if 'finish' in q:
        params={k:s[k] for k in ('seed','steps','cfg','sampler_name','scheduler','denoise')}
        pipe={k:s[k] for k in ('model','positive','negative')}
        pipe['vae']=['1',2]
        for k in ('4','5','6','52'):g.pop(k,None)
        if q['finish']=='tile':
            g['60']=c.read(template('upscale_lanczos_tiled_redraw'))['11']
            g['60']['inputs'].update(upscaled_image=['11',0],**params,**pipe)
        else:
            g['61']=node('ToBasicPipe',clip=clip,**pipe)
            g['60']=c.read(template('face_mask_detail_only'))['12']
            g['60']['inputs'].update(image=['11',0],mask=['51',0],basic_pipe=['61',0],**params)
        g['7']['inputs']['images']=['60',0]
    return g

def composite(q,raw):
    import editor
    alpha,_,stats=editor.mask(q)
    src=editor._open(q['source']).convert('RGB')
    im=Image.composite(Image.open(io.BytesIO(raw)).convert('RGB'),src,alpha)
    result=encode(im)
    return result,dict(stats,**editor.audit(src,Image.open(io.BytesIO(result)),alpha))

