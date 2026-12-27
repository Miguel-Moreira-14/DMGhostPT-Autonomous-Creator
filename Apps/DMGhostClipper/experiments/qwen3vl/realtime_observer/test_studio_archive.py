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
        self.assertEqual(len(list((game / "Clips").glob("*/video.mp4"))), 2)
        for t in (10, 15):
            for folder, role in dated_folders(self.root):
                l.scan(folder, 2, t, role)
        self.assertEqual(len(l.rows("select * from jobs")), 4)
        self.assertEqual(l.get(a)["clips"], str(game / "Clips"))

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
