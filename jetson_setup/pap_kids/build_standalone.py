#!/usr/bin/env python3
"""Empaqueta la app en un solo HTML que se abre sin servidor (Mac, iPhone, iPad).

Genera dist/robot-explorador.html (documento completo) y
dist/robot-explorador-artifact.html (sin <html>/<head>/<body>, para publicarlo
como página web). Ambos se autoconectan al robot o usan el modo demo.
"""

import base64
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
DIST = os.path.join(HERE, "dist")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as stream:
        return stream.read()


def data_uri(name, mime):
    with open(os.path.join(WEB, name), "rb") as stream:
        return "data:%s;base64,%s" % (mime, base64.b64encode(stream.read()).decode("ascii"))


def main():
    html = read("index.html")
    icon = data_uri("icon.svg", "image/svg+xml")
    camera = data_uri("demo-camera.svg", "image/svg+xml")
    html = html.replace('<link rel="manifest" href="manifest.webmanifest">\n', "")
    html = html.replace('href="icon.svg"', 'href="%s"' % icon)
    html = html.replace('href="icon-180.png"', 'href="%s"' % data_uri("icon-180.png", "image/png"))
    html = html.replace('<link rel="stylesheet" href="style.css">', "<style>\n%s</style>" % read("style.css"))
    # Todos los <script src="*.js"> en orden, como un solo bloque en línea.
    tags = re.findall(r'[ \t]*<script src="([\w.-]+\.js)"></script>\n?', html)
    scripts = '<script type="text/plain" id="demo-camera-data">%s</script>\n' % camera
    scripts += "<script>\n%s</script>\n" % "\n".join(read(name) for name in tags)
    first = True

    def inline(match):
        nonlocal first
        if first:
            first = False
            return scripts
        return ""
    html = re.sub(r'[ \t]*<script src="[\w.-]+\.js"></script>\n?', inline, html)
    assert "src=\"app.js\"" not in html and "style.css" not in html

    os.makedirs(DIST, exist_ok=True)
    with open(os.path.join(DIST, "robot-explorador.html"), "w", encoding="utf-8") as stream:
        stream.write(html)

    head = re.search(r"<head>(.*?)</head>", html, re.S).group(1)
    body = re.search(r"<body>(.*?)</body>", html, re.S).group(1)
    head = re.sub(r"\s*<meta[^>]*>", "", head)
    with open(os.path.join(DIST, "robot-explorador-artifact.html"), "w", encoding="utf-8") as stream:
        stream.write(head.strip() + "\n" + body)
    print("Listo: " + DIST)


if __name__ == "__main__":
    main()
