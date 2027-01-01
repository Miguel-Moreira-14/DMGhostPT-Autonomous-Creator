"""Integration checks with local, generated media. No OBS or personal files."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from clip_render import Project, Job
from studio_pipeline import quality, montage_checks
from studio_director import Decision, timeline
from director_trial import speech
from editorial_ab import sample


class Integration(unittest.TestCase):
    def test_batch_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            processed=[]
            def run(cuts,*args):
                processed.append(cuts[0].start)
                if len(processed)==2:
                    raise InterruptedError()
                cuts[0].captions=[[cuts[0].start,cuts[0].start+.5,"Teste"]]
            with patch("director_trial.turbo_captions",run):
                with self.assertRaises(InterruptedError):
                    speech("fixture",125,folder,folder,"job")
                rows=speech("fixture",125,folder,folder,"job")
            self.assertEqual(processed,[0,80,80])
            self.assertEqual([x[0] for x in rows],[0,80])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg")
    def test_direct_cuts_per_track_sync_and_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"source.mp4"
            # Audio impulses and white frames share the same two timestamps.
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                "color=gray:s=180x320:r=60:d=4,drawbox=color=white:t=fill:"
                "enable='between(t,0.5,0.56)+between(t,3,3.06)'",
                "-f","lavfi","-i","aevalsrc=0.6*eq(n\\,24000)+0.6*eq(n\\,144000):s=48000:d=4",
                "-map","0:v","-map","1:a","-map","1:a","-map","1:a",
                "-c:v","libx264","-c:a","aac",str(path)],check=True)
            selected=[Decision(a,b,"combat",60,.95,{},[],"teste",True)
                      for a,b in [(0,1.25),(2.5,4)]]
            project=timeline(path,selected,[[.25,.7,"voz",2],[3,3.4,"game",3]])
            saved=Path(tmp)/"test.dmgclip"
            saved.write_text(project.dumps(),"utf8")
            project=Project.load(saved)
            output=Path(tmp)/"test.mp4"
            Job(hard_picture_cuts=True,bypass_unity_tempo=True).render(project,output)
            montage_checks(output,project)
            qc=quality(output,project)
            self.assertEqual(qc["audio_tracks"],3)
            self.assertLess(qc["av_delta"],1/60)
            self.assertEqual(sample(output,1.25,60)["dark_frames"],0)
            import array
            def decode(*params):
                return subprocess.check_output(["ffmpeg","-v","error","-i",str(output),*params,"-"])
            pixels=decode("-vf","scale=1:1,format=gray","-an","-f","rawvideo")
            for idx in range(3):
                audio=array.array("h",decode("-map",f"0:a:{idx}","-ac","1","-ar","48000","-f","s16le"))
                for at in (.5,1.75):
                    onset=next(i for i in range(round(60*at)-4,round(60*at)+5)
                               if pixels[i]>200)/60
                    peak=max(range(int(48000*(at-.1)),int(48000*(at+.1))),
                             key=lambda i:abs(audio[i]))
                    self.assertGreater(abs(audio[peak]),500)
                    self.assertLessEqual(abs(peak/48000-onset),1/60)
