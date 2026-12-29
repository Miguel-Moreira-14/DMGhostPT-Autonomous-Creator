import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from studio_hud import Tracker, eligible, persist_queue
from studio_ai import review_json, deduplicate
from studio_core import Library, HighlightCandidate
from studio_capture import Capture


class HudTests(unittest.TestCase):
    def test_down_and_gap(self):
        tracker = Tracker()
        for i in range(2):
            self.assertIsNone(tracker.observe(i,dict(raw="ENEMY DOWNED")))
        for t,n in [(3,2),(5,4)]:
            r = dict(ordinal=n,raw=f"{n}TH KILL",counter=n)
            self.assertTrue(tracker.observe(t,r))
            self.assertIsNone(tracker.observe(t+.1,r))
        self.assertEqual(tracker.confirmed[-1]["gap"],[3])
        self.assertEqual(len(tracker.confirmed),2)

    def test_single_bad_read(self):
        tracker=Tracker()
        self.assertIsNone(tracker.observe(0,dict(raw="16TH",ordinal=16)))
        self.assertIsNone(tracker.observe(1,dict(raw="313TH KILL",ordinal=313)))

    def test_feed_and_banner(self):
        a=dict(source="HUD ordinal",kind="elimination",at=2)
        b=dict(a,at=3)
        feed=dict(a,source="OCR",kind="enemy_killed")
        self.assertEqual(deduplicate([feed,a,b]),[a,b])
        self.assertEqual(eligible([a,b],[dict(at=2,text="KILLCAM")]),[b])

    def test_review_schema(self):
        ai=Mock()
        ai.ask.side_effect=[TimeoutError(),json.dumps(dict(category="victory",score=1))]
        with self.assertRaises(ValueError):
            review_json(ai,"m","",b"x",[1])
        self.assertEqual(ai.ask.call_count,2)
        ai.ask.side_effect=['{"category":"funny","score":true}','{"category":"funny","score":0.8}']
        self.assertEqual(review_json(ai,"m","",b"x",[])["score"],0.8)

    def test_queue_restart(self):
        with tempfile.TemporaryDirectory() as d:
            lib=Library(Path(d))
            picks=[HighlightCandidate(t,t+1,90-t,"teste",[]) for t in (1,3)]
            self.assertEqual(persist_queue(lib,"asset",picks,{"limit":1},{}),picks[:1])
            lib.db.close()
            lib=Library(Path(d))
            self.assertEqual(lib.get("asset:rank:1")["status"],"pending")
            lib.db.close()

    def test_expired_and_unavailable(self):
        cap=Capture(Mock())
        cap.lib.settings.return_value={"IA":{"multimodal":"","vision":""}}
        cap.backtrack=Mock(side_effect=ValueError("offline"))
        cap.log_candidate=Mock()
        cap.pending=[dict(id=str(n),start=n,due=20,buffer=30) for n in (1,19)]
        cap.flush_pending({},32)
        cap.backtrack.assert_called_once()
        self.assertEqual(cap.log_candidate.call_args_list[0].args[0]["status"],"perdido por buffer")
        self.assertIn("indisponível",cap.log_candidate.call_args_list[1].args[0]["status"])

    def test_vertical_only(self):
        with self.assertRaises(ValueError):
            Capture.ensure_vertical(dict(canvas=[1920,1080]))

    def test_count_requires_supported_jump(self):
        from studio_hud import kill_summary
        events=[dict(at=t,kind="elimination",source="HUD ordinal",evidence=json.dumps(
            dict(ordinal=n,counter_match=True,gap=g))) for t,n,g in [(1,2,[]),(5,4,[3])]]
        self.assertEqual(kill_summary(events)["inferred"],[])
        events.append(dict(at=8,kind="double_kill"))
        self.assertEqual(kill_summary(events)["inferred"],[3])
        events[-1]["review"]="rejected"
        self.assertEqual(kill_summary(events)["inferred"],[])

    def test_stalled_render(self):
        cap=Capture(Mock())
        cap.render_count=55
        cap.render_time=-100
        cap.obs=Mock()
        cap.obs.request.return_value={"renderTotalFrames":55}
        with self.assertRaisesRegex(ValueError,"sem novos"):
            cap.snapshot(dict(live_source="X"))
        cap.obs.get_source_screenshot.assert_not_called()
