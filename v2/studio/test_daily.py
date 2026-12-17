"""All positive confirmations and policy changes in this suite use a temporary DPAPI domain."""
import asyncio
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch, Mock
from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient
import core as c
import daily
import jobs
import server
import workflow as wf


class Daily(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=c.WORK)
        self.addCleanup(tmp.cleanup)
        self.home = c.Path(tmp.name)
        self.production = daily.identity()
        self.enterContext(patch.multiple(c, WORK=self.home, OUT=self.home/'out'))
        self.assertNotEqual(self.production, daily.identity())
        self.enterContext(patch.multiple(server, pages={}, lock=asyncio.Lock(), task=None,
                                         registry=dict(items=[])))
        self.data = dict(id=uuid.uuid4().hex, signature='b'*64, plan=dict(settings=wf.defaults([])))
        self.ask = self.enterContext(patch.object(daily,'prompt',return_value=True))
        self.once = Mock(return_value=True)

    async def authorize(self):
        return await daily.authorize(self.data,daily.snapshot(),self.once)

    async def test_first_persistent_isolated_restart(self):
        self.assertEqual(daily.status()['mode'],'ask')
        self.assertFalse(daily.path().exists())
        r = await self.authorize()
        self.assertEqual(r['method'],'windows-first')
        self.assertNotIn(r['policy_id'].encode(),daily.path().read_bytes())
        # A new interpreter with the same isolated root, no inherited Python state.
        script = ("import core as c,sys,daily; c.WORK=c.Path(sys.argv[1]); c.OUT=c.WORK/'out'; "
                  "print(daily.status()['mode'])")
        out = await asyncio.to_thread(subprocess.check_output,
            [sys.executable,'-B','-X','utf8','-c',script,str(self.home)],cwd=c.APP)
        self.assertEqual(out.strip(),b'active')
        for fields in [dict(random=True,batch=2),dict(positive='changed',loras=[]),
                       dict(mode='img',edit={},finish='detail'),dict(ip={},pose={})]:
            self.data['plan']['settings'].update(fields)
            self.assertEqual((await self.authorize())['method'],'chrome')
        self.ask.assert_called_once()
        self.once.assert_not_called()
        daily.recheck(r)

    async def test_revoke_and_each(self):
        r = await self.authorize()
        daily.disable('ask')
        with self.assertRaises(ValueError):
            daily.recheck(r)
        self.ask.return_value=False
        self.assertIsNone(await self.authorize())
        self.assertEqual(self.ask.call_count,2)
        self.assertEqual(daily.status()['mode'],'ask')
        daily.disable('each')
        for _ in range(2):
            daily.recheck(await self.authorize())
        self.assertEqual(self.once.call_count,2)
        self.assertEqual(daily.status()['mode'],'each')
        daily.disable('ask')
        self.assertIsNone(await self.authorize())
        self.assertEqual(self.ask.call_count,3)

    async def test_invalid_and_different_domain(self):
        await self.authorize()
        self.ask.return_value=False
        for field,value in [('SCOPE','future'),('identity',lambda:self.production)]:
            with patch.object(daily,field,value):
                self.assertEqual(daily.status()['mode'],'invalid')
                self.assertIsNone(await self.authorize())
        daily.path().write_bytes(b'broken')
        self.assertEqual(daily.status()['mode'],'invalid')
        self.assertIsNone(await self.authorize())
        self.assertEqual(self.ask.call_count,4)

    async def test_revoke_during_dialog(self):
        def change(_):
            daily.disable('each')
            return True
        self.ask.side_effect=change
        with self.assertRaisesRegex(ValueError,'改变'):
            await self.authorize()
        self.assertEqual(daily.status()['mode'],'each')

    async def test_reject_unsupported_and_direct(self):
        for mode in ('active','test',None):
            with self.assertRaises(ValueError):
                await server.dispatch('daily-disable',{'mode':mode})
        for q in ({'test':True},{'finish':'tile'}):
            with self.assertRaises(ValueError):
                await server.dispatch('generate',q,click=uuid.uuid4().hex)
        with self.assertRaises(ValueError):
            await server.dispatch('generate',{})
        self.ask.assert_not_called()
        self.assertFalse(daily.path().exists())

    async def test_click_binding_and_race(self):
        page = server.pages['t'] = dict(sid='ok',intent=uuid.uuid4().hex)
        req = Mock(headers={'Sec-Fetch-Mode':'navigate','Sec-Fetch-Dest':'iframe','Sec-Fetch-User':'?1'},
                   cookies={server.COOKIE:'ok'},content_type='application/x-www-form-urlencoded',content_length=99)
        async def post(fields=dict(page='t',intent=page['intent'],settings='{}')):
            return fields
        req.post=post
        with patch.object(daily,'chrome_peer'), patch.object(jobs,'make_draft',side_effect=ValueError('invalid plan')) as make:
            calls=await asyncio.gather(server.generate(req),server.generate(req),return_exceptions=True)
            self.assertTrue(all(isinstance(e,ValueError) for e in calls))
            make.assert_called_once()
            self.assertIsNone(page['intent'])
        self.ask.assert_not_called()

    async def test_http_boundary(self):
        h={'Host':server.HOST,'Origin':server.URL,'Sec-Fetch-Site':'same-origin'}
        async with TestClient(TestServer(server.app())) as client:
            for bad in [{'Origin':'http://127.0.0.1:18744'},{'Host':'other'},{'Sec-Fetch-Site':'cross-site'},{}]:
                r=await client.post('/generate',headers=h|bad,data={'page':'wrong'})
                self.assertEqual(r.status,400)
            for route in ('/intent','/daily-disable','/authorize'):
                r=await client.post(route,headers=h,json={})
                self.assertEqual(r.status,400)
        with patch.object(daily.psutil,'net_connections',return_value=[]),self.assertRaises(ValueError):
            daily.chrome_peer(('127.0.0.1',5),('127.0.0.1',6))
        self.assertFalse(daily.path().exists())

    async def test_revoke_before_reservation_and_before_write(self):
        native=web.Application()
        posts=[]
        async def connect(request):
            sock=web.WebSocketResponse()
            await sock.prepare(request)
            await sock.send_json(dict(type='status'))
            async for _ in sock:
                self.fail('Unexpected socket input')
            return sock
        async def prompt(request):
            posts.append(True)
            return web.json_response({})
        native.router.add_get('/ws',connect)
        native.router.add_post('/prompt',prompt)
        async with TestServer(native) as stub:
            self.assertNotEqual(stub.port,8188)
            self.enterContext(patch.object(jobs,'BASE',str(stub.make_url('/')).rstrip('/')))
            self.enterContext(patch.object(c,'get',return_value={}))
            self.enterContext(patch.object(c,'gate',return_value={}))
            for after in (False,True):
                d=jobs.job(uuid.uuid4().hex)
                payload=dict(client_id='isolated',prompt_id=str(uuid.uuid4()))
                c.save(d/'submitted.json',payload)
                c.save(d/'authorization.json',dict(id=d.name,authorization_id=str(uuid.uuid4()),signature='sig',daily=await self.authorize()))
                original=jobs.progress
                def on_progress(*args):
                    original(*args)
                    daily.disable('ask')
                if not after:
                    daily.disable('ask')
                with patch.object(jobs,'progress',on_progress), self.assertRaisesRegex(ValueError,'撤销'):
                    await jobs.submit(d,payload,'sig')
                self.assertEqual((d/'reservation.json').exists(),after)
                jobs._live.pop(d,None)
        self.assertFalse(posts)
