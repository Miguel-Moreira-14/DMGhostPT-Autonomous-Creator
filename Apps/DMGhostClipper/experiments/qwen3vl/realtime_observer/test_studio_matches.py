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
        self.assertEqual([p.start for p in montage_order(picks,20)],[2,20])
        p=Project([Cut("x",12,2),Cut("x",30,20,style="Realce",captions=[[21,21.5,"Olá"]])])
        self.assertIn("00:00:11,000",p.srt())
        self.assertIn("fscx110",fx.animated(p,"&H0000FFFF",1080,1920))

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
