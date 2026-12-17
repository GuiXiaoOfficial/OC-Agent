"""Read-only proof of the two V0.2 replacement conditions. Never submit here."""
import copy
import core as c

BASE=c.HOME/'evidence/production/browser-1797075992393'
SIG={'A':'cade779a9b2064ae886b2ed2dc2f976aa581a1a2774142fba39c99e671637878',
     'C':'9bde0c6c1d44197582dc6c02bd57d5720f8a75c57565499f3c4a152dd345fcb0',
     'D':'01ff8f53d54321cf3871110f06cd138154a589626558e1e34bc284b34d3d6a73',
     'Mix':'69d01e12599939da9faf357e511f705dfa06e98423dc81a529428bc30a9990cb'}
OLD_FACE='a43d79e758e7f62e3c8477747e00e190030810345e0fa23ae1de1f7bd10c50aa'

def controls(live=False):
    import jobs
    c.resources()
    ids=c.read(BASE/'ids.json')
    c.check(c.sha(BASE/'verified.json')=='f4038258f8c40de455f93a2f70437b0eeb1bb6947775b3680144cfa08da6bbe6','对照回执变化')
    verified=c.read(BASE/'verified.json')['jobs']
    plans={}
    for name,sig in SIG.items():
        item=jobs.info(ids[name])
        p=plans[name]=item['plan']
        r=item['result']
        hist=c.read(jobs.job(ids[name])/'history.api.json')
        c.check(item['signature']==sig and verified[name]['job']==ids[name] and verified[name]['hashes']==r['hashes']
            and hist['prompt'][2]==p['workflow'] and hist['prompt'][1]==r['prompt_id']==verified[name]['prompt_id'],
            '对照图或历史不匹配 '+name)
        if live:c.check(c.get('/history/'+r['prompt_id']).get(r['prompt_id'])==hist,'原生对照历史变化')
    a,ip,pose=plans['A']['settings'],plans['C']['settings']['ip'],plans['D']['settings']['pose']
    c.check(a['seed']==2026121281 and ip['hash']==OLD_FACE and plans['C']['settings']==dict(a,ip=ip)
            and plans['D']['settings']==dict(a,pose=pose) and plans['Mix']['settings']==dict(a,pose=pose,ip=ip),
            '对照条件不一致')
    return plans

def expected(name,plans):
    import pipeline
    c.check(name in ('C','Mix'),'不支持的补测')
    h,path=next(iter(pipeline.references().items()))
    q=copy.deepcopy(plans[name]['settings'])
    q['ip']['hash']=h
    g=copy.deepcopy(plans[name]['workflow'])
    g['30']['inputs'].update(directory=path.parent.as_posix(),skip_first_images=0)
    return q,g

def check_plan(plan):
    name='Mix' if 'pose' in plan['settings'] else 'C'
    baseline=controls()
    q,g=expected(name,baseline)
    c.check(q==plan['settings'] and g==plan['workflow'] and plan['models']==baseline[name]['models']
         and plan['media']['origin']==c.read(c.VISUAL)['reference'],'仅允许 V0.2 参考替换，发现其他差异')
    return name

if __name__=='__main__':
    import workflow as w
    c.instance()
    plans=controls(True)
    items=c.read(c.WORK/'studio-registry.json')['items']
    for n in ('A','D'):
        q=plans[n]['settings']
        c.check(w.compile_graph(q,w.validate(q,items))==plans[n]['workflow'],'旧基准无法复现')
    for n in ('C','Mix'):
        q,g=expected(n,plans)
        data=w.prepare(q,items)
        c.check(check_plan(data['plan'])==n,'目标错误')
        print(n,data['signature'],data['plan']['media'],data['classes'])

