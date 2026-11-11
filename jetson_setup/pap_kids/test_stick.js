"use strict";
// Mapeo del joystick (sin navegador): centro, zona muerta, mitad, tope, fuera, casi recto.
const fs = require("fs");
const src = fs.readFileSync(__dirname + "/web/drive-ui.js", "utf8");
const pick = (re) => src.match(re)[0];
eval(pick(/const STICK_DEAD_ZONE[^\n]*\n[^\n]*\n[^\n]*/) + "\n" + pick(/function stickVector[\s\S]*?\n}\n/)
  + "\nglobalThis.stickVector = stickVector;");
const r = 75, near = (a, b) => Math.abs(a - b) < 1e-6;
const cases = [
  ["centro", 0, 0, (v) => v.x === 0 && v.y === 0],
  ["zona muerta (6 px)", 0, -6, (v) => v.y === 0],
  ["justo fuera de la zona muerta empieza cerca de 0", 0, -7, (v) => v.y > 0 && v.y < 0.03],
  ["mitad del radio", 0, -37.5, (v) => v.y > 0.55 && v.y < 0.6],
  ["80 % del radio ya es tope", 0, -60, (v) => near(v.y, 1)],
  ["borde", 0, -75, (v) => near(v.y, 1) && v.x === 0],
  ["fuera del círculo", 0, -140, (v) => near(v.y, 1)],
  ["casi recto (8°) avanza derecho", Math.tan(8 * Math.PI / 180) * 70, -70, (v) => v.x === 0 && near(v.y, 1)],
  ["diagonal a tope: magnitud 1", 60, -60, (v) => near(Math.hypot(v.x, v.y), 1) && near(v.x, v.y)],
  ["atrás a tope", 0, 75, (v) => near(v.y, -1)],
  ["derecha a tope", 75, 0, (v) => near(v.x, 1) && v.y === 0],
];
let fails = 0;
for (const [name, dx, dy, ok] of cases) {
  const v = stickVector(dx, dy, r);
  const pass = ok(v);
  if (!pass) fails++;
  console.log((pass ? "ok   " : "FALLA") + " " + name + " → x=" + v.x.toFixed(3) + " y=" + v.y.toFixed(3));
}
// Con 🐢/🚶/🐇 el tope del joystick manda exactamente la velocidad del modo.
for (const speed of [0.15, 0.30, 0.45]) {
  const v = stickVector(0, -75, r);
  console.log("modo " + speed * 100 + " cm/s a tope → " + (v.y * speed).toFixed(3) + " m/s");
  if (!near(v.y * speed, speed)) fails++;
}
if (fails) { console.log(fails + " fallas"); process.exit(1); }
console.log("Joystick: todas las pruebas pasaron");
