#!/usr/bin/env python3
"""Asistente de voz local en español para el JetAuto PAP."""

import argparse
import json
import logging
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import unicodedata
import uuid

from vosk import KaldiRecognizer, Model, SetLogLevel


RATE = 16000
MODEL_PATH = os.environ.get(
    "PAP_VOSK_MODEL",
    "/home/ulisex/.local/share/pap-voice/models/vosk-model-small-es-0.42",
)
MIC_DEVICE = os.environ.get("PAP_MIC_DEVICE", "plughw:CARD=XFMDPV0018,DEV=0")
SPEAKER_DEVICE = os.environ.get("PAP_SPEAKER_DEVICE", "plughw:CARD=Device,DEV=0")
OPENCLAW_BIN = os.environ.get(
    "PAP_OPENCLAW_BIN",
    "/home/ulisex/.nvm/versions/node/v22.23.2/bin/openclaw",
)
TELEGRAM_OUTBOX = os.environ.get("PAP_TELEGRAM_OUTBOX", "/var/lib/pap-telegram/outbox")
TELEGRAM_CHAT_IDS = tuple(
    int(value) for value in os.environ.get("PAP_TELEGRAM_ALLOWED_USERS", "").split(",")
    if value.strip()
)
WAKE_PHRASES = ("hola robot", "ola robot", "oye robot", "oye robó", "hey robot")
WAKE_FIRST_WORDS = {"hola", "ola", "oye", "oiga", "cuando"}
WAKE_SECOND_WORDS = {"robot", "robo", "roto", "robó", "ruth", "rut"}
STOP_PHRASES = ("alto", "detente", "emergencia", "para robot", "parate robot")
LISTEN_WINDOW_SECONDS = 9.0
MAX_SPOKEN_CHARS = 650
NUMBER_WORDS = {
    "un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4,
    "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
    "diez": 10, "quince": 15, "veinte": 20, "treinta": 30,
    "cuarenta": 40, "cuarenta y cinco": 45, "sesenta": 60,
    "noventa": 90, "ciento ochenta": 180, "trescientos sesenta": 360,
}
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
    return re.sub(r"[^a-z0-9 ]+", " ", text).strip()


def contains_phrase(text, phrases):
    padded = " " + normalize(text) + " "
    return any(" " + phrase + " " in padded for phrase in phrases)


def extract_wake_command(text):
    """Return (heard_wake_word, command), tolerating common Vosk substitutions."""
    normalized = normalize(text)
    for phrase in WAKE_PHRASES:
        position = normalized.find(phrase)
        if position >= 0:
            return True, normalized[position + len(phrase):].strip()
    words = normalized.split()
    for index in range(len(words) - 1):
        first, second = words[index], words[index + 1]
        if first in WAKE_FIRST_WORDS and (second in WAKE_SECOND_WORDS or second.startswith("rob")):
            return True, " ".join(words[index + 2:]).strip()
    return False, ""


def requested_target(text):
    for spanish, coco_name in TARGET_ALIASES.items():
        if re.search(r"\b" + re.escape(spanish) + r"\b", text):
            return coco_name, spanish
    return None, None


def clean_for_speech(text):
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"[`*_#>|]", "", text)
    text = re.sub(r"https?://\S+", "enlace", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_SPOKEN_CHARS]


