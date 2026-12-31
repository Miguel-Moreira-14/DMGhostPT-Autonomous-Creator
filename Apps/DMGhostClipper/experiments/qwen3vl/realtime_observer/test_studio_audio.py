"""Audio contract for the configured OBS/Aitum capture profile."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from clip_render import Job, Project, Cut, probe
from studio_ai import voice_events
from studio_core import run
from studio_pipeline import quality


class AudioTests(unittest.TestCase):
    def test_microphone_for_reactions(self):
        ai=Mock()
        ai.captions.return_value=[]
        for count,track in [(3,2),(1,1)]:
            voice_events("id",Mock(),ai,"test.mp4",0,10,count)
            self.assertEqual(ai.captions.call_args.args[0].track,track)

    def test_render_tracks_and_solo(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source.mp4"
            run("ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=320x180:rate=30:duration=3",
                "-f","lavfi","-i","sine=frequency=433:duration=3",
                "-f","lavfi","-i","sine=frequency=1031:duration=3",
                "-filter_complex","[1:a][2:a]amix=inputs=2[mix]","-map","0:v","-map","[mix]",
                "-map","1:a","-map","2:a","-c:v","libx264","-c:a","aac",source)
            cuts=[Cut(str(source),1.5,transition="Dissolver"),
                  Cut(str(source),2.8,start=1.5,speed=1.2)]
            project=Project(cuts)
            target=Path(tmp)/"mixed.mp4"
            Job().render(project,target)
            self.assertEqual(quality(target,project)["audio_tracks"],3)
            audio=json.loads(run("ffprobe","-v","error","-select_streams","a","-show_streams",
                                 "-of","json",target))["streams"]
            self.assertEqual([s["tags"]["handler_name"] for s in audio],
                             ["Mistura","Streamplify","Jogo PS"])
            self.assertEqual([s["disposition"]["default"] for s in audio],[1,0,0])
            for track in (2,3):
                out=Path(tmp)/f"solo-{track}.mp4"
                Job().render(Project([Cut(str(source),1,track=track)]),out)
                self.assertEqual(probe(out)[3],1)


class ExportTests(unittest.TestCase):
    def test_audio_union(self):
        from studio_pipeline import merge_words
        self.assertEqual(merge_words([[3,4,"Olá"]],[[1,2,"Ready"]],[[3.1,4,"Olá"],[5,6,"Go"]]),
                         [[1,2,"Ready"],[3,4,"Olá"],[5,6,"Go"]])

    def test_name(self):
        from studio_pipeline import video_name
        name="Original-2026-12-30_23-59-58.mp4"
        self.assertEqual(video_name(name,True),"2026-12-30_23-59-58_Melhores-momentos.mp4")
        self.assertEqual(video_name(name,False,4),"2026-12-31_00-00-02_Clip.mp4")


class SpeechTests(unittest.TestCase):
    def test_parallel_speech(self):
        import clip_effects
        cut=Cut("a",5,style="Realce",captions=[[1,1.5,"Teste"],[1.1,1.6,"Check"]],upper_words=[[1.1,"Check"]])
        lines=clip_effects.animated(Project([cut]),"&H00FFFFFF",1080,1920).split("Dialogue:")[1:]
        self.assertEqual(len(lines),2)
        self.assertIn("578)",lines[0])
        self.assertIn("482)",lines[1])
        self.assertNotIn("Check",lines[0])

    def test_mic_clock(self):
        import runpy
        from clip_render import WORKER
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy only available to worker")
        worker=runpy.run_path(str(WORKER))
        audio=np.zeros(16000*6)
        audio[16000:20000]=.1
        audio[80000:84000]=.1
        chunk,ids,level=next(worker["mic_windows"]([audio]))
        self.assertLess(len(chunk),32000)
        span=worker["mic_time"](.8,2,ids,level)
        self.assertAlmostEqual(span[0],5,places=1)

    def test_voice_channel_and_context(self):
        import runpy,wave
        from types import SimpleNamespace
        from clip_render import WORKER
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy only available to worker")
        worker=runpy.run_path(str(WORKER))
        tone=(np.sin(np.arange(32000)*.17)*4000).astype("<i2")
        silent=np.zeros_like(tone)
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/"stereo.wav"
            def render(left,right):
                with wave.open(str(f),"wb") as w:
                    w.setparams((2,2,16000,0,"NONE","NONE"))
                    w.writeframes(np.stack((left,right),axis=1).tobytes())
                return worker["voice_band"](f)
            a=render(tone,silent)
            b=render(silent,tone)
            self.assertEqual(len(a),len(tone))
            self.assertGreater(a.std(),.01)
            self.assertTrue(np.allclose(a,b))
            self.assertFalse(render(silent,silent).any())
            model=Mock()
            rows=[[3,10,10.3,"Hello"],[3,10.3,10.6,"word"]]
            words=[SimpleNamespace(start=1,end=1.3,word="Hello",probability=.9),
                   SimpleNamespace(start=1.3,end=1.6,word="world",probability=.9)]
            phrase=SimpleNamespace(words=words,text="Hello world",avg_logprob=-.3,no_speech_prob=.05)
            model.transcribe.return_value=([phrase],None)
            refine=worker["refine_calls"]
            self.assertEqual(refine(model,rows,f,10,1,1)[-1][-1],"world")
            self.assertEqual(refine(model,rows,f,10,1,1.1),rows)
            words[0].probability=.2
            self.assertEqual(refine(model,rows,f,10,1,1),rows)
