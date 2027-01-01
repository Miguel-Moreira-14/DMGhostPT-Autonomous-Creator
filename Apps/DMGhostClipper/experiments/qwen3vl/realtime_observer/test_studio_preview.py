import unittest
from unittest.mock import Mock,patch
from studio_preview import Guard,fit
from studio_capture import Capture


class PreviewTests(unittest.TestCase):
    def stats(self,t,render=0,encode=0,cost=1.5):
        return dict(renderTotalFrames=t*60,renderSkippedFrames=render,outputSkippedFrames=encode,
                    averageFrameRenderTime=cost,cpuUsage=10,activeFps=60)

    def test_limit_and_recovery(self):
        guard=Guard()
        self.assertEqual(guard.update(self.stats(0)),60)
        self.assertEqual(guard.update(self.stats(1,cost=14)),30)
        self.assertEqual(guard.update(self.stats(2,cost=14)),15)
        self.assertEqual(guard.update(self.stats(3,encode=1)),0)
        for t in range(4,33):
            self.assertEqual(guard.update(self.stats(t,encode=1)),0)
        self.assertEqual(guard.update(self.stats(33,encode=1)),15)
        for t in range(34,94):
            guard.update(self.stats(t,encode=1))
        self.assertEqual(guard.limit,60)

    def test_stalled(self):
        guard=Guard()
        guard.update(self.stats(0))
        self.assertEqual(guard.update(self.stats(0)),0)

    def test_fit(self):
        r=fit(10,30,800,600)
        self.assertEqual((r.left,r.top,r.right,r.bottom),(10,105,810,555))

    def test_linked_buffer_never_cycles_during_recording(self):
        from pathlib import Path
        cap=Capture(Mock())
        cap.lib.home=Path(".")
        cap.lib.rows.return_value=[]
        cap.obs=Mock()
        cap.url=("ws://localhost",None)
        cfg=dict(obs=cap.url[0],canvas=[1080,1920],recordings="",backtrack="",capture_mode="Gravação")
        cap.obs.get_aitum_status.return_value=dict(recording=True,backtrack=True)
        for t in range(0,275,3):
            with patch("studio_capture.time.monotonic",return_value=t+100):
                cap.poll(cfg)
        self.assertTrue(cap.recording)
        cap.obs.stop_aitum_backtrack.assert_not_called()
        cap.obs.save_aitum_backtrack.assert_not_called()
        cap.obs.get_aitum_status.return_value=dict(recording=False,backtrack=True)
        cap.poll(cfg)
        cap.obs.stop_aitum_backtrack.assert_called_once()

    def test_recording_does_not_restore_backtrack(self):
        cap=Capture(Mock())
        cap.obs=Mock()
        cap.obs.get_aitum_status.side_effect=[
            dict(recording=False,backtrack=True),dict(recording=True,backtrack=True),
            dict(recording=False,backtrack=False)]
        cap.obs.start_aitum_recording.return_value={"success":True}
        cap.obs.stop_aitum_recording.return_value={"success":True}
        from pathlib import Path
        cap.lib.home=Path(".")
        cap.lib.rows.return_value=[]
        cfg=dict(obs="ws://127.0.0.1:4455",canvas=[1080,1920],recordings="",backtrack="")
        cap.url=(cfg["obs"],None)
        cap.command("StartRecord",cfg)
        cap.command("StopRecord",cfg)
        with patch("studio_capture.time.monotonic",return_value=cap.restart_at+1):
            cap.poll(cfg)
        cap.obs.start_aitum_backtrack.assert_not_called()
        cap.obs.stop_aitum_backtrack.assert_called_once_with(1080,1920)
