from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from clip_render import Job, Cut
import clip_highlights as h


class HighlightsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/"profile.sqlite3"
        self.path = Path(tmp.name)/"match.mp4"
        self.path.write_bytes(b"fixture")
        self.data = dict(path=str(self.path),stamp=h.identity(self.path),duration=100,
                         samples=[[10,"elimination",4,"HUD"],[11,"elimination",4,"HUD"],
                                  [40,"double_kill",5,"Qwen"],[90,"headshot",4,"HUD"]])
        self.data["proposal"] = h.plan(self.data,2,{})

    def test_merge_and_rank(self):
        a,b = self.data["proposal"]
        self.assertEqual(a[:2],[4,15])
        self.assertEqual(b[3],"double_kill")
        self.assertEqual(h.plan(self.data,1,{})[0][3],"double_kill")

    def test_relearn(self):
        cuts = [Cut(str(self.path),14,start=7),Cut(str(self.path),94,start=86)]
        votes,_,_ = h.compare(self.data,cuts)
        self.assertFalse(self.db.exists())
        self.assertEqual(votes,[["elimination",True,3,3],["double_kill",False,None,None],["headshot",True,4,4]])
        for _ in range(2):
            h.save_review(self.data,votes,self.db)
        prefs = h.preferences(self.db)
        self.assertEqual(len(prefs["double_kill"]),1)
        self.assertEqual([x[:2] for x in h.plan(self.data,2,prefs)],[[7,14],[86,94]])
        h.save_review(self.data,h.compare(self.data,[])[0],self.db)
        self.assertFalse(h.preferences(self.db)["elimination"][0][0])

    def test_split_is_not_rejection(self):
        cuts = [Cut(str(self.path),9,start=4),Cut(str(self.path),15,start=9)]
        self.assertEqual(h.compare(self.data,cuts)[0][0],["elimination",True,6,4])

    def test_source_change(self):
        import os
        self.path.write_bytes(b"changed")
        os.utime(self.path,ns=(self.path.stat().st_atime_ns,self.data["stamp"][1]))
        with self.assertRaises(ValueError):
            h.compare(self.data,[])

    def test_repeat_veto(self):
        profile = {"double_kill":[(False,None,None)]*3}
        self.assertNotIn("double_kill",[p[3] for p in h.plan(self.data,5,profile)])

    def test_review_vision_contract(self):
        class FakeJob(Job):
            def run(self, args, folder):
                h.Image.new("RGB",(32,32)).save(args[-1])
        cuts = [Cut(str(self.path),15,start=4),Cut(str(self.path),44,start=34),
                Cut(str(self.path),75,start=65)]
        response = dict(highlights=[dict(frame_id="F0002",score=4,category="triple_kill",
                                        reason="test",visible_evidence="test")])
        with patch.object(h,"probe",return_value=(1920,1080,100,0)), \
             patch.object(h.ah,"check_model",return_value="test"), \
             patch.object(h.ah,"ask_qwen",return_value=response) as vision:
            result,_ = h.recheck(FakeJob(),self.data,cuts,lambda msg:None)
            self.assertEqual(vision.call_count,1)
            self.assertEqual(h.compare(result,cuts)[0][-1][0],"triple_kill")

