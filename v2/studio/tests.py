import asyncio, unittest, uuid, json, copy, tempfile
from unittest.mock import patch,AsyncMock
from pathlib import Path
import core as c, jobs, workflow as wf, server

items=c.read(c.HOME/'evidence/models.json')['items']

class Contract(unittest.TestCase):
    def setUp(self):
        self.q=wf.defaults(items)

    def test_txt(self):
        self.q['loras'].append(dict(name=next(x['name'] for x in items if x['role']=='black'),model=.65,clip=0))
        g=wf.compile_graph(self.q,wf.validate(self.q,items))
        self.assertEqual(g['21']['inputs']['model'],['20',0])
        self.assertEqual(g['5']['inputs']['model'],['21',0])
        self.assertEqual(g['21']['inputs']['strength_model'],.65)
        self.assertEqual(g['7']['class_type'],'SaveImageWebsocket')

    def test_img(self):
        self.q.update(mode='img',denoise=.42,source='a'*64,batch=2)
        g=wf.compile_graph(self.q,wf.validate(self.q,items))
        self.assertEqual(g['5']['inputs']['latent_image'],['12',0])
        self.assertEqual(g['4']['class_type'],'VAEEncode')
        self.assertEqual(g['5']['inputs']['denoise'],.42)

    def test_guard(self):
        for change in [dict(seed=True),dict(steps=0),dict(denoise=.4),dict(width=455),dict(source='x'),
            dict(checkpoint='missing'),dict(checkpoint=next(r['name'] for r in items if r['arch']=='SD 1.x')),
            dict(loras=[dict(name='oc_v0.1.safetensors',model=1,clip=0)]),
            dict(loras=[dict(self.q['loras'][0],clip=.4)]),dict(extra='F1'),dict(mode='img',source='../')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                wf.validate(dict(self.q,**change),items)

    def test_bad_image(self):
        with self.assertRaises(OSError):
            wf.upload(b'bad')

    def test_offline(self):
        with patch('http.client.HTTPConnection.request',side_effect=ConnectionRefusedError), self.assertRaisesRegex(ValueError,'离线'):
            c.status()

    def test_busy(self):
        with patch.object(c.subprocess,'check_output',side_effect=['','0, 2300, 98']),self.assertRaisesRegex(ValueError,'忙碌'):
            c.gate()

    def test_bad_nodes(self):
        with self.assertRaises(ValueError):
            wf.schema({'1':{'class_type':'SaveImage'}})

    def test_pins(self):
        self.assertEqual(len(c.read(c.LEGACY)['masters']),4)
        self.assertEqual(len(c.resources()),8)
        self.assertTrue(all(path.startswith('reference/母版/v0.2/') for path in c.resources()))
        for m in c.read(c.LEGACY)['masters']:
            with self.assertRaises(ValueError):wf.allow_source(m['sha256'])
        with self.assertRaises(ValueError):
            wf.allow_source(next(iter(c.resources().values())))

    def test_source_path(self):
        with self.assertRaises(ValueError):
            jobs.job('../stuff')

class Ledger(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=c.WORK)
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        p=patch.multiple(c,WORK=home,OUT=home/'out')
        p.start()
        self.addCleanup(p.stop)
        q=wf.defaults(items)
        plan=dict(settings=q,workflow=wf.compile_graph(q,wf.validate(q,items)))
        self.actual=dict(plan=plan,signature=c.digest(c.canonical(plan)),stats={})
        with patch.object(wf,'prepare',return_value=self.actual.copy()):
            self.data=jobs.make_draft(q,items)
        self.d=jobs.job(self.data['id'])

    async def run_fake(self,callback):
        with patch.object(jobs,'confirm',return_value=True),patch.object(wf,'prepare',return_value=self.actual),patch.object(jobs,'submit',callback):
            return await jobs.execute(self.data,items)

    async def test_cancel(self):
        with patch.object(jobs,'confirm',return_value=False),patch.object(jobs,'submit',new_callable=AsyncMock) as submit:
            self.assertEqual((await jobs.execute(self.data,items))['state'],'cancelled')
            submit.assert_not_called()
            with self.assertRaises(ValueError):
                await jobs.execute(self.data,items)

    async def test_lost_ack(self):
        async def drop(d,payload,signature):
            c.save(d/'reservation.json',dict(prompt_id=payload['prompt_id'],payload=c.sha(d/'submitted.json')))
            raise ConnectionResetError()
        with patch.object(c,'instance',side_effect=ValueError('offline')):
            self.assertEqual((await self.run_fake(drop))['state'],'unknown')
        with self.assertRaises(ValueError):
            await self.run_fake(drop)
        self.assertEqual(jobs.active(),[self.d])

    async def test_failure(self):
        async def fail(d,payload,signature):
            return jobs.finish(d,dict(prompt=[1,payload['prompt_id'],payload['prompt']],status=dict(status_str='error',messages=[])))
        self.assertEqual((await self.run_fake(fail))['state'],'failed')
        self.assertTrue((self.d/'history.api.json').exists())

    async def test_missing(self):
        async def missing(d,payload,signature):
            return jobs.finish(d,dict(prompt=[1,payload['prompt_id'],payload['prompt']],status=dict(status_str='success',completed=True)))
        self.assertEqual((await self.run_fake(missing))['state'],'missing')
        self.assertFalse((self.d/'result.json').exists())

    async def test_local_transport_and_reopen(self):
        await self._transport_and_reopen(None)

    async def test_daily_transport_and_reopen(self):
        import daily
        self.assertNotEqual(c.WORK,c.HOME/'runtime')
        with patch.object(daily,'prompt',return_value=True) as consent:
            await self._transport_and_reopen(daily.snapshot())
            consent.assert_called_once()
            first=c.read(self.d/'authorization.json')
            self.assertEqual(first['method'],'windows-first')
            self.d=jobs.job(uuid.uuid4().hex)
            self.data=dict(self.data,id=self.d.name)
            c.save(c.WORK/'drafts'/(self.d.name+'.json'),self.data)
            await self._transport_and_reopen(daily.snapshot())
            consent.assert_called_once()
            second=c.read(self.d/'authorization.json')
            self.assertEqual(second['method'],'chrome')
            self.assertEqual(first['daily']['policy_id'],second['daily']['policy_id'])
            self.assertNotEqual(first['authorization_id'],second['authorization_id'])
            daily.disable('ask')
            jobs.update(self.d,'unknown','模拟撤销后核对')
            with patch.object(c,'instance',return_value={}):
                receipt=c.read(self.d/'reservation.json')
                with patch.object(c,'get',return_value={receipt['prompt_id']:c.read(self.d/'history.api.json')}):
                    self.assertEqual(jobs.reconcile(self.d)['state'],'success')

    async def _transport_and_reopen(self,policy):
        """Loopback stub only. It echoes the geometric PNG and never contacts 8188."""
        from aiohttp import web
        from aiohttp.test_utils import TestServer
        frames=next((c.HOME/'evidence').glob('chrome-*/landscape-test.png')).read_bytes()
        native=web.Application()
        submitted=[]
        histories={}
        sockets={}
        async def websocket(request):
            ws=web.WebSocketResponse()
            await ws.prepare(request)
            sockets[request.query['clientId']]=ws
            await ws.send_json(dict(type='status'))
            async for message in ws:
                raise AssertionError(message)
            return ws
        async def prompt(request):
            payload=await request.json()
            submitted.append(payload)
            pid=payload['prompt_id']
            ws=sockets[payload['client_id']]
            histories[pid]=dict(prompt=[1,pid,payload['prompt']],status=dict(completed=True,
                status_str='success',messages=[['execution_start',dict(timestamp=1000)],['execution_success',dict(timestamp=3600)]]))
            for kind in ['execution_start','executing','execution_success']:
                await ws.send_json(dict(type=kind,data=dict(prompt_id=pid,node='7')))
                if kind=='executing':
                    await ws.send_bytes(jobs.struct.pack('>II',1,2)+frames)
            return web.json_response(dict(prompt_id=pid,node_errors={}))
        native.router.add_get('/ws',websocket)
        native.router.add_post('/prompt',prompt)
        async with TestServer(native,host='127.0.0.1') as stub:
            self.assertNotEqual(stub.port,8188)
            with patch.object(jobs,'BASE',str(stub.make_url('/')).rstrip('/')), \
                 patch.object(c,'gate',return_value={}),patch.object(c,'instance',return_value={}), \
                 patch.object(c,'get',side_effect=lambda path:histories.copy()), \
                 patch.object(c,'status',return_value=dict(device=dict(vram_free=1))), \
                 patch.object(jobs,'confirm',return_value=True),patch.object(wf,'prepare',return_value=self.actual):
                s=await jobs.execute(self.data,items,policy=policy)
                self.assertEqual(s['state'],'success',s)
                auth=c.read(self.d/'authorization.json')
                self.assertEqual(c.read(self.d/'reservation.json')['authorization_id'],auth['authorization_id'])
                self.assertEqual(c.read(self.d/'parameters.json')['authorization_id'],auth['authorization_id'])
                self.assertEqual(len(submitted),1)
                jobs.update(self.d,'unknown','模拟重启')
                self.assertEqual(jobs.reconcile(self.d)['state'],'success')
                self.assertEqual(len(submitted),1)
                detail=jobs.info(self.d.name)
                self.assertEqual(detail['result']['hashes'],[c.digest(frames)])
                self.assertEqual(detail['result']['review'],'pending')
                self.assertEqual(detail['result']['seconds'],2.6)
                self.assertEqual((self.d/'0/image.png').read_bytes(),frames)

    async def test_refuse_changed_approval(self):
        with patch.object(server,'registry',dict(items=items)),patch.object(jobs,'execute',new_callable=AsyncMock) as run:
            for confirmed,signature in [(False,self.data['signature']),(True,'bad')]:
                with self.assertRaises(ValueError):
                    await server.dispatch('authorize',dict(id=self.d.name,signature=signature,source='',confirm=confirmed))
            run.assert_not_called()

    async def test_progress_does_not_replace_state(self):
        import aiohttp, struct
        from types import SimpleNamespace
        self.d.mkdir(parents=True)
        pid=str(uuid.uuid4())
        payload=dict(prompt=self.actual['plan']['workflow'],prompt_id=pid)
        original=jobs.update(self.d,'unknown','已预留',prompt_id=pid)
        raw=next((c.HOME/'evidence').glob('chrome-*/landscape-test.png')).read_bytes()
        def msg(kind,**extra):
            return SimpleNamespace(type=aiohttp.WSMsgType.TEXT,json=lambda:dict(type=kind,data=dict(prompt_id=pid,**extra)))
        async def messages():
            yield msg('execution_start')
            for n in range(1,29):
                yield msg('progress',value=n,max=28,node='5')
                self.assertEqual(jobs.state(self.d)['message'],f'执行进度 {n} / 28')
            yield msg('executing',node='7')
            yield SimpleNamespace(type=aiohttp.WSMsgType.BINARY,data=struct.pack('>II',1,2)+raw)
            yield msg('execution_success')
        seq=messages()
        async def receive(timeout):
            return await anext(seq)
        try:
            with (self.d/'state.json').open('rb') as held, patch.object(c,'status',side_effect=ValueError('telemetry unavailable')), \
                 patch.object(c,'save',side_effect=PermissionError('state locked')) as writes:
                await jobs.stream(self.d,payload,SimpleNamespace(receive=receive))
                writes.assert_not_called()
                self.assertEqual(json.load(held),original)
            self.assertEqual((self.d/'frame-0.png').read_bytes(),raw)
            self.assertIn('telemetry_error',(self.d/'events.jsonl').read_text('utf8'))
            jobs.update(self.d,'missing','test terminal')
            self.assertNotIn(self.d,jobs._live)
        finally:
            jobs._live.pop(self.d,None)

    @unittest.skipUnless(c.os.name=='nt','Windows file sharing')
    async def test_windows_reader_releases(self):
        import threading
        path=self.d/'state.json'
        c.save(path,dict(n=0))
        with path.open('rb') as held:
            probe=self.d/'probe.tmp'
            c.write(probe,b'test')
            with self.assertRaises(PermissionError) as captured:
                probe.replace(path)
            self.assertIn(captured.exception.winerror,(5,32,33))
            t=threading.Timer(.08,held.close)
            t.start()
            try:
                await asyncio.to_thread(c.save,path,dict(n=1),True)
            finally:
                t.join()
        self.assertEqual(c.read(path),dict(n=1))

    async def test_permanent_denial_preserves_state(self):
        path=self.d/'state.json'
        c.save(path,dict(n=0))
        err=PermissionError('locked')
        err.winerror=5
        with patch.object(Path,'replace',side_effect=err) as replace,patch.object(c.time,'sleep'),self.assertRaises(PermissionError):
            c.save(path,dict(n=1),True)
        self.assertEqual(replace.call_count,7)
        self.assertEqual(c.read(path),dict(n=0))

if __name__=='__main__':
    c.WORK.mkdir(exist_ok=True)
    unittest.main(verbosity=2)
