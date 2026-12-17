"""Offline editor tests on in-memory synthetic swatches only."""
import io
import math
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

import editor


class LocalEditTest(unittest.TestCase):
    def setUp(self):
        self.source = Image.new('RGBA', (111, 288), (38, 41, 45, 178))
        self.selection = Image.new('L', self.source.size, 0)
        ImageDraw.Draw(self.selection).rectangle((8, 16, 80, 269), fill=255)
        self.data = {'input': self.source, 'mask': self.selection}
        p = patch('editor._open', side_effect=self.data.__getitem__)
        p.start()
        self.addCleanup(p.stop)
        self.q = dict(source='input', parent='', edit=dict(mask='mask', feather=5, grow=8))

    def test_channels_and_hashes(self):
        a, b, stats = editor.mask(self.q)
        self.assertEqual(stats['bbox'], [8,16,81,270])
        self.assertEqual(stats['allowed'], 73*254)
        self.assertTrue(np.array_equal(np.asarray(a)>0, np.asarray(self.selection)>0))
        self.assertGreater(stats['noise_pixels'], stats['allowed'])
        self.assertEqual(b.getpixel((0,20)), 255)
        self.assertEqual(a.getpixel((0,20)), 0)
        self.assertTrue(0 < a.getpixel((8,20)) < 255)
        self.assertEqual(a.getpixel((30,40)), 255)
        self.assertEqual(stats, editor.mask(self.q)[2])

    def test_no_feather_or_grow(self):
        self.q['edit'].update(feather=0, grow=0)
        a,b,_ = editor.mask(self.q)
        self.assertEqual(a.tobytes(), b.tobytes())
        self.assertEqual(a.tobytes(), self.selection.tobytes())

    def test_invalid_masks(self):
        for v in [0, 127, 255]:
            self.data['mask'] = Image.new('L', self.source.size, v)
            self.assertRaises(ValueError, editor.mask, self.q)
        self.data['mask'] = Image.new('L', (200,200), 0)
        self.assertRaises(ValueError, editor.mask, self.q)
        self.data['mask'] = self.selection.convert('RGBA')
        self.data['mask'].putalpha(128)
        self.assertRaises(ValueError, editor.mask, self.q)

    def test_invalid_requests(self):
        for k,v in [('grow',-1), ('grow',129), ('grow',True), ('feather',65),
                    ('feather',math.nan), ('feather',math.inf), ('bbox',[1,2,3,4])]:
            q=dict(self.q, edit={**self.q['edit'], k:v})
            self.assertRaises(ValueError, editor.mask, q)

    def test_tint(self):
        self.q['edit'].update(op='tint',grow=0,top='#048fd4',low='#aabbcc',gradient=100,strength=75)
        raw,info=editor.process(self.q)
        with Image.open(io.BytesIO(raw)) as img:
            self.assertEqual(img.getchannel('A').tobytes(),self.source.getchannel('A').tobytes())
            self.assertEqual(img.getpixel((0,0)),self.source.getpixel((0,0)))
            self.assertNotEqual(img.getpixel((50,70)),img.getpixel((50,210)))
            self.assertEqual(info['audit']['outside_changed'], 0)
            self.assertEqual(info['audit'], editor.audit(self.source,img,self.selection))
            self.assertGreater(info['audit']['changed'],0)

    def test_sharp_and_scale(self):
        self.q['edit']=dict(op='enhance',scale=2,amount=65)
        raw,info=editor.process(self.q)
        self.assertEqual(info['output_size'],[222,576])
        with Image.open(io.BytesIO(raw)) as img:
            self.assertEqual(img.size,(222,576))
        for k,v in [('amount',-1),('amount',True),('scale',1.1),('scale',50),('scale',False)]:
            q=dict(self.q,edit={**self.q['edit'], k:v})
            self.assertRaises(ValueError,editor.process,q)

    def test_strict_audit(self):
        self.assertRaises(ValueError,editor.audit,self.source,self.source,self.selection)
        bad=self.source.copy()
        bad.putpixel((0,0),(1,2,3,255))
        self.assertRaises(ValueError,editor.audit,self.source,bad,self.selection)


if __name__=='__main__':
    unittest.main()
