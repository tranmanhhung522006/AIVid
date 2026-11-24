"""Local production engine; deterministic artwork and editable storyboard."""
from __future__ import annotations
import json, os, shutil, subprocess, tempfile, wave, urllib.request, math, random, re
from pathlib import Path
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('STUDIO_DATA',ROOT/'data')).resolve()
DATA.mkdir(parents=True,exist_ok=True)
W,H=1280,720
CHARACTERS={
 'finn':{'name':'Finn','species':'fox','color':'#D98242','accent':'#34776A','personality':'Curious and kind'},
 'luna':{'name':'Luna','species':'rabbit','color':'#E9E4D9','accent':'#7585BE','personality':'Thoughtful and helpful'},
 'teddy':{'name':'Teddy','species':'bear','color':'#A87653','accent':'#E5B957','personality':'Warm and playful'},
}
BACKGROUNDS=['home','forest','school','garden','sunset']
DEMO={'title':"Finn and the Little Seed",'language':'en','age':'4–8','lesson':'Patience and caring for plants','description':'An original short story about helping a seed grow.','scenes':[
 {'title':'A tiny surprise','background':'home','characters':['finn'],'narration':'One morning, Finn found a tiny seed. What could it become?','caption':'A tiny seed','duration':6},
 {'title':'A good friend','background':'forest','characters':['finn','luna'],'narration':'Luna smiled. A seed needs soil, water, and time, she said.','caption':'Soil, water, and time','duration':7},
 {'title':'Planting day','background':'garden','characters':['finn','luna'],'narration':'Together they planted the seed and gave it a little water.','caption':'Plant and water','duration':7},
 {'title':'Waiting patiently','background':'garden','characters':['finn','teddy'],'narration':'Finn waited. Teddy reminded him that growing takes time.','caption':'Be patient','duration':7},
 {'title':'A little green leaf','background':'sunset','characters':['finn','luna','teddy'],'narration':'Then a green leaf appeared! Small acts of care can help big things grow.','caption':'Care helps things grow','duration':8}
]}

def validate(p):
 if not isinstance(p,dict): raise ValueError('Project must be an object')
 out={}
 for k,lim in [('title',120),('lesson',240),('description',800)]:
  v=p.get(k,'');
  if not isinstance(v,str) or len(v)>lim: raise ValueError(f'Invalid {k}')
  out[k]=v.strip()
 if not out['title']: raise ValueError('Title is required')
 out['language']=p.get('language','en'); out['age']='4–8'
 out['format']=p.get('format','landscape'); out['quality']=p.get('quality','preview'); out['voice']=p.get('voice','local')
 if out['format'] not in ('landscape','portrait') or out['quality'] not in ('preview','hd') or out['voice'] not in ('local','openai'): raise ValueError('Invalid output settings')
 if out['language'] not in ('en','vi'): raise ValueError('Unsupported language')
 scenes=p.get('scenes')
 if not isinstance(scenes,list) or not 1<=len(scenes)<=20: raise ValueError('Use 1–20 scenes')
 out['scenes']=[]
 for s in scenes:
  if not isinstance(s,dict): raise ValueError('Invalid scene')
  row={}
  for k,lim in [('title',100),('narration',420),('caption',100)]:
   v=s.get(k,'')
   if not isinstance(v,str) or len(v)>lim: raise ValueError(f'Invalid scene {k}')
   row[k]=v.strip()
  if not row['narration']: raise ValueError('Narration is required')
  row['background']=s.get('background','forest'); row['characters']=s.get('characters',[])
  if row['background'] not in BACKGROUNDS or not isinstance(row['characters'],list) or any(not isinstance(c,str) or c not in CHARACTERS for c in row['characters']) or len(row['characters'])>3 or len(set(row['characters']))!=len(row['characters']): raise ValueError('Invalid background or characters')
  d=s.get('duration',6)
  if isinstance(d,bool) or not isinstance(d,(int,float)) or not math.isfinite(d) or not 3<=d<=30: raise ValueError('Duration must be 3–30 seconds')
  row['duration']=float(d); row['motion']=s.get('motion','gentle')
  if row['motion'] not in ('gentle','walk','wave','still'): raise ValueError('Invalid motion')
  out['scenes'].append(row)
 return out

def load():
 f=DATA/'project.json'
 return validate(json.loads(f.read_text(encoding='utf-8'))) if f.exists() else validate(DEMO)
def save(p):
 p=validate(p); f=DATA/'project.json'
 with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=DATA,delete=False) as t:
  json.dump(p,t,ensure_ascii=False,indent=2); name=t.name
 os.replace(name,f); return p

