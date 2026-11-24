import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio import DEMO,validate,art
from app import app
from fastapi.testclient import TestClient
import copy,pytest

def test_demo():
 p=validate(DEMO); assert len(p['scenes'])==5; assert art(p['scenes'][0]).size==(1280,720)
@pytest.mark.parametrize('field,value',[('background','../bad'),('duration',0),('characters',['unknown']),('narration','')])
def test_invalid(field,value):
 p=copy.deepcopy(DEMO);p['scenes'][0][field]=value
 with pytest.raises(ValueError):validate(p)
def test_api():
 c=TestClient(app);assert c.get('/').status_code==200;assert c.get('/api/project').status_code==200
 assert c.post('/api/preview',json={'scene':DEMO['scenes'][0]}).headers['content-type']=='image/png'
 assert c.post('/api/render',json={'project':DEMO,'approval':{}}).status_code==422
 assert c.get('/api/export/not-valid/episode.mp4').status_code==404

def test_password(monkeypatch):
 import app as module
 monkeypatch.setattr(module,'PASSWORD','test-password-long')
 c=TestClient(app)
 assert c.get('/health').status_code==200
 assert c.get('/api/project').status_code==401
 assert c.get('/api/project',auth=('admin','bad')).status_code==401
 assert c.get('/api/project',auth=('admin','test-password-long')).status_code==200
 assert c.post('/api/render',data='x',auth=('admin','test-password-long')).status_code==415

def test_motion_format():
 from studio import scene_compositor,dimensions
 p=validate(dict(DEMO,format='portrait')); scene=dict(p['scenes'][0],motion='walk'); frame=scene_compositor(scene,0,p)
 assert dimensions(p)==(540,960); assert frame(0).size==(540,960); assert frame(0).tobytes()!=frame(.7).tobytes()
 scene['motion']='still'; frame=scene_compositor(scene,0,p); assert frame(0).tobytes()==frame(1).tobytes()

def test_episode_library(monkeypatch,tmp_path):
 import storage
 monkeypatch.setattr(storage,'DATA',tmp_path); monkeypatch.setattr(storage,'URL','')
 c=TestClient(app); r=c.post('/api/episodes',json=DEMO); assert r.status_code==200
 key=r.json()['id']; assert c.get('/api/episodes').json()[0]['id']==key
 assert c.get('/api/episodes/'+key).json()['title']==DEMO['title']
 assert c.request('DELETE','/api/episodes/'+key,json={}).status_code==200
 assert c.get('/api/episodes/'+key).status_code==404

@pytest.mark.parametrize('setting,value',[('format','square'),('quality','4k'),('voice','invalid')])
def test_invalid_settings(setting,value):
 with pytest.raises(ValueError):validate(dict(DEMO,**{setting:value}))

def test_invalid_motion():
 p=copy.deepcopy(DEMO); p['scenes'][0]['motion']='invalid'
 with pytest.raises(ValueError):validate(p)

def test_actual_duration_limit(monkeypatch,tmp_path):
 import studio,wave
 def fake_voice(text,lang,path,provider):
  with wave.open(str(path),'wb') as a:
   a.setnchannels(1);a.setsampwidth(2);a.setframerate(8000);a.writeframes(b'\0\0'*8000*91)
 monkeypatch.setattr(studio,'voice',fake_voice)
 monkeypatch.setattr(studio.shutil,'which',lambda _: '/fake/ffmpeg')
 p=dict(DEMO,scenes=[DEMO['scenes'][0]])
 with pytest.raises(ValueError,match='90-second'):studio.render(p,tmp_path/'test.mp4',cloud=True)
