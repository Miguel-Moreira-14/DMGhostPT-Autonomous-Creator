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
