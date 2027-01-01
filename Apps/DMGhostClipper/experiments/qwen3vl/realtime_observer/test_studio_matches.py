import tempfile,unittest,os
from pathlib import Path
from studio_core import Library, MediaAsset, HighlightCandidate
from studio_matches import MatchWatch,ended,resolve,manual,decide
from test_match_lifecycle import IDLE_MENU, HELICOPTER_DEPLOYMENT
from studio_editorial import montage_order
from clip_render import Project,Cut,fx
from unittest.mock import patch,MagicMock


class MatchTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lib=Library(self.root)
        self.addCleanup(lambda:self.lib.db.close())

    def test_expiry_waits_for_backtrack_import(self):
        from studio_capture import expire_requests
        for token in ("DMG-first","DMG-second"):
            self.lib.change("insert into requests values(?,1,'accepted',NULL)",token)
        self.lib.enqueue("job","import",["DMG-first.mp4",1,2,None])
        expire_requests(self.lib,400)
        self.assertEqual(dict(self.lib.rows("select token,status from requests")),
                         {"DMG-first":"accepted","DMG-second":"expired"})

    def test_results_with_network_overlay(self):
        w=MatchWatch()
        w.start=2
        w.detector.in_match=True
        stats="PACKET LOSS 20 KILLS 10.50 E/D RATIO DAMAGE CONTRACTS WINSTREAKS"
        for t in (10,11):
            self.assertIsNone(w.observe("SPECTATING "+stats,t))
        self.assertIsNone(w.observe(stats,12))
        self.assertEqual(w.observe(stats,13),("ended",2))
        self.assertIsNone(w.observe(stats,14))

    def test_requeue_never_restarts_on_packet_overlay(self):
        w=MatchWatch()
        w.start=2
        w.detector.in_match=True
        for t in [10,11]:
            w.observe("MATCH SUMMARY 11TH PLACE SCOREBOARD",t)
        self.assertFalse(w.detector.in_match)
        for t in range(12,35):
            self.assertIsNone(w.observe("PING 12 MS PACKET LOSS 0%",t))
        self.assertTrue(any(w.observe("DEPLOYING",t) for t in range(35,40)))

    def test_stop_resets_match_once(self):
        from studio_capture import Capture
        cap=Capture(self.lib)
        cap.watch.start=10
        cap.watch.detector.in_match=True
        cap.recording_stopped()
        cap.recording_stopped()
        self.assertFalse(cap.watch.detector.in_match)
        self.assertIsNotNone(cap.dashboard_state()["end"])
        self.assertEqual(len(self.lib.rows("select * from montages")),1)
        for t in (21,22,23):
            cap.watch.observe(HELICOPTER_DEPLOYMENT,t)
        self.assertEqual(cap.watch.start,23)

    def test_victory_progression(self):
        w=MatchWatch()
        w.start=2
        w.detector.in_match=True
        for t in (3,4):
            self.assertIsNone(w.observe("WEAPON LEVEL NEXT UNLOCK",t))
        screen="LEVEL WEAPON DISMISS NEXT UNLOCK PRESTIGE MASTER SKIP CONNECTING"
        self.assertIsNone(w.observe(screen,5))
        self.assertEqual(w.observe(screen,6),("ended",2))

    def test_requeue_needs_lobby_and_aar(self):
        w=MatchWatch()
        w.start=2
        w.detector.in_match=True
        base="WARZONE DAILY CHALLENGES COMPLETE SEARCHING FOR A MATCH CANCEL"
        for t in (3,4):
            self.assertIsNone(w.observe(base,t))
        self.assertIsNone(w.observe(base,5,"OPEN AAR SUMMARY"))
        self.assertEqual(w.observe(base,6,"OPEN AAR SUMMARY"),("ended",2))
        self.assertIsNone(w.observe(base,7,"OPEN AAR SUMMARY"))

    def media(self,key):
        f=self.root/(key+".mp4")
        f.touch()
        t=f.stat().st_ctime
        os.utime(f,(t+60,t+60))
        self.lib.put(key,key,MediaAsset(str(f),60,1080,1920,3))
        return t

    def test_confirm(self):
        watch=MatchWatch()
        events=[watch.observe(s,i) for i,s in enumerate([HELICOPTER_DEPLOYMENT]*4+[IDLE_MENU]*4)]
        self.assertEqual([x[0] for x in events if x],["started","ended"])
        t=self.media("a")
        for _ in range(2):ended(self.lib,t,t+60)
        resolve(self.lib,t+70)
        rows=self.lib.rows("select * from montages")
        self.assertEqual(len(rows),1)
        key=rows[0]["id"]
        self.lib.db.close()
        self.lib=Library(self.root)
        self.assertEqual(self.lib.rows("select state from montages")[0][0],"pending")
        decide(self.lib,key,"later")
        self.assertEqual(manual(self.lib,"a")["state"],"later")
        self.assertFalse(self.lib.rows("select * from jobs"))
        self.assertTrue(decide(self.lib,key,"queued",30))
        self.assertFalse(decide(self.lib,key,"queued"))
        self.assertEqual(len(self.lib.rows("select * from jobs")),1)
        self.lib.change("update jobs set status='running',checkpoint=17")
        self.lib.recover()
        self.assertEqual(tuple(self.lib.rows("select status,checkpoint from jobs")[0]),("pending",17))

    def test_ambiguous(self):
        import time
        t=time.time()
        ended(self.lib,t,t+60)
        resolve(self.lib,t+61)
        self.assertEqual(self.lib.rows("select state from montages")[0][0],"waiting")
        self.media("a")
        self.media("b")
        resolve(self.lib,t+80)
        self.assertEqual(self.lib.rows("select state from montages")[0][0],"review")

    def test_no(self):
        self.media("b")
        decide(self.lib,manual(self.lib,"b")["id"],"declined")
        self.assertFalse(self.lib.rows("select * from jobs"))

    def test_order_and_words(self):
        picks=[HighlightCandidate(t,t+10,score,"test",[dict(kind="action")])
               for t,score in [(20,85),(2,78),(5,30),(50,20)]]
        self.assertEqual([p.start for p in montage_order(picks,20)],[2,20,50])
        self.assertEqual(montage_order(picks,20)[0].end,15)
        p=Project([Cut("x",12,2),Cut("x",30,20,style="Realce",captions=[[21,21.5,"Olá"]])])
        self.assertIn("00:00:11,000",p.srt())
        ass=fx.animated(p,"&H0000FFFF",1080,1920)
        self.assertIn(r"\1c&HFFFFFF&\3c&HD32B71&",ass)
        self.assertIn("0:00:11.00,0:00:11.50",ass)

