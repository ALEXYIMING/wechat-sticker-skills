import argparse
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

from caption_fixture import caption_fixture

spec=importlib.util.spec_from_file_location('animation',Path(__file__).resolve().parents[1]/'scripts/sticker_animation.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class AnimationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.frames=self.root/'frames';self.frames.mkdir()
        for i in range(4):
            image=Image.new('RGBA',(120,120));p=ImageDraw.Draw(image)
            p.ellipse((32,18,88,104),fill='white',outline='black',width=3)
            p.rectangle((43+i*4,45,60+i*4,60),fill='#ff8800')
            image.save(self.frames/f'{i:03}.png')
        self.gif=self.root/'test.gif'
    def tearDown(self): self.tmp.cleanup()
    def compose(self, pixel=False):
        text, font = caption_fixture()
        args=argparse.Namespace(input=self.frames,output=self.gif,grid=None,frame_ms=100,size=240,
          max_bytes=500000,caption=text,font=font,
          caption_style='classic',pixel=pixel,key_color=None)
        m.compose(args)
    def extract(self):
        m.review(argparse.Namespace(gif=self.gif,out_dir=self.root/'review',size=240,max_bytes=500000,duration_ms=400))
    def test_caption_timing_transparency_and_source_preservation(self):
        before={p.name:m.sha(p) for p in self.frames.iterdir()}
        self.compose();self.extract()
        report=json.loads((self.root/'review/audit.json').read_text())
        self.assertEqual(report['technical_status'],'passed');self.assertEqual(len(report['frames']),4)
        frames,delays=m.read_frames(self.gif)
        self.assertEqual(delays,[100]*4)
        self.assertEqual(len({f.crop((0,195,240,240)).tobytes() for f in frames}),1)
        self.assertEqual(before,{p.name:m.sha(p) for p in self.frames.iterdir()})
        self.assertTrue(all(f.getpixel((0,0))[3]==0 for f in frames))
    def test_review_never_auto_approves_and_rejects_changed_revision(self):
        self.compose();self.extract();directory=self.root/'review'
        check=argparse.Namespace(gif=self.gif,review_dir=directory)
        with self.assertRaises(ValueError):m.check(check)
        pending=json.loads((directory/'review.json').read_text())
        self.assertEqual(pending['playback'],'pending')
        pending.update(reviewer='synthetic test',light_dark='pass',playback='pass',loop_seam='pass')
        for frame in pending['frames']:frame['decision']='pass'
        m.write_json(directory/'review.json',pending);m.check(check)
        self.gif.write_bytes(self.gif.read_bytes()+b'changed')
        with self.assertRaises(ValueError):m.check(check)
    def test_pixel_sampling_does_not_introduce_art_colors(self):
        self.compose(pixel=True)
        meta=json.loads(self.gif.with_suffix('.json').read_text())
        self.assertEqual(meta['render_style'],'pixel')
        self.assertEqual(meta['size'],[240,240])
        frames,_=m.read_frames(self.gif)
        art_colors={(r,g,b) for frame in frames for r,g,b,a in frame.crop((0,0,240,180)).getdata() if a}
        self.assertTrue(art_colors <= {(255,255,255),(0,0,0),(255,136,0)},art_colors)
        self.assertLess(meta['bytes'],500000)
    def test_chroma_only_removes_edge_connected_color(self):
        image=Image.new('RGBA',(40,40),'#ff00ff');p=ImageDraw.Draw(image)
        p.rectangle((5,5,34,34),fill='white');p.rectangle((12,12,20,20),fill='#ff00ff')
        out=m.remove_edge_key(image,'#ff00ff')
        self.assertEqual(out.getpixel((0,0))[3],0)
        self.assertEqual(out.getpixel((15,15))[3],255)
        self.assertEqual(out.getpixel((7,7)),(255,255,255,255))
    def test_wrong_grid_and_overwrite_are_rejected(self):
        atlas=self.root/'atlas.png';Image.new('RGBA',(101,100)).save(atlas)
        with self.assertRaises(ValueError):m.read_frames(atlas,[4,4])
        self.compose()
        with self.assertRaises(ValueError):self.compose()

if __name__=='__main__':unittest.main()
