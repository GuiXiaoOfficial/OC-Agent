"""Studio V2 HTTP boundary. No request accepts paths, raw graphs or engine URLs."""
import asyncio, http.client, json, os, re, secrets, subprocess, sys, time, traceback
from aiohttp import web
import core as c
import jobs
import workflow as wf

import library,session,comic,pipeline,daily,uuid
HOST='127.0.0.1:18745'
URL='http://'+HOST
pages={}
COOKIE='studio18745'
def page_session(request):
    sid=request.cookies.get(COOKIE)
    if not sid or not any(v['sid']==sid for v in pages.values()):
        sid=secrets.token_hex(32)
    while len(pages)>=128:
        pages.pop(next(iter(pages)))
    token=secrets.token_hex(32)
    pages[token]=dict(sid=sid,intent=None)
    return token,sid

def page_for(request,token):
    page=pages.get(token)
    check(page and secrets.compare_digest(request.cookies.get(COOKIE,''),page['sid']),
          '本页会话已失效，请刷新工作台并核对历史')
    return page

def invalidate_clicks():
    for page in pages.values():
        page['intent']=None

BUILD=wf.BUILD
lock=asyncio.Lock()
task=None
registry=None
check=c.check

def handle_done(t):
    if not t.cancelled() and t.exception():
        traceback.print_exception(t.exception())

async def generate(request):
    check(request.headers.get('Sec-Fetch-Mode')=='navigate' and
          request.headers.get('Sec-Fetch-Dest')=='iframe' and
          request.headers.get('Sec-Fetch-User')=='?1' and
          request.content_type=='application/x-www-form-urlencoded' and
          0<(request.content_length or 0)<=262144,'请从 Studio 主动点击生成')
    fields=await request.post()
    check(len(fields)==3 and set(fields)=={'page','intent','settings'},'生成请求格式错误')
    page=page_for(request,fields['page'])
    key=page['intent']
    check(key and secrets.compare_digest(key,fields['intent']),'操作已过期或重复，请核对历史')
    page['intent']=None
    daily.chrome_peer(request.transport.get_extra_info('peername'),request.transport.get_extra_info('sockname'))
    q=json.loads(fields['settings'])
    check(type(q)==dict,'方案格式错误')
    return await dispatch('generate',q,click=key)

async def dispatch(route,q,raw=None,*,click=None):
    global registry,task
    run=asyncio.to_thread
    if route.startswith('comic-'):
        return await run(comic.dispatch,route,q)
    if route=='assets':return await run(library.listing)
    if route=='annotate':return await run(library.annotate,q)
    if route=='edit':return await run(library.edit,q)
    if route=='prefs':return await run(library.prefs,q)
    if route=='profile':
        masters=await run(c.resources)
        refs=await run(pipeline.references)
        return dict(profile=c.read(c.HOME/'character.json'),masters=masters,refs={k:'V0.2 · 面部原图' for k in refs},poses=pipeline.POSES)
    if route=='daily':
        return daily.status()
    if route=='daily-disable':
        check(set(q)=={'mode'},'仅可撤销或切换确认方式')
        invalidate_clicks()
        return daily.disable(q['mode'])
    if route=='session':return session.status()
    if route=='revoke':return session.revoke()
    if route=='begin':
        check(not jobs.active(),'请先核对上一项任务')
        check(q=={'confirm':True} and not lock.locked() and (task is None or task.done()),'请核对测试会话')
        async with lock:
            return await run(session.begin)
    if route=='status':
        return await run(c.status)
    if route=='history':
        return await run(jobs.listing)
    if route=='detail':
        return await run(jobs.info,q['id'])
    if route=='upload':
        return await run(wf.upload,raw)
    if route in ('init','scan'):
        async with lock:
            issue=''
            try:
                registry=await run(c.scan,route=='scan')
                spec=await run(c.get,'/object_info/KSampler')
                schema=spec['KSampler']['input']['required']
            except Exception as e:
                if route=='scan':
                    raise
                issue=str(e)
                registry=next((c.read(c.WORK/f) for f in ('studio-registry.json','registry.json') if (c.WORK/f).exists()),dict(items=[],categories=[]))
                schema=c.read(c.HOME/'evidence/inventory.json')['classes']['KSampler']
            return dict(registry=registry,defaults=wf.defaults(registry['items']),samplers=schema['sampler_name'][0],
                        schedulers=schema['scheduler'][0],warning=issue,version=wf.VERSION,build=BUILD)
    check(registry is not None,'请重新载入模型目录')
    check(not lock.locked() and (task is None or task.done()),'已有任务正在核验或执行')
    async with lock:
        if route=='generate':
            check(click and not jobs.job(click).exists() and not jobs.active(),'重复请求或有未核对的任务')
            daily.allowed(q)
            invalidate_clicks()
            policy=daily.snapshot()
            data=await run(jobs.make_draft,q,registry['items'],click)
            daily.unchanged(policy)
            check(not jobs.active() and c.canonical(jobs.draft(click))==c.canonical(data),'任务或方案变化，停止提交')
            task=asyncio.create_task(jobs.execute(data,registry['items'],policy=policy))
            task.add_done_callback(handle_done)
            return dict(id=click,seed=data['plan']['settings']['seed'])
        if route=='prepare':
            check(not jobs.active(),'有未核对的任务，请先查看历史')
            return await run(jobs.make_draft,q,registry['items'])
        if route=='check':
            d=jobs.job(q['id'])
            check(d.exists(),'草稿尚未提交')
            return await run(jobs.reconcile,d)
        if route=='authorize':
            check(set(q)-{'session'}=={'id','signature','confirm','source'} and q['confirm'] is True,'请明确授权本次任务')
            data=jobs.draft(q['id'])
            check(data['plan'].get('code')==wf.STARTUP_HASHES==wf.code_hashes(),'草稿版本过期，请重新预检')
            check(q['signature']==data['signature'] and q['source']==data['plan']['settings']['source'],'确认内容不匹配')
            check(not jobs.job(q['id']).exists() and not jobs.active(),'重复请求或上次任务仍待核对')
            check(bool(q.get('session'))==bool(data['plan']['settings'].get('test')),'测试标识不匹配')
            check(q.get('session'),'普通方案请回到工作台点击生成')
            ticket=session.reserve(data,q['session'])
            task=asyncio.create_task(jobs.execute(data,registry['items'],ticket))
            task.add_done_callback(handle_done)
            return dict(message='测试授权已登记，正在复核')
        raise ValueError('操作不存在')

