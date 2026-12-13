from fastapi import FastAPI, HTTPException, Body, Request
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from threading import Thread, Lock, Event
from io import BytesIO
import uuid, copy, json, os, secrets, base64, shutil, logging, time
from contextlib import asynccontextmanager
from studio import ROOT, DATA, DEMO, CHARACTERS, BACKGROUNDS, validate, art, render, ai_story, scene_compositor
from storage import load, save, init_db, CLOUD, URL, init_episodes, list_episodes, save_episode, get_episode, delete_episode
PASSWORD=os.getenv('STUDIO_PASSWORD','')
if CLOUD and len(PASSWORD)<16: raise RuntimeError('Set STUDIO_PASSWORD to at least 16 characters')
@asynccontextmanager
async def lifespan(app):
 init_db()
 init_episodes()
 # Single-owner, single-worker service. Exports are deliberately disposable.
 root=DATA/'exports'
 if root.exists(): shutil.rmtree(root)
 root.mkdir(parents=True,exist_ok=True)
 with lock:
  job.clear(); job.update(state='idle',done=0,total=0); active_transfers.clear()
 stop=Event()
 def sweep():
  while not stop.wait(15):
   with lock: expire_locked()
 janitor=Thread(target=sweep,daemon=True); janitor.start()
 try: yield
 finally:
  stop.set(); janitor.join(timeout=2)
