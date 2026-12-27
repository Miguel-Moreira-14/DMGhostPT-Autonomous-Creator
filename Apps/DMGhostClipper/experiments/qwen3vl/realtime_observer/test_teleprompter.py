import json
import subprocess
from pathlib import Path
import shutil
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import camera_recorder as rec
from clip_editor import Editor


class CameraTests(unittest.TestCase):
    def test_profile_only_w8gs(self):
        camera=rec.Device("Streaming Camera W8GS","vid")
        args=rec.inputs(camera,None,"Automático",rec.PROFILES[0])
        self.assertIn("mjpeg",args)
        self.assertIn("30",args)
        self.assertNotIn("mjpeg",rec.inputs(rec.Device("Other","x"),None,"Automático",rec.PROFILES[0]))
        self.assertNotIn("mjpeg",rec.inputs(camera,None,"Automático","Original"))
        cmd=rec.Capture(args,"target.mp4","0:a:0",camera,rec.PROFILES[0],False).command()
        self.assertFalse(any("dynaudnorm" in arg for arg in cmd))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg")
    def test_fps_warmup_and_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.mp4"
            source=["-f","lavfi","-i","testsrc2=s=320x240:r=30:d=6","-f","lavfi","-i","sine=frequency=550:duration=6"]
            c=rec.Capture(source,path,"1:a:0",rec.Device("Streaming Camera W8GS","test"),rec.PROFILES[0])
            self.assertTrue(any("dynaudnorm" in arg for arg in c.command()))
            subprocess.run(c.command(),capture_output=True,check=True,creationflags=rec.FLAGS)
            streams=json.loads(subprocess.check_output(["ffprobe","-v","error","-count_frames","-show_streams",
                               "-of","json",str(path)],creationflags=rec.FLAGS))["streams"]
            self.assertEqual(streams[0]["avg_frame_rate"],"30/1")
            self.assertEqual(int(streams[0]["nb_read_frames"]),150)
            self.assertAlmostEqual(float(streams[1]["duration"]),5,delta=.06)

    def test_portrait_levels_and_camera(self):
        cam=rec.Device("Streaming Camera W8GS","mock")
        args=rec.inputs(cam,None,"Automático",rec.PORTRAIT)
        self.assertNotIn("-framerate",args)
        self.assertIn("mjpeg",args)
        for level in rec.LEVELS:
            cap=rec.Capture(args,"target.mp4",None,cam,rec.PORTRAIT,level=level)
            cmd=cap.command()
            filters=[cmd[i+1] for i,v in enumerate(cmd) if v=="-vf"]
            self.assertEqual(len(filters),2)
            self.assertTrue(all(rec.lighting(rec.PORTRAIT,level) in f for f in filters))
            self.assertIn("vfr",cmd)
            with cap.settings() as controls:
                self.assertIsNone(controls)

    def test_portrait_30_uses_native_frames_and_restores_controls(self):
        import w8gs_control as hw
        from contextlib import nullcontext
        camera=rec.Device("Streaming Camera W8GS","mock")
        args=rec.inputs(camera,None,"Automático",rec.PORTRAIT_30)
        self.assertEqual(args[args.index("-framerate")+1],"30")
        cap=rec.Capture(args,"target.mp4",None,camera,rec.PORTRAIT_30)
        command=cap.command()
        filters=command[command.index("-vf")+1]
        self.assertNotIn("fps=",filters)
        self.assertIn("vfr",command)
        self.assertIn(rec.lighting(rec.PORTRAIT_30),filters)
        original={("camera",4):(-6,1),("proc",9):(0,2),("proc",5):(100,2)}
        values=original.copy()
        def write(p,k,v,f):
            values[p,k]=(v,f)
        with patch.object(hw,"controls",return_value=nullcontext({"camera":"camera","proc":"proc"})), \
             patch.object(hw,"read",side_effect=lambda p,k:values[p,k]), \
             patch.object(hw,"write",side_effect=write), \
             patch.object(hw,"limits",return_value=(-13,500,1,0,3)):
            with self.assertRaises(InterruptedError):
                with cap.settings():
                    self.assertEqual(values,{("camera",4):(-5,2),("proc",9):(100,2),("proc",5):(160,2)})
                    raise InterruptedError()
            self.assertEqual(values,original)

    def test_device_names_and_mute(self):
        found=rec.parse_devices('''"Webcam" (video)
 Alternative name "device_1"
 "Webcam" (video)
 Alternative name "device_2"
 "Microfone" (audio)
 Alternative name "mic_1"''')
        a,b=found["video"]
        self.assertNotEqual(a.name,b.name)
        self.assertEqual(rec.inputs(b,found["audio"][0],"HD 720p")[-1],"video=device_2:audio=mic_1")
        self.assertEqual(rec.inputs(a,None,"Automático")[-1],"video=device_1")
        self.assertNotIn("-thread_queue_size",rec.inputs(a,None,"Automático"))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg")
    def test_studio(self):
        import gc
        if gc.isenabled():
            self.addCleanup(gc.enable)
            gc.disable()
        self.addCleanup(gc.collect)
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk()
            root.withdraw()
            errors=[]
            root.report_callback_exception=lambda t,v,b:errors.append(str(v))
            e=Editor(root)
            e.attributes("-alpha",0)
            sources={"video":[rec.Device("Teste","vid")],"audio":[rec.Device("Som","mic")]}
            def test_inputs(camera,mic,mode,profile):
                args=["-re","-f","lavfi","-i","testsrc2=s=640x360:r=30"]
                if mic:
                    args+=["-re","-f","lavfi","-i","sine=frequency=440"]
                return args
            def until(check):
                end=time.monotonic()+12
                while time.monotonic()<end:
                    root.update()
                    if check():
                        return
                    time.sleep(.025)
                self.fail((t.status["text"],errors))
            with patch.object(rec,"devices",return_value=sources),patch.object(rec,"inputs",side_effect=test_inputs),\
                 patch.object(rec.Capture,"command",autospec=True,side_effect=self.command_for_test()):
                e.open_prompter()
                t=e.prompter
                t.attributes("-alpha",0)
                t.geometry("975x650")
                t.folder=Path(folder)
                try:
                    until(lambda:not t.pending)
                    self.assertEqual(t.profile.get(),"Original")
                    self.assertEqual(t.level.get(),"")
                    t.script.insert("1.0","Um guião de ensaio. "*100)
                    t.saved=t.text()
                    t.record_btn.invoke()
                    t.stop_btn.invoke()
                    self.assertFalse(list(Path(folder).iterdir()))
                    self.assertIsNone(t.capture)
                    t.focus_view()
                    t.focus_view()
                    t.preview_btn.invoke()
                    until(lambda:t.started)
                    self.assertFalse(t.close())
                    self.assertFalse(t.playing)
                    t.stop_btn.invoke()
                    until(lambda:t.capture is None)
                    self.assertFalse(list(Path(folder).iterdir()))
                    self.assertGreater(t.send_btn.winfo_width(),90)
                    self.assertGreater(t.monitor.winfo_height(),160)
                    t.mic.current(1)
                    t.delay.set("0")
                    t.record_btn.invoke()
                    until(lambda:t.playing and t.offset>30)
                    t.pause()
                    self.assertFalse(t.playing)
                    t.stop_btn.invoke()
                    until(lambda:t.capture is None)
                    self.assertTrue(t.latest,t.status["text"])
                    self.assertEqual(rec.probe(t.latest)[3],1)
                    t.send_btn.invoke()
                    self.assertEqual(e.cut.path,str(t.latest))
                    self.assertFalse(errors)
                finally:
                    if t.capture:
                        t.stop()
                        until(lambda:t.capture is None)
                    t.saved=t.text()
                    e.saved=e.project.dumps()
                    e.close()
                    root.destroy()

    @staticmethod
    def command_for_test():
        original=rec.Capture.command
        def command(cap):
            # Two synthetic inputs. Real DirectShow has video and audio in one input.
            if cap.audio:
                cap.audio="1:a:0"
            return original(cap)
        return command