async def handler(request):
    try:
        check(request.remote=='127.0.0.1' and request.headers.get('Host')==HOST and
              request.raw_path==request.path,'仅允许本机入口')
        path=request.path
        if request.method=='GET':
            if path=='/health':
                return web.json_response(dict(app='oc-v2',pid=os.getpid(),version=wf.VERSION,build=BUILD))
            if path.startswith('/comic-file/'):
                raw,mime=await asyncio.to_thread(comic.file,path)
                return web.Response(body=raw,content_type=mime)
            if path.startswith('/asset/'):
                return web.Response(body=await asyncio.to_thread(library.image,path[7:]),content_type='image/png')
            if path.startswith('/media/'):
                h=path[7:]
                masters={v:k for k,v in (await asyncio.to_thread(c.resources)).items()}
                p=c.safe(c.ROOT/masters[h]) if h in masters else await asyncio.to_thread(pipeline.locate,h)
                b=p.read_bytes()
                check(c.digest(b)==h,'图片摘要错误')
                return web.Response(body=b,content_type='image/png')
            if path in ('/','/app.js','/style.css','/studio.js','/editor.js','/editor.css','/comic.js','/comic.css'):
                p=(c.HOME if path.startswith(('/comic','/editor')) else c.APP)/('index.html' if path=='/' else path[1:])
                body=p.read_bytes()
                if path=='/':
                    check(request.headers.get('Sec-Fetch-Site') in ('none','same-origin')
                          and request.headers.get('Sec-Fetch-Dest')=='document','请直接打开本机工作台')
                    token,sid=page_session(request)
                    resp=web.Response(body=body.replace(b'__TOKEN__',token.encode()),content_type='text/html',charset='utf-8')
                    resp.set_cookie(COOKIE,sid,httponly=True,samesite='Strict',path='/')
                    return resp
                return web.Response(body=body,content_type={'.html':'text/html','.js':'application/javascript','.css':'text/css'}[p.suffix],charset='utf-8')
            match=re.fullmatch('/source/([a-f0-9]{64})',path)
            if match:
                raw=c.safe(wf.source(match[1])).read_bytes()
                check(c.digest(raw)==match[1],'原图摘要不匹配')
                return web.Response(body=raw,content_type='image/png')
            match=re.fullmatch('/candidate/([a-f0-9]{32})/([0-3])',path)
            if match:
                data=await asyncio.to_thread(jobs.info,match[1])
                check(data['status']['state']=='success','尚无候选')
                raw=c.safe(jobs.job(match[1])/match[2]/'image.png').read_bytes()
                check(c.digest(raw)==data['result']['hashes'][int(match[2])],'候选摘要不匹配')
                return web.Response(body=raw,content_type='image/png')
            raise web.HTTPNotFound()
        check(request.method=='POST' and request.headers.get('Origin')==URL and
              request.headers.get('Sec-Fetch-Site')=='same-origin','请仅从本机工作台操作')
        if path=='/generate':
            return web.Response(text=json.dumps(await generate(request)))
        page=page_for(request,request.headers.get('X-Studio',''))
        if path=='/daily-disable':
            daily.chrome_peer(request.transport.get_extra_info('peername'),request.transport.get_extra_info('sockname'))
        if path=='/intent':
            if lock.locked() or (task and not task.done()) or jobs.active():
                return web.json_response(dict(intent=None))
            if not page['intent']:
                page['intent']=uuid.uuid4().hex
            return web.json_response(dict(intent=page['intent']))
        upload=path=='/upload'
        check(request.content_type==('image/png' if upload else 'application/json') and
              0<(request.content_length or 0)<=(24*1024**2 if upload else 131072),'请求格式或大小不符')
        raw=await request.read()
        q={} if upload else json.loads(raw)
        check(type(q)==dict,'请求体错误')
        return web.json_response(await dispatch(path[1:],q,raw))
    except web.HTTPException:
        raise
    except Exception as e:
        if not isinstance(e,ValueError):
            traceback.print_exc()
        if request.path=='/generate':
            return web.Response(text=json.dumps(dict(error=str(e) or type(e).__name__)),status=400)
        return web.json_response(dict(error=str(e) or type(e).__name__),status=400)

