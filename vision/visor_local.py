"""Visor privado para la LAN; no sube imagenes a servicios externos."""
from collections import deque
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import parse_qs

LOGIN = '''<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>EcotecnIA · Acceso</title><style>body{font:18px system-ui;background:#10251f;color:#eef8ee;max-width:420px;margin:12vh auto;padding:24px}input,button{font:inherit;padding:14px;width:100%;box-sizing:border-box;margin:12px 0;border-radius:10px;border:0}button{background:#98e5a4}</style><h1>EcotecnIA</h1><p>Visor local del bote</p><form method="post" action="/login"><label>Clave del visor<input name="password" type="password" autocomplete="current-password" required></label><button>Entrar</button></form><p>Conecta este dispositivo a la misma red que la Raspberry.</p></html>'''
PAGE = '''<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>EcotecnIA · Visor local</title><style>*{box-sizing:border-box}body{font:16px system-ui;background:#0b1713;color:#edf7ee;margin:0;padding:18px}main{max-width:1000px;margin:auto}header{display:flex;justify-content:space-between;align-items:center}h1{font-size:28px}small{color:#a9bdaf}.panel{background:#172a22;border-radius:16px;padding:16px;margin:14px 0}#status{font-size:20px;color:#baf5c1}#video{position:relative;touch-action:none;line-height:0}img{width:100%;height:auto;display:block;border-radius:12px}canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:none}nav{display:flex;gap:10px;flex-wrap:wrap}button{font:inherit;border:0;border-radius:10px;padding:13px;background:#b1edba;color:#10251a}button:disabled{opacity:.5}#notice{min-height:26px;color:#ffdb8c}a{color:#c4eed0}</style><main><header><h1>EcotecnIA</h1><strong id="fresh">Cargando cámara…</strong></header><section class="panel"><div id="status">Conectando con la Raspberry...</div><small id="legend" hidden>El contorno rosa marca el cambio que impide el rearme.</small><p id="detail"></p><strong id="mode"></strong><p id="notice" role="status"></p></section><section id="video"><img id="feed" width="400" height="300" alt="Camara del bote"><canvas id="selection"></canvas></section><section class="panel"><nav><button id="move" disabled>Mover bote</button><button id="zone">1. Elegir zona</button><button id="background">2. Capturar fondo</button><button id="sample">Guardar muestra</button></nav><p>Para cambiar de lugar: fija la camara, elige la zona, retira objetos y manos y captura el fondo vacio. Para otro residuo, deja la zona vacia 1.5 segundos.</p><small id="model"></small></section></main><script>
const csrf=__CSRF__;let choosing=false,start=null,live=null;const canvas=document.querySelector('#selection'),ctx=canvas.getContext('2d'),notice=document.querySelector('#notice');let noticeUntil=0;
function say(text){notice.textContent=text;noticeUntil=Date.now()+5000}
async function command(payload){try{let r=await fetch('/command',{method:'POST',headers:{'Content-Type':'application/json','X-Ecotecnia-CSRF':csrf},body:JSON.stringify(payload)});let j=await r.json();if(!r.ok)throw Error(j.error||'No se pudo enviar');say(j.message)}catch(e){if(payload.action==='move')clicked=null;say(e.message)}}
function point(e){let r=canvas.getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))]}
document.querySelector('#zone').onclick=()=>{choosing=true;say('Arrastra un rectangulo sobre el video. En celular usa el dedo.');canvas.style.cursor='crosshair'};
canvas.onpointerdown=e=>{if(!choosing)return;e.preventDefault();start=point(e);canvas.setPointerCapture(e.pointerId)};
canvas.onpointermove=e=>{if(!start)return;let p=point(e);canvas.width=canvas.clientWidth;canvas.height=canvas.clientHeight;ctx.strokeStyle='#aaff80';ctx.lineWidth=3;ctx.strokeRect(start[0]*canvas.width,start[1]*canvas.height,(p[0]-start[0])*canvas.width,(p[1]-start[1])*canvas.height)};
canvas.onpointerup=e=>{if(!start)return;let p=point(e);let x=Math.min(start[0],p[0]),y=Math.min(start[1],p[1]),w=Math.abs(p[0]-start[0]),h=Math.abs(p[1]-start[1]);start=null;choosing=false;canvas.style.cursor='default';ctx.clearRect(0,0,canvas.width,canvas.height);if(w<.05||h<.07){say('Zona demasiado pequena; vuelve a elegir.');return}command({action:'roi',roi:[x,y,w,h]})};
document.querySelector('#background').onclick=()=>{if(confirm('La zona debe estar VACIA y la camara FIJA. ¿Capturar ese fondo?'))command({action:'background'})};
document.querySelector('#sample').onclick=()=>command({action:'sample'});
const move=document.querySelector('#move');
let clicked=null;
move.onclick=()=>{if(move.disabled||!live?.ticket)return;clicked=live.ticket;move.disabled=true;command({action:'move',ticket:clicked})};
const rearm=document.createElement('button');rearm.textContent='Rearmar prueba';rearm.hidden=true;rearm.onclick=()=>command({action:'rearm'});document.querySelector('nav').appendChild(rearm);setInterval(()=>{rearm.hidden=!live||live.wifi_state||live.serial!==false},700);
let lastFrame=0, lastSeq='', frameUrl='', statusFresh=0;
const feed=document.querySelector('#feed'), fresh=document.querySelector('#fresh');
async function refreshFrame(){
  let url='';
  try{
    const started=performance.now();
    const r=await fetch('/snapshot.jpg',{cache:'no-store',signal:AbortSignal.timeout(2200)});
    if(!r.ok)throw Error();
    const seq=r.headers.get('X-Frame-Sequence'), age=Number(r.headers.get('X-Frame-Age'));
    if(seq!==lastSeq){
      url=URL.createObjectURL(await r.blob());
      const next=new Image();next.src=url;await next.decode();
      feed.src=url;if(frameUrl)URL.revokeObjectURL(frameUrl);frameUrl=url;url='';
      lastFrame=started-age*1000;lastSeq=seq;
    }
  }catch(e){}finally{if(url)URL.revokeObjectURL(url);setTimeout(refreshFrame,240)}
}
refreshFrame();
setInterval(()=>{
  const elapsed=(performance.now()-lastFrame)/1000, ok=lastSeq && elapsed<2.5;
  fresh.textContent=ok?'● Cámara en vivo':lastSeq?'Imagen detenida · hace '+Math.floor(elapsed)+' s':'Esperando imagen…';
  fresh.style.color=ok?'#baf5c1':'#ffdb8c';
  if(!ok || performance.now()-statusFresh>2500)move.disabled=true;
},250);
async function refreshStatus(){try{let r=await fetch('/status',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(r.status===401){location.reload();return}let s=await r.json();live=s;statusFresh=performance.now();document.querySelector('#legend').hidden=!s.outline;if(!s.ticket)clicked=null;move.disabled=!lastSeq||performance.now()-lastFrame>2500||s.stale||!s.ticket||s.ticket===clicked;
move.textContent=s.ticket?'Mover bote · '+s.material:'Mover bote';
document.querySelector('#status').textContent=s.stale?'Camara sin imagen reciente. Espera o revisa la conexion.':s.status;document.querySelector('#detail').textContent=s.detail||'';document.querySelector('#mode').textContent=s.wifi_state?'ESP32 por Wi-Fi · '+s.wifi_state:s.serial?'ESP32 conectado · movimiento solo con el botón':s.manual?'Modo manual · esperando ESP32 por USB':'MODO PRUEBA · sin movimientos del bote';document.querySelector('#model').textContent='Modelo: '+(s.model||'');if(Date.now()>noticeUntil)notice.textContent=s.notification||''}catch(e){live=null;move.disabled=true;document.querySelector('#status').textContent='Visor sin conexión con la Raspberry';document.querySelector('#mode').textContent='ESP32 · estado desconocido'}finally{setTimeout(refreshStatus,600)}}
refreshStatus();
</script></html>'''


