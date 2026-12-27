from pathlib import Path
import tempfile
import json
import unittest
import subprocess
import tkinter as tk
from types import SimpleNamespace
from PIL import Image,ImageStat
from clip_render import Project, Cut, Job, FLAGS, probe
from clip_layers import Layer
from clip_editor import Editor


class LayerTests(unittest.TestCase):
    def setUp(self):
        cache=tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.folder=Path(cache.name)
        self.video=self.folder/"base.mp4"
        self.img=self.folder/"marca.png"
        self.audio=self.folder/"som.wav"
        Image.new("RGB",(32,32),"red").save(self.img)
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=black:s=320x180:r=30:d=3",
                        "-f","lavfi","-i","sine=550:d=3","-map","0:v",self.video,"-map","1:a",self.audio],
                       creationflags=FLAGS,check=True)
        self.project=Project([Cut(str(self.video),3)])

    def test_existing_format(self):
        data=json.loads(self.project.dumps())
        for field in ("layers","quality","resolution","duck"):
            del data[field]
        for field in ("contrast","saturation","rotation","denoise"):
            del data["cuts"][0][field]
        file=self.folder/"old.dmgclip"
        file.write_text(json.dumps(data))
        self.assertEqual(Project.load(file),self.project)

    def test_layers_and_pixels(self):
        p=self.project
        p.layers=[Layer("Texto",.3,1,text="Título",x=20,y=12,width=25),
                  Layer("Vídeo",1,1,path=str(self.video),width=20,x=80),
                  Layer("Imagem",.5,1.4,path=str(self.img),width=25),
                  Layer("Áudio",.5,1,path=str(self.audio),volume=40)]
        p.music=str(self.audio)
        p.mix=0
        p.duck=True
        file=self.folder/"layers.dmgclip"
        file.write_text(p.dumps(),"utf8")
        self.assertEqual(p,Project.load(file))
        out=Job().render(p,self.folder/"layers.mp4")
        self.assertEqual(probe(out)[:2],(320,180))
        def red(t):
            rgb=subprocess.check_output(["ffmpeg","-v","error","-ss",str(t),"-i",out,"-frames:v","1",
                              "-pix_fmt","rgb24","-f","rawvideo","-"],creationflags=FLAGS)
            return Image.frombytes("RGB",(320,180),rgb).getpixel((160,90))[0]
        self.assertLess(red(.1),10)
        self.assertGreater(red(1),200)
        self.assertLess(red(2.4),10)
        def peak(t):
            data=subprocess.check_output(["ffmpeg","-v","error","-ss",str(t),"-i",out,"-t","0.2",
                               "-vn","-f","u8","-"],creationflags=FLAGS)
            return max(data)-min(data)
        self.assertLess(peak(.1),3)
        self.assertGreater(peak(.8),5)

    def test_controls(self):
        import gc
        if gc.isenabled():
            self.addCleanup(gc.enable)
            gc.disable()
        self.addCleanup(gc.collect)
        root=tk.Tk()
        root.withdraw()
        editor=Editor(root)
        editor.attributes("-alpha",0)
        try:
            root.update()
            editor.add([str(self.video)])
            editor.go(.5)
            editor.add_layer("Texto")
            editor.fields["text"].set("Título")
            editor.fields["duration"].set("1")
            self.assertTrue(editor.apply())
            root.update()
            a,b,y,_,_=editor.lanes[0]
            x=(a+b)/2
            editor.press(SimpleNamespace(x=x,y=y+6))
            editor.release_drag(SimpleNamespace(x=x+.5*editor.unit))
            self.assertAlmostEqual(editor.layer.start,1,delta=.01)
            editor.go(1.5)
            editor.split_selected()
            self.assertEqual(len(editor.project.layers),2)
            editor.undo(False)
            self.assertEqual(len(editor.project.layers),1)
            editor.undo(True)
            self.assertEqual(len(editor.project.layers),2)
            editor.zoom_by(2)
            self.assertEqual(editor.zoom_factor,2)
            editor.change_tab("IMAGEM")
            editor.fields["rotation"].set("90")
            self.assertTrue(editor.apply())
            out=Job().render(editor.project,self.folder/"rotate.mp4",True)
            self.assertEqual(probe(out)[:2],(180,320))
        finally:
            editor.saved=editor.project.dumps()
            editor.last_form=editor.snapshot()
            editor.close()
            root.destroy()

