"""Single-owner project persistence. Never silently fall back to disk on cloud."""
import os
from studio import DEMO, validate, load as local_load, save as local_save

URL = os.getenv('DATABASE_URL', '').strip()
CLOUD = os.getenv('APP_ENV') == 'production'
if CLOUD and not URL:
    raise RuntimeError('DATABASE_URL is required in production')

def connect():
    import psycopg
    return psycopg.connect(URL, connect_timeout=10)

def init_db():
    if URL:
        with connect() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS aivid_project (id integer PRIMARY KEY CHECK (id=1), document jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())')

def load():
    if not URL:
        return local_load()
    with connect() as conn:
        row=conn.execute('SELECT document FROM aivid_project WHERE id=1').fetchone()
    return validate(row[0] if row else DEMO)

def save(project):
    project=validate(project)
    if not URL:
        return local_save(project)
    from psycopg.types.json import Jsonb
    with connect() as conn:
        conn.execute('INSERT INTO aivid_project(id,document) VALUES (1,%s) ON CONFLICT(id) DO UPDATE SET document=EXCLUDED.document, updated_at=now() WHERE aivid_project.document IS DISTINCT FROM EXCLUDED.document', (Jsonb(project),))
    return project

# Named episode snapshots; preserve the existing v0.2 working draft.
import uuid, json
from studio import DATA
from threading import RLock
from datetime import datetime, timezone
from pathlib import Path
import tempfile
_episode_lock=RLock()

def init_episodes():
    if URL:
        with connect() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS aivid_episodes (id uuid PRIMARY KEY, document jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())')

def episode_path():
    p=DATA/'episodes'; p.mkdir(exist_ok=True); return p

def list_episodes():
    if URL:
        with connect() as conn:
            rows=conn.execute("SELECT id, document->>'title', updated_at FROM aivid_episodes ORDER BY updated_at DESC LIMIT 100").fetchall()
        return [{'id':str(a),'title':b,'updated_at':c.isoformat()} for a,b,c in rows]
    with _episode_lock:
        paths=sorted(episode_path().glob('*.json'),key=lambda f:f.stat().st_mtime,reverse=True)[:100]
        return [{'id':f.stem,'title':json.loads(f.read_text(encoding='utf-8'))['title'],'updated_at':datetime.fromtimestamp(f.stat().st_mtime,timezone.utc).isoformat()} for f in paths]

def save_episode(project):
    project=validate(project); key=uuid.uuid4()
    with _episode_lock:
        if URL:
            from psycopg.types.json import Jsonb
            with connect() as conn:
                conn.execute('LOCK TABLE aivid_episodes IN SHARE ROW EXCLUSIVE MODE')
                if conn.execute('SELECT count(*) FROM aivid_episodes').fetchone()[0]>=100: raise ValueError('Library limit: 100 episodes')
                conn.execute('INSERT INTO aivid_episodes(id,document) VALUES (%s,%s)',(key,Jsonb(project)))
        else:
            if len(list(episode_path().glob('*.json')))>=100: raise ValueError('Library limit: 100 episodes')
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=episode_path(),delete=False) as f:
                json.dump(project,f,ensure_ascii=False); name=f.name
            os.replace(name,episode_path()/f'{key}.json')
    return {'id':str(key),'title':project['title']}

def get_episode(key):
    if URL:
        with connect() as conn:
            row=conn.execute('SELECT document FROM aivid_episodes WHERE id=%s',(key,)).fetchone()
        return validate(row[0]) if row else None
    with _episode_lock:
        f=episode_path()/f'{key}.json'
        return validate(json.loads(f.read_text(encoding='utf-8'))) if f.exists() else None

def delete_episode(key):
    if URL:
        with connect() as conn:
            return conn.execute('DELETE FROM aivid_episodes WHERE id=%s',(key,)).rowcount>0
    with _episode_lock:
        f=episode_path()/f'{key}.json'
        if not f.exists(): return False
        f.unlink(); return True
