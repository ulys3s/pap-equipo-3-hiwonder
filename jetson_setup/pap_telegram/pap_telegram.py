#!/usr/bin/env python3
"""Bot Telegram restringido para el JetAuto PAP."""

import json
import logging
import os
import re
import secrets
import subprocess
import time
import unicodedata
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Lock, Thread


TOKEN_FILE = os.environ.get("PAP_TELEGRAM_TOKEN_FILE", "/home/ulisex/.config/openclaw/telegram-token")
ALLOWED_USERS = {
    int(value) for value in os.environ.get("PAP_TELEGRAM_ALLOWED_USERS", "").split(",") if value.strip()
}
OPENCLAW_BIN = os.environ.get(
    "PAP_OPENCLAW_BIN", "/home/ulisex/.nvm/versions/node/v22.23.2/bin/openclaw"
)
OUTBOX_DIRECTORY = os.environ.get("PAP_TELEGRAM_OUTBOX", "/var/lib/pap-telegram/outbox")
POWEROFF_CONFIRM_SECONDS = 90
POWEROFF_COMMAND = ("/usr/bin/sudo", "-n", "/usr/bin/systemctl", "poweroff")
ALLOWED_ARTIFACT_ROOTS = (
    "/var/lib/pap-robot/maps/",
    "/var/lib/pap-robot/captures/",
)
CLASS_NAMES = {
    "person": "persona", "backpack": "mochila", "tv": "pantalla",
    "chair": "silla", "bottle": "botella", "cup": "taza",
    "laptop": "computadora portátil", "cell phone": "teléfono",
    "book": "libro", "clock": "reloj", "dog": "perro", "cat": "gato",
    "refrigerator": "refrigerador", "couch": "sofá", "dining table": "mesa",
    "potted plant": "planta", "suitcase": "maleta", "handbag": "bolsa",
}
TARGET_ALIASES = {
    "mochila": "backpack", "persona": "person", "silla": "chair",
    "botella": "bottle", "taza": "cup", "computadora": "laptop",
    "portatil": "laptop", "telefono": "cell phone", "celular": "cell phone",
    "libro": "book", "perro": "dog", "gato": "cat", "maleta": "suitcase",
    "refrigerador": "refrigerator", "refri": "refrigerator",
}


def normalize(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9.,/ -]+", " ", text).strip()


def numeric_value(text, units):
    match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*(?:" + units + r")", text)
    return float(match.group(1).replace(",", ".")) if match else None


def requested_target(text):
    for spanish, coco_name in TARGET_ALIASES.items():
        if re.search(r"\b" + re.escape(spanish) + r"\b", text):
            return coco_name, spanish
    return None, None


def robot_call(*arguments):
    proc = subprocess.run(
        ["/usr/local/bin/jetautoctl", *map(str, arguments)],
        text=True, capture_output=True, timeout=980, check=False,
    )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "error": proc.stderr.strip() or "respuesta inválida del robot"}


def battery_text(raw):
    if raw is None:
        return "La lectura de batería todavía no está disponible."
    volts = raw / 1000.0 if raw > 100 else float(raw)
    percentage = round(max(0.0, min(100.0, (volts - 10.9) / 1.6 * 100.0)))
    return f"La batería marca {volts:.2f} voltios, aproximadamente {percentage} por ciento."


def status_text(data):
    if not data.get("ok"):
        return "No pude leer el estado: " + data.get("error", "error desconocido")
    parts = [battery_text(data.get("battery_raw"))]
    parts.append("Software armado" if data.get("armed") else "Software desarmado")
    parts.append("LiDAR listo" if data.get("lidar_ready") else "LiDAR no disponible")
    parts.append("cámara lista" if data.get("camera_ready") else "cámara no disponible")
    parts.append("SLAM listo" if data.get("map_ready") else "SLAM aún sin mapa")
    return ". ".join(parts) + "."


