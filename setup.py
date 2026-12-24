import os,glob,signal,time,subprocess,json,urllib.request,secrets,shutil
LOG=open('/root/ai-setup.log','a')
def log(*a):
    s=' '.join(str(x) for x in a); print(s,flush=True); LOG.write(s+'\n'); LOG.flush()
def procs():
    out=[]
    for p in glob.glob('/proc/[0-9]*'):
        try:
            cmd=open(p+'/cmdline','rb').read().replace(b'\x00',b' ').decode(errors='ignore').strip()
            cwd=os.readlink(p+'/cwd'); rss=0
            for l in open(p+'/status'):
                if l.startswith('VmRSS'): rss=int(l.split()[1])//1024
            out.append((int(p.split('/')[-1]),rss,cwd,cmd))
        except Exception: pass
    return out
def show(tag):
    log('==',tag,time.strftime('%F %T'))
    for pid,rss,cwd,cmd in sorted(procs(),key=lambda x:-x[1])[:20]: log(pid,str(rss)+'MB',cwd,cmd[:140])
    try: log(subprocess.check_output(['ss','-tlnp'],text=True,timeout=10))
    except Exception as e: log('ss err',e)
show('before')
for pid,rss,cwd,cmd in procs():
    if 'homarr' in (cwd+' '+cmd).lower() or pid in (449389,449387,449388,449396):
        log('kill homarr',pid,rss,cwd,cmd[:120])
        try: os.kill(pid,signal.SIGTERM)
        except Exception as e: log(e)
time.sleep(5)
for pid,rss,cwd,cmd in procs():
    if 'homarr' in (cwd+' '+cmd).lower():
        try: os.kill(pid,signal.SIGKILL); log('kill9',pid)
        except Exception: pass
show('after homarr stop')
def http(url,data=None,headers=None,timeout=30):
    req=urllib.request.Request(url,data=data,headers=headers or {})
    with urllib.request.urlopen(req,timeout=timeout) as r: return r.status,r.read()
