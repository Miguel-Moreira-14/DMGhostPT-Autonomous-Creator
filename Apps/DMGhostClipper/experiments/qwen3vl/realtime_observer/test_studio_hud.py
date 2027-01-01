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

    def replay_queue(self, starts, deadlines):
        cap=Capture(Mock())
        cap.lib.settings.return_value={"IA":{"multimodal":"","vision":""}}
        cap.backtrack=Mock(side_effect=["DMG-one","DMG-two"])
        cap.log_candidate=Mock()
        cap.pending=[dict(id=str(n),start=start,at=start+10,due=due,buffer=30)
                     for n,(start,due) in enumerate(zip(starts,deadlines))]
        return cap

    def test_consecutive_kills_share_one_file_but_keep_both_events(self):
        cap=self.replay_queue([0,2],[20,22])
        cap.flush_pending({},20)
        cap.backtrack.assert_not_called()
        cap.flush_pending({},22)
        cap.backtrack.assert_called_once()
        self.assertFalse(cap.pending)
        events=[call.args[0] for call in cap.log_candidate.call_args_list]
        self.assertEqual([(x["id"],x["token"]) for x in events],
                         [("0","DMG-one"),("1","DMG-one")])

    def test_never_delay_if_preroll_or_deadline_at_risk(self):
        for starts,deadlines in [([0,7],[26,28]),([0,5],[20,25])]:
            cap=self.replay_queue(starts,deadlines)
            cap.flush_pending({},deadlines[0])
            cap.backtrack.assert_called_once()
            cap.flush_pending({},deadlines[1])
            self.assertEqual(cap.backtrack.call_count,2)

    def test_flush_at_end_uses_one_replay_without_waiting(self):
        cap=self.replay_queue([0,1,3],[20,20,20])
        cap.flush_pending({},20)
        self.assertEqual(cap.log_candidate.call_count,3)
        cap.backtrack.assert_called_once()

    def test_fight_with_late_badge(self):
        cap=self.replay_queue([0,6,10,23],[24,30,34,47])
        for i,x in enumerate(cap.pending):
            x.update(at=x["start"]+17,kind="elimination" if i<3 else "squad_wipe",
                     hit={"ordinal":19+i} if i<3 else None)
        for t in (24,30,34,47):
            cap.flush_pending({},t)
        cap.backtrack.assert_called_once()
        events=[call.args[0] for call in cap.log_candidate.call_args_list]
        self.assertEqual(len(events),4)
        self.assertTrue(events[-1]["support_only"])
        from studio_editorial import native_moments
        picks=native_moments(dict(path="DMG-one.mp4",duration=30,height=1920,width=1080,
                                  role="backtrack"),events,{})
        self.assertEqual([x["at"] for x in picks[0].events],[13,19,23])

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

    def test_gap_requires_two_frames_and_ignores_spectating(self):
        from studio_hud import recover_gaps, kill_summary, Image
        from unittest.mock import patch
        box=Image.new("L",(160,32))
        box.paste(255,(30,0,50,32))
        def frames(path,start,end):
            if end<=1:
                return
            for t in (3,3.25,4,4.5):
                yield t,box
        def event(n,t):
            return dict(at=t,kind="elimination",source="HUD ordinal",
                        evidence=json.dumps(dict(ordinal=n,counter_match=True,gap=[n-1])))
        anchors=[event(9,1),event(11,6)]
        with patch("studio_hud.gap_frames",frames),patch("studio_hud.read") as reader:
            reader.side_effect=["10TH KILL","11TH KILL"]
            args=({"path":"x","duration":12},anchors,[dict(text="SPECTATING",at=3)],Mock)
            self.assertFalse(recover_gaps(*args))
            reader.side_effect=["10TH KILL","10TH KILL"]
            found=recover_gaps(*args)
            self.assertEqual(kill_summary(anchors+found)["direct"],[9,10,11])
            self.assertTrue(json.loads(found[0]["evidence"])["recovered"])
            from studio_hud import include_recovered
            queue=[dict(candidate=dict(events=anchors+found),status="selected")]
            self.assertEqual(kill_summary(include_recovered(anchors,queue*2))["direct"],[9,10,11])
            anchors.append(dict(kind="double_kill",at=10))
            reader.side_effect=["",""]
            self.assertFalse(recover_gaps(*args))
            self.assertEqual(kill_summary(anchors)["inferred"],[10])
            self.assertGreater(anchors[1]["double_until"],10)

    def test_first_and_last_require_evidence(self):
        from studio_hud import recover_gaps,kill_summary,Image
        from unittest.mock import patch
        box=Image.new("L",(160,32))
        box.paste(255,(30,0,50,32))
        media=dict(path="test",duration=30)
        events=[dict(at=10,kind="elimination",source="HUD ordinal",evidence=json.dumps(dict(ordinal=2)))]
        obs=[dict(at=18,text="ENEMY DOWN"),dict(at=28,text="ELIMINATIONS ASSISTS")]
        def frames(*args):
            yield 6,box
            yield 6.25,box
        with patch("studio_hud.gap_frames",frames),patch("studio_hud.results_frame",return_value=Image.new("RGB",(1080,600))),patch("studio_hud.read") as reader:
            score=["ELIMINATIONS KILLS ASSISTS","Player 1200 4 3 1"]
            reader.side_effect=score*2+["FEARLESS","KILL","1ST KILL","1ST KILL"]
            found=recover_gaps(media,events,obs,Mock)
            self.assertEqual(kill_summary(events+found),dict(direct=[1,2],score=[3],total=3,inferred=[]))
            reader.side_effect=score+["ELIMINATIONS KILLS ASSISTS","Player 1200 5 4 1"]+["",""]
            self.assertFalse(recover_gaps(media,events,obs,Mock))

    def test_stalled_render(self):
        cap=Capture(Mock())
        cap.render_count=55
        cap.render_time=-100
        cap.obs=Mock()
        cap.obs.request.return_value={"renderTotalFrames":55}
        with self.assertRaisesRegex(ValueError,"sem novos"):
            cap.snapshot(dict(live_source="X"))
        cap.obs.get_source_screenshot.assert_not_called()
