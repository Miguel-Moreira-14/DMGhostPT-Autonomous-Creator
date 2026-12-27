"""Read-only independent evaluation including v4 event/group metadata."""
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
    args=parser.parse_args();root=ROOT/'data'
    with sqlite3.connect((root/'jobs.sqlite3').as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        row=db.execute('SELECT * FROM analyses WHERE id=?',(args.analysis_id,)).fetchone()
        if row is None:raise ValueError('Análise desconhecida.')
        analysis=dict(row);analysis['summary']=json.loads(analysis['summary'])
        job=dict(db.execute('SELECT * FROM jobs WHERE id=?',(analysis['job_id'],)).fetchone())
        analysis['candidates']=[dict(r) for r in db.execute('SELECT * FROM candidates WHERE analysis_id=? ORDER BY start,id',(args.analysis_id,))]
        for candidate in analysis['candidates']:
            candidate['evidence']=json.loads(candidate['evidence'])
            if json.loads(analysis['config']).get('engine_version')==4:
                event=db.execute('SELECT payload FROM combat_events_v4 WHERE candidate_id=?',(candidate['id'],)).fetchone()
                if event:candidate['combat_event']=json.loads(event[0])
    engine=SimpleNamespace(store=SimpleNamespace(root=root,uploads=root/'uploads',get=lambda _:job))
    print(json.dumps(evaluate_analysis(engine,analysis,args.tolerance),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
