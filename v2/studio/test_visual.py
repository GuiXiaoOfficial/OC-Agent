"""Read-only V0.2 contracts. Simulate bad reads, never touch protected files."""
import unittest
from unittest.mock import patch
import core as c,workflow as w,pipeline as p,comparison as comp

class Visual(unittest.TestCase):
    def test_no_fallback(self):
        original=c.sha
        for file in [c.INDEX,c.MANIFEST,c.VISUAL,c.WF02,*[c.ROOT/v for v in c.resources()],*p.references().values()]:
            with self.subTest(file=file),patch.object(c,'sha',side_effect=lambda path:'0'*64 if path==file else original(path)):
                with self.assertRaises(ValueError):c.resources()
    def test_no_old_ref(self):
        self.assertNotIn(comp.OLD_FACE,p.references())
        with self.assertRaises(ValueError):p.locate(comp.OLD_FACE)
        for h in p.protected():
            with self.assertRaises(ValueError):w.allow_source(h)
    def test_replacement_only(self):
        plans=comp.controls()
        models=c.read(c.WORK/'studio-registry.json')['items']
        for n in ['C','Mix']:
            q,g=comp.expected(n,plans)
            m=w.validate(q,models)
            self.assertEqual(g,w.compile_graph(q,m))
            plan=dict(settings=q,workflow=g,media=p.verify(q),models=m)
            self.assertEqual(comp.check_plan(plan),n)
            q['seed']+=1
            with self.assertRaises(ValueError):comp.check_plan(plan)
    def test_excluded(self):
        self.assertEqual(len(p.references()),1)
        for row in c.read(c.MANIFEST):
            self.assertEqual(row['role']=='accessory_excluded',row['path'] not in c.resources())

