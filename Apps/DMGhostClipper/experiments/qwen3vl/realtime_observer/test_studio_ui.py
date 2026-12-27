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
