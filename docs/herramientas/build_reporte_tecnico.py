#!/usr/bin/env python3
"""Genera el Reporte Técnico en Word a partir de docs/REPORTE_TECNICO.md.

Uso (desde la raíz del repositorio):
    python3 docs/herramientas/build_reporte_tecnico.py salida.docx [paginas.json]

Requiere pandoc, python-docx y Pillow. El segundo argumento es opcional: una lista
JSON con el número de página de cada entrada del índice (segunda pasada).
"""
import json, os, subprocess, sys, tempfile
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

OUT = sys.argv[1]
PAGES = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else []
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
BLACK = RGBColor(0, 0, 0)
FONT = 'Arial'

tmp = tempfile.mkdtemp()
raw = os.path.join(tmp, 'raw.docx')

# Las ecuaciones ($$ ... \qquad (n)$$, con \\ entre renglones) se convierten en imágenes
# con matplotlib, para que se vean igual en Word, en LibreOffice y en el PDF.
import re
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
matplotlib.rcParams['mathtext.fontset'] = 'stix'


def render_equation(tex, path):
    lines = [l.strip() for l in tex.split(r'\\')]
    fig = plt.figure(figsize=(8, 0.46 * len(lines)), dpi=300)
    for i, line in enumerate(lines):
        fig.text(0.5, 1 - (i + 0.5) / len(lines), '$' + line.replace(r'\frac', r'\dfrac') + '$', ha='center', va='center', fontsize=12)
    fig.savefig(path, dpi=300, bbox_inches='tight', pad_inches=0.03)
    plt.close(fig)
    from PIL import Image
    w, h = Image.open(path).size
    return w / 300.0 * 2.54


def equation(match):
    tex = match.group(1).strip()
    number = re.search(r'\\qquad \((\d+)\)$', tex)
    tex = tex[:number.start()].strip()
    path = os.path.join(tmp, 'eq%s.png' % number.group(1))
    width = render_equation(tex, path)
    return '![](%s){width=%.2fcm}      (%s)' % (path, width, number.group(1))


source = open(os.path.join(REPO, 'docs', 'REPORTE_TECNICO.md'), encoding='utf-8').read()
source = re.sub(r'^\$\$(.*)\$\$$', equation, source, flags=re.M)
prepared = os.path.join(tmp, 'reporte.md')
open(prepared, 'w', encoding='utf-8').write(source)
subprocess.run(['pandoc', prepared, '-o', raw, '--resource-path', REPO, '--no-highlight'], check=True)
doc = Document(raw)
S = {s.name: s for s in doc.styles}


def set_font(target, size, bold=None, name=FONT):
    target.font.name = name; target.font.size = Pt(size); target.font.color.rgb = BLACK
    if bold is not None:
        target.font.bold = bold
    rpr = target.element.get_or_add_rPr(); rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts'); rpr.append(rf)
    for a in ('w:ascii', 'w:hAnsi', 'w:cs', 'w:eastAsia'):
        rf.set(qn(a), name)
    for a in ('w:asciiTheme', 'w:hAnsiTheme', 'w:cstheme', 'w:eastAsiaTheme'):
        if rf.get(qn(a)) is not None:
            del rf.attrib[qn(a)]


for n in ('Normal', 'Body Text', 'First Paragraph', 'Compact'):
    if n in S:
        set_font(S[n], 11)
for n in ('Body Text', 'First Paragraph'):
    S[n].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    S[n].paragraph_format.space_after = Pt(6); S[n].paragraph_format.line_spacing = 1.15
for n, size, before in (('Heading 1', 14, 18), ('Heading 2', 12, 14), ('Heading 3', 11, 10)):
    if n in S:
        set_font(S[n], size, True); S[n].font.italic = False
        S[n].paragraph_format.space_before = Pt(before); S[n].paragraph_format.space_after = Pt(6)
        S[n].paragraph_format.keep_with_next = True
for s in doc.styles:
    if s.name == 'Hyperlink':
        s.font.color.rgb = BLACK
    if s.name in ('Verbatim Char', 'Source Code'):
        set_font(s, 8.5, name='Courier New')


AFTER_PPR = ('tabs', 'suppressAutoHyphens', 'kinsoku', 'wordWrap', 'overflowPunct', 'topLinePunct', 'autoSpaceDE',
             'autoSpaceDN', 'bidi', 'adjustRightInd', 'snapToGrid', 'spacing', 'ind', 'contextualSpacing',
             'mirrorIndents', 'suppressOverlap', 'jc', 'textDirection', 'textAlignment', 'textboxTightWrap',
             'outlineLvl', 'divId', 'cnfStyle', 'rPr', 'sectPr', 'pPrChange')
