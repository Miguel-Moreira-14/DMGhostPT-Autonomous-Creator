import unittest
from studio_editorial import editorial
from studio_core import MatchSession


def hit(t, **kwargs):
    return dict(at=t, kind="elimination", source="HUD ordinal", **kwargs)


class EditorialTests(unittest.TestCase):
    def rank(self, events, sound=(), matches=(), **kw):
        return editorial([], events, sound, matches, 120, dict(duration=15, **kw))

    def test_group_and_hold(self):
        events = [hit(22), hit(26), hit(36), hit(46), hit(115)]
        clips = sorted(self.rank(events), key=lambda p:p.start)
        self.assertEqual([len(c.events) for c in clips], [2,2,1])
        self.assertTrue(all(c.end <= n.start for c,n in zip(clips, clips[1:])))
        self.assertTrue(all(c.start <= e["at"] < c.end <= 120 for c in clips for e in c.events))

    def test_no_invented_kills(self):
        self.assertFalse(self.rank([hit(20,review="rejected"),hit(40,review="unconfirmed")]))
        self.assertFalse(self.rank([], [dict(at=5,sound=.99)]))

    def test_audio_tiebreak_and_diversity(self):
        clips = self.rank([hit(20),hit(34),hit(100)], [dict(at=19,sound=.1),dict(at=20,sound=.2)])
        self.assertEqual([p.events[0]["at"] for p in clips], [20,100,34])

    def test_session_and_custom_margins(self):
        clips = self.rank([hit(58),hit(62)], matches=[MatchSession(0,60,True),MatchSession(60,120,True)])
        self.assertEqual(len(clips),2)
        p, = self.rank([hit(30)],event_margins={"elimination":[7,1]})
        self.assertEqual((p.start,p.end),(23,31))

    def test_late_banner(self):
        p, = self.rank([hit(20),dict(at=25,kind="double_kill")])
        self.assertGreaterEqual(p.end,27)


class FinalTests(unittest.TestCase):
    def test_confirmed_victory_reserved(self):
        from studio_editorial import victory_cut, montage_order
        from studio_core import HighlightCandidate
        media=dict(duration=150,width=1080,height=1920)
        events=[dict(kind="victory",at=126)]
        win=victory_cut(media,[],events,15)
        self.assertEqual((win.start,win.end),(120,130))
        fight=HighlightCandidate(96,108,90,"fight",[hit(102)])
        self.assertEqual(montage_order([fight,win],15),[fight,win])
        self.assertIsNone(victory_cut(media,[dict(at=126,text="ENEMY VICTORY")],events,15))
        self.assertIsNone(victory_cut(media,[dict(at=126,text="SQUAD WIPED")],[],15))

    def test_full_montage(self):
        from studio_editorial import montage_order
        from studio_core import HighlightCandidate
        picks=[HighlightCandidate(t,t+8,80,"fight",[hit(t+5)]) for t in range(0,200,10)]
        merged=montage_order(picks[::-1]+[HighlightCandidate(196,206,1000,"win",[dict(kind="victory",at=202)])],90)
        self.assertEqual(len(merged),20)
        self.assertEqual(sum(p.end-p.start for p in merged),168)
        self.assertEqual(len(merged[-1].events),2)

    def test_dark_banner_cannot_confirm(self):
        from unittest.mock import patch
        from studio_editorial import victory_cut
        obs=[dict(at=60,text="SQUAD WIPED"),dict(at=62,text="SCOREBOARD")]
        with patch("subprocess.check_output",return_value=bytes(216*384*3)):
            self.assertIsNone(victory_cut(dict(path="fixture",duration=75,width=1080,height=1920),obs,[],60))

    def test_title_only_on_selected_victory(self):
        from studio_pipeline import victory_title
        from studio_editorial import victory_cut
        from clip_render import Project,Cut
        win=victory_cut(dict(height=1920,width=1080,duration=120),[],[dict(kind="victory",at=80)],60)
        p=Project([Cut("a",10)],"9:16")
        victory_title(p,win)
        self.assertFalse(p.layers)
        p.cuts.append(Cut("a",win.end,win.start))
        victory_title(p,win)
        self.assertEqual(p.layers[0].start,16)
        p.layers[0].validate()
