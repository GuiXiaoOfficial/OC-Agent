"""Non-generating contracts. No approval stubs, no post or network writes."""
import unittest, tempfile, json, struct
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import aiohttp
import core as c, workflow as w, jobs

items=c.read(c.HOME/'evidence/models.json')['items']
class Controls(unittest.TestCase):
    def test_center_opt_in(self):
        q=dict(w.defaults(items),mode='img',source='a'*64,width=1024,height=1024)
        with self.assertRaisesRegex(ValueError,'比例不同'):
            w.geometry(q,(832,1216))
        for bad in [1,'center',False]:
            with self.assertRaises(ValueError):
                w.validate(dict(q,center_crop=bad),items)
        q['center_crop']=True
        self.assertEqual(w.geometry(q,(832,1216))['method'],'center')
        self.assertEqual(w.compile_graph(q,w.validate(q,items))['11']['inputs']['crop'],'center')

    def test_identity_and_scale(self):
        q=w.defaults(items)
        self.assertEqual(w.geometry(q,(832,1216))['method'],'identity')
        self.assertEqual(w.geometry(q,(416,608))['method'],'proportional')

    def test_clip_model_clip(self):
        # Synthetic header capabilities for linkage only, no actual loading.
        base=w.defaults(items)
        resources=[x.copy() for x in items]
        base['loras']=[]
        for i,role in enumerate(['identity','black','white']):
            m=next(x for x in resources if x['role']==role)
            m['clip']=i!=1
            base['loras'].append(dict(name=m['name'],model=[.4,.65,.75][i],clip=[-.2,0,.8][i]))
        graph=w.compile_graph(base,w.validate(base,resources))
        self.assertEqual([graph[str(n)]['inputs']['model'] for n in (20,21,22,5)],[['1',0],['20',0],['21',0],['22',0]])
        self.assertEqual([graph[str(n)]['inputs']['clip'] for n in (20,22,2,3)],[['1',1],['20',1],['22',1],['22',1]])
        self.assertEqual([graph[str(n)]['inputs']['strength_model'] for n in (20,21,22)],[.4,.65,.75])
        self.assertEqual([graph[str(n)]['inputs'].get('strength_clip') for n in (20,21,22)],[-.2,None,.8])

    def test_batch_mapping(self):
        for n in range(1,5):
            for mode in ['txt','img']:
                q=dict(w.defaults(items),batch=n,mode=mode,source='a'*64 if mode=='img' else '')
                g=w.compile_graph(q,w.validate(q,items))
                if mode=='txt':
                    self.assertEqual(g['4']['inputs']['batch_size'],n)
                elif n>1:
                    self.assertEqual(g['12']['inputs']['amount'],n)
                    self.assertEqual(g['5']['inputs']['latent_image'],['12',0])
                else:self.assertNotIn('12',g)
        for change in [dict(batch=5),dict(batch=4,width=1536,height=1536)]:
            with self.assertRaises(ValueError):
                w.validate(dict(w.defaults(items),**change),items)

    def test_concurrent_studio(self):
        with patch.object(c,'read',return_value={'active':True}),self.assertRaisesRegex(ValueError,'旧工作室'):
            c.studio_idle()
        with tempfile.TemporaryDirectory(dir=c.WORK) as tmp,patch.object(c,'OUT',Path(tmp)/'out'):
            p=Path(tmp)/'workflow_v11_studio/gpu/active'
            p.mkdir(parents=True)
            with self.assertRaisesRegex(ValueError,'F1'):c.studio_idle()
            c.save(p/'state.json',dict(state='unknown'))
            with self.assertRaisesRegex(ValueError,'F1'):c.studio_idle()

    def test_queue_busy(self):
        with patch.object(c.subprocess,'check_output',side_effect=['','0,100,10']),patch.object(c,'status',return_value=dict(running=0,waiting=1)),self.assertRaisesRegex(ValueError,'队列非空'):
            c.gate()

class FrameTests(unittest.IsolatedAsyncioTestCase):
    async def test_batch_receiver(self):
        # In-memory WS message fixture; isolated directory, no native job or approval.
        with tempfile.TemporaryDirectory(dir=c.WORK) as tmp:
            d=Path(tmp)
            inputs=[(c.HOME/'evidence/chrome-1797053643186/landscape-test.png').read_bytes(),
                    (c.OUT/c.read(c.HOME/'evidence/p03/C3.json')['id']/'frame-0.png').read_bytes()]
            def msg(kind,node):
                return SimpleNamespace(type=aiohttp.WSMsgType.TEXT,json=lambda:dict(type=kind,data=dict(prompt_id='fixture',node=node)))
            def binary(raw):
                return SimpleNamespace(type=aiohttp.WSMsgType.BINARY,data=struct.pack('>II',1,2)+raw)
            seq=iter([msg('executing','5'),binary(b'preview'),msg('executing','7'),*map(binary,inputs),msg('execution_success',None)])
            async def receive(timeout):return next(seq)
            await jobs.receive_frames(d,dict(prompt_id='fixture',prompt={'7':{'class_type':'SaveImageWebsocket'}}),SimpleNamespace(receive=receive))
            self.assertEqual([p.read_bytes() for p in sorted(d.glob('frame-*.png'))],inputs)
            self.assertEqual([json.loads(line)['index'] for line in (d/'events.jsonl').read_text().splitlines() if json.loads(line)['kind']=='frame'],[0,1])
