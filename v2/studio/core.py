"""Local read-only discovery, resource pins and evidence primitives."""
import datetime, hashlib, http.client, json, os, re, struct, subprocess, time, uuid
from pathlib import Path
from contextlib import closing

APP = Path(__file__).resolve().parent
HOME = APP.parent
import sys
sys.path.insert(1,str(HOME))
ROOT = HOME.parent
V1 = ROOT/'workflow/v1.1'
C = Path('F:/ComfyUI-aki/ComfyUI-aki-v3.2/ComfyUI')
WORK = HOME/'runtime'
OUT = ROOT/'data/candidates/studio_v2'
CATEGORIES = ('checkpoints','loras','vae','controlnet','clip_vision','upscale_models','ipadapter',
              'text_encoders','diffusion_models','embeddings','latent_upscale_models')
OLD = '3a37c7b5ba915a4525ebc159da48bcb712198bbce98dcf3edd0fb60ddffb5ea5'
DEPS = V1/'audit/dependencies.json'
TEMPLATE = V1/'api/identity_assisted_bookshop.expected.api.json'
VISUAL=APP/'visual-v02.json'
INDEX=ROOT/'experiments/v0.3_overnight/production/frozen_anchor_index.json'
MANIFEST=ROOT/'dataset/production/v0.2_overnight_20261207/metadata/master_manifest.json'
WF02=ROOT/'workflow/references/WF02_REFERENCE.json'
LEGACY=ROOT/'manifests/masters.v0.2.json'
PINS = {
    VISUAL:'e6dfd13606a508675cab1827c20241eb7908afb55e97831d06fee9e6c3e91c57',
    INDEX:'509da73c9eeb74f518ff9ba3b930db259bab3b1409c425bbc1134afb3d26a5d0',
    MANIFEST:'fe3ad3f4ad77fdace19bfd2a78465361129b520f708f06625533d5beadaa7bed',
    WF02:'fce7ef8c5559f231c78346dbf5fa60ae7320df53c567353b83584239b6a3ce66',
    DEPS:'e96a9de64843e9137de4dd6a114686bd4bb45591ba89c06954f984aa10c0aa0c',
    TEMPLATE:'644ebbfe4990084bdcaab50922ad6ac6175f70ae7fbfacde4808cd0579fb3dac',
    ROOT/'manifests/masters.v0.2.json':'52ce1d89b8c7290ff19c6ebb7bb5fa4f489569f624d5d9795bb92adcdd112262',
    C/'custom_nodes/websocket_image_save.py':'0b66b69eb7dab007d55bf63c5bd0f1343dcfbc2f5a350983f906ba2cd3dd5d23',
    C/'custom_nodes/ComfyUI-VideoHelperSuite/videohelpersuite/load_images_nodes.py':'a43854754a334fea1ece1a013155a572a654cd244cf01dc69330054d7be59304'
}
def check(ok, message):
    if not ok:
        raise ValueError(message)

def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='milliseconds')

def safe(p, root=ROOT):
    check(p.is_absolute() and p.is_relative_to(root) and p.resolve()==p, '路径越界或链接 '+p.name)
    return p

def digest(b):
    return hashlib.sha256(b).hexdigest()

def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def read(p):
    return json.loads(p.read_text('utf-8-sig'))

def canonical(data):
    return json.dumps(data,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':')).encode()

def write(p,b):
    safe(p)
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:
        f.write(b)
        f.flush()
        os.fsync(f.fileno())

def save(p,data,update=False):
    target=p.with_name(uuid.uuid4().hex+'.tmp') if update else p
    write(target,canonical(data))
    if update:
        # Readers on Windows can briefly deny FILE_SHARE_DELETE. Retry only
        # the same local rename, never a reservation or a network request.
        for attempt in range(7):
            try:
                target.replace(safe(p))
                break
            except PermissionError as exc:
                if getattr(exc,'winerror',None) not in (5,32,33) or attempt==6:
                    raise
                time.sleep(.01 * 2**attempt)

