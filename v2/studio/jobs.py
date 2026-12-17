"""One explicitly approved task at a time. Never replay a POST."""
import asyncio, ctypes, json, re, struct, time, traceback, uuid
import aiohttp
import daily
import core as c
import workflow as wf

BASE='http://127.0.0.1:8188'
TERMINAL={'success','failed','cancelled','missing'}
check=c.check
_live={}

def job(key):
    check(type(key)==str and re.fullmatch('[a-f0-9]{32}',key),'任务编号无效')
    return c.safe(c.OUT/key)

def draft(key):
    d=job(key)
    data=c.read(c.safe(c.WORK/'drafts'/(key+'.json')))
    check(data['id']==key and c.digest(c.canonical(data['plan']))==data['signature'],'草稿摘要错误')
    return data

def make_draft(q,items,key=None):
    if q.get('random') is True:
        q=dict(q,seed=wf.secrets.randbelow(2**53))
    data=wf.prepare(q,items)
    key=key or uuid.uuid4().hex
    job(key)
    data.update(id=key,created=c.now())
    c.save(c.WORK/'drafts'/(key+'.json'),data)
    return data

def event(d,kind,**data):
    with c.safe(d/'events.jsonl').open('ab') as stream:
        stream.write(c.canonical(dict(at=c.now(),kind=kind,**data))+b'\n')

def state(d):
    current=_live.get(d)
    if current is not None:
        return current.copy()
    if (d/'state.json').exists():
        return c.read(c.safe(d/'state.json'))
    return dict(state='unknown' if d.exists() else 'draft',id=d.name)

def progress(d,stage,message):
    # The durable state already holds the UUID. WebSocket events are journaled
    # separately. Never make receipt of a PNG depend on replacing a UI file.
    _live[d]=dict(state(d),state=stage,message=message,at=c.now())

def update(d,stage,message,**kw):
    s=dict(state(d),state=stage,message=message,at=c.now(),**kw)
    c.save(d/'state.json',s,True)
    _live.pop(d,None)
    event(d,'state',record=s)
    return s

def active():
    return [job(p.name) for p in c.OUT.glob('*') if p.is_dir() and state(p)['state'] not in TERMINAL]

def info(key):
    data=draft(key)
    d=job(key)
    s=state(d)
    if s['state']=='success':
        result=c.read(c.safe(d/'result.json'))
        for i,h in enumerate(result['hashes']):
            check(c.sha(c.safe(d/str(i)/'image.png'))==h,'候选 SHA-256 不匹配')
        check(c.digest(c.canonical(c.read(c.safe(d/'workflow.api.json'))))==result['graph_sha256']
              and result['signature']==data['signature'],'任务记录与草稿不匹配')
        data['result']=result
    data['status']=s
    return data

def listing():
    rows=[]
    for p in (c.WORK/'drafts').glob('*.json'):
        data=draft(p.stem)
        s=state(job(p.stem))
        q=data['plan']['settings']
        rows.append(dict(s,created=data['created'],mode=q['mode'],seed=q['seed'],
                         checkpoint=q['checkpoint'],positive=q['positive'][:80],batch=q['batch']))
    return sorted(rows,key=lambda r:r['created'],reverse=True)

def confirm(data):
    q=data['plan']['settings']
    desc='文生图' if q['mode']=='txt' else '图生图'
    lines=['仅授权以下一次本地 GPU 任务？',data['id'],desc+' · '+q['checkpoint'],
           f"Seed {q['seed']} · {q['width']} × {q['height']} · {q['batch']} 张",
           f"Steps {q['steps']} · CFG {q['cfg']} · Denoise {q['denoise']} · {q['sampler']} / {q['scheduler']}",
           *[f"{l['name']} · 模型 {l['model']} / CLIP {l['clip']}" for l in q['loras']],
           q['positive'][:160], '方案 SHA-256',data['signature']]
    if q['source']:
        lines+=['批准此原图仅供本次使用',q['source']]
    return ctypes.windll.user32.MessageBoxW(None,'\n'.join(lines),'OC-Agent V2 · 本机确认',0x10000|0x100|0x24)==6

