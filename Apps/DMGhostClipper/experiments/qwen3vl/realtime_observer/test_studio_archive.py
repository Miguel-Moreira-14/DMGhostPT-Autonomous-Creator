from datetime import datetime
import tempfile, unittest
from pathlib import Path
from studio_archive import locate, dated_folders, day_folder
from studio_core import Library, digest
from studio_pipeline import Pipeline
from test_studio_media import fixture


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.src = Path(t.name)
        self.root = self.src / "OBS"

    def test_backtrack_during_recording(self):
        l = Library(self.src / "home")
        self.addCleanup(l.db.close)
        for name in ("game.mkv", "2026-12-27 21-40-10-vertical.mp4"):
            (self.src / name).write_bytes(b"fixture")
        for t in (1, 5):
            l.scan(self.src, 2, t, backtracks_only=True)
        rows = l.rows("select path from files")
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0][0].endswith("-vertical.mp4"))

    def test_midnight_and_collision(self):
        first = day_folder(self.root, datetime(2026, 12, 31, 23, 59))
        second = day_folder(self.root, datetime(2027, 1, 1))
        self.assertEqual(first.name, "2026-12-31")
        self.assertEqual(second.name, "2027-01-01")
        for name in ("Backtrack-23-59-58.mp4", "Backtrack-23-59-58 (2).mp4"):
            path = first / name
            path.write_bytes(b"fixture")
            self.assertEqual(locate(path, self.root, "game"), ("backtrack", ""))
        self.assertEqual(len(list(first.glob("*.mp4"))), 2)

    def test_external_import_never_copies(self):
        p = self.src / "2026-12-27 21-40-10.mkv"
        p.write_bytes(b"unique")
        self.assertEqual(locate(p, self.root, "game"), ("game", ""))
        self.assertFalse(self.root.exists())
        self.assertEqual(p.read_bytes(), b"unique")

    def test_no_import_from_clips(self):
        with self.assertRaises(ValueError):
            locate(
                self.root / "2026-12-27/20-30-10/Clips/project/video.mp4",
                self.root,
                "game",
            )

    def test_creator_sets_daily_format(self):
        from studio_capture import Capture
        from unittest.mock import Mock

        l = Library(self.src / "home")
        self.addCleanup(l.db.close)
        self.root.mkdir()
        cap = Capture(l)
        cap.obs = Mock()
        cap.obs.get_aitum_status.return_value=dict(recording=False,backtrack=True)
        cap.obs.request.return_value=dict(outputActive=False)
        cap.obs.save_aitum_backtrack.return_value = {"success": True}
        token = cap.backtrack(
            dict(
                backtrack=str(self.root),
                archive_root=str(self.root),
                canvas=[1080, 1920],
            )
        )
        cap.obs.save_aitum_backtrack.assert_called_once_with(
            1080, 1920, "%CCYY-%MM-%DD/" + token
        )

    def test_archive_pipeline(self):
        l = Library(self.src / "home")
        self.addCleanup(l.db.close)
        cfg = l.settings()["Configurações"]
        cfg.update(
            archive_root=str(self.root),
            backtrack=str(self.src),
            recordings=str(self.src),
            resolution="720p",
            free_gb=0,
        )
        l.configure("Configurações", cfg)
        game = self.root / "2026-12-27" / "20-30-10"
        game.mkdir(parents=True)
        p = fixture(self.src).rename(game / "Original-2026-12-27_20-30-10.mp4")
        a = digest(p)
        for t in (1, 5):
            for folder, role in dated_folders(self.root):
                l.scan(folder, 2, t, role)
        pipe = Pipeline(l)
        while l.step(pipe.handlers):
            pass
        self.assertFalse(
            [x[0] for x in l.rows("select error from jobs where status='failed'")]
        )
        game = self.root / "2026-12-27" / "20-30-10"
        self.assertEqual(digest(game / p.name), a)
        self.assertEqual(digest(p), a)
        self.assertEqual(len(list(self.root.rglob(p.name))), 1)
        self.assertFalse(list((game / "Clips").glob("*/*.mp4")))
        import json, os
        from studio_core import run
        vertical = game / "Aitum.mp4"
        run("ffmpeg","-v","error","-i",p,"-vf","transpose=clock","-c:a","copy",vertical)
        start = vertical.stat().st_ctime
        os.utime(vertical,(start+8,start+8))
        cfg["event_margins"]={"elimination":[2,2]}
        l.configure("Configurações",cfg)
        live=dict(canvas=[720,1280],hit={"ordinal":1},kind="elimination",
                  at=10,timeline_end=10,utc=start+4)
        l.change("insert into items(id,asset,type,v,payload) values(?,?,?,?,?)",
                 "live1","live","LiveCandidate",1,json.dumps(live))
        for t in (6,9):
            l.scan(game,2,t,"game")
        while l.step(pipe.handlers):
            pass
        self.assertFalse(l.rows("select error from jobs where status='failed'"))
        self.assertFalse(list((game / "Clips").glob("*/*.mp4")))
        from studio_matches import manual,decide
        decide(l,manual(l,digest(vertical))["id"],"queued")
        while l.step(pipe.handlers):
            pass
        self.assertEqual(len(list((game / "Clips").glob("*/*.mp4"))), 1)
        for t in (10, 15):
            for folder, role in dated_folders(self.root):
                l.scan(folder, 2, t, role)
        self.assertEqual(len(l.rows("select * from jobs")), 4)
        self.assertEqual(l.get(a)["clips"], str(game / "Clips"))

    def test_aitum_daily_recording(self):
        import os
        from studio_core import run
        from studio_archive import daily_recording
        lib = Library(self.src / "home")
        self.addCleanup(lib.db.close)
        cfg = lib.settings()["Configurações"]
        lib.configure("Configurações", dict(cfg, archive_root=str(self.root)))
        day = day_folder(self.root, datetime(2026,12,27))
        p = day / "Backtrack-21-02-13.mp4"
        run("ffmpeg","-v","error","-i",fixture(self.src),"-vf","transpose=clock","-c:a","copy",p)
        birth = p.stat().st_ctime
        os.utime(p,(birth,birth))
        self.assertFalse(daily_recording(p,8))
        os.utime(p,(birth+8,birth+8))
        st=p.stat()
        asset=lib.ingest([str(p),st.st_mtime_ns,st.st_size,"backtrack"])
        self.assertEqual(lib.get(asset)["role"],"game")
        self.assertEqual(lib.get(asset)["clips"],str(day/"21-02-13"/"Clips"))
        original=day/"21-02-13"/"Original-2026-12-27_21-02-13.mp4"
        self.assertFalse(p.exists())
        self.assertEqual(Path(lib.get(asset)["path"]),original)
        self.assertEqual(digest(original),asset)
        self.assertEqual(len(list(day.rglob("*.mp4"))),1)
        lib.scan(original.parent,0)
        self.assertFalse(lib.rows("select 1 from jobs where kind='import'"))

    def test_recording_collision(self):
        from studio_archive import game_paths
        day=day_folder(self.root,datetime(2026,12,27))
        p=day/"Backtrack-21-02-13.mp4"
        p.touch()
        dest,_=game_paths(p)
        dest.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            game_paths(p)
        self.assertEqual(dest.read_bytes(),b"existing")
        self.assertTrue(p.exists())

    def test_backtrack(self):
        l = Library(self.src / "home")
        self.addCleanup(l.db.close)
        cfg = l.settings()["Configurações"]
        cfg.update(
            archive_root=str(self.root),
            backtrack=str(self.src),
            recordings=str(self.src),
            free_gb=0,
        )
        l.configure("Configurações", cfg)
        day = day_folder(self.root, datetime(2026, 12, 27))
        p = fixture(self.src).rename(day / "Backtrack-20-30-10.mp4")
        s = p.stat()
        a = l.ingest([str(p), s.st_mtime_ns, s.st_size])
        self.assertEqual(l.get(a)["role"], "backtrack")
        self.assertEqual(Path(l.get(a)["path"]), self.root / "2026-12-27" / p.name)
        self.assertEqual(digest(p), a)
        self.assertEqual(len(list(self.root.rglob(p.name))), 1)