def get(path):
    try:
        with closing(http.client.HTTPConnection('127.0.0.1',8188,timeout=6)) as conn:
            conn.request('GET',path)
            r=conn.getresponse()
            check(r.status==200,f'绘世接口异常 {path} HTTP {r.status}')
            return json.load(r)
    except (OSError,http.client.HTTPException) as e:
        raise ValueError('绘世 8188 离线或连接中断，未自动启动或重试') from e

def instance():
    st=get('/system_stats')
    system=st['system']
    check(Path(system['argv'][0]).resolve()==C/'main.py' and system['comfyui_version']=='0.42.1',
          '绘世实例路径或版本不符')
    check(any(d['type']=='cuda' for d in st['devices']),'未检测到 CUDA')
    return st

def folders():
    paths={x['name']:x for x in get('/experiment/models') if x['name'] in CATEGORIES}
    for kind in ('checkpoints','loras'):
        check(C/'models'/kind in map(Path,paths[kind]['folders']),'模型根目录不符')
    return paths

def resources():
    for p,h in PINS.items():
        check(p.is_file() and sha(safe(p,C if p.is_relative_to(C) else ROOT))==h,'冻结依赖或母版映射缺失、摘要不符，停止使用 '+p.name)
    visual=read(VISUAL)
    rows=visual['masters']
    check(visual['version']=='v0.2' and len(rows)==8 and rows==read(INDEX)['references'],'V0.2 八张母版映射不符')
    for m in read(MANIFEST):
        p=safe(ROOT/m['path'])
        check(p.parent==ROOT/'reference/母版/v0.2' and p.is_file() and sha(p)==m['sha256'].lower(),
              'V0.2 视觉源缺失或 SHA-256 不一致，禁止回退 '+p.name)
        if m['role']!='accessory_excluded':
            check(rows[m['role']]==dict(m,sha256=m['sha256'].lower()),'V0.2 来源与冻结索引不一致')
    ref=visual['reference']
    face=rows['face']
    origin=read(WF02)['reference']
    check(face['path']==origin['path']==ref['source'] and face['sha256']==origin['sha256']==ref['source_sha256']==ref['sha256']
          and ref['crop'] is None and ref['transform']=='byte-identical','V0.2 参考来源不符')
    p=safe(ROOT/ref['file'])
    check(p.is_file() and list(p.parent.iterdir())==[p] and sha(p)==ref['sha256'],'V0.2 参考目录或内容不符')
    return {m['path']:m['sha256'] for m in rows.values()}

def inspect_header(p):
    if p.suffix.lower() not in ('.safetensors','.sft'):
        return '未知',False
    with p.open('rb') as f:
        n=struct.unpack('<Q',f.read(8))[0]
        check(0<n<=64*1024*1024,'无效模型头')
        h=json.loads(f.read(n))
    meta=h.pop('__metadata__',{})
    dims={v['shape'][-1] for k,v in h.items()
          if 'attn2.to_k.weight' in k or 'attn2_to_k.lora_down.weight' in k}
    arch={(768,):'SD 1.x',(2048,):'SDXL',(1024,):'SD 2.x'}.get(tuple(dims),'未知')
    hint=(meta.get('ss_base_model_version','')+' '+meta.get('modelspec.architecture','')).lower()
    if 'sdxl' in hint or 'stable-diffusion-xl' in hint:
        arch='SDXL' if not dims or dims=={2048} else '冲突'
    return arch,any(k.startswith(('lora_te','text_encoder')) for k in h)

def find_files(config,kind,name):
    rel=Path(name)
    check(not rel.drive and not rel.root and '..' not in rel.parts and ':' not in name,'模型路径异常')
    return [safe(Path(root)/rel,C) for root in config[kind]['folders'] if (Path(root)/rel).is_file()]