async def headers(request,response):
    frame="'self'" if request.path=='/generate' else "'none'"
    response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
        'Cross-Origin-Resource-Policy':'same-origin','Referrer-Policy':'same-origin',
        'Content-Security-Policy':f"default-src 'self'; img-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors {frame}; form-action 'self'"})

async def startup(app):
    for d in jobs.active():
        try:
            await asyncio.to_thread(jobs.reconcile,d)
        except Exception as e:
            jobs.update(d,'unknown','重启核对未完成 · '+str(e))

def app():
    a=web.Application(client_max_size=25*1024**2)
    a.router.add_route('*','/{tail:.*}',handler)
    a.on_response_prepare.append(headers)
    a.on_startup.append(startup)
    return a

def running():
    conn=http.client.HTTPConnection('127.0.0.1',18745,timeout=3)
    try:
        conn.request('GET','/health')
        info=json.load(conn.getresponse())
        check(info.get('app')=='oc-v2' and info.get('version')==wf.VERSION and info.get('build')==BUILD,'18745 已被其他版本或程序占用')
        return True
    except ConnectionRefusedError:
        return False
    finally:
        conn.close()

def launch():
    c.safe(c.WORK).mkdir(exist_ok=True)
    try:
        print(c.status()['device']['name'])
        c.resources()
        for kind in ('checkpoints','loras','clip_vision','controlnet','ipadapter'):
            if not c.get('/models/'+kind):print('未找到 '+kind)
        for node in sorted(wf.ALLOWED|pipeline.ALLOWED):
            if node not in c.get('/object_info/'+node):print('缺少节点 '+node)
    except Exception as exc:
        print('启动检查提示',exc,'可浏览本机历史')
    if not running():
        logpath=c.WORK/('server-'+secrets.token_hex(6)+'.log')
        with logpath.open('xb') as f:
            child=subprocess.Popen([sys.executable,'-B','-X','utf8',str(c.APP/'server.py'),'--server'],
                cwd=c.APP,stdin=subprocess.DEVNULL,stdout=f,stderr=f,creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(40):
            if running():
                break
            check(child.poll() is None,'启动失败 '+str(logpath))
            time.sleep(.4)
        else:
            raise RuntimeError('等待超时 '+str(logpath))
    if '--serve-only' not in sys.argv:
        url=URL+'/'
        if '--review' in sys.argv:
            key=sys.argv[sys.argv.index('--review')+1]
            jobs.draft(key)
            url+='#'+key
        subprocess.Popen(['C:/Program Files/Google/Chrome/Application/chrome.exe','--new-window',url])
    print(URL)

if __name__=='__main__':
    if '--server' in sys.argv:
        web.run_app(app(),host='127.0.0.1',port=18745,access_log=None)
    else:
        launch()
