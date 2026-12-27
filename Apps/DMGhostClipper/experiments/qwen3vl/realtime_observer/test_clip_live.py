import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from clip_render import Cut, Job, Project, probe, FLAGS
from clip_player import Player
from clip_tools import pauses, subtract


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class LiveEditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.src = str(Path(folder.name) / "silent.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=320x180:rate=30", "-f", "lavfi", "-i",
                        "anullsrc=r=48000:cl=stereo", "-t", "1", cls.src],
                       creationflags=FLAGS, check=True)

    def test_seek_direct(self):
        times = []
        player = Player(lambda t, img: times.append(t), True)
        player.play(Project([Cut(self.src, 1)]), .4)
        self.assertAlmostEqual(times[0], .4)
        self.assertEqual(len(times) + player.dropped, 18)
        self.assertFalse(list(Path(self.src).parent.glob("*.avi")))

    def test_interpolated_stabilized_export(self):
        target = Path(self.src).with_name("slow.mp4")
        c = Cut(self.src, 1, speed=.5, interpolate=True, stabilize=True)
        Job().render(Project([c]), target)
        self.assertAlmostEqual(probe(target)[2], 2, delta=.08)

    def test_review_pauses(self):
        c = Cut(self.src, 1)
        [(start, end, _)] = pauses(Job(), c)
        self.assertAlmostEqual(start, .12)
        self.assertAlmostEqual(end, .88, delta=.01)
        kept = subtract(c, [(start, end)])
        self.assertEqual([(t.start, t.end) for t in kept], [(0, start), (end, 1)])
        self.assertEqual((c.start, c.end), (0, 1))
        with self.assertRaises(ValueError):
            subtract(c, [(0, 1)])

