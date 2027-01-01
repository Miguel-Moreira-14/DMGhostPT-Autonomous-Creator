import unittest
from types import SimpleNamespace
import numpy as np
from editing_director import decide, duck_filter, Editing


class VisualTest(unittest.TestCase):
    def setUp(self):
        self.c=SimpleNamespace(start=10,end=15,duration=5,speed=1,captions=[],upper_words=[])
        self.event=dict(context={},score=62,end=15,kind="combat",evidence=[])
        self.cam=np.zeros(25)
        self.game=np.ones(25)*40

    def plan(self,win=False):
        return decide(self.c,self.event,self.cam,self.game,"normal",win)

    def test_quick(self):
        self.assertEqual(self.plan()["focus"],"natural")

    def test_mic(self):
        self.cam[12]=12
        self.c.captions=[[12,13,"Olá"]]
        self.assertEqual(self.plan()["focus"],"camera")
        self.c.upper_words=[[12,"Olá"]]
        self.assertEqual(self.plan()["focus"],"natural")

    def test_series(self):
        for kind,n in zip(("double","triple","quad"),(2,3,4)):
            self.event["evidence"]=[dict(kind=kind+"_kill",at=14)]
            self.assertEqual(self.plan()["tag"],kind.upper()+" KILL")
            self.assertEqual(self.plan(True)["style"],"final")

    def test_music(self):
        self.assertNotIn("clip",duck_filter([]))
        self.assertIn("0.3500",duck_filter([(0.35,1)]))

    def test_reject(self):
        row=self.plan()
        row["tag"]="not a valid tag"
        with self.assertRaises(ValueError):
            Editing([row]).segment([],0,"[0:v]",["null"],1080,1920,60,self.c)

    def test_voice_release(self):
        import subprocess
        samples=np.frombuffer(subprocess.check_output([
            "ffmpeg","-v","error","-f","lavfi","-i","aevalsrc=0.25:s=48000:d=3",
            "-af",duck_filter([(1,1.7)]),"-f","f32le","-"]),np.float32)
        np.testing.assert_allclose(samples[[24000,60000,120000]],[.25,.07,.25],atol=.001)
