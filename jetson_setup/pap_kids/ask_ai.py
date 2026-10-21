"""Preguntas a la IA de lenguaje (Ollama) sobre lo que ve el robot.

El modelo de Ollama instalado (qwen3) sólo entiende texto: no ve la imagen. Le
contamos lo que encontraron YOLO, la cámara de profundidad y el LiDAR, y él lo
explica con sus palabras. Así los niños comparan un detector rápido que sólo
nombra objetos con una IA que platica pero depende de esos datos.
"""

import re

MAX_QUESTION_CHARS = 200
MAX_HISTORY_TURNS = 4

SYSTEM_PROMPT = (
    "Eres PAP, un robot explorador que platica con niñas y niños de 8 a 12 años en "
    "español de México. Responde en 2 a 4 frases cortas, con palabras sencillas y "
    "entusiasmo. Tú no ves la imagen de la cámara: sólo sabes lo que te cuentan tus "
    "sensores (la lista de abajo). Nunca inventes objetos que no estén en la lista; si te "
    "preguntan por algo que no aparece, di que tu detector YOLO no lo encontró y "
    "explica por qué pudo pasar (no lo conoce, está tapado, muy lejos o con poca "
    "luz). Usa sólo los números de la lista; si un objeto dice \"distancia sin "
    "medir\", di que no pudiste medirla y no inventes una. Si la pregunta es de ciencia o de cómo funcionas, explícalo con un "
    "ejemplo de la vida diaria. Si te piden algo peligroso o que no tiene que ver "
    "con el robot o la ciencia, invita amablemente a preguntar otra cosa. No puedes "
    "moverte desde aquí: moverte siempre necesita a un adulto."
)

# YOLO entrega nombres en inglés (COCO); los traducimos para el modelo y la app.
CLASS_ES = {
    "person": "persona", "chair": "silla", "bottle": "botella", "backpack": "mochila",
    "laptop": "laptop", "cup": "taza", "dog": "perro", "cat": "gato", "book": "libro",
    "sports ball": "pelota", "tv": "televisión", "couch": "sillón", "dining table": "mesa",
    "cell phone": "celular", "keyboard": "teclado", "mouse": "mouse", "clock": "reloj",
    "potted plant": "planta", "bed": "cama", "teddy bear": "peluche", "scissors": "tijeras",
}


def class_name(raw):
    return CLASS_ES.get(str(raw), str(raw))


def clean_question(value):
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text or len(text) > MAX_QUESTION_CHARS:
        return None
    return text


def clean_history(value):
    """Últimos turnos que manda la app: [{"q": str, "a": str}, ...]."""
    turns = []
    if not isinstance(value, list):
        return turns
    for item in value[-MAX_HISTORY_TURNS:]:
        if not isinstance(item, dict):
            continue
        q, a = item.get("q"), item.get("a")
        if isinstance(q, str) and isinstance(a, str) and q.strip() and a.strip():
            turns.append((q.strip()[:MAX_QUESTION_CHARS], a.strip()[:600]))
    return turns


def describe_sensors(objects, status=None):
    lines = []
    if objects:
        for obj in objects[:8]:
            text = "- " + class_name(obj.get("class"))
            distance = obj.get("distance_m")
            if isinstance(distance, (int, float)):
                text += " a %.1f m" % distance
            else:
                text += ", distancia sin medir"
            score = obj.get("score")
            if isinstance(score, (int, float)):
                text += " (YOLO está %d%% seguro de que es eso)" % round(score * 100)
            lines.append(text)
    else:
        lines.append("- YOLO no reconoció ningún objeto en la imagen.")
    # Sin números del LiDAR: el modelo pequeño los pegaba a objetos sin distancia.
    if objects and not any(isinstance(o.get("distance_m"), (int, float)) for o in objects[:8]):
        lines.append("- La cámara de profundidad no pudo medir la distancia de ningún objeto esta vez.")
    return "Lo que reportan mis sensores ahora mismo:\n" + "\n".join(lines)


def build_messages(question, history, objects, status):
    messages = [{"role": "system", "content": SYSTEM_PROMPT + "\n\n" + describe_sensors(objects, status)}]
    for q, a in history:
        messages.append({"role": "user", "content": q})
        messages.append({"role": "assistant", "content": a})
    messages.append({"role": "user", "content": question + " /no_think"})
    return messages


THINK_RE = re.compile(r"<think>.*?</think>", re.S)


def clean_answer(text):
    text = THINK_RE.sub("", text or "").replace("<think>", "").replace("</think>", "")
    return text.strip()


def demo_answer(question, objects):
    """Respuesta simulada para practicar sin robot ni Ollama."""
    names = [class_name(o.get("class")) for o in objects]
    if not names:
        seen = "no reconozco ningún objeto"
    elif len(names) == 1:
        seen = "veo una " + names[0] if names[0].endswith("a") else "veo un " + names[0]
    else:
        seen = "veo " + ", ".join(names[:-1]) + " y " + names[-1]
    near = min((o for o in objects if isinstance(o.get("distance_m"), (int, float))),
               key=lambda o: o["distance_m"], default=None)
    extra = ""
    if near:
        extra = " Lo más cercano es %s, a %.1f m: lo medí con mi cámara de profundidad." % (
            class_name(near.get("class")), near["distance_m"])
    return ("(Modo práctica) Me preguntaste: “%s”. Según mi detector YOLO, %s.%s "
            "Con el robot real, una IA de lenguaje te respondería con más detalle." % (question, seen, extra))