class ConfirmationWindow(unittest.TestCase):
    def test_buttons_and_single_window(self):
        import tkinter as tk
        import studio_ui as ui
        from creator import App
        with tempfile.TemporaryDirectory() as d:
            app=App(Path(d),live=False)
            app.withdraw()
            try:
                app.lib.put("a","a",MediaAsset("sample.mp4",90,1080,1920,3))
                app.lib.change("insert into montages(id,asset,state,started) values('m','a','pending',1)")
                ui.check_montages(app)
                first=app.montage_window
                ui.check_montages(app)
                self.assertIs(first,app.montage_window)
                def click(title):
                    for bar in app.montage_window.winfo_children():
                        for button in bar.winfo_children():
                            if isinstance(button,tk.Button) and button.cget("text")==title:
                                button.invoke()
                                return
                    self.fail(title)
                click("MAIS TARDE")
                self.assertEqual(manual(app.lib,"a")["state"],"later")
                ui.montage_prompt(app,manual(app.lib,"a"))
                click("NÃO, OBRIGADO")
                self.assertEqual(manual(app.lib,"a")["state"],"declined")
                self.assertFalse(app.lib.rows("select * from jobs"))
                ui.montage_prompt(app,manual(app.lib,"a"))
                click("CRIAR EDIÇÃO")
                self.assertEqual(app.page,"Fila de processamento")
                self.assertEqual(len(app.lib.rows("select * from jobs")),1)
            finally:
                app.close()

class HomeScreenRegression(unittest.TestCase):
    def test_december_29_partial_ocr(self):
        from studio_matches import menu_context
        watch=MatchWatch()
        watch.detector.force_start()
        watch.start=10
        a="WARZONE PAILY.CHALLENGES e MATC Invite Player ONLINE PLAYER LIST"
        b="Complete Daily Challenges IrwitePlayer ONLINE View All Friends"
        roi="MAP ROTATION 6:43 e FIND A MATC SQUAD FILL OPEN AAR SUMMARY"
        self.assertTrue(menu_context(a) and menu_context(b))
        self.assertIsNone(watch.observe(a,100,roi))
        self.assertEqual(watch.observe(b,101,roi),("ended",10))
        self.assertIsNone(watch.observe(a,102,roi))

    def test_cancel_search_and_isolated_hits_do_not_end(self):
        watch=MatchWatch()
        watch.detector.force_start()
        for index,text in enumerate(["CANCEL","LAUNCHING","SEARCHING FOR A MATCH","KILLCAM",
                                     "SPECTATING","PACKET LOSS","SELECT CLASS","MATCH START"]):
            self.assertIsNone(watch.observe(IDLE_MENU,index*2,"FIND A MATCH"))
            self.assertIsNone(watch.observe(IDLE_MENU+text,index*2+1,"FIND A MATCH"))
        self.assertTrue(watch.detector.in_match)
        for t in (30,31):
            self.assertIsNone(watch.observe("WARZONE",t,"FIND A MATC"))

    def test_wait_for_long_import(self):
        with tempfile.TemporaryDirectory() as d:
            lib=Library(Path(d))
            try:
                ended(lib,1,100)
                lib.enqueue("original","import",[])
                resolve(lib,250)
                self.assertEqual(lib.rows("select state from montages")[0][0],"waiting")
                lib.change("update jobs set status='done'")
                resolve(lib,251)
                self.assertEqual(lib.rows("select state from montages")[0][0],"review")
            finally:
                lib.db.close()
