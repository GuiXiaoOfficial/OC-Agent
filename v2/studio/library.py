"""Immutable outputs with a local annotation and human review journal."""
import ctypes,io,re,uuid,threading
from PIL import Image
import core as c
import jobs,workflow as wf
check=c.check
CPU=c.OUT.parent/'studio_v2_cpu'
STORE=c.WORK/'catalog'
LOCK=threading.Lock()
CATEGORIES='角色参考图 正式服装 公共配件 人物立绘 表情素材 姿态素材 场景素材 漫画画格 临时生成 待审核候选'.split()

def parse(key):
    check(type(key)==str and re.fullmatch('[a-f0-9]{32}-[0-3]',key),'资产编号不合法')
    return key.split('-')

def record(key):
    k,i=parse(key)
    d=c.safe(CPU/k)
    if d.exists():
        check(i=='0','CPU 输出序号错误')
        r=c.read(c.safe(d/'result.json'))
        p=c.read(c.safe(d/'parameters.json'))
        check(c.digest(c.canonical(p))==r['signature'],'编辑记录变更')
        return d,dict(created=r['created'],hash=r['sha256'],size=p['output_size'],settings=p,engine='CPU',session=r['session'])
    d=jobs.job(k)
    job=jobs.info(k)
    check(job['status']['state']=='success','不可用的候选')
    q=job['plan']['settings']
    ticket=c.read(c.safe(d/'authorization.json')).get('session') or {}
    return c.safe(d/i),dict(created=job['created'],hash=job['result']['hashes'][int(i)],size=[q['width'],q['height']],
                            settings=q,engine='GPU',session=ticket.get('id',''))

def image(key):
    d,m=record(key)
    b=c.safe(d/'image.png').read_bytes()
    check(c.digest(b)==m['hash'],'图片完整性验证失败')
    return b

def meta(key):
    d,m=record(key)
    q=m['settings']
    if m['engine']=='CPU':check(c.sha(c.safe(d/'image.png'))==m['hash'],'CPU 图片摘要错误')
    info=dict(m,id=key,url='/asset/'+key,parent=q.get('parent',''),title=m['engine']+' · '+str(q.get('seed',q.get('edit',{}).get('op')))+' / '+key[-1],
              review='pending',category='临时生成' if m['session'] else '待审核候选',tags='',favorite=False)
    f=c.safe(STORE/'annotations'/(key+'.json'))
    if f.exists():
        a=c.read(f)
        check(a['hash']==m['hash'],'标注与图片不匹配')
        info.update(a)
    return info

def parent(q):
    if q['parent']:
        check(meta(q['parent'])['hash']==q['source'],'父图及输入摘要不同')
    elif q.get('source'):
        check(not any(m['hash']==q['source'] and m['session'] for m in listing()['items']),'请选择资产库中的测试父图继续操作')

def edit(q):
    import editor
    parent(q)
    b,p=editor.process(q)
    session=meta(q['parent'])['session'] if q['parent'] else ''
    k=uuid.uuid4().hex
    d=CPU/k
    stamp=c.now()
    c.write(d/'image.png',b)
    c.save(d/'parameters.json',p)
    c.save(d/'workflow.api.json',dict(engine='CPU',version=wf.VERSION,code=wf.STARTUP_HASHES,operation=q['edit']))
    c.write(d/'events.jsonl',c.canonical(dict(at=stamp,op=q['edit']['op']))+b'\n')
    c.save(d/'result.json',dict(created=stamp,review='pending',sha256=c.digest(b),signature=c.digest(c.canonical(p)),session=session))
    return meta(k+'-0')

def listing():
    keys=[]
    for row in jobs.listing():
        if row['state']=='success':
            keys.extend(row['id']+'-'+str(i) for i in range(row['batch']))
    keys.extend(p.parent.name+'-0' for p in CPU.glob('*/result.json'))
    rows=[];warnings=[]
    for k in keys:
        try:rows.append(meta(k))
        except Exception as e:warnings.append(k+' '+str(e))
    return dict(items=sorted(rows,key=lambda x:x['created'],reverse=True),categories=CATEGORIES,warnings=warnings)

def annotate(q):
    with LOCK:
        key=q['id']
        a=meta(key)
        check(a['hash']==q['hash'],'资产摘要不同')
        state={k:a[k] for k in ('hash','category','tags','favorite','review','title')}
        if 'review' in q:
            v=q['review']
            check(v in ('approved','rejected') and not a['session'] and a['review']=='pending','测试图或已审核素材不可转为正式资产')
            check(ctypes.windll.user32.MessageBoxW(None,('正式入库' if v=='approved' else '驳回')+'此图？\n'+key+'\n'+a['hash'],
                     'OC-Agent · 人工终审',0x10000|0x100|0x24)==6,'未批准变更')
            state['review']=v
        else:
            check(q['category'] in CATEGORIES and type(q['favorite'])==bool and all(type(q[k])==str and len(q[k])<=160 for k in ('title','tags')),'标注格式错误')
            for k in ('category','tags','favorite','title'):state[k]=q[k]
        c.save(STORE/'journal'/key/(uuid.uuid4().hex+'.json'),dict(state,at=c.now(),previous=a['review']))
        c.save(STORE/'annotations'/(key+'.json'),state,True)
        return meta(key)

def prefs(q):
    with LOCK:
        p=c.safe(STORE/'presets.json')
        data=c.read(p) if p.exists() else {}
        if q:
            check(q['name'] in ('texts','fav','combos','parameters') and type(q['value'])==list and len(q['value'])<=100,'预设格式或数量错误')
            data[q['name']]=q['value']
            c.save(p,data,True)
        return data

