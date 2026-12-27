"""Read-only evaluation of any run of the reference video, including Phase 2."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.app.analysis.validation import evaluate_analysis


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analysis-id',required=True)
    parser.add_argument('--tolerance',type=float,default=5)
    parser.add_argument('--reviews',type=Path)
    args=parser.parse_args()
    root=ROOT/'data'
    with sqlite3.connect((root/'jobs.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        row=db.execute('SELECT * FROM analyses WHERE id=?',(args.analysis_id,)).fetchone()
        if row is None: raise ValueError('Análise não encontrada.')
        analysis=dict(row)
        job=dict(db.execute('SELECT * FROM jobs WHERE id=?',(analysis['job_id'],)).fetchone())
        analysis['summary']=json.loads(analysis['summary'])
        analysis['candidates']=[dict(r) for r in db.execute('SELECT * FROM candidates WHERE analysis_id=? ORDER BY start,id',(args.analysis_id,))]
    for candidate in analysis['candidates']: candidate['evidence']=json.loads(candidate['evidence'])
    engine=SimpleNamespace(store=SimpleNamespace(root=root,uploads=root/'uploads',get=lambda _:job))
    reviews=json.loads(args.reviews.read_text(encoding='utf-8')) if args.reviews else None
    result=evaluate_analysis(engine,analysis,args.tolerance,reviews)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
