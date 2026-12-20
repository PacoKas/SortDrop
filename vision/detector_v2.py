"""Prueba del detector: no acciona hardware salvo con --serial explicito."""
import uuid
import argparse
import json
from collections import deque
from pathlib import Path
import threading
import time
import os


class Decision:
    """Confirmacion temporal; el retiro depende de presencia, no de YOLO."""
    def __init__(self):
        self.history = deque()
        self.waiting = False
        self.empty_since = None
        self.last_box = None
        self.confirmed_class = None
        self.ticket = None

    def reset(self):
        self.__init__()

    def rearm_test(self, serial_enabled):
        if serial_enabled:
            return False
        self.reset()
        return True

    def update(self, now, occupied, detection=None):
        if not occupied:
            self.history.clear()
            self.last_box = None
            if self.empty_since is None:
                self.empty_since = now
            if self.waiting and now - self.empty_since >= 1.5:
                self.waiting = False
                self.confirmed_class = None
                self.ticket = None
            return None
        self.empty_since = None
        if self.waiting:
            return None
        while self.history and now - self.history[0][0] > 2.5:
            self.history.popleft()
        if detection is None:
            # Un fallo aislado no borra toda la evidencia.
            return None
        cls, box = detection
        if self.last_box is not None:
            ax, ay, bx, by = self.last_box
            x1, y1, x2, y2 = box
            intersection = max(0, min(bx, x2) - max(ax, x1)) * max(0, min(by, y2) - max(ay, y1))
            union = (bx-ax)*(by-ay) + (x2-x1)*(y2-y1) - intersection
            if intersection / max(union, 1) < 0.25:
                self.history.clear()
        self.last_box = box
        self.history.append((now, cls))
        votes = sum(c == cls for _, c in self.history)
        matching = [t for t, c in self.history if c == cls]
        if votes >= 3 and votes / len(self.history) >= 0.75 and now - matching[0] >= 1.0:
            self.waiting = True
            self.confirmed_class = cls
            self.ticket = uuid.uuid4().hex
            self.history.clear()
            return cls
        return None


    def send_manual(self, ticket, port, current_class, wifi=None):
        if not ticket or ticket != self.ticket or self.empty_since is not None:
            return 'Solicitud vencida. Revisa el objeto actual.'
        if current_class != self.confirmed_class or (port is None and wifi is None):
            return 'Espera una deteccion coincidente y el ESP32 conectado.'
        self.ticket = None
        digit = str(self.confirmed_class + 1)
        if wifi is not None:
            return wifi.send(digit)
        try:
            if port.write(digit.encode('ascii')) != 1:
                raise OSError('escritura incompleta')
        except OSError:
            return 'Envio incierto. Revisa el bote antes de otra prueba.'
        return f'Orden {digit} enviada al ESP32. Retira el objeto.' 


class Camera:
    """Lee continuamente y conserva solo el cuadro mas reciente."""
    def __init__(self, cv2, index):
        self.cap = cv2.VideoCapture(index)
        if not self.cap.isOpened():
            self.cap.release()
            raise RuntimeError('No se pudo abrir la camara')
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.lock = threading.Lock()
        self.frame = None
        self.sequence = 0
        self.stamp = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            ok, frame = self.cap.read()
            if not ok:
                self.stop.wait(0.03)
                continue
            with self.lock:
                self.frame = frame
                self.sequence += 1
                self.stamp = time.monotonic()

    def read(self):
        with self.lock:
            return (None if self.frame is None else self.frame.copy(), self.sequence, self.stamp)

    def close(self):
        self.stop.set()
        self.thread.join(2)
        if not self.thread.is_alive():
            self.cap.release()


