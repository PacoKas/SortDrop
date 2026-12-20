"""Control HTTP local del ESP32. Un clic produce como maximo un POST."""
import http.client
import json
import socket
import threading
import time
from pathlib import Path

class MotorWifi:
    def __init__(self):
        self.key = (Path.home()/'.config/ecotecnia/controller.key').read_text().strip()
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.last = ('SIN CONEXION', None, None, 0)
        self.thread = threading.Thread(target=self.poll, daemon=True)
        self.thread.start()

    def request(self, ip, method, path, body=None, nonce=None):
        conn = http.client.HTTPConnection(ip, timeout=1.2)
        headers = {'X-Bote-Key':self.key}
        if nonce:
            headers['X-Bote-Nonce'] = nonce
        try:
            conn.request(method, path, body, headers)
            r = conn.getresponse()
            return r.status, r.read(512).decode()
        finally:
            conn.close()

    def poll(self):
        ip = None
        misses = 0
        while not self.stop.is_set():
            try:
                if ip is None:
                    ip = socket.gethostbyname('ecotecnia-motor.local')
                code, body = self.request(ip, 'GET', '/status')
                s = json.loads(body)
                if code != 200 or s.get('device') != 'ecotecnia-esp32' or s['state'] not in ('LISTO','OCUPADO','FALLA') or len(s['nonce']) != 32:
                    raise ValueError('Respuesta inesperada')
                misses = 0
                snapshot = (s['state'], ip, s['nonce'], time.monotonic())
            except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
                misses += 1
                if misses >= 3:
                    ip = None
                snapshot = ('RECONECTANDO' if misses < 3 else 'SIN CONEXION',None,None,time.monotonic())
            with self.lock:
                self.last = snapshot
            self.stop.wait(0.5)

    def snapshot(self):
        with self.lock:
            state = self.last
        return state if time.monotonic()-state[3]<2 else ('SIN CONEXION',None,None,0)

    def send(self, digit):
        state, ip, nonce, _ = self.snapshot()
        if state != 'LISTO':
            return 'ESP32: '+state+'. Orden descartada.'
        try:
            code, reply = self.request(ip,'POST','/move',digit.encode('ascii'),nonce)
        except (OSError, http.client.HTTPException, ValueError):
            return 'Sin confirmacion del ESP32. Comprueba el bote antes de repetir.'
        if code == 200 and reply == 'ACEPTADA':
            return f'ESP32 acepto la orden {digit}.'
        if reply in ('OCUPADO','VENCIDA'):
            return 'ESP32: '+reply+'. Orden descartada.'
        return 'Sin confirmacion del ESP32. Comprueba el bote antes de repetir.'

    def close(self):
        self.stop.set()
