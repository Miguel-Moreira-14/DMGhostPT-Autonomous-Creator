"""Offline evaluation only: never imports the engine or writes its database."""
import argparse
import hashlib
import json
import math
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def evaluate(reference, candidates, windows, tolerance=5, reviews=None):
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError('A margem deve ser finita e não negativa.')
    reviews = reviews or []
    refs = reference['events']
    ids = {c['id'] for c in candidates}
    ref_ids = {r['id'] for r in refs}
    confirmed = set()
    false_positive = set()
    for review in reviews:
        if review['candidate_id'] not in ids:
            raise ValueError('Candidato desconhecido na revisão.')
        if not review.get('reviewer') or not review.get('evidence_note'):
            raise ValueError('A revisão exige autor e evidência/motivo.')
        if review['verdict'] == 'confirmed':
            if review.get('reference_id') not in ref_ids:
                raise ValueError('Referência desconhecida.')
            confirmed.add((review['candidate_id'], review['reference_id']))
        elif review['verdict'] == 'false_positive':
            false_positive.add(review['candidate_id'])
        else:
            raise ValueError('Veredicto inválido.')
    if false_positive & {c for c, _ in confirmed}:
        raise ValueError('Revisões contraditórias.')

    def overlaps(start, end, t):
        return start <= t + tolerance and end >= t - tolerance

    rows, edges = [], {}
    for ref in refs:
        t = ref['time_seconds']
        temporal = [c for c in candidates if overlaps(c['start'], c['end'], t)]
        semantic = [c for c in temporal if c['category'] == ref['category']]
        edges[ref['id']] = [c['id'] for c in semantic
                            if (c['id'], ref['id']) in confirmed and c.get('evidence')]
        rows.append({**ref, 'temporal_candidate_ids': [c['id'] for c in temporal],
                     'category_candidate_ids': [c['id'] for c in semantic],
                     'window_indices': [i for i,w in enumerate(windows)
                                        if overlaps(w['start'], w['end'], t)],
                     'sample_times': [s for w in windows for s in w.get('timestamps', [])
                                      if abs(s-t) <= tolerance]})
    # Maximum one-to-one matching: one long candidate cannot count as many kills.
    assignments = {}
    def assign(ref_id, seen):
        for candidate_id in edges[ref_id]:
            if candidate_id in seen:
                continue
            seen.add(candidate_id)
            if candidate_id not in assignments or assign(assignments[candidate_id], seen):
                assignments[candidate_id] = ref_id
                return True
        return False
    for ref in refs:
        assign(ref['id'], set())
    matched = set(assignments.values())
    for row in rows:
        row['confirmed_candidate_id'] = next((c for c,r in assignments.items() if r == row['id']), None)
    tp, fp = len(assignments), len(false_positive)
    return {'tolerance_seconds': tolerance, 'reference_count': len(refs),
            'candidate_count': len(candidates),
            'references_with_window_overlap': sum(bool(r['window_indices']) for r in rows),
            'references_with_sample_nearby': sum(bool(r['sample_times']) for r in rows),
            'references_with_temporal_candidate': sum(bool(r['temporal_candidate_ids']) for r in rows),
            'confirmed_true_positives': tp,
            'references_not_confirmed': len(refs)-len(matched),
            'confirmed_false_positives': fp,
            'unadjudicated_candidate_ids': sorted(ids-set(assignments)-false_positive),
            'confirmed_recall': tp/len(refs) if refs else None,
            'precision_on_adjudicated_candidates': tp/(tp+fp) if tp+fp else None,
            'by_category': {category: {'references': sum(r['category']==category for r in refs),
                                      'confirmed': sum(r['category']==category and r['id'] in matched for r in refs)}
                            for category in sorted({r['category'] for r in refs})},
            'events': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, default=ROOT/'validation/VOD_teste/reference.v1.json')
    parser.add_argument('--database', type=Path, default=ROOT/'data/jobs.sqlite3')
    parser.add_argument('--analysis-id', required=True)
    parser.add_argument('--tolerance', type=float)
    parser.add_argument('--reviews', type=Path)
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text(encoding='utf-8'))
    with sqlite3.connect(args.database.resolve().as_uri()+'?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        analysis = db.execute('SELECT * FROM analyses WHERE id=?', (args.analysis_id,)).fetchone()
        if analysis is None:
            raise ValueError('Análise não encontrada.')
        job = db.execute('SELECT * FROM jobs WHERE id=?', (analysis['job_id'],)).fetchone()
        source = args.database.parent/'uploads'/job['stored_name']
        with source.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != reference['video']['sha256']:
            raise ValueError('O vídeo da análise não corresponde à referência (SHA-256).')
        candidates = [dict(r) for r in db.execute('SELECT * FROM candidates WHERE analysis_id=? ORDER BY start,id', (args.analysis_id,))]
    for candidate in candidates:
        candidate['evidence'] = json.loads(candidate['evidence'])
    summary = json.loads(analysis['summary'])
    reviews = json.loads(args.reviews.read_text(encoding='utf-8')) if args.reviews else []
    report = evaluate(reference, candidates, summary.get('vision_windows', []),
                      reference['default_tolerance_seconds'] if args.tolerance is None else args.tolerance, reviews)
    report.update(analysis_id=args.analysis_id, video_sha256=digest,
                  reference_version=reference['version'],
                  reference_sha256=hashlib.sha256(args.reference.read_bytes()).hexdigest(),
                  candidates_snapshot=candidates,
                  warning='Cobertura temporal não confirma acontecimentos. Falsos positivos exigem revisão explícita; lista não declarada exaustiva.')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