AFTER_TCPR = ('noWrap', 'tcMar', 'textDirection', 'tcFitText', 'vAlign', 'hideMark')


def insert_ordered(parent, element, successors):
    """Inserta el elemento antes del primer sucesor que exista, para respetar el esquema."""
    for child in parent:
        if child.tag.split('}')[1] in successors:
            child.addprevious(element); return
    parent.append(element)


def shade(parent, fill, successors=AFTER_PPR):
    sh = OxmlElement('w:shd'); sh.set(qn('w:val'), 'clear'); sh.set(qn('w:color'), 'auto'); sh.set(qn('w:fill'), fill)
    insert_ordered(parent, sh, successors)


# Título de primer nivel con línea inferior
ppr = S['Heading 1'].element.get_or_add_pPr(); bd = OxmlElement('w:pBdr'); b = OxmlElement('w:bottom')
for k, v in (('w:val', 'single'), ('w:sz', '8'), ('w:space', '2'), ('w:color', '000000')):
    b.set(qn(k), v)
bd.append(b); insert_ordered(ppr, bd, ('shd',) + AFTER_PPR)

# Tablas: bordes, encabezado gris, texto de 9 pt
for t in doc.tables:
    tblPr = t._tbl.tblPr; borders = OxmlElement('w:tblBorders')
    for e in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        x = OxmlElement('w:' + e)
        for k, v in (('w:val', 'single'), ('w:sz', '4'), ('w:space', '0'), ('w:color', '000000')):
            x.set(qn(k), v)
        borders.append(x)
    look = tblPr.find(qn('w:tblLook'))
    if look is not None:
        look.addprevious(borders)
    else:
        tblPr.append(borders)
    ncols = len(t.columns)
    weight = [max(6.0, min(60.0, max(len(c.text) for c in col.cells))) ** 0.6 for col in t.columns]
    widths = [16.0 * w / sum(weight) for w in weight]
    t.autofit = False
    grid = t._tbl.find(qn('w:tblGrid'))
    if grid is not None:
        for g, w in zip(grid.findall(qn('w:gridCol')), widths):
            g.set(qn('w:w'), str(int(w * 567)))
    for row in t.rows:
        for c, w in zip(row.cells, widths):
            c.width = Cm(w)
    for ri, row in enumerate(t.rows):
        row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
        if ri == 0:
            row._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for c in row.cells:
            if ri == 0:
                shade(c._tc.get_or_add_tcPr(), 'D9D9D9', AFTER_TCPR)
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(2); p.paragraph_format.space_before = Pt(2)
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                for r in p.runs:
                    r.font.size = Pt(9); r.font.name = FONT
                    if ri == 0:
                        r.font.bold = True

# Párrafos: códigos sombreados, pies de figura y títulos de tabla
for p in doc.paragraphs:
    name = p.style.name
    text = p.text.strip()
    style_el = p._p.find(qn('w:pPr'))
    style_id = style_el.find(qn('w:pStyle')).get(qn('w:val')) if style_el is not None and style_el.find(qn('w:pStyle')) is not None else ''
    if style_id == 'SourceCode':
        for r in p.runs:
            r.font.name = 'Courier New'; r.font.size = Pt(8.5)
            rf = r._r.get_or_add_rPr().find(qn('w:rFonts'))
            if rf is not None:
                for a in ('w:ascii', 'w:hAnsi', 'w:cs'):
                    rf.set(qn(a), 'Courier New')
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pp = p._p.get_or_add_pPr(); shade(pp, 'F2F2F2')
        p.paragraph_format.left_indent = Cm(0.3); p.paragraph_format.space_after = Pt(8)
        p.paragraph_format.line_spacing = 1.0
    elif name.startswith('Heading'):
        for r in p.runs:
            r.font.color.rgb = BLACK; r.font.bold = True
        if name == 'Heading 1':
            p.paragraph_format.page_break_before = True
    elif name in ('Captioned Figure', 'Figure'):
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.keep_with_next = True
    elif name == 'Image Caption':
        p._p.getparent().remove(p._p)      # el pie se escribe aparte, con su fuente
    elif text.startswith('Figura ') and p.runs and p.runs[0].italic:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after = Pt(10)
        for r in p.runs:
            r.font.size = Pt(9.5)
    elif text.startswith('Fuente:'):
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT; p.paragraph_format.space_after = Pt(10)
        for r in p.runs:
            r.font.size = Pt(9)
    elif text.startswith('Tabla ') and p.runs and p.runs[0].bold:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT; p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_before = Pt(8); p.paragraph_format.space_after = Pt(4)
    elif re.search(r'\(\d+\)$', text) and p._p.findall('.//' + qn('w:drawing')) and len(text) < 16:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after = Pt(8)
