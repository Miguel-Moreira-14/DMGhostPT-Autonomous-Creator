from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
import shutil
import subprocess
from PIL import Image,ImageStat,ImageChops
from clip_render import Project, Cut, Job, probe, FLAGS
import clip_effects as fx


class TimingTests(unittest.TestCase):
    def test_pause_splits_highlights(self):
        c=Cut("a",6,style="Realce",captions=[[0,.3,"Um"],[.4,.7,"dois"],[3,3.3,"Três"],
                                             [3.3,3.6,"fim."],[3.6,4,"Outra"]])
        rows=[r for r in fx.animated(Project([c]),"&H0000FFFF",1080,1920).splitlines()
              if r.startswith("Dialogue:")]
        self.assertEqual(len(rows),6)
        self.assertNotIn("Três",rows[0])
        self.assertNotIn("Outra",rows[4])
        self.assertIn(r"\1c&HFFFFFF&",rows[0])
        self.assertIn(r"\bord3.5\shad1}Um",rows[0])
        self.assertNotIn("bord3.5",rows[1])
        self.assertIn(r"\bord3.5\shad1}dois",rows[2])

    def test_timing(self):
        a=Cut("a",4,start=1,speed=1.5,transition="Dissolver",seconds=.5,
              captions=[[1,1.3,"Um"],[1.9,2.2,"Dois"]],style="Realce")
        p=Project([a,replace(a,style="Palavra pop")])
        self.assertEqual(list(fx.starts(p.cuts)),[0,1.5])
        ass=fx.animated(p,"&H00ffffff",360,640)
        self.assertIn("0:00:01.50,0:00:01.70",ass)
        self.assertIn(r"\t(0,85,",ass)
        self.assertIn(r"\rMain",ass)
        self.assertEqual(a.split(1)[0].transition,"Corte")
        self.assertEqual(a.split(1)[1].transition,"Dissolver")

    def test_guardrails(self):
        c=Cut("a",4)
        for kwargs in ({"keycolor":"00ff00;movie"},{"keys":[[0,10,20,1],[0,20,30,1]]},
                       {"mask":"foo"},{"transition":"foo"},{"cx":-1},{"tolerance":2}):
            with self.assertRaises(ValueError):
                replace(c,**kwargs).validate(4)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg")
class PixelTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.source=self.folder/"patch.mp4"
        cmd=["ffmpeg","-v","error","-nostdin","-f","lavfi","-i","color=0x00ff00:s=256x144:r=30:d=2",
             "-f","lavfi","-i","color=red:s=32x32:r=30:d=2,drawbox=x=12:y=0:w=8:h=32:color=white:t=fill",
             "-filter_complex","[0][1]overlay=x='48+40*t':y=56","-c:v","libx264","-crf","10",self.source]
        subprocess.run(cmd,check=True,creationflags=FLAGS)
        self.c=Cut(str(self.source),2)
        self.job=Job()

    def frame(self,path,t=.1):
        data=subprocess.check_output(["ffmpeg","-v","error","-ss",str(t),"-i",str(path),
            "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"],creationflags=FLAGS)
        return Image.frombytes("RGB",(256,144),data)

    def test_picture_cuts_keep_outer_fades_and_old_default(self):
        project=Project([replace(self.c,end=1,fade=.08),
                         replace(self.c,start=1,fade=.08)],fps=30)
        old=self.job.render(project,self.folder/"old.mp4")
        new=Job(hard_picture_cuts=True).render(project,self.folder/"new.mp4")
        self.assertLess(self.frame(old,1).getpixel((10,10))[1],18)
        self.assertGreater(self.frame(new,1).getpixel((10,10))[1],190)
        self.assertLess(self.frame(new,0).getpixel((10,10))[1],18)
        self.assertLess(self.frame(new,1.96).getpixel((10,10))[1],155)

    def test_follow(self):
        keys,lost=fx.track(self.job,self.c,0,25,50,FLAGS)
        self.assertFalse(lost)
        self.assertAlmostEqual(keys[-1][1]*2.56,140,delta=4)
        c=replace(self.c,keys=keys,zoom=1,mask="Elipse",mw=22,mh=40)
        out=self.job.render(Project([c]),self.folder/"follow.mp4")
        for t in (.1,1.8):
            img=self.frame(out,t)
            self.assertLess(max(img.getpixel((10,10))),18)
            self.assertGreater(img.getpixel((int(64+40*t)-9,72))[0],170)
        c=replace(self.c,keys=[[*row[:3],2] for row in keys])
        zoom=self.job.render(Project([c]),self.folder/"zoom.mp4")
        for t in (.1,1.8):
            self.assertGreater(self.frame(zoom,t).getpixel((109,72))[0],160)

    def test_key_and_plate(self):
        for key in ["Verde","Fundo fixo"]:
            c=replace(self.c,key=key,back="Branco",tolerance=.1)
            img=self.frame(self.job.render(Project([c]),self.folder/(key+".mp4")),1.7)
            self.assertGreater(min(img.getpixel((12,12))),225)
            self.assertLess(img.getpixel((120,72))[1],60)

    def test_transitions(self):
        for i,k in enumerate(list(fx.TRANSITIONS)[1:]):
            c=replace(self.c,end=1,transition=k)
            p=Project([c,replace(c,start=1,end=2,look="Preto e branco")])
            out=self.job.render(p,self.folder/f"t{i}.mp4",True)
            self.assertAlmostEqual(probe(out)[2],1.6,delta=.1)

    def test_animation(self):
        c=replace(self.c,captions=[[.2,.9,"TESTE"]],style="Palavra pop")
        path=self.job.render(Project([c],size=30),self.folder/"words.mp4")
        def diff(t):
            im=self.frame(path,t).crop((0,100,256,144))
            return sum(ImageStat.Stat(ImageChops.difference(im,Image.new("RGB",im.size,(0,255,0)))).mean)
        self.assertGreater(diff(.5),diff(1.2)+2)

