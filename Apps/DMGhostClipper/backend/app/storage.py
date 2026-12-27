import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Storage:
    def __init__(self, root: Path):
        self.root = root
        self.uploads = root / 'uploads'
        self.temporary = root / 'temporary'
        for directory in (root, self.uploads, self.temporary):
            directory.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, filename TEXT NOT NULL, status TEXT NOT NULL,
                size INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
                duration REAL, width INTEGER, height INTEGER, error TEXT,
                stored_name TEXT)''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.root / 'jobs.sqlite3', timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, job_id, filename, created_at):
        with self.connect() as db:
            db.execute('INSERT INTO jobs (id,filename,status,created_at) VALUES (?,?,?,?)',
                       (job_id, filename, 'uploading', created_at))

    def update(self, job_id, **fields):
        allowed = {'status', 'size', 'duration', 'width', 'height', 'error', 'stored_name'}
        if not fields or not set(fields) <= allowed:
            raise ValueError('Campos inválidos')
        with self.connect() as db:
            db.execute('UPDATE jobs SET ' + ','.join(f'{key}=?' for key in fields) + ' WHERE id=?',
                       (*fields.values(), job_id))

    def get(self, job_id):
        with self.connect() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
            return dict(row) if row else None

    def list(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM jobs ORDER BY created_at DESC LIMIT 200')]

    def recover(self):
        # A single local server owns this data directory.
        with self.connect() as db:
            rows = db.execute("SELECT id FROM jobs WHERE status IN ('uploading','validating')").fetchall()
            for row in rows:
                (self.temporary / (row['id'] + '.part')).unlink(missing_ok=True)
            db.execute("UPDATE jobs SET status='failed', error='Transferência interrompida. Volta a carregar o vídeo.' WHERE status IN ('uploading','validating')")
