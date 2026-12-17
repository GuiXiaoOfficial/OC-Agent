"""Studio V2 HTTP boundary. No request accepts paths, raw graphs or engine URLs."""
import asyncio, http.client, json, os, re, secrets, subprocess, sys, time, traceback
from aiohttp import web
import core as c
import jobs
import workflow as wf

HOST='127.0.0.1:18744'
URL='http://'+HOST
TOKEN=secrets.token_hex(32)
BUILD=wf.BUILD
lock=asyncio.Lock()
task=None
registry=None
check=c.check

def handle_done(t):
    if not t.cancelled() and t.exception():
        traceback.print_exception(t.exception())

async def dispatch(route,q,raw=None):
    global registry,task
    run=asyncio.to_thread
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
                registry=c.read(c.WORK/'registry.json') if (c.WORK/'registry.json').exists() else dict(items=[],categories=[])
                schema=c.read(c.HOME/'evidence/inventory.json')['classes']['KSampler']
            return dict(registry=registry,defaults=wf.defaults(registry['items']),samplers=schema['sampler_name'][0],
                        schedulers=schema['scheduler'][0],warning=issue,version=wf.VERSION)
    check(registry is not None,'请重新载入模型目录')
    check(not lock.locked() and (task is None or task.done()),'已有任务正在核验或执行')
    async with lock:
        if route=='prepare':
            check(not jobs.active(),'有未核对的任务，请先查看历史')
            return await run(jobs.make_draft,q,registry['items'])
        if route=='check':
            d=jobs.job(q['id'])
            check(d.exists(),'草稿尚未提交')
            return await run(jobs.reconcile,d)
        if route=='authorize':
            check(set(q)=={'id','signature','confirm','source'} and q['confirm'] is True,'请明确授权本次任务')
            data=jobs.draft(q['id'])
            check(data['plan'].get('code')==wf.STARTUP_HASHES==wf.code_hashes(),'草稿版本过期，请重新预检')
            check(q['signature']==data['signature'] and q['source']==data['plan']['settings']['source'],'确认内容不匹配')
            check(not jobs.job(q['id']).exists() and not jobs.active(),'重复请求或上次任务仍待核对')
            task=asyncio.create_task(jobs.execute(data,registry['items']))
            task.add_done_callback(handle_done)
            return dict(message='请在 Windows 窗口核对本次任务，默认取消')
        raise ValueError('操作不存在')

async def handler(request):
    try:
        check(request.remote=='127.0.0.1' and request.headers.get('Host')==HOST and
              request.raw_path==request.path,'仅允许本机入口')
        path=request.path
        if request.method=='GET':
            if path=='/health':
                return web.json_response(dict(app='oc-v2',pid=os.getpid(),version=wf.VERSION,build=BUILD))
            if path in ('/','/app.js','/style.css'):
                p=c.HOME/('index.html' if path=='/' else path[1:])
                body=p.read_bytes()
                if path=='/':
                    body=body.replace(b'__TOKEN__',TOKEN.encode())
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
        check(request.method=='POST' and request.headers.get('Origin')==URL
              and secrets.compare_digest(request.headers.get('X-Studio',''),TOKEN),'本页凭证无效，请刷新工作台')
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
        return web.json_response(dict(error=str(e) or type(e).__name__),status=400)

async def headers(request,response):
    response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
        'Cross-Origin-Resource-Policy':'same-origin','Referrer-Policy':'no-referrer',
        'Content-Security-Policy':"default-src 'self'; img-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})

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
    conn=http.client.HTTPConnection('127.0.0.1',18744,timeout=3)
    try:
        conn.request('GET','/health')
        info=json.load(conn.getresponse())
        check(info.get('app')=='oc-v2' and info.get('version')==wf.VERSION and info.get('build')==BUILD,'18744 已被其他版本或程序占用')
        return True
    except ConnectionRefusedError:
        return False
    finally:
        conn.close()

def launch():
    c.safe(c.WORK).mkdir(exist_ok=True)
    if not running():
        logpath=c.WORK/('server-'+secrets.token_hex(6)+'.log')
        with logpath.open('xb') as f:
            child=subprocess.Popen([sys.executable,'-B','-X','utf8',str(c.HOME/'server.py'),'--server'],
                cwd=c.HOME,stdin=subprocess.DEVNULL,stdout=f,stderr=f,creationflags=subprocess.CREATE_NO_WINDOW)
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
        web.run_app(app(),host='127.0.0.1',port=18744,access_log=None)
    else:
        launch()