def finish(d,hist):
    payload=c.read(d/'submitted.json')
    pid=payload['prompt_id']
    plan=draft(d.name)
    q=plan['plan']['settings']
    name=d/'history.api.json'
    if not name.exists():
        c.save(name,hist)
    check(c.read(name)==hist and hist['prompt'][1]==pid and hist['prompt'][2]==payload['prompt']==plan['plan']['workflow'],
          'History 与任务图不符')
    status=hist['status']
    if status['status_str']=='error':
        interrupted=any(k=='execution_interrupted' for k,_ in status['messages'])
        return update(d,'cancelled' if interrupted else 'failed','原生任务中断' if interrupted else '绘世执行失败，已保留 History')
    check(status['completed'] and status['status_str']=='success','原生状态未确定')
    frames=sorted(d.glob('frame-*.png'))
    if len(frames)!=q['batch']:
        return update(d,'missing','原生成功但回传帧不完整，保留证据且不重投')
    stamps={k:x['timestamp'] for k,x in status['messages'] if 'timestamp' in x}
    elapsed=(stamps['execution_success']-stamps['execution_start'])/1000
    hashes=[]
    def archive(p,b):
        if p.exists():
            check(c.sha(c.safe(p))==c.digest(b),'已有证据不一致 '+p.name)
        else:
            c.write(p,b)
    if q['source']:
        check(c.sha(d/'original.png')==q['source'],'归档原图有变化')
    for i,f in enumerate(frames):
        raw=c.safe(f).read_bytes()
        wf.png(raw,(q['width'],q['height']))
        if 'edit' in q:
            raw,audit=wf.pipeline.composite(q,raw)
            archive(d/str(i)/'pixel-audit.json',c.canonical(audit))
        hashes.append(c.digest(raw))
        target=d/str(i)
        archive(target/'image.png',raw)
        for n in ['parameters.json','workflow.api.json','events.jsonl']:
            archive(target/n,(d/n).read_bytes() if n!='events.jsonl' else (d/'execution.jsonl').read_bytes())
        archive(target/'result.json',c.canonical(dict(index=i,prompt_id=pid,sha256=hashes[-1],review='pending',seconds=elapsed,
                  frame_sha256=c.sha(f),output_node=next(k for k,v in payload['prompt'].items() if v['class_type']=='SaveImageWebsocket'))))
    result=dict(hashes=hashes,seconds=elapsed,review='pending',signature=plan['signature'],
                graph_sha256=c.sha(d/'workflow.api.json'),history_sha256=c.sha(name),prompt_id=pid)
    archive(d/'result.json',c.canonical(result))
    return update(d,'success','候选已核验，待人工审核',seconds=elapsed)

def reconcile(d):
    if state(d)['state'] in TERMINAL:
        return state(d)
    if not (d/'reservation.json').exists():
        return update(d,'failed','未形成预留，未提交')
    c.instance()
    ticket=c.read(d/'reservation.json')
    pid=ticket['prompt_id']
    check(str(uuid.UUID(pid))==pid and ticket['payload']==c.sha(d/'submitted.json'),'预留凭证不一致')
    if 'authorization_id' in ticket:
        authority=c.read(d/'authorization.json')
        check(ticket['authority']==c.sha(d/'authorization.json')
              and ticket['authorization_id']==authority['authorization_id']
              and authority['id']==d.name and authority['signature']==ticket['signature']==draft(d.name)['signature'],
              '原任务授权凭证不一致，保留现场')
    hist=c.get('/history/'+pid).get(pid)
    if hist:
        if not (d/'execution.jsonl').exists():
            c.write(d/'execution.jsonl',(d/'events.jsonl').read_bytes())
        return finish(d,hist)
    queue=c.get('/queue')
    for k,stage,label in [('queue_running','running','原生执行中'),('queue_pending','waiting','原生等待中')]:
        if any(row[1]==pid for row in queue[k]):
            return update(d,stage,label+'，稍后再核对')
    return update(d,'unknown','队列和 History 均无回执，请勿重复提交')

