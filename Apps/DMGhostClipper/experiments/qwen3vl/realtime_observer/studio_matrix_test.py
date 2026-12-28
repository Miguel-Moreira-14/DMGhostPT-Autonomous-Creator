"""Matriz opcional de render com um original sintético."""

import os, tempfile, unittest
from studio_pipeline import *


@unittest.skipUnless(os.getenv("CREATOR_MATRIX") == "1", "Matriz longa a pedido")
class Matrix(unittest.TestCase):
    def test_lengths(self):
        with tempfile.TemporaryDirectory() as d:
            l = Library(d)
            try:
                source = Path(d) / "original.mp4"
                run(
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc2=size=480x270:rate=24",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=450",
                    "-t",
                    91,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-c:a",
                    "aac",
                    source,
                )
                asset = digest(source)
                l.put(asset, asset, MediaAsset(str(source), 91, 480, 270, 1))
                l.configure(
                    "Configurações",
                    dict(
                        l.settings()["Configurações"],
                        encoder=os.getenv("TEST_ENCODER", "cpu"),
                        fps=24,
                        resolution="720p",
                    ),
                )
                l.configure("IA", dict(l.settings()["IA"], fallback=False))
                pipe = Pipeline(l)
                for seconds in (15, 30, 60, 90):
                    for ratio in ("9:16", "16:9"):
                        p = Project(
                            [
                                Cut(
                                    str(source),
                                    seconds,
                                    captions=[[1, 3, "Teste PT-PT / EN"]],
                                )
                            ],
                            ratio,
                            24,
                            resolution="720p",
                        )
                        pipe.queue(asset, "", p)
                        pipe.queue(asset, "", p)
                        self.assertTrue(l.step(pipe.handlers))
                        self.assertFalse(l.step(pipe.handlers))
                        row = l.rows(
                            "select status,error from jobs order by rowid desc limit 1"
                        )[0]
                        self.assertEqual(row[0], "done", row[1])
                        print(seconds, ratio, "OK", flush=True)
                self.assertEqual(
                    len(
                        l.rows(
                            "select 1 from items where type='PublishedPackage' and approved=0"
                        )
                    ),
                    8,
                )
                self.assertEqual(digest(source), asset)
            finally:
                l.db.close()
