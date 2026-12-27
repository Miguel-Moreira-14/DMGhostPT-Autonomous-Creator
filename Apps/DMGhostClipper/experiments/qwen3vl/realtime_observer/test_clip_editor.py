from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
import shutil
import subprocess

from clip_render import Cut, Project, Job, probe, FLAGS


class TimelineTests(unittest.TestCase):
    def test_subtitles_follow_split_trim_speed(self):
        c=Cut("example.mp4",9,start=3,speed=2,captions=[[2,5,"Um"],[6,10,"Dois"]])
        left,right=c.split(2)
        p=Project([left,right])
        self.assertEqual(list(p.lines()),[(0,1,"Um"),(1.5,2,"Dois"),(2,3,"Dois")])
        self.assertIn("00:00:01,500 --> 00:00:02,000",p.srt())

    def test_bad_values(self):
        for c in (Cut("v",0),Cut("v",3,speed=0),Cut("v",2,volume=float('nan')),
                  Cut("v",2,look="bad"),Cut("v",2,captions=[[1,.5,"bad"]])):
            with self.assertRaises(ValueError):
                c.validate(10)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg")
    def test_render_tracks_and_music(self):
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"áudio duplo.mp4"
            silent=Path(tmp)/"silent.mp4"
            audio=Path(tmp)/"music.wav"
            target=Path(tmp)/"result.mp4"
            def ff(*args):
                subprocess.run(["ffmpeg","-v","error","-nostdin",*args],check=True,creationflags=FLAGS)
            ff("-f","lavfi","-i","testsrc2=s=320x240:r=30:d=2","-f","lavfi","-i","sine=350:d=2",
               "-f","lavfi","-i","sine=900:d=2","-map","0","-map","1","-map","2",src)
            ff("-i",src,"-map","0:v","-c","copy",silent)
            ff("-i",src,"-map","0:a:0","-t","0.5",audio)
            c=Cut(str(src),1.5,track=2,fill=True,mirror=True,zoom=1.2,brightness=.1,
                  speed=1.5,fade=.1,look="Cinema",captions=[[.1,1,"Olá"]])
            p=Project([c,Cut(str(silent),1)],format="9:16",music=str(audio))
            saved=Path(tmp)/"project.dmgclip"
            saved.write_text(p.dumps(),"utf8")
            self.assertEqual(Project.load(saved).dumps(),p.dumps())
            Job().render(p,target,True)
            w,h,length,tracks=probe(target)
            self.assertEqual((w,h,tracks),(360,640,1))
            self.assertAlmostEqual(length,2,delta=.1)
            with self.assertRaises(ValueError):
                Job().render(p,src,True)
            with self.assertRaises(ValueError):
                Project([replace(c,track=3)]).validate()
            self.assertEqual(probe(src)[3],2)