async def monitor_vram(d):
    while True:
        try:
            stats=await asyncio.to_thread(c.status)
            free=stats['device']['vram_free']
        except (OSError,ValueError,KeyError,TypeError,IndexError,StopIteration) as exc:
            event(d,'telemetry_error',error=str(exc))
        else:
            event(d,'vram',free=free)
        await asyncio.sleep(2)

async def stream(d,payload,ws):
    monitor=asyncio.create_task(monitor_vram(d))
    try:
        await receive_frames(d,payload,ws)
    finally:
        # Never let a slow stats request hold up the dedicated PNG receiver.
        await asyncio.wait({monitor},timeout=.15)
        if not monitor.done():
            monitor.cancel()
        try:
            await monitor
        except asyncio.CancelledError:
            if not monitor.cancelled():
                raise

async def receive_frames(d,payload,ws):
    pid=payload['prompt_id']
    output=next(k for k,v in payload['prompt'].items() if v['class_type']=='SaveImageWebsocket')
    code=None
    count=0
    end=time.monotonic()+1200
    while time.monotonic()<end:
        try:
            msg=await ws.receive(timeout=3)
        except TimeoutError:
            continue
        if msg.type==aiohttp.WSMsgType.TEXT:
            item=msg.json()
            data=item.get('data',{})
            if data.get('prompt_id')!=pid:
                continue
            event(d,'native',message=item)
            kind=item['type']
            if kind=='executing':
                code=data.get('node')
            if kind=='execution_start':
                progress(d,'running','绘世执行中')
            if kind=='progress':
                progress(d,'running',f"执行进度 {data['value']} / {data['max']}")
            if kind in ('execution_success','execution_error','execution_interrupted'):
                return
        elif msg.type==aiohttp.WSMsgType.BINARY:
            if code==output and msg.data[:8]==struct.pack('>II',1,2):
                c.write(d/f'frame-{count}.png',msg.data[8:])
                event(d,'frame',index=count,sha256=c.digest(msg.data[8:]),node=output,prompt_id=pid)
                count+=1
            else:
                event(d,'preview_ignored',node=code,header=msg.data[:8].hex())
        else:
            raise ConnectionError('WebSocket 已断开')
    raise TimeoutError('等待终态超时')

class PolicyStopped(ValueError):
    pass

async def submit(d,payload,signature):
    authority=c.read(d/'authorization.json')
    def recheck():
        check(c.read(d/'authorization.json')==authority and authority['id']==d.name and
              authority['signature']==signature and c.read(d/'submitted.json')==payload,
              '授权或请求内容变更')
        if authority.get('daily'):
            daily.recheck(authority['daily'])
        if authority.get('session'):
            import session as grants
            grants.recheck(authority['session'])

    timeout=aiohttp.ClientTimeout(total=None,sock_connect=6,sock_read=45)
    trace=aiohttp.TraceConfig()
    async def sent(session,ctx,params):
        if params.method=='POST':
            # aiohttp calls this hook before serializing headers. A revocation
            # during connection setup must still prevent the first byte.
            try:
                recheck()
            except ValueError as exc:
                raise PolicyStopped(str(exc)) from exc
            event(d,'http_headers_sent',method=params.method,path=params.url.path,prompt_id=payload['prompt_id'])
    trace.on_request_headers_sent.append(sent)
    async with aiohttp.ClientSession(timeout=timeout,trust_env=False,trace_configs=[trace]) as session:
        async with session.ws_connect(BASE+'/ws',params={'clientId':payload['client_id']},max_msg_size=32*1024**2) as ws:
            check((await ws.receive_json(timeout=8))['type']=='status','绘世未确认专用连接')
            pid=payload['prompt_id']
            check(not await asyncio.to_thread(c.get,'/history/'+pid),'任务编号已有历史')
            gate=await asyncio.to_thread(c.gate)
            check(wf.code_hashes()==wf.STARTUP_HASHES,'服务文件变化，停止提交')
            recheck()
            c.save(d/'reservation.json',dict(at=c.now(),prompt_id=pid,signature=signature,limit=1,
                   payload=c.sha(d/'submitted.json'),authority=c.sha(d/'authorization.json'),
                   authorization_id=authority['authorization_id'],gate=gate))
            update(d,'unknown','正在提交一次，等待回执',submitted=c.now(),prompt_id=pid)
            progress(d,'waiting','正在提交一次，等待回执')
            async with session.post(BASE+'/prompt',json=payload,allow_redirects=False) as r:
                ack=await r.json()
                c.save(d/'ack.json',ack)
                event(d,'http_ack',status=r.status,prompt_id=ack.get('prompt_id'))
                if r.status==400 and 'error' in ack and not ack.get('prompt_id'):
                    return update(d,'failed','绘世拒绝工作流，详见 ack.json')
                check(r.status==200 and ack.get('prompt_id')==pid and not ack.get('node_errors'),'回执异常')
            progress(d,'waiting','绘世已接收')
            await stream(d,payload,ws)
    for _ in range(12):
        hist=await asyncio.to_thread(c.get,'/history/'+pid)
        if pid in hist:
            return await asyncio.to_thread(reconcile,d)
        await asyncio.sleep(.5)
    raise TimeoutError('History 尚无终态')

