import unittest, tempfile
from studio_pipeline import *

class Production(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.l=Library(tmp.name)
        self.addCleanup(self.l.db.close)
        self.c=self.l.settings()["IA"]

    def test_roles(self):
        ai=Providers(self.c,vision=lambda *a:"v",language=lambda *a:"l",speech=lambda c:[c],ocr=str)
        self.assertEqual((ai.ask("m","",b"x"),ai.ask("m",""),ai.captions(1),ai.ocr(2)),("v","l",[1],"2"))
        self.assertFalse(ai.c["allow_cloud_text"])

    def test_engines(self):
        for name in Engines.__annotations__:
            p=Pipeline(self.l,engines=Engines(**{name:str}))
            self.assertEqual(getattr(p.engines,name)(42),"42")
            self.assertIs(p.l,self.l)

