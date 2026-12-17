"""Isolated contracts. No grants, inference requests or writes to existing jobs."""
import unittest,asyncio
from unittest.mock import patch
import core as c,workflow as w,pipeline as p,jobs,server,session,library

class Production(unittest.TestCase):
    def setUp(self):
        self.models=c.read(c.WORK/'studio-registry.json')['items']
        self.q=w.defaults(self.models)
        def name(role):
            return next(m['name'] for m in self.models if m['role']==role)
        self.ip=dict(hash=next(iter(p.references())),model=name('ipadapter'),vision=name('clip_vision'),weight=.55,start=0,end=.75)
        self.pose=dict(hash=p.POSES[0],model=name('controlnet'),weight=.7,start=0,end=.8)
        self.q['loras'].append(dict(name=name('black'),model=.85,clip=0))
    def test_compose(self):
        for mode in ('txt','img'):
            for ip in [False,True]:
                for pose in [False,True]:
                    q=dict(self.q,mode=mode,source='a'*64 if mode=='img' else '')
                    if ip:q['ip']=self.ip
                    if pose:q['pose']=self.pose
                    g=w.compile_graph(q,w.validate(q,self.models))
                    self.assertEqual(g['5']['inputs']['model'],['34' if ip else '21',0])
                    self.assertEqual(g['5']['inputs']['negative'],['42',1] if pose else ['3',0])
                    self.assertEqual(g['4']['class_type'],'VAEEncode' if mode=='img' else 'EmptyLatentImage')
                    self.assertEqual('30' in g,ip)
                    self.assertEqual('40' in g,pose)
                    self.assertEqual(g['7']['class_type'],'SaveImageWebsocket')
    def test_controls(self):
        for change in [dict(ip=dict(self.ip,end=0)),dict(pose=dict(self.pose,start=1)),dict(ip=dict(self.ip,vision='missing')),dict(edit={}),dict(finish='tile'),dict(pad=True),dict(test=1)]:
            with self.assertRaises(ValueError):w.validate(dict(self.q,**change),self.models)
        with self.assertRaises(ValueError):p.verify(dict(self.q,ip=self.ip))
        with self.assertRaises(ValueError):p.locate(next(h for h in p.protected() if h not in p.references()))
    def test_paths(self):
        for bad in ['../','A'*32+'-0','0'*32+'-4','0'*32+'-0/..']:
            with self.assertRaises(ValueError):library.meta(bad)
    def test_refuse_sessions(self):
        self.assertFalse(session.status()['active'])
        with self.assertRaises(ValueError):session.reserve(dict(plan=dict(settings={'test':True})), '')
        with self.assertRaises(ValueError):session.recheck({})
        self.assertEqual(session.revoke(),dict(active=False))
    def test_duplicate_busy(self):
        async def run():
            lock=asyncio.Lock()
            async with lock:
                with patch.object(server,'registry',{}),patch.object(server,'lock',lock):
                    with self.assertRaisesRegex(ValueError,'已有任务'):
                        await server.dispatch('authorize',{})
        asyncio.run(run())
    def test_preflight_pad(self):
        self.assertEqual(w.geometry(dict(self.q,pad=True),(800,800))['method'],'pad')
        with self.assertRaises(ValueError):w.validate(dict(self.q,mode='img',source='a'*64,pad=True,center_crop=True),self.models)
    def test_legacy_checks(self):
        for line in (c.HOME/'SHA256SUMS-p03.txt').read_text().splitlines():
            h,f=line.split('  ',1)
            self.assertEqual(c.sha(c.ROOT/f),h)
if __name__=='__main__':unittest.main()