async def execute(data,items,ticket=None,policy=None):
    d=job(data['id'])
    check(not d.exists() and not active(),'已受理、重复请求或前一任务待核对')
    d.mkdir(parents=True,exist_ok=False)
    try:
        receipt=None
        update(d,'waiting','正在核对授权' if ticket or policy and policy['mode']=='active' else '等待 Windows 本机确认')
        check(bool(ticket)==bool(data['plan']['settings'].get('test')),'任务与授权类型不匹配')
        if ticket:
            import session as grants
            grants.recheck(ticket)
            check(ticket['job']==d.name and ticket['signature']==data['signature'],'授权绑定错误')
        elif policy is not None:
            receipt=await daily.authorize(data,policy,confirm)
            if not receipt:
                return update(d,'cancelled','本机取消，未提交')
        elif not await asyncio.to_thread(confirm,data):
            return update(d,'cancelled','本机取消，未提交')
        authority=dict(at=c.now(),id=d.name,scope='studio_v2_only',session=ticket,
            authorization_id=str(uuid.uuid4()),daily=receipt,
            method='browser + Windows bounded development session' if ticket else receipt['method'] if receipt else 'browser + Windows Yes',
            limit=1,signature=data['signature'],source=data['plan']['settings']['source'],images=data['plan']['settings']['batch'])
        c.save(d/'authorization.json',authority)
        update(d,'waiting','重新核验绘世、模型和输入')
        q=data['plan']['settings']
        actual=await asyncio.to_thread(wf.prepare,q,items)
        check(actual['signature']==data['signature'],'授权方案变化，已停止')
        c.save(d/'preflight.json',actual)
        if q['source']:
            c.write(d/'original.png',wf.source(q['source']).read_bytes())
            check(c.sha(d/'original.png')==q['source'],'原图变化')
        if 'edit' in q:
            mask=wf.source(q['edit']['mask']).read_bytes()
            check(c.digest(mask)==q['edit']['mask'],'选区变化')
            c.write(d/'mask.png',mask)
        payload=dict(prompt=actual['plan']['workflow'],client_id=str(uuid.uuid4()),prompt_id=str(uuid.uuid4()))
        c.save(d/'parameters.json',dict(actual['plan'],prompt_id=payload['prompt_id'],stats=actual['stats'],
               authorization=c.sha(d/'authorization.json'),authorization_id=authority['authorization_id'],review='pending'))
        c.save(d/'workflow.api.json',payload['prompt'])
        c.save(d/'submitted.json',payload)
        check(c.read(d/'authorization.json')==authority,'授权记录变化，已停止')
        return await submit(d,payload,data['signature'])
    except Exception as e:
        c.save(d/'error.json',dict(at=c.now(),traceback=traceback.format_exc()))
        if isinstance(e,PolicyStopped):
            return update(d,'cancelled','已预留，发送前停止 · '+str(e))
        if (d/'reservation.json').exists():
            update(d,'unknown','待核对，禁止自动重试 · '+str(e))
            try:
                return await asyncio.to_thread(reconcile,d)
            except Exception:
                event(d,'reconcile_error',error=traceback.format_exc())
                return state(d)
        return update(d,'failed','提交前停止 · '+str(e))
    finally:
        _live.pop(d,None)