# Referencias con sangría francesa
in_refs = False
for p in doc.paragraphs:
    if p.style.name.startswith('Heading'):
        in_refs = p.text.strip() == 'Referencias'
    elif in_refs:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.left_indent = Cm(1.27); p.paragraph_format.first_line_indent = Cm(-1.27)

for s in doc.sections:
    s.left_margin = s.right_margin = Cm(2.5); s.top_margin = s.bottom_margin = Cm(2.5)

body = doc.element.body; first = body[0]


def para(text, size=11, bold=False, align=WD_ALIGN_PARAGRAPH.CENTER, after=6, before=0):
    p = doc.add_paragraph(); p.alignment = align
    p.paragraph_format.space_after = Pt(after); p.paragraph_format.space_before = Pt(before)
    r = p.add_run(text); r.bold = bold; r.font.size = Pt(size); r.font.name = FONT; r.font.color.rgb = BLACK
    first.addprevious(p._p); return p


# Portada
para('ITESO, Universidad Jesuita de Guadalajara', 16, True, before=40, after=10)
para('Proyecto de Aplicación Profesional (PAP)', 13, True, after=4)
para('PAP 4D08', 12, after=4)
para('Programa de Desarrollo Tecnológico para la Sustentabilidad Ambiental, Energética y Alimentaria III', 12, after=60)
para('REPORTE TÉCNICO', 24, True, after=14)
para('Navegación y percepción en el robot HiWonder JetAuto: SLAM con LiDAR, fusión con cámara RGB-D y operación segura', 14, True, after=8)
para('Guía de replicación para la plataforma RoboMeshA', 12, after=8)
para('Equipo 3: Navegación y Percepción Avanzada HiWonder', 12, True, after=55)
para('Integrantes', 12, True, after=4)
for n in ('Ulises Jesús Pérez González', 'Diego Hernández Mora', 'Ricardo Becerra Hernández',
          'Adán Tadeo Chávez Cabrales', 'Juan Carlos Vázquez Téllez'):
    para(n, 12, after=2)
para('Docente responsable: Guillermo Luis Osuna González', 12, before=34, after=2)
para('Coordinadora: Jaqueline Bernal', 12, after=55)
last = para('Tlaquepaque, Jalisco. Diciembre de 2026', 12)
last.add_run().add_break(WD_BREAK.PAGE)

# Índice
para('ÍNDICE', 14, True, after=12)
heads = [(p.style.name, p.text) for p in doc.paragraphs if p.style.name in ('Heading 1', 'Heading 2')]
for hi, (st, tx) in enumerate(heads):
    lvl = 1 if st == 'Heading 1' else 2
    p = para(tx, 10.5 if lvl == 1 else 10, lvl == 1, WD_ALIGN_PARAGRAPH.LEFT, after=1, before=5 if lvl == 1 else 0)
    p.paragraph_format.left_indent = Cm(0 if lvl == 1 else 0.8)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    if hi < len(PAGES) and PAGES[hi]:
        r = p.add_run('\t%d' % PAGES[hi]); r.font.size = Pt(10); r.font.name = FONT; r.bold = False

# Pie con número de página
for s in doc.sections:
    fp = s.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run('Reporte Técnico, Equipo 3, PAP 4D08, Otoño 2026    |    Página '); r.font.size = Pt(8.5); r.font.name = FONT
    for kind in ('begin', None, 'end'):
        rr = OxmlElement('w:r')
        if kind:
            f = OxmlElement('w:fldChar'); f.set(qn('w:fldCharType'), kind); rr.append(f)
        else:
            t = OxmlElement('w:instrText'); t.text = 'PAGE'; rr.append(t)
        fp._p.append(rr)

doc.save(OUT)
json.dump([h[1] for h in heads], open(os.path.join(os.path.dirname(os.path.abspath(OUT)), 'heads.json'), 'w'))
print('ok', len(heads), 'entradas de índice')
