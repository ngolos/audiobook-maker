import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

class BusyError(ValueError):
    pass

class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, owner TEXT, state TEXT, updated REAL, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS uploads (ip TEXT, created REAL)')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.root/'jobs.sqlite', timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, ident):
        with self.connect() as db:
            row = db.execute('SELECT * FROM jobs WHERE id=?', (ident,)).fetchone()
        return dict(row, **json.loads(row['payload'])) if row else None

    def listing(self, owner):
        with self.connect() as db:
            ids = db.execute('SELECT id FROM jobs WHERE owner=? ORDER BY updated DESC', (owner,)).fetchall()
        return [self.get(r['id']) for r in ids]

    def create(self, ident, owner, ip, payload):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            active = "('uploaded','preparing','review','queued','running','cancelling')"
            if db.execute('SELECT count(*) FROM jobs WHERE state IN '+active).fetchone()[0] >= 10:
                raise BusyError('The queue is full. Please try later.')
            if db.execute('SELECT count(*) FROM jobs WHERE owner=? AND state IN '+active,(owner,)).fetchone()[0] >= 3:
                raise BusyError('Finish or delete an existing job before uploading another.')
            db.execute('DELETE FROM uploads WHERE created<?',(time.time()-3600,))
            if db.execute('SELECT count(*) FROM uploads WHERE ip=?',(ip,)).fetchone()[0] >= 5:
                raise BusyError('Upload limit reached. Please try in an hour.')
            db.execute('INSERT INTO uploads VALUES (?,?)',(ip,time.time()))
            db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(ident,owner,'uploaded',time.time(),json.dumps(payload)))

    def update(self, ident, **values):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload FROM jobs WHERE id=?',(ident,)).fetchone()
            if row:
                payload = json.loads(row[0]); payload.update(values)
                db.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(payload),ident))

    def set_state(self, ident, state, **values):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT state,payload FROM jobs WHERE id=?',(ident,)).fetchone()
            if not row: return
            payload=json.loads(row['payload']); payload.update(values)
            if row['state']=='cancelling' and state!='cancelled': state='cancelled'
            db.execute('UPDATE jobs SET state=?,updated=?,payload=? WHERE id=?',(state,time.time(),json.dumps(payload),ident))

    def claim(self, role):
        before, after = ('uploaded','preparing') if role=='prepare' else ('queued','running')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT id FROM jobs WHERE state=? ORDER BY updated LIMIT 1',(before,)).fetchone()
            if not row: return None
            db.execute("UPDATE jobs SET state=?,updated=?,payload=json_set(payload,'$.work_role',?) WHERE id=?",(after,time.time(),role,row['id']))
        return self.get(row['id'])

    def recover(self, role):
        before,after=('preparing','uploaded') if role=='prepare' else ('running','queued')
        with self.connect() as db:
            db.execute('UPDATE jobs SET state=? WHERE state=?',(after,before))
            db.execute("UPDATE jobs SET state='cancelled' WHERE state='cancelling' AND json_extract(payload,'$.work_role')=?",(role,))

    def start(self, ident, selected):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
            if row['state'] not in ('review','error','cancelled'): raise BusyError('This job cannot start yet.')
            p=json.loads(row['payload'])
            if not p.get('chapters'): raise BusyError('Upload the file again to prepare it.')
            if db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running','cancelling')").fetchone()[0]>=3:
                raise BusyError('Narration queue is full. Please try later.')
            if selected is not None:
                if row['state']!='review': raise BusyError('Resume uses the previously selected sections.')
                if not isinstance(selected,list) or not selected or any(type(i)!=int or i<0 or i>=len(p['chapters']) for i in selected):
                    raise ValueError('Select at least one valid section.')
                p['selected']=sorted(set(selected))
            p.setdefault('selected',list(range(len(p['chapters'])))); p['error']=''
            db.execute("UPDATE jobs SET state='queued',updated=?,payload=? WHERE id=?",(time.time(),json.dumps(p),ident))

    def cancel(self, ident):
        with self.connect() as db:
            db.execute("UPDATE jobs SET state=CASE WHEN state IN ('preparing','running','cancelling') THEN 'cancelling' ELSE 'cancelled' END,updated=? WHERE id=?",(time.time(),ident))

    def delete(self, ident):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT state FROM jobs WHERE id=?',(ident,)).fetchone()
            if row and row[0] in ('preparing','running','cancelling'): raise BusyError('Wait for cancellation to finish.')
            db.execute('DELETE FROM jobs WHERE id=?',(ident,))
