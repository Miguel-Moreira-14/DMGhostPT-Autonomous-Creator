import unittest
from studio_hud import kill_summary,recorded_cards
from studio_editorial import combat_cuts
from studio_core import HighlightCandidate
from studio_pipeline import slice_words
from clip_render import caption_words


class CombatTests(unittest.TestCase):
    def cards(self,delay=4):
        observations=[dict(at=t,text=f"{n}TH KILL") for n,t in
                      [(4,10),(4,11),(6,10+delay),(6,11+delay)]]
        return list(recorded_cards(observations))

    def test_burst_without_fake_timestamp(self):
        cards=self.cards()
        self.assertEqual(len(cards),2)
        self.assertEqual(kill_summary(cards),dict(direct=[4,6],inferred=[5],total=3))
        self.assertEqual(kill_summary(self.cards(12))["inferred"],[])
        cards[1]["review"]="rejected"
        self.assertEqual(kill_summary(cards)["inferred"],[])

    def test_no_kill_no_cut(self):
        fake=HighlightCandidate(6,16,1000,"",[dict(at=9,kind="triple_kill")])
        self.assertFalse(combat_cuts([fake],[]))
        real=HighlightCandidate(4,16,30,"",self.cards())
        self.assertFalse(combat_cuts([real],[dict(at=10,text="WARM UP")]))
        cut=combat_cuts([real],[])[0]
        self.assertEqual((cut.start,cut.end),(3.5,15.6))

    def test_long_burst_lead_respects_match_start(self):
        from types import SimpleNamespace
        pick=HighlightCandidate(7,16,30,"",self.cards())
        cut=combat_cuts([pick],[])[0]
        self.assertEqual((cut.start,cut.end),(5,15.6))
        match=SimpleNamespace(start=6,end=19)
        self.assertEqual(combat_cuts([pick],[],[match])[0].start,6)

    def test_spectator(self):
        self.assertFalse(list(recorded_cards([dict(at=t,text="SPECTATING 4TH KILL") for t in (1,2)])))

    def test_caption_boundaries(self):
        self.assertEqual(slice_words([[0,1,"antes"],[2,2.4,"sim"],[4,5,"fim"]],2,4),[[2,2.4,"sim"]])

    def test_draft_and_silence(self):
        row=dict(start=0,end=1,avg_logprob=-1.1,no_speech_prob=.2,words=[dict(text="Olá")])
        self.assertEqual(caption_words([row],True),(row["words"],True))
        self.assertEqual(caption_words([dict(row,no_speech_prob=.8)],True),([],False))
        self.assertFalse(caption_words([dict(row,words=row["words"]*9)],True)[0])
