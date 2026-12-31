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
                cap.obs.get_aitum_status.return_value=dict(recording=False,backtrack=True)
                cap.obs.request.return_value=dict(outputActive=False)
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
                # This fixture exercises the general trial (medals and victory, no ordinal cards).
                pipe = Pipeline(lib,combat_only=False)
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
                    lib.rows("select status from requests")[0][0], "accepted"
                )

                def items(k):
                    return [
                        json.loads(r[0])
                        for r in lib.rows("select payload from items where type=?", k)
                    ]

                self.assertEqual(len(items("MediaAsset")), 1)
                self.assertFalse(items("MatchSession"))
                self.assertFalse(items("CombatEvent"))
                self.assertFalse(items("PublishedPackage"))
                self.assertFalse(items("EditProject"))
                vertical = folder / (token + ".mkv")
                run("ffmpeg","-v","error","-i",path,"-vf","transpose=clock","-c:a","copy",vertical)
                live = dict(token=token,kind="victory",at=5,due=7,start=1,review=False)
                lib.change("insert into items(id,asset,type,v,payload) values(?,?,?,?,?)",
                           "live1","live","LiveCandidate",1,json.dumps(live))
                st=vertical.stat()
                native=lib.ingest([str(vertical),st.st_mtime_ns,st.st_size,"backtrack"])
                while lib.step(pipe.handlers):
                    pass
                self.assertEqual(lib.rows("select status from requests")[0][0],"verified")
                self.assertFalse(items("PublishedPackage"))
                from studio_matches import manual,decide
                req=manual(lib,native)
                lib.change("update montages set partner=? where id=?",asset,req["id"])
                decide(lib,req["id"],"queued")
                while lib.step(pipe.handlers):
                    pass
                self.assertTrue(items("MatchSession")[0]["complete"])
                self.assertIn("double_kill", [e["kind"] for e in items("CombatEvent")])
                self.assertEqual(len(items("HighlightCandidate")), 1)
                self.assertEqual(
                    items("HighlightCandidate")[0]["events"][0]["kind"], "victory"
                )

                self.assertFalse(lib.rows("select error from jobs where status='failed'"))
                self.assertEqual(
                    {x["qc"]["width"] for x in items("PublishedPackage")},
                    ({1080} if c["resolution"] == "1080p" else {720}),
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
                self.assertEqual(p.cuts[0].path,str(vertical))
                self.assertFalse(p.cuts[0].keys or p.cuts[0].fill or p.layers)
                pipe.queue(native, "", p)
                self.assertTrue(lib.step(pipe.handlers))
                self.assertTrue(
                    list(lib.home.rglob("captions.srt")),
                    [r[0] for r in lib.rows("select error from jobs")],
                )
            finally:
                lib.db.close()
