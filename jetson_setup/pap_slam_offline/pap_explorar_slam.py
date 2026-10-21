#!/usr/bin/env python3
"""Lanzador de escritorio: SLAM autónomo sin Internet, guardado en la Jetson.

Se abre con doble clic desde la pantalla de la Jetson. Comprueba sensores,
abre la app del recorrido, pide confirmación presencial, arma sólo durante la
exploración y desarma al terminar o al cancelar (Ctrl+C).
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

BRIDGE = "http://127.0.0.1:8765"
KIDS_APP = "http://127.0.0.1:8080/#recorrido"
DURATIONS = {"1": 300, "2": 600, "3": 900}
MAX_DISTANCE_M = 25.0


def call(method, path, payload=None, timeout=5.0):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(BRIDGE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            return json.load(exc)
        except Exception:
            return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def safe_shutdown(*_):
    call("POST", "/stop", {})
    call("POST", "/disarm", {})


def wait_ready(timeout_s=120):
    print("Esperando a que el robot esté listo (LiDAR, odometría y mapa)…")
    deadline = time.monotonic() + timeout_s
    missing = ["API del robot"]
    while time.monotonic() < deadline:
        status = call("GET", "/status", timeout=3.0)
        if status.get("ok"):
            missing = [name for key, name in (
                ("lidar_ready", "LiDAR"),
                ("odom_ready", "odometría"),
                ("motion_odom_ready", "odometría de ruedas"),
                ("map_ready", "mapa SLAM"),
            ) if not status.get(key)]
            if not missing:
                return status
        print("  falta: " + ", ".join(missing), end="\r", flush=True)
        time.sleep(2)
    print()
    raise RuntimeError("El robot no quedó listo; falta: " + ", ".join(missing))


def battery_text(status):
    raw = status.get("battery_raw")
    if raw is None:
        return "sin lectura"
    percent = max(0, min(100, round((raw - 10000) * 100 / 2300)))
    return "%.2f V (~%d %%)" % (raw / 1000.0, percent)


def open_app():
    try:
        subprocess.Popen(["xdg-open", KIDS_APP], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def desktop_directory():
    try:
        path = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, check=False).stdout.strip()
        if path and os.path.isdir(path):
            return path
    except OSError:
        pass
    for name in ("Escritorio", "Desktop"):
        path = os.path.join(os.path.expanduser("~"), name)
        if os.path.isdir(path):
            return path
    return os.path.expanduser("~")


def copy_results(result):
    target = os.path.join(desktop_directory(), "Mapas_SLAM")
    os.makedirs(target, exist_ok=True)
    copied = []
    for key in ("archive", "png", "ply"):
        path = result.get(key)
        if path and os.path.isfile(path):
            shutil.copy2(path, target)
            copied.append(os.path.join(target, os.path.basename(path)))
    return target, copied


def main():
    signal.signal(signal.SIGTERM, lambda *_: (safe_shutdown(), sys.exit(1)))
    print("=" * 60)
    print("  Robot Explorador · SLAM sin Internet")
    print("=" * 60)
    status = wait_ready()
    print("\nBatería: " + battery_text(status))
    if status.get("battery_raw") is not None and status["battery_raw"] < status.get("minimum_battery_mv", 10230):
        raise RuntimeError("Batería demasiado baja; cárgala antes de explorar")

    open_app()
    print("\nDuración de la exploración:")
    print("  1) 5 minutos   2) 10 minutos   3) 15 minutos")
    choice = input("Elige 1, 2 o 3 [2]: ").strip() or "2"
    duration = DURATIONS.get(choice, 600)

    print("\nANTES DE EMPEZAR confirma que:")
    print("  • El robot está en el piso (no elevado) y el área está despejada.")
    print("  • Hay una persona junto al interruptor físico.")
    print("  • Los niños miran desde la app, lejos del camino del robot.")
    if input("Escribe SI para que el robot empiece a explorar: ").strip().upper() != "SI":
        print("Cancelado. El robot no se movió.")
        return 0

    armed = call("POST", "/arm", {"seconds": duration + 20})
    if not armed.get("ok"):
        raise RuntimeError("No se pudo armar: %s" % armed.get("error"))

    outcome = {}

    def run():
        outcome["result"] = call(
            "POST", "/explore/slam",
            {"duration_s": duration, "max_distance_m": MAX_DISTANCE_M},
            timeout=duration + 180,
        )

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    print("\n¡Explorando! Pulsa Ctrl+C para detener.\n")
    try:
        while worker.is_alive():
            progress = call("GET", "/explore/status", timeout=3.0)
            if progress.get("active"):
                print("  %4.0f s · %5.2f m recorridos   " % (progress.get("elapsed_s") or 0, progress.get("travelled_m") or 0),
                      end="\r", flush=True)
            worker.join(2.0)
    except KeyboardInterrupt:
        print("\nDeteniendo…")
        safe_shutdown()
        worker.join(30)
    finally:
        call("POST", "/disarm", {})

    result = outcome.get("result") or {}
    print()
    if not result.get("ok"):
        print("La exploración terminó con error: %s" % result.get("error"))
        return 1
    print("Terminado: %s" % result.get("finish_reason"))
    print("Recorrido: %.1f m en %.0f s · mapa conocido %.1f %%" % (
        result.get("travelled_m", 0), result.get("duration_s", 0), result.get("known_percent", 0)))
    target, copied = copy_results(result)
    print("Mapa guardado en la Jetson y copiado a: " + target)
    if result.get("png") and copied:
        subprocess.Popen(["xdg-open", os.path.join(target, os.path.basename(result["png"]))],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        safe_shutdown()
        code = 1
    except Exception as exc:
        safe_shutdown()
        print("\nError: %s" % exc)
        code = 1
    input("\nPulsa Enter para cerrar esta ventana.")
    sys.exit(code)