def scan(force=False):
    instance()
    config=folders()
    resources()
    known={m['sha256']:k for k,m in read(DEPS)['models'].items()}
    cachefile=WORK/'studio-registry.json'
    if not cachefile.exists() and (WORK/'registry.json').is_file():
        cache={r['path']:r for r in read(WORK/'registry.json')['items']} if not force else {}
    else:
        cache={r['path']:r for r in read(cachefile)['items']} if cachefile.exists() and not force else {}
    items=[]
    for kind in config:
        for name in sorted(get('/models/'+kind)):
            files=find_files(config,kind,name)
            for p in files:
                st=p.stat()
                old=cache.get(str(p),{})
                h=old['sha256'] if old.get('stamp')==str(st.st_mtime_ns) and old['bytes']==st.st_size else sha(p)
                issue=''
                try:
                    arch,clip=inspect_header(p)
                except (ValueError,KeyError,AttributeError,TypeError,struct.error,IndexError):
                    arch,clip,issue='未知',False,'模型头损坏'
                role=known.get(h,'')
                if role in ('controlnet','ipadapter'):
                    arch='SDXL'
                if role=='clip_vision':
                    arch='ViT-H'
                if len(files)!=1:
                    issue='同名路径冲突'
                if arch in ('未知','冲突') and kind in ('checkpoints','loras'):
                    issue='架构不明或冲突'
                if kind=='loras' and (h==OLD or re.search(r'v0[._-]1\b',name,re.I)):
                    issue='旧 v0.1 禁用'
                for pin in read(DEPS)['models'].values():
                    if Path(pin['path'])==p and pin['sha256']!=h:
                        issue='登记摘要不符'
                items.append(dict(kind=kind,name=name,bytes=st.st_size,path=str(p),sha256=h,role=role,
                                  arch=arch,clip=clip,issue=issue,stamp=str(st.st_mtime_ns)))
    data=dict(at=now(),items=items,categories=list(config))
    save(cachefile,data,True)
    return data

def status():
    st=instance()
    q=get('/queue')
    return dict(device=next(d for d in st['devices'] if d['type']=='cuda'),
                running=len(q['queue_running']),waiting=len(q['queue_pending']),at=now())

def studio_idle():
    check(not (ROOT/'experiments/gpu.lock').exists(),'项目 GPU 锁已占用')
    for d in ['production_pilot','studio_manual_audit']:
        check(read(V1/d/'gpu_status.json')['active'] is False,'旧工作室有活动任务')
    for p in (OUT.parent/'workflow_v11_studio/gpu').glob('*'):
        if p.is_dir():
            check((p/'state.json').exists() and read(p/'state.json')['state'] in
                  {'success','failed_before_submit','native_failed','native_success_no_image'},'F1 正在执行或有待核对任务')

def gate():
    studio_idle()
    def smi(query):
        return subprocess.check_output(['nvidia-smi',query,'--format=csv,noheader,nounits'],
            encoding='mbcs',errors='replace',timeout=6,creationflags=subprocess.CREATE_NO_WINDOW).splitlines()
    lines=smi('--query-compute-apps=pid,process_name')
    check(all(str(C.parent/'python').lower() in s.lower() for s in lines if 'python' in s.lower()),'其他 Python 计算任务正在使用 GPU')
    rows=smi('--query-gpu=index,memory.used,utilization.gpu')
    idx,used,util=map(int,next(s for s in rows if s.split(',')[0].strip()=='0').split(','))
    check(util<35,'GPU 忙碌，请稍后手动检查')
    current=status()
    check(not current['running'] and not current['waiting'],'绘世队列非空，未提交')
    studio_idle()
    return dict(**current,gpu_pct=util,used_MiB=used,compute=[s.split(",")[0] for s in lines if "python" in s.lower()])

if __name__=='__main__':
    result=scan(True)
    print([(m['name'],m['arch'],m['role'],m['issue']) for m in result['items']])
    print(gate())