def main():
    os.environ.setdefault('QT_QPA_FONTDIR', '/usr/share/fonts/truetype/dejavu')
    import cv2
    import numpy as np
    from ultralytics import YOLO

    parser = argparse.ArgumentParser(description=__doc__)
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument('--motor-wifi', action='store_true')
    transport.add_argument('--serial', action='store_true', help='Permitir ordenes al ESP32')
    parser.add_argument('--port', default='/dev/ttyUSB0')
    parser.add_argument('--camera', default='0', help='Indice o ruta estable /dev/v4l/by-id/...')
    parser.add_argument('--conf', type=float, default=0.50)
    parser.add_argument('--model', default='best_ncnn_model')
    parser.add_argument('--web', action='store_true', help='Visor local para celular/laptop')
    parser.add_argument('--headless', action='store_true', help='Funcionar sin pantalla ni sesion grafica')
    parser.add_argument('--bind', default='0.0.0.0')
    parser.add_argument('--web-port', type=int, default=8765)
    parser.add_argument('--reuse-calibration', action='store_true', help='Reutilizar fondo y zona de la ultima prueba; recalibrar si se movio la camara')
    args = parser.parse_args()
    if not 0 < args.conf <= 1:
        parser.error('--conf debe estar entre 0 y 1')
    if args.headless and not args.web:
        parser.error('--headless requiere --web para poder calibrar')
    if (args.serial or args.motor_wifi) and not args.web:
        parser.error('--serial requiere --web para el movimiento manual')
    root = Path(__file__).resolve().parent
    model_path=Path(args.model)
    if not model_path.is_absolute():model_path=root/model_path
    model_path=model_path.resolve()
    model = YOLO(str(model_path), task='detect')
    viewer = None
    if args.web:
        from visor_local import Viewer
        viewer=Viewer(root,args.bind,args.web_port)
    last_publish=0.0
    camera = Camera(cv2, int(args.camera) if args.camera.isdigit() else args.camera)
    decision = Decision()
    roi = None
    background = None
    last_sequence = -1
    wifi = None
    if args.motor_wifi:
        from motor_wifi import MotorWifi
        wifi = MotorWifi()
    serial_port = None
    serial_ready_at = 0.0
    retry_at = 0.0
    status = 'R: seleccionar zona de entrada'
    notification = ''
    notification_until = 0.0
    commands = deque()
    buttons = [('ZONA', 'r'), ('FONDO', 'b'), ('MUESTRA', 's'), ('REARMAR', 'n'), ('SALIR', 'q')]
    from paper_reference import PaperReference
    folder = root / 'pruebas_v2'
    paper_reference = PaperReference(folder)
    paper_class = next(i for i,name in model.names.items() if name.upper() == 'PAPER')
    folder.mkdir(exist_ok=True)
    saved_calibration = None
    if args.reuse_calibration:
        try:
            saved_calibration = json.loads((folder/'calibracion.json').read_text())
        except (OSError, ValueError):
            pass
    window = 'EcotecnIA v2 - PRUEBA' if not args.serial else 'EcotecnIA v2 - ESP32'
    if not args.headless:
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window, 960, 720)
    def mouse(event, mx, my, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN and 115 <= my <= 155:
            index = mx // 128
            if 0 <= index < len(buttons):
                commands.append(ord(buttons[index][1]))
    if not args.headless:cv2.setMouseCallback(window, mouse)
    try:
        if args.serial:
            import serial
        while True:
            now = time.monotonic()
            if args.serial and now >= retry_at:
                retry_at = now + 1
                if serial_port is not None and not Path(args.port).exists():
                    serial_port.close()
                    serial_port = None
                    decision.reset()
                if serial_port is None and Path(args.port).exists():
                    try:
                        serial_port = serial.Serial(args.port, 115200, timeout=0.1, write_timeout=1, exclusive=True)
                        serial_ready_at = now + 2
                        decision.reset()
                    except (OSError, serial.SerialException):
                        pass
            ready_port = serial_port if now >= serial_ready_at else None
            wifi_state = wifi.snapshot()[0] if wifi else None
            motor_ready = wifi_state == "LISTO" or ready_port is not None
            current_class = None
            frame, sequence, stamp = camera.read()
            now = time.monotonic()
            if frame is None:
                if not args.headless and cv2.waitKey(20) & 0xff == ord('q'):
                    break
                if args.headless:time.sleep(0.02)
                continue
            if sequence == last_sequence:
                if now - stamp > 2:
                    decision.reset()
                    background = None
                    status = 'Camara detenida. Recalibrar con B.'
                if not args.headless and cv2.waitKey(10) & 0xff == ord('q'):
                    break
                if args.headless:time.sleep(0.01)
                continue
            last_sequence = sequence
            if saved_calibration is not None:
                saved_roi = tuple(map(int,saved_calibration['roi']))
                sx,sy,sw,sh=saved_roi
                saved_background = cv2.imread(str(folder/'ultimo_fondo.jpg'))
                shape_matches = saved_calibration.get('frame_shape',list(frame.shape)) == list(frame.shape)
                if shape_matches and sx>=0 and sy>=0 and sw>=32 and sh>=32 and sx+sw<=frame.shape[1] and sy+sh<=frame.shape[0] and saved_background is not None and saved_background.shape==(240,320,3):
                    roi=saved_roi
                    background=cv2.GaussianBlur(saved_background,(7,7),0)
                    notification='Fondo reutilizado. Si moviste camara, recalibra.'
                    notification_until=time.monotonic()+6
                    print('FONDO_REUTILIZADO',roi,flush=True)
                saved_calibration=None
            shown = frame.copy()
            change_outline = None
            detail = 'Sin calibrar'
            if roi is not None:
                x, y, w, h = roi
                crop = frame[y:y+h, x:x+w]
                cv2.rectangle(shown, (x,y), (x+w,y+h), (0,255,255), 2)
                if background is not None:
                    small = cv2.GaussianBlur(cv2.resize(crop, (320,240)), (7,7), 0)
                    difference = np.max(cv2.absdiff(small, background), axis=2)
                    changed = (difference > 35).astype(np.uint8) * 255
                    changed = cv2.morphologyEx(changed, cv2.MORPH_OPEN, np.ones((3,3), np.uint8))
                    contours, _ = cv2.findContours(changed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    area = max((cv2.contourArea(c) for c in contours), default=0) / (320*240)
                    occupied = area >= 0.015
                    candidate = None
                    confidence = 0.0
                    inference_ms = 0.0
                    if occupied:
                        started = time.monotonic()
                        result = model(crop, conf=0.15, imgsz=320, verbose=False)[0]
                        inference_ms = 1000*(time.monotonic()-started)
                        if time.monotonic() - stamp > 2:
                            decision.reset()
                            status = 'Imagen atrasada: sin confirmar'
                            continue
                        for box in sorted(result.boxes, key=lambda b: float(b.conf[0]), reverse=True):
                            x1,y1,x2,y2 = map(int, box.xyxy[0].tolist())
                            x1=max(0,x1); y1=max(0,y1); x2=min(w,x2); y2=min(h,y2)
                            fraction = max(0,x2-x1)*max(0,y2-y1)/(w*h)
                            # Rechazar cajas gigantes y exigir cambio real dentro de la caja.
                            a,b = int(x1*320/w),int(y1*240/h)
                            c,d = min(320,int(x2*320/w)),min(240,int(y2*240/h))
                            patch = changed[b:d,a:c]
                            support = float(np.mean(patch > 0)) if patch.size else 0
                            if fraction < 0.003 or fraction > 0.85 or support < 0.12:
                                continue
                            cls=int(box.cls[0]); confidence=float(box.conf[0])
                            label=f'{model.names[cls]} {confidence:.0%}'
                            color=(0,255,0) if confidence >= args.conf else (0,190,255)
                            cv2.rectangle(shown,(x+x1,y+y1),(x+x2,y+y2),color,2)
                            cv2.putText(shown,label,(x+x1,max(25,y+y1-5)),0,0.6,color,2)
                            if confidence >= args.conf:
                                candidate=(cls,(x1,y1,x2,y2))
                            break
                    reference_box = paper_reference.locate(crop, changed) if occupied else None
                    if reference_box is not None:
                        candidate = (paper_class, reference_box)
                        x1,y1,x2,y2 = reference_box
                        shown[y:y+h,x:x+w] = crop
                        cv2.rectangle(shown,(x+x1,y+y1),(x+x2,y+y2),(0,255,0),2)
                        cv2.putText(shown,'PAPER (muestra)',(x+x1,max(25,y+y1-5)),0,0.6,(0,255,0),2)
                    current_class = candidate[0] if candidate else None
                    confirmed = decision.update(time.monotonic(), occupied, candidate)
                    if confirmed is not None:
                        material=model.names[confirmed]
                        status=f'Confirmado: {material}. Retirar objeto.'
                        print(f'CONFIRMADO {material} conf={confidence:.3f} serial={args.serial}',flush=True)
                    elif decision.waiting:
                        status=f'CONFIRMADO: {model.names[decision.confirmed_class]}. Retira objeto/mano.'
                    elif occupied:
                        status=f'Objeto/cambio presente. Evidencias: {len(decision.history)}'
                    else:
                        status='Zona vacia. Listo para otro objeto.'
                    detail=f'Cambio {area:.1%} | confianza {confidence:.0%}/{args.conf:.0%} | IA {inference_ms:.0f} ms'
                    if decision.waiting:
                        if occupied and contours:
                            change_outline = max(contours, key=cv2.contourArea)
                        elapsed=0 if decision.empty_since is None else time.monotonic()-decision.empty_since
                        detail=f'Esperando retiro | cambio {area:.1%} (umbral 1.5%) | vacia {min(elapsed,1.5):.1f}/1.5 s | IA {confidence:.0%}'
                    if reference_box is not None:
                        detail += ' | PAPEL por muestra visual'
            canvas = np.zeros((shown.shape[0]+165, max(640, shown.shape[1]), 3), dtype=np.uint8)
            canvas[165:165+shown.shape[0],:shown.shape[1]] = shown
            visible = notification if time.monotonic() < notification_until else status
            for i,text in enumerate([visible,detail,'ESP32: SOLO BOTON MANUAL' if (args.serial or wifi) else 'MODO PRUEBA: sin ordenes al ESP32', 'Selecciona zona; retira objetos/manos; captura FONDO.']):
                cv2.putText(canvas,text,(10,22+27*i),0,0.52,(80,255,80) if i == 0 else (255,255,255),1)
            for index,(label,_) in enumerate(buttons):
                left = index*128
                cv2.rectangle(canvas,(left+3,115),(left+124,155),(70,70,70),-1)
                cv2.putText(canvas,label,(left+9,141),0,0.52,(255,255,255),1)
            if viewer and time.monotonic()-last_publish>=0.2:
                scale = min(1.0, 400 / shown.shape[1])
                preview = cv2.resize(shown, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                if change_outline is not None:
                    points = change_outline * np.array([w/320, h/240]) + [x, y]
                    cv2.polylines(preview, [np.int32(points * scale)], True, (220,80,255), 2)
                success,encoded=cv2.imencode('.jpg',preview,[cv2.IMWRITE_JPEG_QUALITY,52])
                if success:
                    viewer.publish(encoded.tobytes(),{'status':status,'detail':detail,'notification':notification if time.monotonic()<notification_until else '', 'serial':ready_port is not None,'manual':args.serial or args.motor_wifi,'wifi_state':wifi_state,'outline':change_outline is not None,
                        'ticket':decision.ticket if motor_ready and current_class is not None and current_class == decision.confirmed_class else None,
                        'material':model.names[decision.confirmed_class] if decision.confirmed_class is not None else None,'calibrated':background is not None,'roi':roi,'width':frame.shape[1],'height':frame.shape[0],'model':model_path.parent.name+'/'+model_path.name})
                last_publish=time.monotonic()
            if not args.headless:
                cv2.imshow(window, canvas)
                key=cv2.waitKey(1) & 0xff
            else:
                key=-1
            remote_roi=None
            if viewer:
                remote=viewer.drain()
                if remote:
                    if remote['action']=='move':
                        if time.monotonic()-stamp < 2 and time.monotonic()-remote['received'] < 2:
                            notification=decision.send_manual(remote['ticket'], ready_port, current_class, wifi)
                        else:
                            notification='Solicitud vencida. Revisa la imagen.'
                        notification_until=time.monotonic()+6
                        print(notification,flush=True)
                    elif remote['action']=='roi':
                        rx,ry,rw,rh=remote['roi']
                        fw,fh=frame.shape[1],frame.shape[0]
                        remote_roi=(int(rx*fw),int(ry*fh),min(int(rw*fw),fw-int(rx*fw)),min(int(rh*fh),fh-int(ry*fh)))
                        key=ord('r')
                    else:key=ord({'background':'b','sample':'s','rearm':'n'}[remote['action']])
            if commands:
                key = commands.popleft()
            if ord('A') <= key <= ord('Z'):
                key += 32
            if key == ord('q'):
                break
            if key == ord('n'):
                allowed=decision.rearm_test(wifi is not None or serial_port is not None)
                notification='PRUEBA REARMADA. Puedes mostrar otro objeto.' if allowed else 'Rearme manual disponible solo en modo prueba.'
                notification_until=time.monotonic()+5
                print(notification,flush=True)
            if key == ord('r'):
                if remote_roi is not None:
                    chosen=remote_roi
                elif args.headless:
                    continue
                else:
                    chosen=cv2.selectROI('Selecciona zona - ENTER confirma',frame,False,False)
                    cv2.destroyWindow('Selecciona zona - ENTER confirma')
                if chosen[2] >= 32 and chosen[3] >= 32:
                    roi=tuple(map(int,chosen)); background=None; decision.reset()
                    status='Retira objetos/manos; B para capturar fondo vacio'
                    print('ZONA',roi,flush=True)
                else:
                    notification='Zona cancelada o demasiado pequena; pulsa ZONA'
                    notification_until=time.monotonic()+5
            if key == ord('b') and roi is None:
                notification='Primero pulsa ZONA y confirma con ENTER'
                notification_until=time.monotonic()+5
            if key == ord('b') and roi is not None:
                x,y,w,h=roi
                samples=[]; seen=-1; limit=time.monotonic()+3
                while len(samples)<15 and time.monotonic()<limit:
                    fresh,number,ts=camera.read()
                    if fresh is not None and number != seen and time.monotonic()-ts<0.5:
                        samples.append(cv2.resize(fresh[y:y+h,x:x+w],(320,240)))
                        seen=number
                    if args.headless:time.sleep(0.03)
                    else:cv2.waitKey(30)
                if len(samples)>=10:
                    reference=np.median(samples,axis=0).astype(np.uint8)
                    background=cv2.GaussianBlur(reference,(7,7),0)
                    decision.reset(); status='Fondo capturado. Listo.'
                    notification='FONDO CAPTURADO. Ahora coloca un objeto.'
                    notification_until=time.monotonic()+5
                    cv2.imwrite(str(folder/'ultimo_fondo.jpg'),reference)
                    (folder/'calibracion.json').write_text(json.dumps({'roi':roi,'time':time.time(),'samples':len(samples),'frame_shape':list(frame.shape)}))
                    print('FONDO_CAPTURADO',roi,len(samples),flush=True)
                else:
                    background=None; status='No se pudo calibrar; revisar camara'
                    notification=status; notification_until=time.monotonic()+5
                    print('ERROR_CALIBRACION',len(samples),flush=True)
            if key == ord('s'):
                tag=time.strftime('%Y%m%d_%H%M%S')
                raw_ok=cv2.imwrite(str(folder/f'muestra_{tag}.jpg'),frame)
                view_ok=cv2.imwrite(str(folder/f'vista_{tag}.jpg'),canvas)
                notification=f'MUESTRA GUARDADA {tag}' if raw_ok and view_ok else 'ERROR al guardar muestra'
                notification_until=time.monotonic()+5
                print(notification,flush=True)
    finally:
        if wifi: wifi.close()
        camera.close()
        if viewer:viewer.close()
        if not args.headless:cv2.destroyAllWindows()
        if serial_port is not None:
            serial_port.close()


if __name__ == '__main__':
    main()
