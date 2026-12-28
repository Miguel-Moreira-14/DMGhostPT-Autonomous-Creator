from studio_pipeline import *
from studio_capture import Capture
from unittest.mock import Mock
import unittest, tempfile
from PIL import Image, ImageDraw, ImageFont


def fixture(folder):
    path = folder / "controlled.mp4"
    for i, text in enumerate(
        ["WARM UP"] * 3
        + ["DOUBLE KILL"] * 2
        + [
            "VICTORY",
            "WARZONE FIND A MATCH CAMOS PARTY ONLINE VIEW ALL FRIENDS SQUAD FILL",
            "",
        ]
    ):
        im = Image.new("RGB", (1280, 720), (22, 36, 55))
        draw = ImageDraw.Draw(im)
        for j, line in enumerate(
            [
                "WARZONE FIND A MATCH",
                "CAMOS PARTY ONLINE",
                "VIEW ALL FRIENDS SQUAD FILL",
            ]
            if i == 6
            else [text]
        ):
            draw.text(
                (640, 220 + 90 * j),
                line,
                font=ImageFont.truetype("arialbd.ttf", 62),
                anchor="mm",
            )
        im.save(folder / f"{i}.png")
    run(
        "ffmpeg",
        "-v",
        "error",
        "-framerate",
        1,
        "-i",
        folder / "%d.png",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=550:duration=8",
        "-r",
        30,
        "-t",
        8,
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        path,
    )
    return path


class Integration(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            lib = Library(folder / "home")
            try:
                cap = Capture(lib)
                cap.obs = Mock()
                cap.obs.save_aitum_backtrack.return_value = {"success": True}
                token = cap.backtrack(dict(backtrack=d, canvas=[1080, 1920]))
                path = fixture(folder).rename(folder / (token + ".mp4"))
                asset = digest(path)
                shutil.copyfile(path, folder / "copy.mp4")
                lib.scan(folder, 2, 1)
                self.assertFalse(lib.rows("select * from jobs"))
                lib.scan(folder, 2, 5)
                c = lib.settings()["Configurações"]
                c.update(
                    resolution=os.getenv("TEST_RESOLUTION", "720p"),
                    free_gb=0,
                    encoder=os.getenv("TEST_ENCODER", "cpu"),
                )
                lib.configure("Configurações", c)
                if c["encoder"] == "amf":
                    lib.configure("IA", dict(lib.settings()["IA"], fallback=False))
                pipe = Pipeline(lib)
                while lib.step(pipe.handlers):
                    pass
                self.assertEqual(
                    [
                        r[0]
                        for r in lib.rows(
                            "select error from jobs where status='failed'"
                        )
                    ],
                    [],
                )
                self.assertEqual(
                    lib.rows("select status from requests")[0][0], "verified"
                )

                def items(k):
                    return [
                        json.loads(r[0])
                        for r in lib.rows("select payload from items where type=?", k)
                    ]

                self.assertEqual(len(items("MediaAsset")), 1)
                self.assertTrue(items("MatchSession")[0]["complete"])
                self.assertIn("double_kill", [e["kind"] for e in items("CombatEvent")])
                self.assertEqual(len(items("HighlightCandidate")), 1)
                self.assertEqual(
                    items("HighlightCandidate")[0]["events"][0]["kind"], "victory"
                )
                self.assertEqual(
                    {x["qc"]["width"] for x in items("PublishedPackage")},
                    ({1080, 1920} if c["resolution"] == "1080p" else {720, 1280}),
                )
                self.assertFalse(lib.rows("select * from items where approved=1"))
                key = lib.rows("select id from items where type='PublishedPackage'")[0][
                    0
                ]
                lib.approve(key)
                self.assertEqual(
                    len(lib.rows("select * from items where approved=1")), 1
                )
                self.assertEqual(digest(path), asset)
                p = Project.load(items("EditProject")[0]["path"])
                p.cuts[0].captions = [[3, 4, "Olá · DMGhostPT"]]
                pipe.queue(asset, "", p)
                self.assertTrue(lib.step(pipe.handlers))
                self.assertTrue(
                    list(lib.home.rglob("captions.srt")),
                    [r[0] for r in lib.rows("select error from jobs")],
                )
            finally:
                lib.db.close()
