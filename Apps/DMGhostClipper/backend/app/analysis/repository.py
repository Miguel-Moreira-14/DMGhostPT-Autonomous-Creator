import json
from datetime import datetime, timezone
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat()


class AnalysisRepository:
    def __init__(self, store):
        self.store = store
        with store.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS analyses (
                    id TEXT PRIMARY KEY, job_id TEXT NOT NULL, status TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0, stage TEXT NOT NULL,
                    created_at TEXT NOT NULL, finished_at TEXT, error TEXT,
                    config TEXT NOT NULL, warnings TEXT NOT NULL DEFAULT '[]',
                    summary TEXT NOT NULL DEFAULT '{}');
                CREATE INDEX IF NOT EXISTS analyses_job ON analyses(job_id,created_at);
                CREATE TABLE IF NOT EXISTS candidates (
                    id TEXT PRIMARY KEY, analysis_id TEXT NOT NULL, start REAL NOT NULL,
                    end REAL NOT NULL, category TEXT NOT NULL, reason TEXT NOT NULL,
                    confidence REAL NOT NULL, uncertain INTEGER NOT NULL,
                    method TEXT NOT NULL, evidence TEXT NOT NULL,
                    review TEXT NOT NULL DEFAULT 'pending', preview TEXT,
                    preview_error TEXT);
                CREATE INDEX IF NOT EXISTS candidates_analysis ON candidates(analysis_id);
            ''')

    def recover(self):
        with self.store.connect() as db:
            db.execute("UPDATE analyses SET status='interrupted', stage='Interrompida pelo encerramento do servidor', finished_at=? WHERE status IN ('queued','running')", (now(),))

    def create(self, job_id, config):
        key = uuid4().hex
        with self.store.connect() as db:
            db.execute('INSERT INTO analyses(id,job_id,status,stage,created_at,config) VALUES(?,?,?,?,?,?)',
                       (key, job_id, 'queued', 'A aguardar execução', now(), json.dumps(config)))
        return key

    def update(self, key, **fields):
        allowed = {'status', 'progress', 'stage', 'finished_at', 'error', 'warnings', 'summary'}
        if not fields or not set(fields) <= allowed:
            raise ValueError('Campos de análise inválidos')
        fields = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in fields.items()}
        with self.store.connect() as db:
            db.execute('UPDATE analyses SET ' + ','.join(f'{k}=?' for k in fields) + ' WHERE id=?', (*fields.values(), key))

    def get(self, key):
        with self.store.connect() as db:
            row = db.execute('SELECT * FROM analyses WHERE id=?', (key,)).fetchone()
            if not row:
                return None
            result = dict(row)
            for field in ('config', 'warnings', 'summary'):
                result[field] = json.loads(result[field])
            result['candidates'] = [self.decode_candidate(c) for c in db.execute('SELECT * FROM candidates WHERE analysis_id=? ORDER BY start', (key,))]
            if json.loads(row['config']).get('engine_version') == 4:
                for candidate in result['candidates']:
                    extra=db.execute('SELECT payload FROM combat_events_v4 WHERE candidate_id=?',(candidate['id'],)).fetchone()
                    if extra:
                        candidate['combat_event']=json.loads(extra['payload'])
                        candidate['combat_event']['review']=candidate['review']
                result['events'] = [
                    json.loads(event_row['payload'])
                    for event_row in db.execute(
                        'SELECT payload FROM combat_events_v4 WHERE analysis_id=? ORDER BY rowid',
                        (key,),
                    )
                ]
            return result

    def ensure_v4(self):
        # Explicit additive transaction. No historic rows are updated.
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS observations_v4 (id TEXT NOT NULL, analysis_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(analysis_id,id))')
            db.execute('CREATE TABLE IF NOT EXISTS combat_events_v4 (id TEXT NOT NULL, analysis_id TEXT NOT NULL, candidate_id TEXT, payload TEXT NOT NULL, PRIMARY KEY(analysis_id,id))')
            db.execute('CREATE TABLE IF NOT EXISTS combat_relations_v4 (analysis_id TEXT NOT NULL, parent_id TEXT NOT NULL, child_id TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(analysis_id,parent_id,child_id,kind))')
            db.execute('PRAGMA user_version=4')

    def save_observations(self, analysis_id, observations):
        with self.store.connect() as db:
            db.executemany('INSERT OR IGNORE INTO observations_v4 VALUES(?,?,?)',
                [(o.id,analysis_id,o.model_dump_json()) for o in observations])

    def save_combat_events(self, analysis_id, events):
        """Persist the individual-event/sequence ledger separately from clip candidates."""
        rows = [
            (event.id, analysis_id, None, event.model_dump_json())
            for event in events
        ]
        relations = [
            (analysis_id, event.id, child_id, 'group_child')
            for event in events
            for child_id in event.child_ids
        ]
        with self.store.connect() as db:
            db.executemany(
                'INSERT OR REPLACE INTO combat_events_v4 VALUES(?,?,?,?)',
                rows,
            )
            if relations:
                db.executemany(
                    'INSERT OR IGNORE INTO combat_relations_v4 VALUES(?,?,?,?)',
                    relations,
                )

    def latest(self, job_id):
        with self.store.connect() as db:
            row = db.execute('SELECT id FROM analyses WHERE job_id=? ORDER BY created_at DESC LIMIT 1', (job_id,)).fetchone()
        return self.get(row['id']) if row else None

    @staticmethod
    def decode_candidate(row):
        item = dict(row)
        item['evidence'] = json.loads(item['evidence'])
        item['uncertain'] = bool(item['uncertain'])
        item['preview_available'] = bool(item.pop('preview'))
        return item

    def add(self, analysis_id, candidate):
        key = uuid4().hex
        with self.store.connect() as db:
            db.execute('''INSERT INTO candidates (id,analysis_id,start,end,category,reason,confidence,uncertain,method,evidence)
                          VALUES (?,?,?,?,?,?,?,?,?,?)''',
                       (key, analysis_id, candidate['start'], candidate['end'], candidate['category'],
                        candidate['reason'], candidate['confidence'], int(candidate['uncertain']),
                        candidate['method'], json.dumps(candidate['evidence'], ensure_ascii=False)))
            if 'combat_event' in candidate:
                event=candidate['combat_event']
                db.execute('INSERT OR REPLACE INTO combat_events_v4 VALUES(?,?,?,?)',
                    (event['id'],analysis_id,key,json.dumps(event,ensure_ascii=False)))
                db.executemany('INSERT OR IGNORE INTO combat_relations_v4 VALUES(?,?,?,?)',
                    [(analysis_id,event['id'],child,'group_child') for child in event['child_ids']])
        return key

    def preview(self, key, filename=None, error=None):
        with self.store.connect() as db:
            db.execute('UPDATE candidates SET preview=?,preview_error=? WHERE id=?', (filename, error, key))

    def review(self, analysis_id, key, state):
        with self.store.connect() as db:
            return db.execute('UPDATE candidates SET review=? WHERE id=? AND analysis_id=?', (state, key, analysis_id)).rowcount > 0

    def preview_path(self, analysis_id, key):
        with self.store.connect() as db:
            row = db.execute('SELECT preview FROM candidates WHERE id=? AND analysis_id=?', (key, analysis_id)).fetchone()
        return row['preview'] if row else None
