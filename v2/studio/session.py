"""Local test grants are process-bound. Never replay a reservation."""
import ctypes,uuid,time,secrets
import core as c
import pipeline

grant=None
MAX=2
SCOPE=c.WORK/'v02-night-20261212'
TTL=2700
def status():
    if not grant:return dict(active=False)
    return dict(active=valid(),remaining=MAX-grant['used'],
                seconds=max(0,int(grant['until']-time.monotonic())),id=grant['id'])

def valid():
    return bool(grant and not grant['revoked'] and time.monotonic()<grant['until'])

def revoke():
    if valid():
        grant['revoked']=True
        c.save(grant['dir']/'revoked.json',dict(at=c.now(),count=grant['used']))
    return status()

def begin():
    global grant
    c.check(not valid(),'已有测试会话，请先撤销')
    title='OC-Agent V2 · 研发测试任务'
    c.check(not all((SCOPE/(n+'.json')).exists() for n in ('C','Mix')),'夜间两项补测额度已用完')
    desc=('确认 V2 Studio 夜间补测？仅限本标签页，45 分钟内最多两次，每项一张。\n'
          '固定 Seed 2026121281，C 与 Mix 仅替换 V0.2 只读面部参考 893ed045，Mix 保持原姿态。\n'
          '仍须在工作台逐项预检、勾选并提交。设置中随时撤销，不中断已提交任务。禁止正式入库。')
    c.check(ctypes.windll.user32.MessageBoxW(None,desc,title,0x10000|0x100|0x24)==6,'测试会话已取消')
    key=uuid.uuid4().hex
    path=c.WORK/'test-sessions'/key
    c.save(path/'grant.json',dict(id=key,at=c.now(),scope=desc,method='Windows Yes',maximum=MAX,seconds=TTL))
    grant=dict(id=key,dir=path,until=time.monotonic()+TTL,used=0,secret=secrets.token_hex(32),revoked=False)
    return dict(status(),key=grant['secret'])

def reserve(data,key):
    import comparison
    q=data['plan']['settings']
    c.check(valid() and grant['used']<MAX and secrets.compare_digest(key,grant['secret']),'测试会话无效或额度耗尽')
    c.check(q.get('test') and q['batch']==1,'仅限单张补测')
    name=comparison.check_plan(data['plan'])
    c.check(not (SCOPE/(name+'.json')).exists(),'此条件已预留，禁止重投')
    grant['used']+=1
    rec=dict(id=grant['id'],case=name,number=grant['used'],job=data['id'],at=c.now(),signature=data['signature'],
             grant_sha=c.sha(grant['dir']/'grant.json'))
    c.save(SCOPE/(name+'.json'),rec)
    c.save(grant['dir']/(str(grant['used'])+'.json'),rec)
    return rec

def recheck(ticket):
    c.check(c.read(SCOPE/(ticket['case']+'.json'))==ticket if valid() else False,'补测凭据无效')
    c.check(valid() and grant['id']==ticket['id'] and c.read(grant['dir']/(str(ticket['number'])+'.json'))==ticket,
            '测试会话已撤销或过期，停止提交')