class Viewer:
    def __init__(self, root, bind='0.0.0.0', port=8765, password_file=None):
        self.root=Path(root)
        self.password_file=Path(password_file) if password_file else Path.home()/'.config/ecotecnia/visor_password'
        self.password_file.parent.mkdir(parents=True,exist_ok=True)
        if not self.password_file.exists():
            self.password_file.write_text(secrets.token_hex(6))
            self.password_file.chmod(0o600)
        self.password=self.password_file.read_text().strip()
        self.csrf=secrets.token_urlsafe(24)
        self.sessions=set()
        self.attempts={}
        self.lock=threading.Lock()
        self.commands=deque(maxlen=8)
        self.jpeg=None
        self.stamp=0.0
        self.sequence=0
        self.state={'status':'Iniciando camara y modelo','serial':False}
        self.active_streams=0
        self.closed=threading.Event()
        viewer=self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send(self,status,body,kind='application/json; charset=utf-8',headers=None):
                if isinstance(body,dict):body=json.dumps(body).encode()
                if isinstance(body,str):body=body.encode()
                self.send_response(status)
                self.send_header('Content-Type',kind)
                self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('X-Frame-Options','DENY')
                for key,value in (headers or {}).items():self.send_header(key,value)
                self.end_headers();self.wfile.write(body)
            def authorized(self):
                try:
                    cookies=SimpleCookie();cookies.load(self.headers.get('Cookie',''))
                    value=cookies['ecotecnia_session'].value
                    with viewer.lock:return value in viewer.sessions
                except (KeyError,ValueError):return False
            def do_GET(self):
                if self.path=='/health':
                    self.send(200,{'service':'ecotecnia','online':True});return
                authorized=self.authorized()
                if self.path=='/':
                    body=PAGE.replace('__CSRF__',json.dumps(viewer.csrf)) if authorized else LOGIN
                    self.send(200,body,'text/html; charset=utf-8');return
                if not authorized:self.send(401,{'error':'Acceso requerido'});return
                if self.path=='/status':
                    with viewer.lock:
                        status=dict(viewer.state);status['stale']=time.monotonic()-viewer.stamp>3
                    self.send(200,status);return
                if self.path=='/snapshot.jpg':
                    with viewer.lock:
                        frame=viewer.jpeg
                        headers={'X-Frame-Sequence':str(viewer.sequence),'X-Frame-Age':str(round(time.monotonic()-viewer.stamp,3))}
                    self.send(200,frame,'image/jpeg',headers=headers) if frame else self.send(503,{'error':'Camara iniciando'})
                    return
                if self.path=='/stream':
                    with viewer.lock:
                        if viewer.active_streams>=4:self.send(503,{'error':'Demasiados visores abiertos'});return
                        viewer.active_streams+=1
                    try:
                        self.send_response(200);self.send_header('Content-Type','multipart/x-mixed-replace; boundary=frame')
                        self.send_header('Cache-Control','no-store');self.end_headers()
                        self.connection.settimeout(5)
                        last=-1
                        while not viewer.closed.wait(0.2):
                            with viewer.lock:frame=viewer.jpeg;seq=viewer.sequence;stamp=viewer.stamp
                            if frame is None or seq==last:continue
                            if time.monotonic()-stamp>3:break
                            last=seq
                            self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(frame)).encode()+b'\r\n\r\n'+frame+b'\r\n')
                            self.wfile.flush()
                    except (OSError,ConnectionError):pass
                    finally:
                        with viewer.lock:viewer.active_streams-=1
                    return
                self.send(404,{'error':'No encontrado'})
            def do_POST(self):
                try:
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=4096:self.send(400,{'error':'Solicitud invalida'});return
                    content=self.rfile.read(size)
                    if self.path=='/login':
                        ip=self.client_address[0];now=time.monotonic()
                        with viewer.lock:
                            attempts=[t for t in viewer.attempts.get(ip,[]) if now-t<60]
                            viewer.attempts[ip]=attempts
                            limited=len(attempts)>=10
                        if limited:self.send(429,{'error':'Espera un minuto antes de volver a intentar'});return
                        password=parse_qs(content.decode()).get('password',[''])[0]
                        if not hmac.compare_digest(password,viewer.password):
                            with viewer.lock:viewer.attempts[ip].append(now)
                            self.send(403,'Clave incorrecta. Vuelve atras para intentar.','text/plain; charset=utf-8');return
                        session=secrets.token_urlsafe(32)
                        with viewer.lock:
                            if len(viewer.sessions)>=20:viewer.sessions.clear()
                            viewer.sessions.add(session)
                        self.send(303,b'',headers={'Location':'/','Set-Cookie':f'ecotecnia_session={session}; HttpOnly; SameSite=Strict; Path=/'})
                        return
                    if self.path!='/command':self.send(404,{'error':'No encontrado'});return
                    if not self.authorized():self.send(401,{'error':'Acceso requerido'});return
                    if not hmac.compare_digest(self.headers.get('X-Ecotecnia-CSRF',''),viewer.csrf):self.send(403,{'error':'Solicitud no autorizada'});return
                    origin=self.headers.get('Origin')
                    if origin is not None and origin!='http://'+self.headers.get('Host',''):
                        self.send(403,{'error':'Origen no autorizado'});return
                    data=json.loads(content)
                    if data.get('action') not in ('roi','background','sample','rearm','move'):
                        self.send(400,{'error':'Accion invalida'});return
                    if data['action']=='rearm':
                        with viewer.lock:allowed=not viewer.state.get('wifi_state') and viewer.state.get('serial') is False and viewer.jpeg is not None
                        if not allowed:
                            self.send(403,{'error':'Rearme manual disponible solo en modo prueba'});return
                    if data['action']=='roi':
                        roi=data.get('roi')
                        if not isinstance(roi,list) or len(roi)!=4 or not all(isinstance(v,(int,float)) and 0<=v<=1 for v in roi):
                            self.send(400,{'error':'Zona invalida'});return
                        x,y,w,h=roi
                        if w<=0 or h<=0 or x+w>1.001 or y+h>1.001:self.send(400,{'error':'Zona fuera de imagen'});return
                    with viewer.lock:
                        if len(viewer.commands)>=8:self.send(429,{'error':'Espera a terminar la accion anterior'});return
                        if data['action']=='move':
                            ticket=data.get('ticket')
                            if not ticket or ticket!=viewer.state.get('ticket') or time.monotonic()-viewer.stamp>=2:
                                self.send(409,{'error':'El objeto ya cambio. Revisa el visor.'});return
                            data['received']=time.monotonic()
                        viewer.commands.append(data)
                    self.send(202,{'message':'Solicitud recibida; espera la confirmacion del detector.'})
                except (ValueError,TypeError,UnicodeError):self.send(400,{'error':'Solicitud invalida'})
        self.server=ThreadingHTTPServer((bind,port),Handler)
        self.server.daemon_threads=True
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def publish(self, jpeg, state):
        with self.lock:
            self.jpeg=jpeg;self.state=dict(state);self.stamp=time.monotonic();self.sequence+=1

    def drain(self):
        with self.lock:
            command=self.commands.popleft() if self.commands else None
        return command

    def close(self):
        self.closed.set();self.server.shutdown();self.server.server_close();self.thread.join(2)
