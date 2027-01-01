"""Director behaviour on constructed evidence only."""
from pathlib import Path
from unittest import TestCase
import json
import tempfile

from studio_director import plan, timeline
from studio_core import HighlightCandidate
from director_trial import cache


def hit(n,t):
    return dict(kind="elimination",at=t,source="HUD ordinal",confidence=.94,
                evidence=json.dumps(dict(ordinal=n,readings=[[t,dict(ordinal=n)],
                                                           [t+.1,dict(ordinal=n)]])))


def decide(events, *, duration=160, words=(), obs=(), mic=None, **options):
    return plan(duration,obs,events,words,[.01]*int(duration*10),
                mic or [.02]*int(duration*10),**options)


class DirectorTests(TestCase):
    def test_not_every_signal_is_a_kill(self):
        fake=dict(hit(1,10),source="model")
        weak=dict(hit(2,20),evidence='{"ordinal":2}')
        rows=decide([fake,weak,dict(hit(3,30),review="rejected"),hit(4,40)],
                    obs=[dict(at=40,text="SPECTATING")])
        self.assertFalse(any(c.selected for c in rows))
        self.assertTrue(all(c.rejected for c in rows))

    def test_merge_and_deduplicate(self):
        rows=decide([hit(1,10),hit(1,10.2),hit(2,12),
                     dict(kind="double_kill",at=16,source="OCR")])
        active=[c for c in rows if c.selected]
        self.assertEqual(len(active),1)
        self.assertEqual(active[0].context["ordinals"],[1,2])
        self.assertGreater(active[0].end,16)
        self.assertTrue(any(c.rejected=="Ordinal repetido" for c in rows))

    def test_burst_and_award(self):
        s=[.001]*300
        s[40:45]=[.1]*5
        e=dict(hit(1,10),award_until=20)
        result=plan(30,[],[e,hit(2,11)],[],s,[])[0]
        self.assertLessEqual(result.start,4)
        self.assertGreaterEqual(result.end,19.9)

    def test_never_trim_a_transcribed_phrase(self):
        words=[[6,7,"Como",2],[7,7.8,"assim?",2],[12,14,"Stop",3],[13,15,"Não",2]]
        rows=decide([hit(1,10)],words=words)
        project=timeline("source.mp4",rows,words)
        self.assertEqual(len(project.cuts),1)
        self.assertEqual(len(project.cuts[0].captions),4)
        self.assertLessEqual(project.cuts[0].start,6)
        self.assertGreaterEqual(project.cuts[0].end,15)

    def test_both_ends_and_no_fill(self):
        selected=[c for c in decide([hit(1,.2),hit(2,29.8)],duration=30,seconds=15) if c.selected]
        self.assertEqual(len(selected),2)
        self.assertEqual((selected[0].start,selected[1].end),(0,30))
        self.assertLess(sum(c.end-c.start for c in selected),15)

    def test_no_arbitrary_count_limit(self):
        events=[hit(i+1,10+i*14) for i in range(10)]
        self.assertEqual(sum(c.selected for c in decide(events)),10)
        for seconds in (15,30,60,90):
            selected=[c for c in decide(events,seconds=seconds) if c.selected]
            self.assertLessEqual(sum(c.end-c.start for c in selected),seconds+.001)
            self.assertTrue(all(a.end<b.start for a,b in zip(selected,selected[1:])))

    def test_summary_ranks_late_double_above_early_single(self):
        rows=decide([hit(1,10),hit(2,56),hit(3,58)],seconds=9)
        self.assertEqual([x.context["ordinals"] for x in rows if x.selected],[[2,3]])

    def test_reaction_needs_microphone_and_speech(self):
        words=[[7,8,"Como assim?",3]]
        self.assertFalse(decide([],words=words))
        words[0][3]=2
        self.assertFalse(decide([],words=words,mic=[0]*100)[0].selected)
        self.assertEqual(decide([],words=words)[0].kind,"unexpected")
        self.assertFalse(decide([]))

    def test_wipe_is_not_personal_kill(self):
        obs=[dict(at=t,text="SQUAD WIPED") for t in (8,9)]
        self.assertFalse(decide([],obs=obs[:1])[0].selected)
        self.assertEqual(decide([],obs=obs)[0].kind,"squad_wipe")

    def test_victory_kept_once(self):
        end=HighlightCandidate(130,140,1000,"fim",[dict(at=135,kind="victory",source="HUD final")])
        rows=decide([hit(1,132)],finale=end)
        selected=[x for x in rows if x.selected]
        self.assertEqual(len(selected),1)
        self.assertGreaterEqual(selected[0].end,140)

    def test_vision_cannot_award_victory(self):
        end=HighlightCandidate(130,140,1000,"fim",[dict(at=135,kind="victory",source="vision")])
        self.assertFalse(decide([],finale=end))

    def test_spoken_challenge_and_empty_budget(self):
        c=decide([],words=[[3,4,"hahaha",2]])[0]
        self.assertEqual(c.kind,"funny")
        self.assertTrue(c.selected)
        rows=decide([hit(1,6)],words=[[1,23,"uma frase longa",2]],seconds=15)
        self.assertFalse(rows[0].selected)
        self.assertTrue(rows[0].rejected)

    def test_four_cards_one_quad(self):
        markers=[hit(i+1,20+i) for i in range(4)]
        markers.append(dict(at=26,kind="quad_kill",source="OCR"))
        active=[c for c in decide(markers) if c.selected]
        self.assertEqual(len(active),1)
        self.assertIn("quad_kill",active[0].reason)

    def test_checkpoint_resume(self):
        with tempfile.TemporaryDirectory() as d:
            first,second=[Path(d)/f"{n}.json" for n in (1,2)]
            cache(first,"a",lambda:[1])
            with self.assertRaises(InterruptedError):
                cache(second,"b",lambda:(_ for _ in ()).throw(InterruptedError()))
            self.assertFalse(second.exists())
            self.assertEqual(cache(first,"a",lambda:self.fail("repeated")),[1])
            self.assertEqual(cache(second,"b",lambda:[2]),[2])
            with self.assertRaises(ValueError):
                cache(first,"other",lambda:[1])