def vision_text(data):
    if not data.get("ok"):
        return "No pude consultar la cámara: " + data.get("error", "error desconocido")
    objects = data.get("objects", [])
    if not objects:
        return "La cámara funciona, pero no detecté objetos conocidos."
    descriptions = []
    for item in objects[:8]:
        name = CLASS_NAMES.get(item.get("class"), item.get("class", "objeto"))
        distance = item.get("distance_m")
        descriptions.append(name if distance is None else f"{name} a unos {distance:.1f} metros")
    return "Veo " + ", ".join(descriptions) + "."


class TelegramBot:
    def __init__(self):
        if not ALLOWED_USERS:
            raise RuntimeError("PAP_TELEGRAM_ALLOWED_USERS está vacío")
        with open(TOKEN_FILE, encoding="utf-8") as stream:
            self.token = stream.read().strip()
        self.base = f"https://api.telegram.org/bot{self.token}/"
        self.offset = 0
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pap-telegram")
        self.poweroff_lock = Lock()
        self.poweroff_requests = {}
        os.makedirs(OUTBOX_DIRECTORY, mode=0o700, exist_ok=True)
        self.outbox_thread = Thread(target=self.process_outbox, daemon=True, name="pap-telegram-outbox")

    def api(self, method, fields=None, timeout=45):
        payload = urllib.parse.urlencode(fields or {}).encode()
        request = urllib.request.Request(self.base + method, data=payload)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.load(response)
        if not result.get("ok"):
            raise RuntimeError(str(result))
        return result.get("result")

    def send(self, chat_id, text):
        self.api("sendMessage", {"chat_id": chat_id, "text": text[:4000]})

    def send_file(self, chat_id, path, method="sendDocument", field="document", caption=None):
        boundary = "----pap" + uuid.uuid4().hex
        parts = []
        for key, value in (("chat_id", str(chat_id)), ("caption", caption or "")):
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode())
        filename = os.path.basename(path)
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode()
        )
        with open(path, "rb") as stream:
            parts.append(stream.read())
        parts.append(f"\r\n--{boundary}--\r\n".encode())
        request = urllib.request.Request(self.base + method, data=b"".join(parts))
        request.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.load(response)
        if not result.get("ok"):
            raise RuntimeError(str(result))

    def safe_artifact(self, path):
        real_path = os.path.realpath(path)
        if not any(real_path.startswith(root) for root in ALLOWED_ARTIFACT_ROOTS):
            raise RuntimeError("ruta de archivo no permitida")
        if not os.path.isfile(real_path):
            raise RuntimeError("el archivo solicitado no existe")
        return real_path

    def process_outbox(self):
        """Deliver artifacts queued by the offline voice process."""
        while True:
            jobs = sorted(
                os.path.join(OUTBOX_DIRECTORY, name)
                for name in os.listdir(OUTBOX_DIRECTORY)
                if name.endswith(".json")
            )
            if not jobs:
                time.sleep(0.5)
                continue
            for job_path in jobs:
                try:
                    with open(job_path, encoding="utf-8") as stream:
                        job = json.load(stream)
                    chat_id = int(job.get("chat_id") or min(ALLOWED_USERS))
                    if chat_id not in ALLOWED_USERS:
                        raise RuntimeError("destinatario no autorizado")
                    kind = job.get("kind")
                    if job.get("text"):
                        self.send(chat_id, str(job["text"]))
                    if kind == "photo":
                        self.send_file(
                            chat_id,
                            self.safe_artifact(job["path"]),
                            method="sendPhoto",
                            field="photo",
                            caption=job.get("caption"),
                        )
                    elif kind == "document":
                        self.send_file(
                            chat_id,
                            self.safe_artifact(job["path"]),
                            caption=job.get("caption"),
                        )
                    elif kind != "message":
                        raise RuntimeError("tipo de envío no permitido")
                    os.unlink(job_path)
                except Exception:
                    logging.exception("No se pudo procesar %s", job_path)
                    failed_path = job_path + ".failed"
                    try:
                        os.replace(job_path, failed_path)
                    except OSError:
                        pass

    def general_answer(self, text):
        prompt = "Responde en español, de manera breve y sin usar herramientas: " + text
        proc = subprocess.run(
            [OPENCLAW_BIN, "agent", "--agent", "main", "--session-id", "pap-telegram-local",
             "--message", prompt, "--thinking", "off", "--timeout", "150", "--json"],
            text=True, capture_output=True, timeout=165, check=False,
            env={**os.environ, "HOME": "/home/ulisex"},
        )
        raw = proc.stdout.strip()
        data = json.loads(raw[raw.find("{"):])
        answer = " ".join(item.get("text", "") for item in data.get("result", {}).get("payloads", []))
        return answer.strip() or "No obtuve una respuesta del modelo local."

    def request_poweroff(self, user_id):
        code = "%06d" % secrets.randbelow(1000000)
        with self.poweroff_lock:
            self.poweroff_requests[int(user_id)] = (
                code,
                time.monotonic() + POWEROFF_CONFIRM_SECONDS,
            )
        return code

    def confirm_poweroff(self, user_id, code):
        with self.poweroff_lock:
            request = self.poweroff_requests.pop(int(user_id), None)
        if request is None:
            return False
        expected, expires_at = request
        return time.monotonic() <= expires_at and secrets.compare_digest(expected, code)

    def cancel_poweroff(self, user_id):
        with self.poweroff_lock:
            return self.poweroff_requests.pop(int(user_id), None) is not None

    def poweroff(self, chat_id):
        """Stop motion, disarm, then perform the narrowly authorized shutdown."""
        try:
            robot_call("stop")
            robot_call("disarm")
            time.sleep(3)
            proc = subprocess.run(
                POWEROFF_COMMAND,
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if proc.returncode:
                error = proc.stderr.strip() or "systemctl poweroff falló"
                logging.error("No se pudo apagar la Jetson: %s", error)
                self.send(chat_id, "No pude apagar la Jetson: " + error)
        except Exception:
            logging.exception("Falló el apagado solicitado por Telegram")
            try:
                self.send(chat_id, "El apagado falló. La Jetson permanece encendida y el robot quedó detenido.")
            except Exception:
                logging.exception("No se pudo informar el fallo de apagado")

    def handle(self, chat_id, user_id, text):
        try:
            clean = normalize(text)
            if clean in ("/start", "/ayuda", "ayuda"):
                self.send(
                    chat_id,
                    "JetAuto PAP listo. Comandos: /foto, /mapa, /explorar, /estado, "
                    "/stop y /apagar. "
                    "También puedes escribir: qué ves, envíame el mapa SLAM, batería, "
                    "mapea el laboratorio, avanza N metros, gira N grados o detente.",
                )
                return
            if clean == "/apagar":
                code = self.request_poweroff(user_id)
                self.send(
                    chat_id,
                    "Solicitud de apagado creada. Para detener, desarmar y apagar la Jetson "
                    f"envía /confirmar {code} durante los próximos "
                    f"{POWEROFF_CONFIRM_SECONDS} segundos. Para cancelar usa /cancelar_apagado.",
                )
                return
            if clean in ("/cancelar apagado", "/cancelar-apagado"):
                cancelled = self.cancel_poweroff(user_id)
                self.send(
                    chat_id,
                    "Solicitud de apagado cancelada." if cancelled
                    else "No había una solicitud de apagado pendiente.",
                )
                return
            confirmation = re.fullmatch(r"/confirmar\s+([0-9]{6})", clean)
            if confirmation:
                if not self.confirm_poweroff(user_id, confirmation.group(1)):
                    self.send(chat_id, "Código incorrecto o vencido. Usa /apagar para generar uno nuevo.")
                    return
                self.send(
                    chat_id,
                    "Confirmado. Detendré y desarmaré el robot; la Jetson se apagará en unos segundos.",
                )
                Thread(
                    target=self.poweroff,
                    args=(chat_id,),
                    daemon=True,
                    name="pap-telegram-poweroff",
                ).start()
                return
            if any(word in clean for word in ("detente", "alto", "para robot", "/stop")):
                robot_call("stop")
                self.send(chat_id, "Robot detenido.")
                return
            if "bateria" in clean:
                self.send(chat_id, battery_text(robot_call("status").get("battery_raw")))
                return
            if "estado" in clean or "sensores" in clean:
                self.send(chat_id, status_text(robot_call("status")))
                return
            if (
                clean == "/foto"
                or any(phrase in clean for phrase in (
                    "que ves", "que estas viendo", "ves algo", "toma una foto",
                    "envia una foto", "enviame una foto", "manda una foto",
                    "envia una imagen", "enviame una imagen", "manda una imagen",
                ))
            ):
                self.send(chat_id, "Capturando la cámara y analizando la escena…")
                result = robot_call("snapshot")
                if not result.get("ok"):
                    self.send(chat_id, "No pude tomar la foto: " + result.get("error", "error desconocido"))
                    return
                caption = vision_text(result)
                if result.get("warning"):
                    caption += " La foto se obtuvo, pero el detector no respondió a tiempo."
                self.send_file(chat_id, result["path"], method="sendPhoto", field="photo", caption=caption)
                return
            wants_search = any(word in clean for word in ("busca", "buscar", "encuentra", "encontrar", "localiza"))
            if wants_search:
                target, target_spanish = requested_target(clean)
                if target is None:
                    self.send(chat_id, "Indica un objeto compatible, por ejemplo: mochila, persona, silla, botella, computadora, teléfono, libro, perro o gato.")
                    return
                status = robot_call("status")
                if not status.get("armed"):
                    self.send(chat_id, "La búsqueda está bloqueada. Debes armar el movimiento presencialmente desde una terminal.")
                    return
                forward = any(phrase in clean for phrase in ("avanza hasta", "avanzar hasta", "adelante hasta"))
                self.send(
                    chat_id,
                    ("Avanzaré con LiDAR en segmentos de 25 centímetros" if forward else "Haré un barrido local de 360 grados")
                    + f" para buscar {target_spanish}. Puedes cancelarlo con /stop.",
                )
                if forward:
                    limit = numeric_value(clean, r"m|metro|metros") or 2.0
                    result = robot_call("find-forward", target, "--max-distance", min(2.0, max(0.25, abs(limit))))
                else:
                    result = robot_call("search", target)
                if not result.get("ok"):
                    self.send(chat_id, "Búsqueda interrumpida: " + result.get("error", "error desconocido"))
                    return
                if result.get("found"):
                    caption = f"Encontré {target_spanish}. " + vision_text(result)
                    self.send_file(chat_id, result["path"], method="sendPhoto", field="photo", caption=caption)
                else:
                    self.send(chat_id, f"No encontré {target_spanish} dentro del límite seguro de búsqueda.")
                return
            explore_request = clean in ("/explorar", "/slam_lab") or any(
                phrase in clean for phrase in (
                    "mapea el laboratorio", "mapear el laboratorio",
                    "haz un mapa del laboratorio", "hacer un mapa del laboratorio",
                    "explora el laboratorio", "explorar el laboratorio",
                    "slam del laboratorio", "slam de este laboratorio",
                    "mapea este cuarto", "explora este cuarto",
                )
            )
            if explore_request:
                status = robot_call("status")
                if not status.get("armed"):
                    self.send(
                        chat_id,
                        "El mapeo autónomo está bloqueado. Debes armar el robot presencialmente "
                        "con: jetautoctl arm --seconds 180",
                    )
                    return
                if not status.get("lidar_ready") or not status.get("odom_ready"):
                    self.send(chat_id, status_text(status) + " No iniciaré el recorrido por seguridad.")
                    return
                self.send(
                    chat_id,
                    "Iniciaré una sesión SLAM nueva y exploraré por fronteras del mapa. Avanzaré en "
                    "segmentos de 10 cm a 8 cm/s, con paro mínimo a 30 cm al frente y 20 cm a los lados. "
                    "Replanificaré alrededor de obstáculos y verificaré cuatro orientaciones antes de "
                    "declarar completa la cobertura. Los límites de "
                    "15 minutos, 25 metros y 10 % de batería son protecciones de respaldo. Puedes "
                    "cancelarlo con /stop.",
                )
                result = robot_call("explore-slam", "--seconds", 900, "--max-distance", 25.0)
                if not result.get("ok"):
                    self.send(chat_id, "Mapeo interrumpido: " + result.get("error", "error desconocido"))
                    return
                summary = (
                    f"Mapeo terminado: {result.get('travelled_m', 0):.2f} m recorridos en "
                    f"{result.get('duration_s', 0):.0f} s; área observada "
                    f"{result.get('known_percent', 0):.1f} %. Motivo: "
                    f"{result.get('finish_reason', 'finalizado')}."
                )
                counts = result.get("object_counts") or {}
                if counts:
                    identified = ", ".join(
                        f"{name}: {count}" for name, count in sorted(counts.items())
                    )
                    summary += " Objetos identificados: " + identified + "."
                elif result.get("vision_warning"):
                    summary += " Percepción semántica no disponible: " + result["vision_warning"]
                self.send(chat_id, summary)
                self.send_file(
                    chat_id, result["png"], method="sendPhoto", field="photo",
                    caption="Mapa SLAM autónomo del laboratorio",
                )
                self.send_file(
                    chat_id, result["archive"],
                    caption="Paquete SLAM 2: YAML, PGM, trayectoria, cobertura RGB-D, detecciones, mapa de calor, JSON y nube 3D PLY.",
                )
                if result.get("heatmap_png"):
                    self.send_file(
                        chat_id, result["heatmap_png"], method="sendPhoto", field="photo",
                        caption="Mapa de calor de cobertura de cámara y objetos identificados",
                    )
                if result.get("ply"):
                    self.send_file(
                        chat_id, result["ply"],
                        caption=f"Modelo 3D del laboratorio: {result.get('point_count_3d', 0)} puntos; ábrelo con MeshLab o CloudCompare.",
                    )
                return
            map_scan_request = any(phrase in clean for phrase in (
                "haz un slam", "hacer un slam", "slam de la zona", "mapea la zona",
                "mapear la zona", "escanea la zona", "barrido slam",
            ))
            if "inspeccion" in clean or "inspecciona" in clean or map_scan_request:
                status = robot_call("status")
                if not status.get("armed"):
                    self.send(chat_id, "La inspección está bloqueada. Debes armar el robot presencialmente desde una terminal.")
                    return
                self.send(chat_id, "Inicio una inspección local de 360 grados. Puedes cancelarla con /stop.")
                result = robot_call("inspect-local")
                if not result.get("ok"):
                    self.send(chat_id, "Inspección interrumpida: " + result.get("error", "error desconocido"))
                    return
                names = []
                for observation in result.get("observations", []):
                    for item in observation.get("objects", []):
                        name = CLASS_NAMES.get(item.get("class"), item.get("class", "objeto"))
                        if name not in names:
                            names.append(name)
                summary = "Inspección local terminada."
                if names:
                    summary += " Detecté: " + ", ".join(names[:10]) + "."
                self.send(chat_id, summary)
                self.send_file(chat_id, result["png"], method="sendPhoto", field="photo", caption="Mapa al finalizar la inspección")
                self.send_file(chat_id, result["archive"], caption="Paquete ROS completo de la inspección.")
                if result.get("ply"):
                    self.send_file(chat_id, result["ply"], caption="Nube 3D PLY acumulada por la cámara de profundidad.")
                return
            if "mapa" in clean or "mapeo" in clean or "slam" in clean or clean == "/mapa":
                self.send(chat_id, "Guardando el mapa SLAM actual…")
                result = robot_call("map-save")
                if not result.get("ok"):
                    self.send(chat_id, "No pude guardar el mapa: " + result.get("error", "error desconocido"))
                    return
                caption = (
                    f"Mapa SLAM actual: {result.get('width')}×{result.get('height')} celdas; "
                    f"área observada {result.get('known_percent')} %."
                )
                self.send_file(chat_id, result["png"], method="sendPhoto", field="photo", caption=caption)
                self.send_file(
                    chat_id, result["archive"],
                    caption="Paquete completo: YAML, PGM, imágenes y nube 3D PLY cuando esté disponible.",
                )
                if result.get("ply"):
                    self.send_file(chat_id, result["ply"], caption="Nube 3D PLY acumulada por la cámara de profundidad.")
                return

            distance = numeric_value(clean, r"m|metro|metros")
            if any(word in clean for word in ("avanza", "avanzar", "retrocede", "retroceder")):
                if distance is None:
                    self.send(chat_id, "Indica una distancia en metros.")
                    return
                if abs(distance) > 2.0:
                    self.send(chat_id, "Rechazado: el máximo de seguridad es 2 metros por segmento.")
                    return
                status = robot_call("status")
                if not status.get("armed") or not status.get("lidar_ready") or not status.get("odom_ready"):
                    self.send(chat_id, status_text(status) + " Movimiento bloqueado por seguridad.")
                    return
                distance = -abs(distance) if "retroced" in clean else abs(distance)
                result = robot_call("move", distance)
                self.send(chat_id, "Movimiento completado." if result.get("ok") else "Movimiento interrumpido: " + result.get("error", "error"))
                return

            if any(word in clean for word in ("gira", "girar")):
                degrees = numeric_value(clean, r"grado|grados")
                if degrees is None:
                    self.send(chat_id, "Indica el ángulo en grados y la dirección.")
                    return
                degrees = -abs(degrees) if "derecha" in clean else abs(degrees)
                status = robot_call("status")
                if not status.get("armed") or not status.get("lidar_ready") or not status.get("odom_ready"):
                    self.send(chat_id, status_text(status) + " Giro bloqueado por seguridad.")
                    return
                result = robot_call("turn", degrees)
                self.send(chat_id, "Giro completado." if result.get("ok") else "Giro interrumpido: " + result.get("error", "error"))
                return

            self.send(chat_id, self.general_answer(text))
        except Exception:
            logging.exception("Falló la petición de Telegram del usuario %s", user_id)
            try:
                self.send(chat_id, "No pude completar la petición. El robot permanece en estado seguro.")
            except Exception:
                logging.exception("Tampoco se pudo enviar el aviso de error")

    def run(self):
        logging.info("Bot PAP iniciado para %d usuario(s) autorizado(s)", len(ALLOWED_USERS))
        self.outbox_thread.start()
        while True:
            try:
                updates = self.api("getUpdates", {"offset": self.offset, "timeout": 30}, timeout=40)
                for update in updates:
                    self.offset = max(self.offset, int(update["update_id"]) + 1)
                    message = update.get("message") or update.get("edited_message") or {}
                    sender = message.get("from", {})
                    user_id = int(sender.get("id", 0))
                    chat_id = message.get("chat", {}).get("id")
                    text = message.get("text")
                    if not chat_id or not text:
                        continue
                    if user_id not in ALLOWED_USERS:
                        logging.warning("Mensaje rechazado de Telegram user_id=%s", user_id)
                        continue
                    if any(word in normalize(text) for word in ("detente", "alto", "para robot", "/stop")):
                        robot_call("stop")
                        self.send(chat_id, "Robot detenido.")
                    else:
                        self.workers.submit(self.handle, chat_id, user_id, text)
            except Exception:
                logging.exception("Error de long polling; reintento")
                time.sleep(5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    TelegramBot().run()