def oval(d,x,y,w,h,fill,outline=None,width=1): d.ellipse((x,y,x+w,y+h),fill=fill,outline=outline,width=width)
def poly(d,pts,fill): d.polygon(pts,fill=fill)
def character(im,key,x,y,scale=1,pose=0,blink=False,wave_arm=False):
 # A consistent original vector-style puppet. Coordinates in a 340x400 sprite.
 c=CHARACTERS[key]; a=Image.new('RGBA',(340,400)); d=ImageDraw.Draw(a); fur=c['color']; accent=c['accent']; ink='#463A36'
 oval(d,48,357,244,24,'#00000020')
 if key=='finn':
  d.line([(227,300),(286,270),(306,211)],fill=fur,width=55,joint='curve'); oval(d,279,180,55,67,'#F7E7CE')
 oval(d,100,191,140,156,fur); oval(d,118,217,104,104,'#F5E4CA' if key!='luna' else '#FAF8F1')
 oval(d,72,235+pose,56,86,fur); oval(d,212,235-pose,56,86,fur)
 if wave_arm: d.line((242,262,278,208,292,170),fill=fur,width=38,joint='curve'); oval(d,273,150,40,40,fur)
 oval(d,93,315+pose,75,51,fur); oval(d,172,315-pose,75,51,fur)
 if key=='finn':
  poly(d,[(70,111),(83,21),(150,75)],fur); poly(d,[(190,75),(258,21),(271,111)],fur)
  poly(d,[(92,88),(99,47),(131,85)],'#F2B3A1'); poly(d,[(209,85),(242,47),(250,88)],'#F2B3A1')
 elif key=='luna':
  oval(d,100,0,51,120,fur); oval(d,189,0,51,120,fur); oval(d,113,12,25,80,'#E7B8BB'); oval(d,202,12,25,80,'#E7B8BB')
 else:
  oval(d,58,47,80,82,fur); oval(d,202,47,80,82,fur); oval(d,76,65,44,45,'#D7A88B'); oval(d,220,65,44,45,'#D7A88B')
 oval(d,70,75,200,156,fur)
 if key=='finn':
  oval(d,77,141,106,80,'#FAE9CF'); oval(d,157,141,106,80,'#FAE9CF')
 elif key=='teddy': oval(d,129,143,82,64,'#E6C6A5')
 for xx in (125,197):
  if blink: d.line((xx,140,xx+20,140),fill=ink,width=4)
  else: oval(d,xx,127,20,27,ink); oval(d,xx+4,130,6,7,'#FFFFFF')
 oval(d,159,157,22,15,ink if key!='luna' else '#BC797F'); d.arc((143,161,197,194),0,180,fill=ink,width=3)
 oval(d,101,165,24,12,'#E5A28D'); oval(d,215,165,24,12,'#E5A28D')
 d.rounded_rectangle((111,212,229,240),radius=12,fill=accent); poly(d,[(190,234),(218,234),(228,292),(200,282)],accent)
 sz=(int(340*scale),int(400*scale)); a=a.resize(sz,Image.Resampling.LANCZOS); im.alpha_composite(a,(int(x-sz[0]/2),int(y-sz[1])))

def art(scene,index=0):
 bg=scene['background']; sky={'home':'#F4DCC0','forest':'#DCE9D0','school':'#D9E9E6','garden':'#DDE9D0','sunset':'#F4D2AD'}[bg]
 im=Image.new('RGBA',(W,H),sky); d=ImageDraw.Draw(im); rng=random.Random(13)
 if bg in ('forest','garden','school','sunset'):
  oval(d,960,54,120,120,'#F9E7AF'); oval(d,-170,270,960,450,'#B9CDA3'); oval(d,520,290,920,390,'#A0BB91'); d.rectangle((0,475,W,H),fill='#D5D7A8')
  for x in [20,180,1100,1240]:
   d.rounded_rectangle((x,173,x+26,520),radius=8,fill='#927D5F'); oval(d,x-66,83,160,175,'#779A73'); oval(d,x-35,38,145,160,'#89AA7D')
  for _ in range(42):
   x=rng.randrange(W); y=rng.randrange(490,710); d.line((x,y,x-4,y-10),fill='#A4AF80',width=2); d.line((x,y,x+6,y-8),fill='#A4AF80',width=2)
  if bg=='garden' or bg=='sunset':
   d.rounded_rectangle((490,460,790,590),radius=60,fill='#AF8967'); oval(d,510,458,260,76,'#947451')
   if index>=4 or bg=='sunset':
    d.line((640,495,640,412),fill='#497E4E',width=10); oval(d,640,405,60,30,'#6B985D'); oval(d,587,427,57,30,'#7DA66B')
   else: oval(d,628,482,19,13,'#664D39')
  if bg=='school':
   d.rounded_rectangle((340,150,940,482),radius=12,fill='#F2E4C8'); poly(d,[(290,180),(640,45),(990,180)],'#AF775E'); d.rounded_rectangle((585,292,695,482),radius=45,fill='#7D9F99')
   for x in [405,760]: d.rounded_rectangle((x,232,x+104,330),radius=8,fill='#A4C3C8')
 else:
  d.rectangle((0,485,W,H),fill='#D8B28B'); d.rectangle((0,470,W,485),fill='#B88F71'); d.rounded_rectangle((860,82,1150,365),radius=16,fill='#B68C6F'); d.rounded_rectangle((875,97,1135,350),radius=8,fill='#C8E1D9'); d.line((1005,97,1005,350),fill='#B68C6F',width=10); d.line((875,224,1135,224),fill='#B68C6F',width=10)
  d.rounded_rectangle((100,300,390,480),radius=18,fill='#A0A985'); d.rounded_rectangle((115,265,375,365),radius=18,fill='#D6D9B9'); oval(d,370,555,540,110,'#F0D2AB')
  oval(d,735,470,19,12,'#785E42')
 chars=scene['characters']; positions={0:[],1:[640],2:[380,900],3:[310,640,970]}[len(chars)]
 for k,x in zip(chars,positions): character(im,k,x,620,.86 if len(chars)>1 else 1.12)
 return im.convert('RGB')

