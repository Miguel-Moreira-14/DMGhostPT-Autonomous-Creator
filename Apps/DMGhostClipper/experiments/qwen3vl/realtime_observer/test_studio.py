import unittest, tempfile
from unittest.mock import Mock
from studio_core import *
from studio_capture import Capture, protect


class Tests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.folder = Path(t.name)
        self.l = Library(self.folder / "studio")
        self.addCleanup(self.l.db.close)

    def test_aitum(self):
        c = Capture(self.l)
        c.obs = Mock()
        c.obs.get_aitum_status.return_value=dict(recording=False,backtrack=True)
        c.obs.request.return_value=dict(outputActive=False)
        c.obs.save_aitum_backtrack.return_value = {"success": True}
        token = c.backtrack(dict(backtrack=str(self.folder), canvas=[1080, 1920]))
        self.assertEqual(self.l.rows("select status from requests")[0][0], "accepted")
        self.assertFalse(self.l.rows("select * from items"))

    def test_recording_excludes_replays(self):
        cap=Capture(self.l)
        cap.obs=Mock()
        cfg=dict(backtrack=str(self.folder),canvas=[1080,1920],capture_mode="Backtrack")
        for vertical,horizontal in [(True,False),(False,True),(None,False),(False,None)]:
            cap.obs.get_aitum_status.return_value=dict(recording=vertical,backtrack=True)
            cap.obs.request.return_value=dict(outputActive=horizontal)
            with self.assertRaises(ValueError):
                cap.backtrack(cfg)
        cfg["capture_mode"]="Gravação"
        cap.pending=[dict(id="kill",kind="elimination",hit=dict(ordinal=4))]
        cap.flush_pending(cfg,10)
        self.assertFalse(cap.pending)
        self.assertIn("ordinal",self.l.rows("select payload from items where id='kill'")[0][0])
        cap.obs.save_aitum_backtrack.assert_not_called()

    def test_recovery(self):
        self.l.enqueue("1", "test", 1)
        self.l.enqueue("1", "test", 1)
        self.l.change("update jobs set status='running',checkpoint=45")
        b = Library(self.l.home)
        b.recover()
        self.assertEqual(
            tuple(b.rows("select status,checkpoint from jobs")[0]), ("pending", 45)
        )
        self.assertTrue(b.step({"test": str}))
        self.assertFalse(b.step({}))
        b.backup()
        b.db.close()

    def test_dpapi(self):
        self.assertEqual(protect(protect("teste-á"), True), "teste-á")

    def test_control_and_reconnect(self):
        from unittest.mock import patch

        c = Capture(self.l)
        config = self.l.settings()["Configurações"]
        config.update(recordings=str(self.folder))
        with patch("studio_capture.read_obs_password", return_value=None), patch(
            "studio_capture.ObsWebSocket"
        ) as ws:
            ws.return_value.connect.side_effect = [ConnectionError("offline"),None]
            ws.return_value.get_aitum_status.side_effect = [
                {"recording":True},{"recording":True},{"recording":False},{"recording":True}]
            ws.return_value.start_aitum_recording.return_value={"success":True}
            ws.return_value.stop_aitum_recording.return_value={"success":True}
            c.poll(config)
            self.assertIsNone(c.obs)
            c.poll(config)
            self.assertTrue(c.recording)
            with self.assertRaises(ValueError):
                c.command("StopRecord", config)
            c.command("StartRecord", config)
            c.command("StopRecord", config)
            self.assertFalse(c.owned)
            self.assertEqual(ws.call_count, 2)
            ws.return_value.start_aitum_recording.assert_called_once_with(1080,1920)
            ws.return_value.stop_aitum_recording.assert_called_once_with(1080,1920)
            ws.return_value.request.assert_not_called()

    def test_live_cooldown(self):
        cap = Capture(self.l)
        cap.obs = Mock()
        cap.worker = Mock()
        from PIL import Image
        cap.snapshot = Mock(return_value=(Image.new("RGB",(1920,1080)),b"frame"))
        cap.worker.request.return_value = {"regions": [{"text": "TRIPLE KILL"}]}
        cap.obs.get_aitum_status.return_value=dict(recording=False,backtrack=True)
        cap.obs.request.return_value=dict(outputActive=False)
        cap.obs.save_aitum_backtrack.return_value = {"success": True}
        cfg = dict(backtrack=str(self.folder), live_source="Game", canvas=[1080, 1920])
        cfg.update(source_confirmed=True,buffer_seconds=30,before_seconds=15,after_seconds=0,sync_samples=[0,0])
        cap.live(cfg)
        cap.live(cfg)
        cap.obs.save_aitum_backtrack.assert_called_once()

    def test_invalid_source(self):
        p = self.folder / "empty.mp4"
        p.write_bytes(b"corrupt")
        self.l.scan(self.folder, 2, 1)
        self.l.scan(self.folder, 2, 5)
        self.l.step({"import": self.l.ingest})
        self.assertEqual(self.l.rows("select status from jobs")[0][0], "failed")
        self.assertFalse(self.l.rows("select * from items"))
        self.assertEqual(p.read_bytes(), b"corrupt")

    def test_readonly_diagnostics(self):
        c = Capture(self.l)
        c.obs = Mock()
        c.obs.get_record_directory.return_value = str(self.folder)
        c.command("diagnose", self.l.settings()["Configurações"])
        c.obs.get_aitum_status.assert_called_once_with(1080, 1920)
        c.obs.save_aitum_backtrack.assert_not_called()
        c.obs.request.assert_not_called()

    def test_password_reopen(self):
        from studio_capture import saved_password
        from unittest.mock import patch

        file = self.l.home / "data/obs.dpapi"
        with patch("studio_capture.read_obs_password", return_value="legacy"):
            self.assertEqual(saved_password(file), "legacy")
            atomic(file, protect("teste-privado"))
            self.assertNotIn("teste-privado", file.read_text())
            self.assertEqual(saved_password(file), "teste-privado")
            self.assertEqual(saved_password(Path(str(file))), "teste-privado")

    def test_voice_and_translation(self):
        from studio_pipeline import translated_srt, Project, Cut
        from studio_ai import voice_events

        ai = Mock()
        ai.c = {"speech": "local", "llm": "local"}
        ai.captions.return_value = [[2, 3, "Não acredito!"]]
        voice_events("a", self.l, ai, "fixture", 0, 10)
        self.assertEqual(self.l.get("a:2:voice")["kind"], "unexpected")
        p = Project([Cut("fixture", 10, captions=ai.captions.return_value)])
        ai.ask.return_value = '["No way!"]'
        self.assertIn("No way!", translated_srt(p, ai, "en"))
        self.assertIn("Não acredito!", p.srt())
        ai.ask.return_value = "[]"
        with self.assertRaises(ValueError):
            translated_srt(p, ai, "en")

    def test_process_crash(self):
        import sys

        script = """from studio_core import Library
import sys,os
l=Library(sys.argv[1])
l.enqueue("crash","trial",1)
def crash(x):
    l.change("update jobs set checkpoint=30 where id='crash'")
    os._exit(23)
l.step({"trial":crash})"""
        child = subprocess.run(
            [sys.executable, "-c", script, str(self.l.home)], cwd=Path(__file__).parent
        )
        self.assertEqual(child.returncode, 23)
        self.l.recover()
        self.assertEqual(
            tuple(
                self.l.rows("select status,checkpoint from jobs where id='crash'")[0]
            ),
            ("pending", 30),
        )
        self.assertTrue(self.l.step({"trial": str}))
        self.assertEqual(self.l.rows("select status from jobs")[0][0], "done")