app=FastAPI(title='AIVid',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
@app.middleware('http')
async def protect(request:Request,call_next):
 if request.url.path=='/health': return await call_next(request)
 if PASSWORD:
  try:
   scheme,token=request.headers.get('authorization','').split(' ',1)
   raw=base64.b64decode(token,validate=True) if scheme.lower()=='basic' else b''
   valid=secrets.compare_digest(raw,('admin:'+PASSWORD).encode())
  except (ValueError,TypeError): valid=False
  if not valid: return JSONResponse({'detail':'Authentication required'},401,headers={'WWW-Authenticate':'Basic realm="AIVid", charset="UTF-8"','Cache-Control':'no-store'})
 if request.method in ('POST','PUT','PATCH','DELETE') and not request.headers.get('content-type','').startswith('application/json'):
  return JSONResponse({'detail':'JSON required'},415)
 response=await call_next(request)
 response.headers['Cache-Control']='no-store'
 response.headers['X-Content-Type-Options']='nosniff'
 response.headers['X-Frame-Options']='DENY'
 return response
@app.get('/health')
def health(): return {'status':'ok'}
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
# GPU generation is deliberately disabled on Render/Neon production.
if not CLOUD:
 from cinema import router as cinema_router
 app.include_router(cinema_router)
lock=Lock(); job={'state':'idle','done':0,'total':0}; approvals=['story','accuracy','rights','safety']
TTL=max(60,min(3600,int(os.getenv('EXPORT_TTL_SECONDS','1800'))))
active_transfers={}
EXPORT_NAMES=('episode.mp4','episode.srt','project.json','thumbnail.png')

def delete_locked(reason):
 token=job['id']; folder=DATA/'exports'/token
 if folder.exists(): shutil.rmtree(folder)
 job.clear(); job.update(state='deleted',done=0,total=0,reason=reason)

def expire_locked():
 if job['state']=='complete' and time.time()>=job['expires_at'] and not active_transfers.get(job['id'],0):
  try: delete_locked('expired')
  except OSError: logging.exception('Temporary export cleanup failed')

class LeasedFileResponse(FileResponse):
 # Hold a lease until the ASGI response ends, including disconnect/errors.
 def __init__(self,*args,token,**kwargs):
  super().__init__(*args,**kwargs); self.token=token
 async def __call__(self,scope,receive,send):
  try: await super().__call__(scope,receive,send)
  finally:
   with lock:
    n=active_transfers.get(self.token,0)-1
    if n>0: active_transfers[self.token]=n
    else: active_transfers.pop(self.token,None)
    expire_locked()

@app.get('/')
def index(): return FileResponse(ROOT/'static/index.html')
@app.get('/api/project')
def project(): return {'project':load(),'characters':CHARACTERS,'backgrounds':BACKGROUNDS,'demo':DEMO,'storage':'Neon PostgreSQL' if URL else 'Local','cloud':CLOUD,'ttsAvailable':bool(os.getenv('OPENAI_API_KEY') and os.getenv('OPENAI_TTS_MODEL')),'exportTtl':TTL}
@app.put('/api/project')
def update(p:dict=Body(...)):
 try: return save(p)
 except ValueError as e: raise HTTPException(422,str(e))
@app.post('/api/preview')
def preview(p:dict=Body(...)):
 try:
  project=validate({'title':'Preview','scenes':[p['scene']],'format':p.get('format','landscape')}); idx=int(p.get('index',0)); b=BytesIO(); scene_compositor(project['scenes'][0],idx,project)(0.6).save(b,'PNG'); b.seek(0); return StreamingResponse(b,media_type='image/png')
 except (ValueError,KeyError,TypeError) as e: raise HTTPException(422,str(e))
@app.get('/api/episodes')
def episodes(): return list_episodes()
@app.post('/api/episodes')
def archive(p:dict=Body(...)):
 try: return save_episode(p)
 except ValueError as e: raise HTTPException(422,str(e))
@app.get('/api/episodes/{key}')
def episode(key:uuid.UUID):
 p=get_episode(key)
 if p is None: raise HTTPException(404,'Episode not found')
 return p
@app.delete('/api/episodes/{key}')
def remove_episode(key:uuid.UUID):
 if not delete_episode(key): raise HTTPException(404,'Episode not found')
 return {'deleted':True}
@app.post('/api/validate')
def check_project(p:dict=Body(...)):
 try: return validate(p)
 except ValueError as e: raise HTTPException(422,str(e))
@app.post('/api/generate')
def generate(p:dict=Body(...)):
 topic=p.get('topic',''); language=p.get('language','en')
 if not isinstance(topic,str) or not 1<=len(topic.strip())<=300 or language not in ('en','vi'): raise HTTPException(422,'Invalid topic or language')
 try: return ai_story(topic,language)
 except ValueError as e: raise HTTPException(422,str(e))
 except Exception: raise HTTPException(502,'AI request failed. Check your API settings and quota.')
@app.get('/api/job')
def status():
 with lock:
  expire_locked(); result=copy.deepcopy(job)
  if result['state']=='complete': result['seconds_remaining']=max(0,int(result['expires_at']-time.time()))
  return result
@app.post('/api/render')
def start(p:dict=Body(...)):
 try: data=validate(p.get('project')); checks=p.get('approval',{})
 except ValueError as e: raise HTTPException(422,str(e))
 if not isinstance(checks,dict) or not all(checks.get(k) is True for k in approvals): raise HTTPException(422,'Complete the human review checklist first.')
 with lock:
  expire_locked()
  if job['state']=='rendering': raise HTTPException(409,'A render is already running')
  if job['state']=='complete': raise HTTPException(409,'Download or discard the previous video first.')
  if data['voice']=='openai' and not (os.getenv('OPENAI_API_KEY') and os.getenv('OPENAI_TTS_MODEL')): raise HTTPException(422,'Cloud voice is not configured')
  if CLOUD and data['quality']=='hd': raise HTTPException(422,'Use preview resolution on Render Free; render HD locally')
  if CLOUD and (len(data['scenes'])>8 or sum(s['duration'] for s in data['scenes'])>90 or sum(len(s['narration']) for s in data['scenes'])>1200): raise HTTPException(422,'Cloud preview limit: 8 scenes, 90 seconds planned, 1200 narration characters.')
  token=uuid.uuid4().hex; job.clear(); job.update(state='rendering',done=0,total=len(data['scenes']),id=token)
 def progress(done,total):
  with lock: job.update(done=done,total=total)
 def work():
  folder=DATA/'exports'/token
  try:
   folder.mkdir(parents=True)
   duration=render(data,folder/'episode.mp4',progress,cloud=CLOUD); (folder/'project.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8'); scene_compositor(data['scenes'][0],0,data)(0.6).save(folder/'thumbnail.png')
   files={name:(folder/name).stat().st_size for name in EXPORT_NAMES}
   with lock: job.update(state='complete',duration=duration,expires_at=time.time()+TTL,files=files,bytes=sum(files.values()))
  except Exception as e:
   shutil.rmtree(folder,ignore_errors=True)
   logging.exception('Render failed')
   with lock: job.update(state='error',error=str(e)[:300] if isinstance(e,ValueError) or not CLOUD else 'Render failed. Check server logs.')
 Thread(target=work,daemon=True).start(); return status()
@app.get('/api/export/{token}/{name}')
def download(token:str,name:str,preview:bool=False):
 if len(token)!=32 or any(c not in '0123456789abcdef' for c in token) or name not in EXPORT_NAMES: raise HTTPException(404)
 with lock:
  expire_locked()
  if job['state']!='complete' or job.get('id')!=token or time.time()>=job['expires_at']: raise HTTPException(404,'Export no longer available')
  f=DATA/'exports'/token/name
  if not f.is_file(): raise HTTPException(404)
  response=LeasedFileResponse(f,token=token,filename=name,content_disposition_type='inline' if preview and name=='episode.mp4' else 'attachment')
  active_transfers[token]=active_transfers.get(token,0)+1
  return response

@app.delete('/api/export/{token}')
def discard(token:uuid.UUID,p:dict=Body(...)):
 if p.get('decision') not in ('downloaded','discard'): raise HTTPException(422,'Confirm downloaded or discard explicitly')
 with lock:
  expire_locked()
  if job['state']!='complete' or job.get('id')!=token.hex: raise HTTPException(404,'Export no longer available')
  if active_transfers.get(token.hex,0): raise HTTPException(409,'A preview or download is still transferring. Finish it and try again.')
  size=job['bytes']
  try: delete_locked(p['decision'])
  except OSError: raise HTTPException(500,'Cleanup failed. Retry before rendering again.')
  return {'deleted':True,'released_bytes':size}
