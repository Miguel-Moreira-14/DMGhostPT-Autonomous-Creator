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
