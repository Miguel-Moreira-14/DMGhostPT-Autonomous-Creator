import unittest, tempfile
from studio_pipeline import *


class Production(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.l = Library(tmp.name)
        self.addCleanup(self.l.db.close)
        self.c = self.l.settings()["IA"]

    def test_roles(self):
        ai = Providers(
            self.c,
            vision=lambda *a: "v",
            language=lambda *a: "l",
            speech=lambda c: [c],
            ocr=str,
        )
        self.assertEqual(
            (ai.ask("m", "", b"x"), ai.ask("m", ""), ai.captions(1), ai.ocr(2)),
            ("v", "l", [1], "2"),
        )
        self.assertFalse(ai.c["allow_cloud_text"])

    def test_engines(self):
        for name in Engines.__annotations__:
            p = Pipeline(self.l, engines=Engines(**{name: str}))
            self.assertEqual(getattr(p.engines, name)(42), "42")
            self.assertIs(p.l, self.l)

    def test_bench(self):
        from studio_bench import compare

        ref = dict(
            annotated=True,
            duration=10,
            highlights=[3, 8],
            text="Que jogada",
            events=[dict(at=3, kind="action")],
        )
        for engine, key in [
            ("clipper", "clips"),
            ("auto", "moments"),
            ("creator", "candidates"),
        ]:
            x = dict(start=2, end=4)
            data = {key: [x, x], "events": [], "text": "que"}
            r = compare(ref, engine, data)
            self.assertEqual(r["wer"], 0.5)
            self.assertEqual(
                r["highlights"], dict(tp=1, fp=1, fn=1, precision=0.5, recall=0.5)
            )
            self.assertEqual(r["events"]["action"]["fn"], 1)
            x["end"] = 12
            with self.assertRaises(ValueError):
                compare(ref, engine, data)

    def test_detector(self):
        from studio_ai import signals

        for s in [
            "MISSION VICTORY",
            "SCOREBOARD DOUBLE KILL",
            "MEDAL TRIPLE KILL",
            "ENEMY DOWNED",
        ]:
            self.assertFalse(signals(Observation(0, s, 0, 0, 50)))
        for s in [
            "VICTORY",
            "DOUBLE KILL",
            "TRIPLE KILL",
            "QUAD KILL",
            "SQUAD WIPED",
            "ELIMINATION",
        ]:
            self.assertTrue(signals(Observation(0, s, 0, 0, 50)))
        self.l.put("e", "a", CombatEvent(2, "action", "{}", "audio", 0.3))
        self.assertEqual(
            direct([self.l.get("e")], 10, 15, 1, weights={"action": 80})[0].score, 83
        )
        self.l.review_event("e", "rejected")
        self.assertFalse(direct([self.l.get("e")], 10, 15, 1))

    def test_local(self):
        from unittest.mock import patch
        from studio_ai import availability

        with patch("studio_ai.httpx.get", side_effect=TimeoutError):
            self.assertEqual(availability()["ollama"], "indisponível")
        with patch("studio_ai.httpx.Client") as m:
            client = m.return_value.__enter__.return_value
            ai = Providers(
                dict(self.c, backend="lmstudio", vision_backend="ollama", memory_mb=1)
            )
            with self.assertRaises(ValueError):
                ai.ask("x", "", b"a")
            client.post.assert_not_called()
            ai.c["memory_mb"] = 0
            ai.ask("x", "hi")
            self.assertIn(":1234/", client.post.call_args.args[0])

    def test_quality_warnings(self):
        from unittest.mock import patch, Mock

        p = Mock()
        p.cuts = [Cut("x", 2)]
        p.lines.return_value = [(1, 2, "ola")]
        with patch(
            "studio_pipeline.run", side_effect=[bytes(64 * 36 * 5), bytes(100)] * 2
        ):
            self.assertEqual(len(inspect_media("x", p)["warnings"]), 3)
            p.lines.return_value = [(1, 3, "ola")]
            with self.assertRaises(ValueError):
                inspect_media("x", p)

    def test_migration(self):
        home = self.l.home / "old"
        (home / "data").mkdir(parents=True)
        db = sqlite3.connect(home / "data/library.db")
        db.executescript("""pragma user_version=1;
        create table jobs(id text primary key,kind text,arg text,status text,error text,checkpoint real);
        insert into jobs values('j','analyse','1','running','',30);""")
        db.close()
        l = Library(home)
        self.addCleanup(l.db.close)
        l.recover()
        self.assertEqual(
            tuple(l.rows("select status,checkpoint,priority from jobs")[0]),
            ("pending", 30, 0),
        )
        self.assertEqual(len(list((home / "data").glob("pre-v2*.db"))), 1)

    def test_queue(self):
        l = self.l
        for i in ("a", "b"):
            l.enqueue(i, "analyse", i)
        l.prioritise("b")

        def stop(i):
            l.cancel(i)
            l.checkpoint(i)

        l.step({"analyse": stop})
        self.assertEqual(
            l.rows("select status from jobs where id='b'")[0][0], "cancelled"
        )

        def fail(i):
            raise TimeoutError("timeout")

        for _ in range(4):
            self.assertTrue(l.step({"analyse": fail}))
            self.assertFalse(l.step({"analyse": fail}))
            l.change("update jobs set ready=0")
        self.assertEqual(l.rows("select status from jobs where id='a'")[0][0], "failed")
        self.assertTrue(l.retry("a"))
        self.assertTrue(l.rows("select 1 from job_history where status='failed'"))

    def test_space(self):
        from unittest.mock import patch, Mock

        self.l.enqueue("j", "import", 1)
        with patch("studio_core.shutil.disk_usage", return_value=Mock(free=0)):
            self.assertFalse(self.l.step({}))
        self.assertEqual(self.l.rows("select status from jobs")[0][0], "pending")

    def test_package(self):
        folder = self.l.home
        cover = folder / "cover.jpg"
        video = folder / "video.mp4"
        for x in (cover, video):
            x.write_bytes(b"fixture")
        qc = dict(sha256=digest(video), files={cover.name: digest(cover)})
        pkg = PublishedPackage(str(video), ["TikTok"], {}, qc)
        self.l.put("p", "a", pkg)
        atomic(folder / "package.json", dump(asdict(pkg)))
        cover.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            self.l.approve("p")
        cover.write_bytes(b"fixture")
        atomic(folder / "package.json", "{}")
        with self.assertRaises(ValueError):
            self.l.approve("p")
        self.assertFalse(self.l.rows("select 1 from items where approved=1"))

    def test_compare_library(self):
        from studio_bench import creator_results

        db = self.l.home / "data/library.db"
        self.l.enqueue("a", "analyse", "a")
        with self.assertRaises(ValueError):
            creator_results(db, "a")
        self.l.step({"analyse": lambda _: None})
        self.assertEqual(creator_results(db, "a")["events"], [])

    def test_probe_disconnect(self):
        from unittest.mock import patch
        import studio_validate as v

        with patch.object(v, "saved_password", return_value=""), patch.object(
            v, "ObsWebSocket"
        ) as ws:
            ws.return_value.connect.side_effect = ConnectionError()
            with self.assertRaises(ConnectionError):
                v.inspect_obs()
            ws.return_value.close.assert_called_once()

    def test_render_failure(self):
        from unittest.mock import Mock, patch

        l = self.l
        path = l.home / "original.mp4"
        path.write_bytes(b"fixture")
        asset = digest(path)
        l.put(asset, asset, MediaAsset(str(path), 2, 720, 1280, 1))
        l.put("key", asset, EditProject("test", "", "9:16"))
        arg = dict(project="key", target=str(l.home / "exports"))
        l.enqueue("key", "render", arg)
        renderer = Mock()

        def fail(project, tmp):
            tmp.write_bytes(b"partial")
            raise RuntimeError("encoder")

        renderer.return_value.render.side_effect = fail
        with patch.object(Project, "load", return_value=Mock(cuts=[Mock(start=0)])):
            l.step(Pipeline(l, engines=Engines(renderer=renderer)).handlers)
        self.assertEqual(l.rows("select error from jobs")[0][0], "encoder")
        self.assertFalse(list((l.home / "exports").glob("*.mp4")))
        self.assertEqual(digest(path), asset)
        self.assertFalse(l.rows("select 1 from items where type='PublishedPackage'"))

    def test_boot_simulated(self):
        from studio_validate import boot_test

        folder = self.l.home / "sandbox"
        boot_test(folder, "before", 100)
        with self.assertRaises(FileExistsError):
            boot_test(folder, "before", 100)
        with self.assertRaises(ValueError):
            boot_test(folder, "after", 100)
        self.assertIn("retomado", boot_test(folder, "after", 200))

    def test_profile_resume(self):
        l = self.l
        l.configure(
            "IA",
            dict(
                self.c, allow_cloud_text=True, cloud_text_url="https://example.invalid"
            ),
        )
        profile = l.profile("x")
        l.configure("IA", dict(self.c, interval=2))
        l.configure("Content DNA", dict(l.settings()["Content DNA"], brand="New"))
        self.assertEqual(profile, l.profile("x"))
        self.assertNotEqual(profile, l.profile("y"))
        self.assertNotIn("example.invalid", dump(profile))
        self.assertFalse(profile["IA"]["allow_cloud_text"])

    def test_trial(self):
        from studio_trial import prepare, analyse, evaluate
        from test_studio_media import fixture

        root = self.l.home
        src = fixture(root)
        folder = root / "trial"
        prepare(src, folder)
        with self.assertRaises(FileExistsError):
            prepare(src, folder)
        report = analyse(src, folder)
        self.assertEqual(len(report["exports"]), 1)
        self.assertEqual(analyse(src, folder)["exports"], report["exports"])
        with self.assertRaises(ValueError):
            evaluate(folder)
        path = folder / "marcas.csv"
        header = path.read_text("utf-8-sig")
        path.write_text(header + "00:03,0;double_kill;0\n00:05;victory;1\n", "utf8")
        scores = evaluate(folder)
        self.assertEqual(scores["events"]["victory"]["tp"], 1)
        self.assertEqual(scores["events"]["double_kill"]["fp"], 0)
        self.assertEqual(scores["events_raw"]["double_kill"]["fp"], 1)
        self.assertEqual(scores["highlights"]["tp"], 1)
        path.write_text(header + "00:70;action;0\n", "utf8")
        with self.assertRaises(ValueError):
            evaluate(folder)

    def test_vision_guard(self):
        from studio_ai import visual_review
        from unittest.mock import patch

        event = asdict(
            CombatEvent(
                1, "victory", "{}", "vision", 0.55, review=visual_review("victory")
            )
        )
        self.assertFalse(direct([event], 10, 15, 1))
        event["review"] = "accepted"
        self.assertTrue(direct([event], 10, 15, 1))
        self.assertEqual(visual_review("funny"), "pending")
        with patch("studio_ai.httpx.Client") as m:
            client = m.return_value.__enter__.return_value
            entry = dict(name="model", digest="id", remote_host="remote")
            client.get.return_value.raise_for_status.return_value.json.return_value = (
                dict(models=[entry])
            )
            ai = Providers(self.c)
            with self.assertRaises(ValueError):
                ai.ask("model", "x", b"data")
            client.post.assert_not_called()
            del entry["remote_host"]
            ai.ask("model", "x", b"data")
            self.assertEqual(ai.versions["model"], "id")

    def test_assisted(self):
        from unittest.mock import patch
        from studio_trial import guided
        from test_studio_media import fixture

        root = self.l.home
        src = fixture(root)
        csv = root / "test.csv"
        csv.write_text("tempo;tipo;destaque\n00:05;victory;1\n", "utf8")
        with patch(
            "tkinter.filedialog.askopenfilename", side_effect=[str(src), str(csv)]
        ), patch("tkinter.messagebox.askokcancel", return_value=True), patch(
            "tkinter.messagebox.showinfo"
        ), patch(
            "os.startfile"
        ) as open_file, patch(
            "studio_trial.analyse", return_value=dict(candidates=1, exports=[1, 2])
        ), patch(
            "studio_trial.evaluate",
            return_value=dict(highlights=dict(tp=1, fn=0, fp=0)),
        ):
            guided(root / "trials")
            html = open_file.call_args_list[0].args[0].read_text("utf8")
            self.assertIn('value="victory"', html)
            self.assertNotIn("__EVENTS__", html)

    def test_opponent_and_partial_scoreboard(self):
        from studio_ai import signals
        for text in ["ENEMY\nVICTORY","VITÓRIA INIMIGA","KILLS\nE/D RATIO\nVICTORY\nDAMAGE\nCONTRACTS","VICTORY 11 KILLS WINSTREAKS"]:
            self.assertNotIn("victory",signals(Observation(0,text,0,0,50)))
        for text in ["WARZONE WIN 10 KILLS DAMAGE E/D RATIO","VICTORY","VITÓRIA"]:
            self.assertIn("victory",signals(Observation(0,text,0,0,50)))
