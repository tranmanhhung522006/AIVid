import copy, time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
import app as module
from studio import DEMO

@pytest.fixture
def client(monkeypatch,tmp_path):
    monkeypatch.setattr(module,'DATA',tmp_path)
    monkeypatch.setattr(module,'TTL',1800)
    monkeypatch.setattr(module,'CLOUD',False)
    monkeypatch.setattr(module,'PASSWORD','')
    monkeypatch.setattr(module,'init_db',lambda:None)
    monkeypatch.setattr(module,'init_episodes',lambda:None)
    def fake_render(p,dest,progress,cloud):
        dest.write_bytes(b'0123456789'*100)
        dest.with_suffix('.srt').write_text('subtitles')
        progress(1,1)
        return 6.0
    monkeypatch.setattr(module,'render',fake_render)
    with TestClient(module.app) as c:
        yield c,tmp_path

def produce(c):
    p=copy.deepcopy(DEMO); p['scenes']=p['scenes'][:1]
    r=c.post('/api/render',json={'project':p,'approval':{k:True for k in module.approvals}})
    assert r.status_code==200,r.text
    for _ in range(100):
        j=c.get('/api/job').json()
        if j['state']!='rendering':break
        time.sleep(.02)
    assert j['state']=='complete',j
    return j

def test_preview_download_and_confirm(client):
    c,path=client;j=produce(c);base='/api/export/'+j['id']
    assert j['bytes']==sum(j['files'].values())
    r=c.get(base+'/episode.mp4?preview=true',headers={'Range':'bytes=0-9'})
    assert r.status_code==206 and r.content==b'0123456789'
    assert r.headers['content-disposition'].startswith('inline')
    r=c.get(base+'/episode.mp4'); assert r.headers['content-disposition'].startswith('attachment')
    assert c.get('/api/job').json()['state']=='complete'
    assert c.request('DELETE',base,json={}).status_code==422
    p=copy.deepcopy(DEMO)
    assert c.post('/api/render',json={'project':p,'approval':{k:True for k in module.approvals}}).status_code==409
    assert c.request('DELETE',base,json={'decision':'downloaded'}).json()['released_bytes']==j['bytes']
    assert not (path/'exports'/j['id']).exists()
    assert c.get(base+'/episode.mp4').status_code==404
    assert c.get('/api/job').json()['state']=='deleted'
    produce(c)

def test_discard_preserves_project(client):
    c,path=client; saved=path/'project.json';saved.write_text('keep me')
    j=produce(c);base='/api/export/'+j['id']
    assert c.request('DELETE',base,json={'decision':'discard'}).status_code==200
    assert saved.read_text()=='keep me'
    assert list((path/'exports').iterdir())==[]

def test_expiry_and_transfer_lease(client):
    c,path=client;j=produce(c);base='/api/export/'+j['id']
    with module.lock: module.active_transfers[j['id']]=1
    assert c.request('DELETE',base,json={'decision':'discard'}).status_code==409
    with module.lock: module.job['expires_at']=time.time()-1
    assert c.get('/api/job').json()['state']=='complete'
    assert c.get(base+'/episode.mp4').status_code==404
    assert (path/'exports'/j['id']).exists()
    with module.lock: module.active_transfers.clear();module.expire_locked()
    assert c.get('/api/job').json()['reason']=='expired'
    assert not (path/'exports'/j['id']).exists()

def test_startup_purge(client):
    c,path=client;j=produce(c);saved=path/'project.json';saved.write_text('keep')
    with TestClient(module.app) as restarted:
        assert restarted.get('/api/job').json()['state']=='idle'
        assert list((path/'exports').iterdir())==[]
        assert saved.read_text()=='keep'

def test_failed_render_cleanup(client,monkeypatch):
    c,path=client
    def fail(p,dest,progress,cloud):
        dest.write_bytes(b'partial');raise ValueError('example failure')
    monkeypatch.setattr(module,'render',fail)
    assert c.post('/api/render',json={'project':DEMO,'approval':{k:True for k in module.approvals}}).status_code==200
    for _ in range(100):
        j=c.get('/api/job').json()
        if j['state']!='rendering':break
        time.sleep(.02)
    assert j['state']=='error'
    assert list((path/'exports').iterdir())==[]
