import pytest
from scripts.evaluate_reference import evaluate


def reference(category='kill', times=(10,)):
    return {'events': [{'id': str(i), 'time_seconds': t, 'category': category}
                       for i,t in enumerate(times)]}


def candidate(category='kill', start=15, end=16):
    return {'id': 'C', 'start': start, 'end': end, 'category': category,
            'evidence': [{'kind': 'vision_model', 'detail': 'ELIMINATED'}]}


def review(ref='0'):
    return {'candidate_id': 'C', 'reference_id': ref, 'verdict': 'confirmed',
            'reviewer': 'test fixture', 'evidence_note': 'Synthetic test evidence, not a real detection'}


def test_boundary_tolerance_and_time_alone_never_confirms():
    result = evaluate(reference(), [candidate()], [], 5)
    assert result['references_with_temporal_candidate'] == 1
    assert result['confirmed_true_positives'] == 0
    assert result['precision_on_adjudicated_candidates'] is None
    assert evaluate(reference(), [candidate()], [], 4.99)['references_with_temporal_candidate'] == 0


@pytest.mark.parametrize('category', ['multi_kill', 'team_wipe'])
def test_special_categories_require_matching_category_and_evidence(category):
    assert evaluate(reference(category), [candidate()], [], reviews=[review()])['confirmed_true_positives'] == 0
    c = candidate(category)
    assert evaluate(reference(category), [c], [], reviews=[review()])['confirmed_true_positives'] == 1
    c['evidence'] = []
    assert evaluate(reference(category), [c], [], reviews=[review()])['confirmed_true_positives'] == 0


def test_long_candidate_cannot_count_twice():
    result = evaluate(reference(times=(10,12)), [candidate(start=8,end=20)], [], reviews=[review('0'),review('1')])
    assert result['confirmed_true_positives'] == 1
    assert result['references_not_confirmed'] == 1


def test_window_envelope_does_not_mean_sample_coverage():
    result = evaluate(reference(times=(10,)), [], [{'start':0,'end':20,'timestamps':[0,20]}], 2)
    assert result['references_with_window_overlap'] == 1
    assert result['references_with_sample_nearby'] == 0


def test_unmatched_candidate_is_not_automatically_false_positive():
    c = candidate(start=100,end=110)
    result = evaluate(reference(), [c], [])
    assert result['confirmed_false_positives'] == 0
    assert result['unadjudicated_candidate_ids'] == ['C']
    r = dict(review(), verdict='false_positive')
    assert evaluate(reference(), [c], [], reviews=[r])['confirmed_false_positives'] == 1


@pytest.mark.parametrize('value', [-1, float('nan'), float('inf')])
def test_invalid_tolerance(value):
    with pytest.raises(ValueError):
        evaluate(reference(), [], [], value)