class VoiceAssistant:
    def __init__(self, model_path=MODEL_PATH):
        SetLogLevel(-1)
        self.model = Model(model_path)
        self.commands = queue.Queue(maxsize=2)
        self.stop_event = threading.Event()
        self.speaking = threading.Event()
        self.speech_lock = threading.Lock()
        self.listen_until = 0.0
        self.pending_command = None
        self.pending_until = 0.0
        self.last_emergency = 0.0

    def speak(self, text):
        text = clean_for_speech(text)
        if not text:
            return
        with self.speech_lock:
            self.speaking.set()
            try:
                synth = subprocess.Popen(
                    ["/usr/bin/espeak-ng", "--stdout", "-v", "es-419", "-s", "155", text],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                player = subprocess.Popen(
                    ["/usr/bin/aplay", "-q", "-D", SPEAKER_DEVICE],
                    stdin=synth.stdout,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                synth.stdout.close()
                player.wait(timeout=45)
                synth.wait(timeout=5)
            except Exception:
                logging.exception("No se pudo reproducir la respuesta")
            finally:
                time.sleep(0.35)
                self.speaking.clear()

    def emergency_stop(self):
        now = time.monotonic()
        if now - self.last_emergency < 1.5:
            return
        self.last_emergency = now
        logging.warning("Orden de paro verbal")
        try:
            subprocess.run(
                ["/usr/local/bin/jetautoctl", "stop"],
                timeout=5,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        finally:
            threading.Thread(target=self.speak, args=("Detenido.",), daemon=True).start()

    def ask_openclaw(self, command):
        prompt = (
            "Responde en español de forma breve. La petición hablada del usuario es: "
            + command
        )
        try:
            proc = subprocess.run(
                [
                    OPENCLAW_BIN,
                    "agent",
                    "--agent",
                    "main",
                    "--session-id",
                    "pap-voice",
                    "--message",
                    prompt,
                    "--thinking",
                    "off",
                    "--timeout",
                    "150",
                    "--json",
                ],
                text=True,
                capture_output=True,
                timeout=165,
                check=False,
                env={**os.environ, "HOME": "/home/ulisex"},
            )
            raw = proc.stdout.strip()
            start = raw.find("{")
            data = json.loads(raw[start:])
            payloads = data.get("result", {}).get("payloads", [])
            answer = " ".join(item.get("text", "") for item in payloads).strip()
            if not answer:
                raise RuntimeError(proc.stderr.strip() or "respuesta vacía")
            logging.info("Respuesta: %s", answer)
            self.speak(answer)
        except Exception:
            logging.exception("Falló la consulta local a OpenClaw")
            self.speak("No pude completar la petición. Sigo escuchando.")

    def run_robot(self, *arguments):
        proc = subprocess.run(
            ["/usr/local/bin/jetautoctl", *map(str, arguments)],
            text=True,
            capture_output=True,
            timeout=980,
            check=False,
        )
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            return {"ok": False, "error": proc.stderr.strip() or "respuesta inválida del robot"}

    def queue_telegram(self, kind, path=None, caption=None, text=None):
        if not TELEGRAM_CHAT_IDS:
            raise RuntimeError("Telegram no tiene un destinatario autorizado")
        os.makedirs(TELEGRAM_OUTBOX, mode=0o700, exist_ok=True)
        job = {
            "kind": kind,
            "chat_id": TELEGRAM_CHAT_IDS[0],
            "path": path,
            "caption": caption,
            "text": text,
        }
        job_id = uuid.uuid4().hex
        temporary = os.path.join(TELEGRAM_OUTBOX, "." + job_id + ".tmp")
        destination = os.path.join(TELEGRAM_OUTBOX, job_id + ".json")
        with open(temporary, "x", encoding="utf-8") as stream:
            json.dump(job, stream, ensure_ascii=False)
        os.replace(temporary, destination)

    def number_near_unit(self, text, unit_pattern):
        match = re.search(r"(-?\d+(?:[.,]\d+)?)\s*(?:" + unit_pattern + r")", text)
        if match:
            return float(match.group(1).replace(",", "."))
        for word, value in sorted(NUMBER_WORDS.items(), key=lambda item: -len(item[0])):
            if re.search(r"\b" + re.escape(word) + r"\s+(?:" + unit_pattern + r")", text):
                return float(value)
        return None

    def describe_status(self, data):
        if not data.get("ok"):
            return "No pude consultar el estado: " + data.get("error", "error desconocido")
        parts = ["El robot está " + ("armado" if data.get("armed") else "desarmado") + "."]
        raw_battery = data.get("battery_raw")
        if raw_battery is not None:
            volts = raw_battery / 1000.0 if raw_battery > 100 else float(raw_battery)
            percentage = round(max(0.0, min(100.0, (volts - 10.0) / 2.3 * 100.0)))
            parts.append(f"La batería marca {volts:.2f} voltios, aproximadamente {percentage} por ciento.")
        parts.append("La odometría está " + ("lista" if data.get("odom_ready") else "no disponible") + ".")
        parts.append("El lidar está " + ("listo" if data.get("lidar_ready") else "apagado o no disponible") + ".")
        parts.append("La cámara está " + ("lista" if data.get("camera_ready") else "no disponible") + ".")
        parts.append("El mapa SLAM está " + ("listo" if data.get("map_ready") else "aún no disponible") + ".")
        return " ".join(parts)

    def describe_vision(self, data):
        if not data.get("ok"):
            return "No pude consultar la cámara: " + data.get("error", "error desconocido")
        objects = data.get("objects", [])
        if not objects:
            return "La cámara funciona, pero no detecté objetos conocidos en este momento."
        descriptions = []
        for item in objects[:6]:
            name = CLASS_NAMES.get(item.get("class"), item.get("class", "objeto"))
            distance = item.get("distance_m")
            if distance is None:
                descriptions.append(name)
            else:
                descriptions.append(f"{name} aproximadamente a {distance:.1f} metros")
        return "Veo " + ", ".join(descriptions) + "."

    def handle_robot_request(self, text):
        """Devuelve True si la petición corresponde a hardware del robot."""
        text = normalize(text)
        wants_telegram = any(word in text for word in ("telegram", "chat", "bot", "envia", "enviame", "manda"))
        wants_photo = any(word in text for word in ("foto", "imagen", "fotografia"))
        wants_vision = any(phrase in text for phrase in (
            "que ves", "que vez", "que estas viendo", "que esta viendo",
            "mira alrededor", "ves algo", "vez algo",
        ))
        if any(phrase in text for phrase in ("que puedes hacer", "que sabes hacer", "ayuda", "comandos")):
            self.speak(
                "Puedo responder preguntas, revisar batería y sensores, describir lo que veo, "
                "enviar fotos y mapas por Telegram, moverme distancias limitadas, girar, "
                "buscar objetos, hacer un barrido S L A M local y mapear el laboratorio. "
                "El movimiento requiere "
                "armado temporal, lidar disponible y batería segura."
            )
            return True
        if wants_photo or wants_vision:
            if wants_photo or wants_telegram:
                result = self.run_robot("snapshot")
                if not result.get("ok"):
                    self.speak("No pude tomar la foto: " + result.get("error", "error desconocido"))
                    return True
                description = self.describe_vision(result)
                try:
                    self.queue_telegram("photo", result["path"], caption=description)
                    self.speak(description + " También envié la imagen a Telegram.")
                except Exception as exc:
                    logging.exception("No se pudo poner la foto en Telegram")
                    self.speak(description + " No pude enviarla a Telegram: " + str(exc))
                return True
            self.speak(self.describe_vision(self.run_robot("see")))
            return True
        if any(word in text for word in ("estado", "sensores", "bateria", "bacteria")):
            self.speak(self.describe_status(self.run_robot("status")))
            return True
        wants_search = any(word in text for word in ("busca", "buscar", "encuentra", "encontrar", "localiza"))
        if wants_search:
            target, target_spanish = requested_target(text)
            if target is None:
                self.speak("Dime qué objeto debo buscar, por ejemplo una mochila, persona, silla, botella, computadora, teléfono, libro, perro o gato.")
                return True
            status = self.run_robot("status")
            if not status.get("armed"):
                self.speak("La búsqueda está bloqueada. Primero debes armarme presencialmente desde una terminal.")
                return True
            forward = any(phrase in text for phrase in ("avanza hasta", "avanzar hasta", "adelante hasta"))
            self.speak(
                ("Avanzaré con lidar en segmentos cortos" if forward else "Haré un barrido local")
                + " para buscar " + target_spanish + "."
            )
            if forward:
                limit = self.number_near_unit(text, r"m|metro|metros") or 2.0
                result = self.run_robot("find-forward", target, "--max-distance", min(2.0, max(0.25, abs(limit))))
            else:
                result = self.run_robot("search", target)
            if not result.get("ok"):
                self.speak("Interrumpí la búsqueda: " + result.get("error", "error desconocido"))
                return True
            if result.get("found"):
                description = "Encontré " + target_spanish + ". " + self.describe_vision(result)
                try:
                    self.queue_telegram("photo", result["path"], caption=description)
                    self.speak(description + " Envié la foto a Telegram.")
                except Exception as exc:
                    self.speak(description + " No pude enviar la foto: " + str(exc))
            else:
                self.speak("No encontré " + target_spanish + " dentro del límite seguro.")
            return True
        explore_request = any(phrase in text for phrase in (
            "mapea el laboratorio", "mapear el laboratorio",
            "haz un mapa del laboratorio", "hacer un mapa del laboratorio",
            "explora el laboratorio", "explorar el laboratorio",
            "slam del laboratorio", "slam de este laboratorio",
            "mapea este cuarto", "explora este cuarto",
        ))
        if explore_request:
            status = self.run_robot("status")
            if not status.get("armed"):
                self.speak("El mapeo autónomo está bloqueado. Primero debes armarme presencialmente desde una terminal.")
                return True
            if not status.get("lidar_ready") or not status.get("odom_ready"):
                self.speak(self.describe_status(status) + " No iniciaré el recorrido por seguridad.")
                return True
            self.speak(
                "Iniciaré una sesión nueva y exploraré por fronteras del mapa, con treinta centímetros "
                "al frente y veinte centímetros laterales como límites mínimos. Replanificaré "
                "alrededor de obstáculos y revisaré cuatro orientaciones antes de terminar, "
                "o pararé si queda diez por ciento de batería. "
                "Puedes decir alto para cancelarlo."
            )
            result = self.run_robot("explore-slam", "--seconds", 900, "--max-distance", 25.0)
            if not result.get("ok"):
                self.speak("Interrumpí el mapeo: " + result.get("error", "error desconocido"))
                return True
            summary = (
                "Mapeo terminado. Recorrí %.2f metros y observé %.1f por ciento del mapa."
                % (result.get("travelled_m", 0), result.get("known_percent", 0))
            )
            try:
                self.queue_telegram("message", text=summary + " " + result.get("finish_reason", ""))
                self.queue_telegram("photo", result["png"], caption="Mapa SLAM autónomo del laboratorio")
                if result.get("heatmap_png"):
                    self.queue_telegram(
                        "photo", result["heatmap_png"],
                        caption="Cobertura RGB-D y objetos identificados",
                    )
                self.queue_telegram(
                    "document", result["archive"],
                    caption="Paquete SLAM 2 con mapa 2D, trayectoria, cobertura RGB-D, detecciones y nube 3D.",
                )
                if result.get("ply"):
                    self.queue_telegram(
                        "document", result["ply"],
                        caption="Modelo 3D PLY del laboratorio para MeshLab o CloudCompare.",
                    )
                self.speak(summary + " Envié el mapa y los archivos a Telegram.")
            except Exception as exc:
                logging.exception("No se pudo enviar el mapeo por Telegram")
                self.speak(summary + " No pude enviarlo a Telegram: " + str(exc))
            return True
        map_scan_request = any(phrase in text for phrase in (
            "haz un slam", "hacer un slam", "slam de la zona", "mapea la zona",
            "mapear la zona", "escanea la zona", "barrido slam",
        ))
        if "inspeccion" in text or "inspecciona" in text or map_scan_request:
            status = self.run_robot("status")
            if not status.get("armed"):
                self.speak("La inspección está bloqueada. Primero debes armarme presencialmente desde una terminal.")
                return True
            self.speak("Iniciaré una inspección local de trescientos sesenta grados. Puedes decir alto para cancelarla.")
            result = self.run_robot("inspect-local")
            if result.get("ok"):
                try:
                    self.queue_telegram("photo", result["png"], caption="Mapa SLAM del barrido local")
                    self.queue_telegram(
                        "document", result["archive"],
                        caption="Paquete ROS con mapa 2D y nube 3D PLY.",
                    )
                    if result.get("ply"):
                        self.queue_telegram("document", result["ply"], caption="Nube 3D PLY acumulada.")
                    self.speak("Inspección terminada. Guardé el mapa y lo envié a Telegram.")
                except Exception as exc:
                    self.speak("Inspección terminada y mapa guardado, pero no pude enviarlo: " + str(exc))
            else:
                self.speak("Interrumpí la inspección: " + result.get("error", "error desconocido"))
            return True
        if "mapa" in text or "mapeo" in text or "slam" in text:
            result = self.run_robot("map-save")
            if result.get("ok"):
                if wants_telegram:
                    try:
                        self.queue_telegram("photo", result["png"], caption="Mapa SLAM actual")
                        self.queue_telegram(
                            "document",
                            result["archive"],
                            caption="Paquete ROS con mapa 2D y nube 3D PLY.",
                        )
                        if result.get("ply"):
                            self.queue_telegram("document", result["ply"], caption="Nube 3D PLY acumulada.")
                        self.speak("Guardé el mapa y lo envié al chat de Telegram.")
                    except Exception as exc:
                        logging.exception("No se pudo poner el mapa en Telegram")
                        self.speak("Guardé el mapa, pero no pude enviarlo a Telegram: " + str(exc))
                else:
                    self.speak("Guardé el mapa actual en la memoria del robot. Puedes pedirme que lo envíe por Telegram.")
            else:
                self.speak("No pude guardar el mapa: " + result.get("error", "SLAM no está listo"))
            return True

        distance = self.number_near_unit(text, r"m|metro|metros")
        wants_move = any(word in text for word in (
            "avanza", "avanzar", "avance", "avanzo", "avanso", "adelante",
            "retrocede", "retroceder", "retrocedo", "atras",
        ))
        if wants_move:
            if distance is None:
                self.pending_command = text
                self.pending_until = time.monotonic() + LISTEN_WINDOW_SECONDS
                self.speak("¿Qué distancia en metros?")
                return True
            status = self.run_robot("status")
            if not status.get("armed") or not status.get("lidar_ready") or not status.get("odom_ready"):
                self.speak(self.describe_status(status) + " No puedo moverme hasta cumplir las condiciones de seguridad.")
                return True
            signed_distance = -abs(distance) if ("retroced" in text or "atras" in text) else abs(distance)
            if "regresa" in text or "regresar" in text or "mismo lugar" in text:
                sequence = (("move", signed_distance), ("turn", 180), ("move", signed_distance), ("turn", 180))
                for operation, value in sequence:
                    result = self.run_robot(operation, value)
                    if not result.get("ok"):
                        self.speak("Interrumpí el recorrido: " + result.get("error", "falló un segmento"))
                        return True
                self.speak("Recorrido de ida y vuelta completado.")
                return True
            result = self.run_robot("move", signed_distance)
            self.speak("Movimiento completado." if result.get("ok") else "No pude moverme: " + result.get("error", "error"))
            return True

        wants_turn = any(word in text for word in ("gira", "girar", "vuelta"))
        if wants_turn:
            degrees = self.number_near_unit(text, r"grado|grados")
            if degrees is None and "media vuelta" in text:
                degrees = 180.0
            if degrees is None and "vuelta completa" in text:
                degrees = 360.0
            if degrees is None:
                self.pending_command = text
                self.pending_until = time.monotonic() + LISTEN_WINDOW_SECONDS
                self.speak("¿Cuántos grados y hacia qué dirección?")
                return True
            degrees = -abs(degrees) if "derecha" in text else abs(degrees)
            status = self.run_robot("status")
            if not status.get("armed") or not status.get("lidar_ready") or not status.get("odom_ready"):
                self.speak(self.describe_status(status) + " No puedo girar hasta cumplir las condiciones de seguridad.")
                return True
            result = self.run_robot("turn", degrees)
            self.speak("Giro completado." if result.get("ok") else "No pude girar: " + result.get("error", "error"))
            return True
        return False

    def worker(self):
        while not self.stop_event.is_set():
            try:
                command = self.commands.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                if not self.handle_robot_request(command):
                    self.ask_openclaw(command)
            finally:
                self.commands.task_done()

    def handle_text(self, text, partial=False):
        normalized = normalize(text)
        if not normalized:
            return
        if contains_phrase(normalized, STOP_PHRASES):
            self.emergency_stop()
            self.listen_until = 0.0
            self.pending_command = None
            self.pending_until = 0.0
            return
        if partial or self.speaking.is_set():
            return

        heard_wake, command = extract_wake_command(normalized)
        if heard_wake:
            if command:
                self.enqueue(command)
            else:
                self.listen_until = time.monotonic() + LISTEN_WINDOW_SECONDS
                threading.Thread(target=self.speak, args=("Te escucho.",), daemon=True).start()
            return

        if self.pending_command and time.monotonic() < self.pending_until:
            command = self.pending_command + " " + normalized
            self.pending_command = None
            self.pending_until = 0.0
            self.enqueue(command)
            return
        if self.pending_command:
            self.pending_command = None
            self.pending_until = 0.0

        if time.monotonic() < self.listen_until:
            self.listen_until = 0.0
            self.enqueue(normalized)

    def enqueue(self, command):
        logging.info("Petición reconocida: %s", command)
        try:
            self.commands.put_nowait(command)
            threading.Thread(target=self.speak, args=("Entendido.",), daemon=True).start()
        except queue.Full:
            threading.Thread(
                target=self.speak,
                args=("Estoy procesando otra petición. Di alto si necesitas detenerme.",),
                daemon=True,
            ).start()

    def run(self):
        recognizer = KaldiRecognizer(self.model, RATE)
        worker = threading.Thread(target=self.worker, daemon=True)
        worker.start()
        logging.info("Asistente listo; micrófono=%s", MIC_DEVICE)
        while not self.stop_event.is_set():
            capture = subprocess.Popen(
                [
                    "/usr/bin/arecord", "-q", "-D", MIC_DEVICE, "-t", "raw",
                    "-f", "S16_LE", "-r", str(RATE), "-c", "1",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                while not self.stop_event.is_set():
                    chunk = capture.stdout.read(4000)
                    if not chunk:
                        raise RuntimeError(capture.stderr.read().decode(errors="replace"))
                    if self.speaking.is_set():
                        recognizer.Reset()
                        continue
                    if recognizer.AcceptWaveform(chunk):
                        recognized = json.loads(recognizer.Result()).get("text", "")
                        if recognized:
                            logging.info("Audio reconocido: %s", recognized)
                        self.handle_text(recognized)
                    else:
                        self.handle_text(
                            json.loads(recognizer.PartialResult()).get("partial", ""),
                            partial=True,
                        )
            except Exception:
                logging.exception("Captura de micrófono interrumpida; reintento")
                time.sleep(2)
            finally:
                capture.terminate()
                try:
                    capture.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    capture.kill()


def transcribe_file(path, model_path=MODEL_PATH):
    recognizer = KaldiRecognizer(Model(model_path), RATE)
    capture = subprocess.Popen(
        ["/usr/bin/ffmpeg", "-loglevel", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
        stdout=subprocess.PIPE,
    )
    while True:
        data = capture.stdout.read(4000)
        if not data:
            break
        recognizer.AcceptWaveform(data)
    capture.wait()
    return json.loads(recognizer.FinalResult()).get("text", "")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--transcribe", metavar="AUDIO")
    args = parser.parse_args()
    SetLogLevel(-1)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.transcribe:
        print(transcribe_file(args.transcribe))
        return 0
    assistant = VoiceAssistant()
    signal.signal(signal.SIGTERM, lambda *_: assistant.stop_event.set())
    signal.signal(signal.SIGINT, lambda *_: assistant.stop_event.set())
    assistant.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