def run(cmd):
 r=subprocess.run([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False,timeout=180)
 if r.returncode: raise RuntimeError(r.stderr.decode(errors='replace')[-1800:] or 'Command failed')
 return r.stdout

def voice(text,lang,path,provider='local'):
 if provider=='openai':
  key=os.environ.get('OPENAI_API_KEY'); model=os.environ.get('OPENAI_TTS_MODEL')
  if not key or not model: raise ValueError('Configure OPENAI_API_KEY and OPENAI_TTS_MODEL for cloud voice.')
  payload={'model':model,'voice':os.environ.get('OPENAI_TTS_VOICE','alloy'),'input':text,'response_format':'wav'}
  req=urllib.request.Request('https://api.openai.com/v1/audio/speech',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
  with urllib.request.urlopen(req,timeout=60) as response:
   data=response.read(16*1024*1024+1)
  if len(data)>16*1024*1024: raise ValueError('TTS response too large')
  path.write_bytes(data); return

 exe=shutil.which('espeak-ng') or shutil.which('espeak')
 if exe: run([exe,'-v','en-us' if lang=='en' else 'vi','-s','145','-w',path,'--',text]); return
 if os.name=='nt' and lang=='en':
  script=path.with_suffix('.ps1'); script.write_text("param([string]$OutFile,[string]$Words)\nAdd-Type -AssemblyName System.Speech\n$s=New-Object System.Speech.Synthesis.SpeechSynthesizer\n$s.Rate=-2\n$s.SetOutputToWaveFile($OutFile)\n$s.Speak($Words)\n$s.Dispose()",encoding='utf-8-sig'); run(['powershell','-NoProfile','-File',script,str(path),text]); return
 raise RuntimeError('Install eSpeak NG for local narration (English or Vietnamese).')

def dimensions(p):
    w,h=(960,540) if p['quality']=='preview' else (1280,720)
    return (h,w) if p['format']=='portrait' else (w,h)

def scene_compositor(scene,index,p):
    size=dimensions(p); w,h=size
    background=art(dict(scene,characters=[]),index).convert('RGBA')
    if p['format']=='portrait':
        background=background.crop((437,0,843,720))
    background=background.resize(size,Image.Resampling.LANCZOS)
    chars=scene['characters']; mode=scene.get('motion','gentle'); n=len(chars)
    scale=min(h*.55/400,w*.9/max(340*n,340))
    sprites={}
    for key in chars:
        for pose in (-10,0,10):
            for blink in (False,True):
                for raised in (False,True):
                    layer=Image.new('RGBA',(340,400)); character(layer,key,170,400,1,pose,blink,raised)
                    sprites[key,pose,blink,raised]=layer.resize((max(1,int(340*scale)),max(1,int(400*scale))),Image.Resampling.LANCZOS)
    def frame(t):
        im=background.copy()
        for j,key in enumerate(chars):
            phase=t*math.tau*1.15+j*.6
            pose=round(math.sin(phase))*10 if mode=='walk' else 0
            blink=mode!='still' and (t+j*.9)%3.7<.16
            raised=mode=='wave' and math.sin(phase)>0
            sprite=sprites[key,pose,blink,raised]
            x=w*(j+1)/(n+1)-sprite.width/2
            if mode=='walk': x+=math.sin(t*.9+j)*w*.035
            bob=0 if mode=='still' else math.sin(phase)*h*.008
            y=h*.88-sprite.height+bob
            im.alpha_composite(sprite,(int(x),int(y)))
        return im.convert('RGB')
    return frame

def render(p,dest,progress=lambda a,b:None,cloud=False):
    p=validate(p); dest=Path(dest).resolve(); dest.parent.mkdir(parents=True,exist_ok=True)
    if not shutil.which('ffmpeg'): raise RuntimeError('FFmpeg is not on PATH')
    subtitles=[]; elapsed=0; w,h=dimensions(p); fps=12
    with tempfile.TemporaryDirectory(prefix='animation-',dir=dest.parent) as tmp:
        t=Path(tmp); clips=[]; timings=[]
        # Synthesize narration first: enforce ACTUAL audio duration before encoding.
        for i,scene in enumerate(p['scenes']):
            audio=t/f'{i}.wav'; voice(scene['narration'],p['language'],audio,p['voice'])
            with wave.open(str(audio),'rb') as a: seconds=a.getnframes()/a.getframerate()
            frames=math.ceil(max(scene['duration'],seconds+.65)*fps); timings.append((audio,frames))
        if cloud and sum(f/fps for _,f in timings)>90: raise ValueError('Actual narration exceeds cloud 90-second limit')
        if sum(f/fps for _,f in timings)>600: raise ValueError('Maximum duration is 10 minutes')
        for i,(scene,(audio,frames)) in enumerate(zip(p['scenes'],timings)):
            progress(i,len(p['scenes'])); duration=frames/fps; clip=t/f'{i}.mp4'; frame=scene_compositor(scene,i,p)
            # Use a subprocess pipe so cloud disk is not filled by raw frames.
            cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{w}x{h}','-framerate',str(fps),'-i','pipe:0','-i',str(audio),'-vf','fps=24','-af','apad','-t',str(duration),'-c:v','libx264','-preset','ultrafast' if cloud else 'veryfast','-crf','23',*(['-maxrate','1500k','-bufsize','3000k','-b:a','96k'] if cloud else []),'-pix_fmt','yuv420p','-c:a','aac','-ar','48000','-ac','2','-threads','1','-filter_threads','1',str(clip)]
            with tempfile.TemporaryFile() as err:
                proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=err,stdout=subprocess.DEVNULL)
                from threading import Timer
                watchdog=Timer(180,proc.kill); watchdog.daemon=True; watchdog.start()
                try:
                    for f in range(frames): proc.stdin.write(frame(f/fps).tobytes())
                    proc.stdin.close(); code=proc.wait(timeout=180)
                    if code: raise RuntimeError('FFmpeg encoding failed')
                finally:
                    watchdog.cancel()
                    if proc.poll() is None: proc.kill()
                    proc.wait()
                    if not proc.stdin.closed: proc.stdin.close()
            clips.append(clip); subtitles.append((elapsed,elapsed+duration,scene['narration'])); elapsed+=duration
        concat=t/'concat.txt'; concat.write_text(''.join(f"file '{c.as_posix()}'\n" for c in clips),encoding='utf-8'); pending=dest.with_name(dest.stem+'.partial.mp4')
        run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',concat,'-c','copy','-movflags','+faststart',pending]); os.replace(pending,dest)
    def stamp(v):
        ms=round(v*1000); return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    dest.with_suffix('.srt').write_text('\n\n'.join(f'{i+1}\n{stamp(a)} --> {stamp(b)}\n{line}' for i,(a,b,line) in enumerate(subtitles))+'\n',encoding='utf-8')
    progress(len(p['scenes']),len(p['scenes'])); return elapsed

def ai_story(topic,language):
 key=os.environ.get('OPENAI_API_KEY'); model=os.environ.get('OPENAI_MODEL')
 if not key or not model: raise ValueError('Set OPENAI_API_KEY and OPENAI_MODEL before using AI.')
 system='Write original educational stories for ages 4–8, with simple safe actions and no brand characters, fear bait, advertising or requests for personal data. Output only JSON with title,lesson,description,language,scenes. 5 scenes, each with title,narration,caption,duration (6–12),background (home,forest,school,garden,sunset),characters (array of finn,luna,teddy). No markdown. Narration in requested language. Human review required.'
 payload={'model':model,'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps({'topic':topic,'language':language},ensure_ascii=False)}],'response_format':{'type':'json_object'}}
 req=urllib.request.Request('https://api.openai.com/v1/chat/completions',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=90) as r: answer=json.load(r)
 return validate(json.loads(answer['choices'][0]['message']['content']))