try: log('ollama tags',http('http://127.0.0.1:11434/api/tags')[0])
except Exception:
    env=dict(os.environ,OLLAMA_HOST='127.0.0.1:11434',OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1')
    subprocess.Popen(['ollama','serve'],stdout=open('/root/ollama.log','a'),stderr=subprocess.STDOUT,env=env,start_new_session=True)
    for i in range(30):
        time.sleep(2)
        try: log('ollama up',http('http://127.0.0.1:11434/api/tags')[0]); break
        except Exception: pass
models=''
try:
    models=subprocess.check_output(['ollama','list'],text=True,timeout=30); log('ollama list',models)
except Exception as e: log('list err',e)
if 'qwen2.5:1.5b' not in models:
    log('pulling qwen2.5:1.5b')
    r=subprocess.run(['ollama','pull','qwen2.5:1.5b'],capture_output=True,text=True,timeout=1800)
    log('pull rc',r.returncode,(r.stdout+r.stderr)[-1500:])
log('models after',subprocess.check_output(['ollama','list'],text=True,timeout=30))
kf='/root/ai-api.key'
if not os.path.exists(kf): open(kf,'w').write('sk-'+secrets.token_hex(24)+'\n')
os.chmod(kf,0o600); key=open(kf).read().strip()
log('key file',kf,'mode',oct(os.stat(kf).st_mode)[-3:],'len',len(key))
proxy=r'''
import urllib.request,urllib.error,json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
KEY=open('/root/ai-api.key').read().strip()
class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        if self.path=='/health':
            b=b'{"ok":true,"model":"qwen2.5:1.5b"}'
            self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b); return
        self.handle_req()
    def do_POST(self): self.handle_req()
    def handle_req(self):
        auth=self.headers.get('Authorization','')
        given=auth[7:].strip() if auth.lower().startswith('bearer ') else self.headers.get('X-Api-Key','')
        if given!=KEY:
            b=b'{"error":"unauthorized"}'
            self.send_response(401); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b); return
        if not (self.path.startswith('/v1/') or self.path.startswith('/api/')):
            self.send_response(404); self.end_headers(); return
        n=int(self.headers.get('Content-Length') or 0)
        if n>1048576:
            self.send_response(413); self.end_headers(); return
        body=self.rfile.read(n) if n else None
        req=urllib.request.Request('http://127.0.0.1:11434'+self.path,data=body,method=self.command,headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=300) as r:
                data=r.read(); code=r.status; ct=r.headers.get('Content-Type','application/json')
        except urllib.error.HTTPError as e:
            data=e.read(); code=e.code; ct='application/json'
        except Exception as e:
            data=json.dumps({'error':str(e)}).encode(); code=502; ct='application/json'
        self.send_response(code); self.send_header('Content-Type',ct); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
ThreadingHTTPServer(('127.0.0.1',18081),H).serve_forever()
'''
open('/root/ai-proxy.py','w').write(proxy)
keep='''#!/bin/sh\nexport OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1\ncurl -sf -m 5 http://127.0.0.1:11434/api/tags >/dev/null 2>&1 || nohup ollama serve >>/root/ollama.log 2>&1 &\ncurl -sf -m 5 http://127.0.0.1:18081/health >/dev/null 2>&1 || nohup python3 /root/ai-proxy.py >>/root/ai-proxy.log 2>&1 &\n'''
open('/root/ai-keepalive.sh','w').write(keep); os.chmod('/root/ai-keepalive.sh',0o755)
subprocess.run(['/root/ai-keepalive.sh']); time.sleep(3)
try: cur=subprocess.check_output(['crontab','-l'],text=True,timeout=10)
except Exception: cur=''
line='* * * * * flock -n /tmp/ai-keepalive.lock /root/ai-keepalive.sh >>/root/ai-keepalive.log 2>&1'
if 'ai-keepalive' not in cur:
    p=subprocess.run(['crontab','-'],input=cur.rstrip()+'\n'+line+'\n',text=True,capture_output=True,timeout=10)
    log('crontab add',p.returncode,p.stderr)
try: log('crontab',subprocess.check_output(['crontab','-l'],text=True,timeout=10))
except Exception as e: log(e)
# cloudflared ingress
for f in glob.glob('/root/.cloudflared/*.yml')+glob.glob('/root/.cloudflared/*.yaml')+glob.glob('/etc/cloudflared/*.yml'):
    txt=open(f,errors='ignore').read(); log('cf config',f)
    for l in txt.splitlines():
        if any(k in l.lower() for k in ['hostname','service:','ingress']) and 'token' not in l.lower(): log(' ',l.rstrip()[:180])
    if 'ai.cqnb.kz.ci' not in txt:
        shutil.copy(f,f+'.bak-ai')
        rule='  - hostname: ai.cqnb.kz.ci\n    service: http://localhost:18081\n'
        if 'ingress:' in txt:
            txt=txt.replace('ingress:\n','ingress:\n'+rule,1)
        else:
            txt=txt.rstrip()+'\ningress:\n'+rule+'  - service: http_status:404\n'
        open(f,'w').write(txt); log('cf ingress added to',f)
        for pid,rss,cwd,cmd in procs():
            if 'cloudflared' in cmd:
                log('restart cloudflared',pid); os.kill(pid,signal.SIGTERM)
        time.sleep(3)
        if os.path.exists('/root/cf-tunnel-keepalive.sh'): subprocess.run(['sh','/root/cf-tunnel-keepalive.sh'])
        time.sleep(5)
try: log('proxy health',http('http://127.0.0.1:18081/health'))
except Exception as e: log('health err',e)
try: log('no key',http('http://127.0.0.1:18081/v1/models'))
except Exception as e: log('no key result',e)
payload=json.dumps({'model':'qwen2.5:1.5b','messages':[{'role':'user','content':'用中文一句话介绍你自己，并数到十。'}],'max_tokens':160,'stream':False}).encode()
t0=time.time(); code,data=http('http://127.0.0.1:18081/v1/chat/completions',payload,{'Content-Type':'application/json','Authorization':'Bearer '+key},timeout=300)
dt=time.time()-t0; obj=json.loads(data)
log('chat',code,round(dt,2),'s'); log('reply',obj['choices'][0]['message']['content']); log('usage',obj.get('usage'))
if obj.get('usage',{}).get('completion_tokens'): log('tokens/s approx',round(obj['usage']['completion_tokens']/dt,2))
payload2=json.dumps({'model':'qwen2.5:1.5b','messages':[{'role':'user','content':'写一首四句中文小诗，主题是秋天。'}],'stream':False,'options':{'num_predict':160}}).encode()
code,data=http('http://127.0.0.1:11434/api/chat',payload2,{'Content-Type':'application/json'},timeout=300)
o2=json.loads(data); log('eval',o2.get('eval_count'),o2.get('eval_duration'))
if o2.get('eval_count') and o2.get('eval_duration'): log('ollama tokens/s',round(o2['eval_count']/(o2['eval_duration']/1e9),2))
log('poem',o2.get('message',{}).get('content'))
show('final'); log('DONE')
