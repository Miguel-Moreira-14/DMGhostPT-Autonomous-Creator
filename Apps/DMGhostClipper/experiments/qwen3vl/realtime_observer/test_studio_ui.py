import unittest, tempfile
from creator import App, NAV, Editor, Path


class Interface(unittest.TestCase):
    def test_navigation(self):
        import gc

        if gc.isenabled():
            self.addCleanup(gc.enable)
            gc.disable()
        self.addCleanup(gc.collect)
        with tempfile.TemporaryDirectory() as d:
            app = App(Path(d), live=False)
            app.withdraw()
            try:
                for page in NAV:
                    app.show(page)
                    app.update_idletasks()
                    app.refresh()
                    if page in ("Content DNA", "IA", "Configurações"):
                        app.save()
                editor = Editor(app)
                editor.withdraw()
                app.update_idletasks()
                self.assertTrue(editor.close())
            finally:
                app.close()

    def test_collection_on_ui_thread(self):
        import gc, threading

        prior = gc.isenabled()
        finalized = []

        class WidgetCycle:
            def __del__(self):
                finalized.append(threading.get_ident())

        with tempfile.TemporaryDirectory() as d:
            app = App(Path(d), live=False)
            app.withdraw()
            try:
                cycle = WidgetCycle()
                cycle.link = cycle
                del cycle

                def allocate():
                    junk = [[] for i in range(50000)]

                worker = threading.Thread(target=allocate)
                worker.start()
                worker.join()
                self.assertEqual(finalized, [])
                app.show("Dashboard")
                self.assertEqual(finalized, [threading.get_ident()])
            finally:
                app.close()
        self.assertEqual(gc.isenabled(), prior)

class LivePanel(unittest.TestCase):
    def test_match_states(self):
        from studio_ui import match_display
        from studio_capture import Capture
        from unittest.mock import Mock
        cap=Capture(Mock())
        cap.plan="HUD horizontal ativo"
        state=cap.dashboard_state()
        def title(**changes):
            return match_display(dict(state,**changes),100, state["updated"])[0]
        self.assertEqual(title(),"À espera de jogo")
        self.assertEqual(title(signal=False),"Sem sinal da Elgato")
        self.assertEqual(title(start=98),"Jogo iniciado")
        self.assertEqual(title(start=60),"Jogo em curso")
        self.assertEqual(title(start=60,checking=True),"A confirmar o fim")
        self.assertEqual(title(start=60,due=state["updated"]+5),"Momento detetado")
        self.assertEqual(title(start=60,end=99),"Fim de jogo")
        self.assertEqual(title(start=60,end=65),"À espera de jogo")
        self.assertEqual(title(start=60,fault=True),"Deteção em pausa")

    def test_verified_only(self):
        from studio_capture import Capture
        from unittest.mock import Mock
        cap=Capture(Mock())
        cap.awaiting_files["abc"]=1
        cap.lib.rows.return_value=[("accepted",)]
        cap.check_replays()
        self.assertFalse(cap.activity)
        cap.lib.rows.return_value=[("verified",)]
        cap.check_replays()
        cap.check_replays()
        self.assertEqual([x[1] for x in cap.activity],["Backtrack guardado"])
        cap.awaiting_files["xyz"]=2
        cap.lib.rows.return_value=[("expired",)]
        cap.check_replays()
        self.assertEqual(cap.activity[0][1],"Ficheiro por confirmar")
