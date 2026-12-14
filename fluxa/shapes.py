"""Shape definitions: built-in geometric shapes, flowchart, containers,
network icons (SVG) and UML. Custom SVG packs are registered at runtime."""
import hashlib
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPolygonF

N, E, S, W = (0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0)
PORTS4 = [(0.0, -0.5, N), (0.5, 0.0, E), (0.0, 0.5, S), (-0.5, 0.0, W)]
# first four are the main (dynamic-glue) points; the rest are extra points for manual attachment
PORTS12 = PORTS4 + [(-0.25, -0.5, N), (0.25, -0.5, N), (0.5, -0.25, E), (0.5, 0.25, E),
                    (-0.25, 0.5, S), (0.25, 0.5, S), (-0.5, -0.25, W), (-0.5, 0.25, W)]

# svg key -> bytes
SVG_DATA = {}
# shape id -> ShapeDef
REGISTRY = {}
# ordered categories: (category_id, title, [sid...], custom_pack_name or None)
CATEGORIES = []


class ShapeDef:
    def __init__(self, sid, name, category, kind="path", path=None, size=(120, 60),
                 ports=PORTS4, label="center", style=None, svg_key=None, tags="",
                 text="", text_ratio=1.0):
        self.text_ratio = text_ratio
        self.sid = sid
        self.name = name
        self.category = category
        self.kind = kind          # path | svg | container | lane_h | lane_v | uml_class | text
        self.path = path          # fn(w, h) -> [(QPainterPath, mode)]
        self.size = size
        self.ports = ports
        self.label = label        # center | below | none
        self.style = style or {}
        self.svg_key = svg_key
        self.tags = (tags + " " + category + " " + name).lower()
        self.text = text


def register_svg(data: bytes) -> str:
    key = "sha:" + hashlib.sha1(data).hexdigest()[:16]
    SVG_DATA[key] = data
    return key


# ---------------------------------------------------------------- helpers
def _poly(pts, w, h):
    p = QPainterPath()
    p.addPolygon(QPolygonF([QPointF(x * w, y * h) for x, y in pts]))
    p.closeSubpath()
    return p


def P(pts):
    return lambda w, h: [(_poly(pts, w, h), "fill")]


def rect(w, h):
    p = QPainterPath(); p.addRect(-w / 2, -h / 2, w, h); return [(p, "fill")]


def rrect(w, h):
    p = QPainterPath(); r = min(w, h) * 0.18
    p.addRoundedRect(-w / 2, -h / 2, w, h, r, r); return [(p, "fill")]


def stadium(w, h):
    p = QPainterPath(); r = min(w, h) / 2
    p.addRoundedRect(-w / 2, -h / 2, w, h, r, r); return [(p, "fill")]


def ellipse(w, h):
    p = QPainterPath(); p.addEllipse(-w / 2, -h / 2, w, h); return [(p, "fill")]


def parallelogram(w, h):
    k = min(w * 0.25, h * 0.5)
    p = QPainterPath()
    p.addPolygon(QPolygonF([QPointF(-w / 2 + k, -h / 2), QPointF(w / 2, -h / 2),
                            QPointF(w / 2 - k, h / 2), QPointF(-w / 2, h / 2)]))
    p.closeSubpath(); return [(p, "fill")]


def hexagon(w, h):
    k = min(w * 0.25, h * 0.5)
    p = QPainterPath()
    p.addPolygon(QPolygonF([QPointF(-w / 2 + k, -h / 2), QPointF(w / 2 - k, -h / 2), QPointF(w / 2, 0),
                            QPointF(w / 2 - k, h / 2), QPointF(-w / 2 + k, h / 2), QPointF(-w / 2, 0)]))
    p.closeSubpath(); return [(p, "fill")]


def octagon(w, h):
    k = min(w, h) * 0.29
    pts = [(-w / 2 + k, -h / 2), (w / 2 - k, -h / 2), (w / 2, -h / 2 + k), (w / 2, h / 2 - k),
           (w / 2 - k, h / 2), (-w / 2 + k, h / 2), (-w / 2, h / 2 - k), (-w / 2, -h / 2 + k)]
    p = QPainterPath(); p.addPolygon(QPolygonF([QPointF(*a) for a in pts])); p.closeSubpath()
    return [(p, "fill")]


def star(w, h):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        r = 0.5 if i % 2 == 0 else 0.2
        pts.append(QPointF(math.cos(a) * r * w, (math.sin(a) * r + 0.05) * h))
    p = QPainterPath(); p.addPolygon(QPolygonF(pts)); p.closeSubpath(); return [(p, "fill")]


def document(w, h):
    a = h * 0.1
    p = QPainterPath()
    p.moveTo(-w / 2, -h / 2); p.lineTo(w / 2, -h / 2); p.lineTo(w / 2, h / 2 - a)
    p.cubicTo(w * 0.2, h / 2 - 3 * a, -w * 0.2, h / 2 + 2 * a, -w / 2, h / 2 - a)
    p.closeSubpath(); return [(p, "fill")]


def multi_document(w, h):
    o = min(6.0, w * 0.06, h * 0.08)
    out = []
    for i in (2, 1):
        r = QPainterPath(); r.addRect(-w / 2 + i * o, -h / 2, w - 2 * o, h - 2 * o)
        r.translate(0, (2 - i) * o)
        out.append((r, "fill"))
    d = document(w - 2 * o, h - 2 * o)[0][0]
    d.translate(-o, o)
    out.append((d, "fill"))
    return out


def predefined(w, h):
    p = rect(w, h)[0][0]
    k = min(10.0, w * 0.1)
    l = QPainterPath()
    l.moveTo(-w / 2 + k, -h / 2); l.lineTo(-w / 2 + k, h / 2)
    l.moveTo(w / 2 - k, -h / 2); l.lineTo(w / 2 - k, h / 2)
    return [(p, "fill"), (l, "line")]


def internal_storage(w, h):
    p = rect(w, h)[0][0]
    k = min(10.0, w * 0.12, h * 0.2)
    l = QPainterPath()
    l.moveTo(-w / 2 + k, -h / 2); l.lineTo(-w / 2 + k, h / 2)
    l.moveTo(-w / 2, -h / 2 + k); l.lineTo(w / 2, -h / 2 + k)
    return [(p, "fill"), (l, "line")]


def cylinder(w, h):
    e = min(h * 0.12, w * 0.2, 14.0)
    p = QPainterPath()
    p.moveTo(-w / 2, -h / 2 + e)
    p.lineTo(-w / 2, h / 2 - e)
    p.arcTo(QRectF(-w / 2, h / 2 - 2 * e, w, 2 * e), 180, 180)
    p.lineTo(w / 2, -h / 2 + e)
    p.arcTo(QRectF(-w / 2, -h / 2, w, 2 * e), 0, 180)
    p.closeSubpath()
    t = QPainterPath(); t.addEllipse(QRectF(-w / 2, -h / 2, w, 2 * e))
    return [(p, "fill"), (t, "fill")]


def delay(w, h):
    r = min(h / 2, w / 2)
    p = QPainterPath()
    p.moveTo(-w / 2, -h / 2); p.lineTo(w / 2 - r, -h / 2)
    p.arcTo(QRectF(w / 2 - 2 * r, -h / 2, 2 * r, h), 90, -180)
    p.lineTo(-w / 2, h / 2); p.closeSubpath(); return [(p, "fill")]


def note(w, h):
    f = min(14.0, w * 0.2, h * 0.25)
    p = QPainterPath()
    p.addPolygon(QPolygonF([QPointF(-w / 2, -h / 2), QPointF(w / 2 - f, -h / 2), QPointF(w / 2, -h / 2 + f),
                            QPointF(w / 2, h / 2), QPointF(-w / 2, h / 2)]))
    p.closeSubpath()
    l = QPainterPath(); l.moveTo(w / 2 - f, -h / 2); l.lineTo(w / 2 - f, -h / 2 + f); l.lineTo(w / 2, -h / 2 + f)
    return [(p, "fill"), (l, "line")]


def callout(w, h):
    body = QPainterPath(); r = min(w, h) * 0.15
    body.addRoundedRect(-w / 2, -h / 2, w, h * 0.75, r, r)
    tail = QPainterPath()
    tail.addPolygon(QPolygonF([QPointF(-w * 0.28, h * 0.2), QPointF(-w * 0.3, h / 2), QPointF(-w * 0.05, h * 0.2)]))
    tail.closeSubpath()
    return [(body.united(tail), "fill")]


def cloud(w, h):
    circles = [(-0.28, 0.1, 0.22, 0.3), (-0.08, -0.12, 0.26, 0.36), (0.2, -0.06, 0.24, 0.32),
               (0.3, 0.14, 0.2, 0.26), (0.02, 0.2, 0.3, 0.28)]
    p = QPainterPath()
    for cx, cy, rx, ry in circles:
        c = QPainterPath(); c.addEllipse(QPointF(cx * w, cy * h), rx * w, ry * h)
        p = p.united(c)
    return [(p.simplified(), "fill")]


def cube(w, h):
    d = min(w, h) * 0.15
    front = QPainterPath(); front.addRect(-w / 2, -h / 2 + d, w - d, h - d)
    top = QPainterPath(); top.addPolygon(QPolygonF([QPointF(-w / 2, -h / 2 + d), QPointF(-w / 2 + d, -h / 2),
                                                    QPointF(w / 2, -h / 2), QPointF(w / 2 - d, -h / 2 + d)]))
    top.closeSubpath()
    side = QPainterPath(); side.addPolygon(QPolygonF([QPointF(w / 2 - d, -h / 2 + d), QPointF(w / 2, -h / 2),
                                                      QPointF(w / 2, h / 2 - d), QPointF(w / 2 - d, h / 2)]))
    side.closeSubpath()
    return [(front, "fill"), (top, "fill"), (side, "fill")]


def package(w, h):
    t = min(16.0, h * 0.3)
    tab = QPainterPath(); tab.addRect(-w / 2, -h / 2, max(30.0, w * 0.4), t)
    body = QPainterPath(); body.addRect(-w / 2, -h / 2 + t, w, h - t)
    return [(tab, "fill"), (body, "fill")]


def component(w, h):
    body = QPainterPath(); body.addRect(-w / 2 + 8, -h / 2, w - 8, h)
    a = QPainterPath(); a.addRect(-w / 2, -h * 0.25 - 5, 16, 10)
    b = QPainterPath(); b.addRect(-w / 2, h * 0.25 - 5, 16, 10)
    return [(body, "fill"), (a, "fill"), (b, "fill")]


def actor(w, h):
    hr = min(w, h) * 0.18
    head = QPainterPath(); head.addEllipse(QPointF(0, -h / 2 + hr), hr, hr)
    l = QPainterPath()
    l.moveTo(0, -h / 2 + 2 * hr); l.lineTo(0, h * 0.15)
    l.moveTo(-w / 2, -h / 2 + 2 * hr + h * 0.12); l.lineTo(w / 2, -h / 2 + 2 * hr + h * 0.12)
    l.moveTo(-w / 2 + w * 0.1, h / 2); l.lineTo(0, h * 0.15); l.lineTo(w / 2 - w * 0.1, h / 2)
    hit = QPainterPath(); hit.addRect(-w / 2, -h / 2, w, h)
    return [(head, "fill"), (l, "line"), (hit, "hit")]


def initial_state(w, h):
    p = QPainterPath(); p.addEllipse(-w / 2, -h / 2, w, h); return [(p, "solid")]


def final_state(w, h):
    p = QPainterPath(); p.addEllipse(-w / 2, -h / 2, w, h)
    i = QPainterPath(); i.addEllipse(-w * 0.32, -h * 0.32, w * 0.64, h * 0.64)
    return [(p, "fill"), (i, "solid")]


def bar(w, h):
    p = QPainterPath(); p.addRect(-w / 2, -h / 2, w, h); return [(p, "solid")]


def braces(w, h):  # annotation bracket
    l = QPainterPath(); k = min(12.0, w * 0.3)
    l.moveTo(-w / 2 + k, -h / 2); l.lineTo(-w / 2, -h / 2); l.lineTo(-w / 2, h / 2); l.lineTo(-w / 2 + k, h / 2)
    hit = QPainterPath(); hit.addRect(-w / 2, -h / 2, w, h)
    return [(l, "line"), (hit, "hit")]


# ---------------------------------------------------------------- network icons
_B = 'fill="#DBEAFE" stroke="#1E40AF" stroke-width="2.5" stroke-linejoin="round"'
_Wt = 'fill="#FFFFFF" stroke="#1E40AF" stroke-width="2" stroke-linejoin="round"'
_L = 'fill="none" stroke="#1E40AF" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"'


def _svg(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' + body + '</svg>').encode()


NETWORK_ICONS = [
    ("net_server", "Servidor", "server rack", _svg(
        f'<rect x="14" y="4" width="36" height="56" rx="4" {_B}/>'
        f'<rect x="19" y="11" width="26" height="8" rx="1.5" {_Wt}/>'
        f'<rect x="19" y="23" width="26" height="8" rx="1.5" {_Wt}/>'
        f'<rect x="19" y="35" width="26" height="8" rx="1.5" {_Wt}/>'
        '<circle cx="40" cy="15" r="1.8" fill="#22C55E"/><circle cx="40" cy="27" r="1.8" fill="#22C55E"/>'
        '<circle cx="40" cy="39" r="1.8" fill="#F59E0B"/><circle cx="32" cy="52" r="3" fill="#3B82F6"/>')),
    ("net_pc", "Computador", "desktop pc workstation", _svg(
        f'<rect x="6" y="8" width="52" height="36" rx="3" {_B}/>'
        '<rect x="11" y="13" width="42" height="26" rx="1" fill="#3B82F6" opacity="0.85"/>'
        f'<path d="M27 44 L25 54 H39 L37 44" {_B}/><rect x="18" y="54" width="28" height="4" rx="2" fill="#1E40AF"/>')),
    ("net_laptop", "Notebook", "laptop", _svg(
        f'<rect x="12" y="10" width="40" height="29" rx="2.5" {_B}/>'
        '<rect x="16" y="14" width="32" height="21" rx="1" fill="#3B82F6" opacity="0.85"/>'
        f'<path d="M4 43 H60 L56 51 H8 Z" {_B}/>')),
    ("net_router", "Roteador", "router", _svg(
        f'<path d="M6 28 V38 C6 44 18 48 32 48 S58 44 58 38 V28" {_B}/>'
        f'<ellipse cx="32" cy="28" rx="26" ry="10" {_B}/>'
        f'<path d="M28 28 H16 M20 24.5 L16 28 L20 31.5 M36 28 H48 M44 24.5 L48 28 L44 31.5" {_L}/>')),
    ("net_switch", "Switch", "switch", _svg(
        f'<rect x="4" y="18" width="56" height="28" rx="3" {_B}/>'
        f'<path d="M14 27 H36 M32 23.5 L36 27 L32 30.5 M50 37 H28 M32 33.5 L28 37 L32 40.5" {_L}/>')),
    ("net_firewall", "Firewall", "firewall security", _svg(
        '<rect x="6" y="12" width="52" height="40" rx="2" fill="#FEE2E2" stroke="#B91C1C" stroke-width="2.5"/>'
        '<path d="M6 22 H58 M6 32 H58 M6 42 H58 M20 12 V22 M40 12 V22 M30 22 V32 M50 22 V32 M20 32 V42 M40 32 V42 M30 42 V52 M50 42 V52 M12 22 V32 M12 42 V52" '
        'fill="none" stroke="#B91C1C" stroke-width="2"/>')),
    ("net_cloud", "Nuvem", "cloud internet", _svg(
        f'<path d="M18 48 H48 A12 12 0 0 0 49 24 A16 16 0 0 0 19 20 A11 11 0 0 0 18 48 Z" {_B}/>')),
    ("net_internet", "Internet", "globe web", _svg(
        f'<circle cx="32" cy="32" r="26" {_B}/>'
        f'<ellipse cx="32" cy="32" rx="11" ry="26" fill="none" stroke="#1E40AF" stroke-width="2"/>'
        '<path d="M6 32 H58 M10 19 H54 M10 45 H54" fill="none" stroke="#1E40AF" stroke-width="2"/>')),
    ("net_database", "Banco de dados", "database db sql", _svg(
        f'<path d="M10 14 V50 C10 55 20 59 32 59 S54 55 54 50 V14" {_B}/>'
        f'<ellipse cx="32" cy="14" rx="22" ry="8" {_Wt}/>'
        '<path d="M10 26 C10 31 20 35 32 35 S54 31 54 26 M10 38 C10 43 20 47 32 47 S54 43 54 38" fill="none" stroke="#1E40AF" stroke-width="2"/>')),
    ("net_storage", "Storage / NAS", "nas storage disk", _svg(
        f'<rect x="8" y="8" width="48" height="14" rx="3" {_B}/><rect x="8" y="25" width="48" height="14" rx="3" {_B}/>'
        f'<rect x="8" y="42" width="48" height="14" rx="3" {_B}/>'
        '<circle cx="48" cy="15" r="2" fill="#22C55E"/><circle cx="48" cy="32" r="2" fill="#22C55E"/><circle cx="48" cy="49" r="2" fill="#22C55E"/>')),
    ("net_printer", "Impressora", "printer", _svg(
        f'<rect x="18" y="6" width="28" height="16" {_Wt}/><rect x="6" y="20" width="52" height="24" rx="4" {_B}/>'
        f'<rect x="16" y="38" width="32" height="20" {_Wt}/><circle cx="50" cy="28" r="2.2" fill="#22C55E"/>')),
    ("net_ap", "Access Point Wi-Fi", "wireless wifi ap", _svg(
        f'<rect x="10" y="42" width="44" height="12" rx="6" {_B}/>'
        f'<path d="M24 32 Q32 25 40 32 M18 26 Q32 14 46 26 M12 20 Q32 3 52 20" {_L}/><circle cx="32" cy="37" r="2.8" fill="#1E40AF"/>')),
    ("net_phone", "Smartphone", "phone mobile celular", _svg(
        f'<rect x="18" y="4" width="28" height="56" rx="5" {_B}/><rect x="22" y="10" width="20" height="40" rx="1" fill="#3B82F6" opacity="0.85"/>'
        '<circle cx="32" cy="55" r="2" fill="#1E40AF"/>')),
    ("net_lb", "Balanceador de carga", "load balancer", _svg(
        f'<rect x="4" y="18" width="56" height="28" rx="14" {_B}/>'
        f'<path d="M12 32 H24 L36 24 H48 M24 32 L36 40 H48 M44 21 L48 24 L44 27 M44 37 L48 40 L44 43" {_L}/>')),
    ("net_modem", "Modem", "modem", _svg(
        f'<rect x="6" y="28" width="52" height="20" rx="4" {_B}/><path d="M46 28 L52 10" {_L}/>'
        '<circle cx="16" cy="38" r="2" fill="#22C55E"/><circle cx="24" cy="38" r="2" fill="#22C55E"/><circle cx="32" cy="38" r="2" fill="#F59E0B"/>')),
    ("net_user", "Usuário", "user person pessoa", _svg(
        f'<circle cx="32" cy="20" r="11" {_B}/><path d="M10 58 C10 44 20 36 32 36 S54 44 54 58 Z" {_B}/>')),
    ("net_camera", "Câmera IP", "camera cctv", _svg(
        f'<rect x="8" y="18" width="38" height="20" rx="4" {_B}/><path d="M46 24 L56 19 V37 L46 32 Z" {_B}/>'
        f'<path d="M22 38 V50 H12" {_L}/><circle cx="18" cy="28" r="4" fill="#3B82F6"/>')),
    ("net_vm", "Máquina virtual", "vm virtual container", _svg(
        f'<rect x="8" y="8" width="48" height="48" rx="6" {_B} stroke-dasharray="5 3"/>'
        f'<rect x="18" y="18" width="28" height="28" rx="3" {_Wt}/><path d="M24 28 L32 36 L40 28" {_L}/>')),
]

# ---------------------------------------------------------------- registry
def _add(d):
    REGISTRY[d.sid] = d
    return d.sid


TEXT_STYLE = {"fill": "none", "stroke": "none", "size": 11}
CONTAINER_STYLE = {"fill": "#F8FAFC", "stroke": "#94A3B8", "width": 1.2, "bold": True}
SOLID_STYLE = {"fill": "#1F2937", "stroke": "#1F2937"}


def build_builtin():
    if REGISTRY:
        return
    basic = [
        _add(ShapeDef("rect", "Retângulo", "basic", path=rect)),
        _add(ShapeDef("rrect", "Retângulo arredondado", "basic", path=rrect)),
        _add(ShapeDef("ellipse", "Elipse", "basic", path=ellipse, size=(110, 70))),
        _add(ShapeDef("circle", "Círculo", "basic", path=ellipse, size=(70, 70))),
        _add(ShapeDef("triangle", "Triângulo", "basic", path=P([(0, -.5), (.5, .5), (-.5, .5)]), size=(80, 70),
                      ports=[(0, -.5, N), (.25, 0, E), (0, .5, S), (-.25, 0, W)])),
        _add(ShapeDef("rtriangle", "Triângulo retângulo", "basic", path=P([(-.5, -.5), (.5, .5), (-.5, .5)]), size=(80, 70))),
        _add(ShapeDef("pentagon", "Pentágono", "basic", path=P([(0, -.5), (.5, -.12), (.31, .5), (-.31, .5), (-.5, -.12)]), size=(80, 76))),
        _add(ShapeDef("hexagon", "Hexágono", "basic", path=hexagon, size=(100, 70))),
        _add(ShapeDef("octagon", "Octógono", "basic", path=octagon, size=(80, 80))),
        _add(ShapeDef("star", "Estrela", "basic", path=star, size=(80, 80))),
        _add(ShapeDef("plus", "Cruz", "basic", path=P([(-.17, -.5), (.17, -.5), (.17, -.17), (.5, -.17), (.5, .17), (.17, .17), (.17, .5), (-.17, .5), (-.17, .17), (-.5, .17), (-.5, -.17), (-.17, -.17)]), size=(70, 70))),
        _add(ShapeDef("arrow_r", "Seta bloco", "basic arrow", path=P([(-.5, -.2), (.15, -.2), (.15, -.5), (.5, 0), (.15, .5), (.15, .2), (-.5, .2)]), size=(110, 60))),
        _add(ShapeDef("arrow_lr", "Seta dupla", "basic arrow", path=P([(-.5, 0), (-.25, -.5), (-.25, -.2), (.25, -.2), (.25, -.5), (.5, 0), (.25, .5), (.25, .2), (-.25, .2), (-.25, .5)]), size=(120, 60))),
        _add(ShapeDef("chevron", "Chevron", "basic", path=P([(-.5, -.5), (.25, -.5), (.5, 0), (.25, .5), (-.5, .5), (-.25, 0)]), size=(110, 50))),
        _add(ShapeDef("cube", "Cubo", "basic 3d", path=cube, size=(90, 80))),
        _add(ShapeDef("cylinder", "Cilindro", "basic", path=cylinder, size=(80, 90))),
        _add(ShapeDef("cloud", "Nuvem", "basic", path=cloud, size=(130, 80))),
        _add(ShapeDef("callout", "Balão", "basic speech", path=callout, size=(130, 80))),
        _add(ShapeDef("note", "Anotação", "basic note", path=note, size=(120, 70), style={"fill": "#FEF9C3", "stroke": "#A16207"})),
        _add(ShapeDef("text", "Texto", "basic text label", kind="text", path=rect, size=(140, 40), style=TEXT_STYLE, text="Texto")),
        _add(ShapeDef("bracket", "Colchete", "basic annotation", path=braces, size=(30, 90), label="none")),
    ]
    flow = [
        _add(ShapeDef("fc_process", "Processo", "flow", path=rect)),
        _add(ShapeDef("fc_decision", "Decisão", "flow if", path=P([(0, -.5), (.5, 0), (0, .5), (-.5, 0)]), size=(120, 80), text_ratio=0.72)),
        _add(ShapeDef("fc_terminator", "Início / Fim", "flow terminator start end", path=stadium, size=(120, 50))),
        _add(ShapeDef("fc_data", "Dados (E/S)", "flow input output", path=parallelogram, text_ratio=0.72)),
        _add(ShapeDef("fc_document", "Documento", "flow", path=document, size=(120, 70))),
        _add(ShapeDef("fc_multidoc", "Vários documentos", "flow", path=multi_document, size=(120, 75))),
        _add(ShapeDef("fc_predefined", "Subprocesso", "flow predefined", path=predefined)),
        _add(ShapeDef("fc_manual_input", "Entrada manual", "flow", path=P([(-.5, -.15), (.5, -.5), (.5, .5), (-.5, .5)]))),
        _add(ShapeDef("fc_manual_op", "Operação manual", "flow", path=P([(-.5, -.5), (.5, -.5), (.35, .5), (-.35, .5)]))),
        _add(ShapeDef("fc_preparation", "Preparação", "flow", path=hexagon)),
        _add(ShapeDef("fc_delay", "Espera", "flow delay", path=delay)),
        _add(ShapeDef("fc_database", "Banco de dados", "flow database", path=cylinder, size=(90, 80))),
        _add(ShapeDef("fc_storage", "Armazenamento interno", "flow", path=internal_storage)),
        _add(ShapeDef("fc_connector", "Conector", "flow circle", path=ellipse, size=(40, 40))),
        _add(ShapeDef("fc_offpage", "Conector fora da página", "flow offpage", path=P([(-.5, -.5), (.5, -.5), (.5, .15), (0, .5), (-.5, .15)]), size=(60, 60))),
        _add(ShapeDef("fc_merge", "Mesclar", "flow", path=P([(-.5, -.5), (.5, -.5), (0, .5)]), size=(70, 60),
                      ports=[(0, -.5, N), (.25, 0, E), (0, .5, S), (-.25, 0, W)])),
        _add(ShapeDef("fc_extract", "Extrair", "flow", path=P([(0, -.5), (.5, .5), (-.5, .5)]), size=(70, 60),
                      ports=[(0, -.5, N), (.25, 0, E), (0, .5, S), (-.25, 0, W)])),
        _add(ShapeDef("fc_card", "Cartão", "flow", path=P([(-.3, -.5), (.5, -.5), (.5, .5), (-.5, .5), (-.5, -.3)]))),
        _add(ShapeDef("fc_note", "Comentário", "flow note annotation", path=note, size=(120, 60), style={"fill": "#FEF9C3", "stroke": "#A16207"})),
    ]
    cont = [
        _add(ShapeDef("container", "Contêiner / Grupo", "container group", kind="container", path=rect, size=(320, 220),
                      style=CONTAINER_STYLE, ports=[], text="Grupo")),
        _add(ShapeDef("lane_h", "Raia horizontal", "swimlane lane departamento", kind="lane_h", path=rect, size=(700, 160),
                      style=CONTAINER_STYLE, ports=[], text="Departamento")),
        _add(ShapeDef("lane_v", "Raia vertical", "swimlane lane departamento", kind="lane_v", path=rect, size=(220, 500),
                      style=CONTAINER_STYLE, ports=[], text="Departamento")),
        _add(ShapeDef("zone", "Zona / Sub-rede", "network zone subnet vlan", kind="container", path=rect, size=(360, 240),
                      style={"fill": "#F0FDF4", "stroke": "#16A34A", "width": 1.2, "dash": "dash", "bold": True}, ports=[], text="Rede 192.168.0.0/24")),
    ]
    net = []
    for sid, name, tags, data in NETWORK_ICONS:
        key = "builtin:" + sid
        SVG_DATA[key] = data
        net.append(_add(ShapeDef(sid, name, "network", kind="svg", size=(56, 56), label="below", svg_key=key, tags=tags,
                                 style={"fill": "none", "stroke": "none"}, text=name)))
    uml = [
        _add(ShapeDef("uml_class", "Classe", "uml class classe", kind="uml_class", size=(180, 110), style={"fill": "#FFFFFF", "stroke": "#334155"},
                      text="Classe")),
        _add(ShapeDef("uml_interface", "Interface", "uml interface", kind="uml_class", size=(180, 90), style={"fill": "#F5F3FF", "stroke": "#5B21B6"},
                      text="«interface»\nNomeInterface")),
        _add(ShapeDef("uml_enum", "Enumeração", "uml enum", kind="uml_class", size=(160, 110), style={"fill": "#ECFDF5", "stroke": "#047857"},
                      text="«enumeration»\nTipo")),
        _add(ShapeDef("uml_abstract", "Classe abstrata", "uml abstract", kind="uml_class", size=(180, 110), style={"fill": "#FFFFFF", "stroke": "#334155", "italic": True},
                      text="ClasseAbstrata")),
        _add(ShapeDef("uml_package", "Pacote", "uml package", path=package, size=(160, 110), style={"fill": "#FEF3C7", "stroke": "#92400E"}, text="pacote")),
        _add(ShapeDef("uml_note", "Nota", "uml note", path=note, size=(140, 70), style={"fill": "#FEF9C3", "stroke": "#A16207"})),
        _add(ShapeDef("uml_actor", "Ator", "uml actor", path=actor, size=(40, 70), label="below", style={"fill": "#FFFFFF", "stroke": "#334155"}, text="Ator")),
        _add(ShapeDef("uml_usecase", "Caso de uso", "uml use case", path=ellipse, size=(140, 60), style={"fill": "#FFFFFF", "stroke": "#334155"})),
        _add(ShapeDef("uml_component", "Componente", "uml component", path=component, size=(140, 70), style={"fill": "#FFFFFF", "stroke": "#334155"})),
        _add(ShapeDef("uml_node", "Nó", "uml node deployment", path=cube, size=(140, 90), style={"fill": "#FFFFFF", "stroke": "#334155"})),
        _add(ShapeDef("uml_state", "Estado / Ação", "uml state action activity", path=stadium, size=(130, 50), style={"fill": "#FFFFFF", "stroke": "#334155"})),
        _add(ShapeDef("uml_initial", "Estado inicial", "uml initial", path=initial_state, size=(26, 26), label="none", style=SOLID_STYLE)),
        _add(ShapeDef("uml_final", "Estado final", "uml final", path=final_state, size=(30, 30), label="none", style={"fill": "#FFFFFF", "stroke": "#1F2937"})),
        _add(ShapeDef("uml_fork", "Barra fork/join", "uml fork join", path=bar, size=(140, 8), label="none", style=SOLID_STYLE)),
        _add(ShapeDef("uml_decision", "Decisão (UML)", "uml decision", path=P([(0, -.5), (.5, 0), (0, .5), (-.5, 0)]), size=(40, 40),
                      style={"fill": "#FFFFFF", "stroke": "#334155"})),
    ]
    CATEGORIES[:] = [
        ("flow", "Fluxograma", flow, None),
        ("containers", "Contêineres e raias", cont, None),
        ("basic", "Formas básicas", basic, None),
        ("network", "Rede", net, None),
        ("uml", "UML", uml, None),
    ]
    for d in REGISTRY.values():
        if d.ports is PORTS4 and (d.kind == "uml_class" or d.path in (rect, rrect, stadium, predefined, internal_storage,
                                                                      document, multi_document, package, component)):
            d.ports = PORTS12
    for _cid, title, sids, _p in CATEGORIES:
        for sid in sids:
            REGISTRY[sid].tags += " " + title.lower() + " " + _cid


# ---------------------------------------------------------------- free-form geometry (Visio import, stencils)
def _geom_path_fn(geom):
    """geom = {"paths": [{"fill": bool, "line": bool, "d": [["M",x,y],["L",x,y],["C",x1,y1,x2,y2,x,y],["Z"]]}]}
    with coordinates normalised to the shape box (0..1, y downwards)."""
    def fn(w, h):
        out = []
        fill_all = QPainterPath()
        fill_all.setFillRule(Qt.OddEvenFill)
        strokes = []
        any_fill = False
        for sp in geom.get("paths", []):
            p = QPainterPath()
            closed = False
            for c in sp.get("d", []):
                op = c[0]
                if op == "M":
                    p.moveTo((c[1] - .5) * w, (c[2] - .5) * h)
                elif op == "L":
                    p.lineTo((c[1] - .5) * w, (c[2] - .5) * h)
                elif op == "C":
                    p.cubicTo((c[1] - .5) * w, (c[2] - .5) * h, (c[3] - .5) * w, (c[4] - .5) * h,
                              (c[5] - .5) * w, (c[6] - .5) * h)
                elif op == "Z":
                    p.closeSubpath()
                    closed = True
                elif op == "E":  # ellipse cx, cy, rx, ry
                    p.addEllipse(QPointF((c[1] - .5) * w, (c[2] - .5) * h), c[3] * w, c[4] * h)
                    closed = True
            fill, line = sp.get("fill", True), sp.get("line", True)
            if fill and (closed or sp.get("closed")):
                fill_all.addPath(p)   # Visio fills all geometry sections together (even-odd)
                any_fill = True
            if line:
                strokes.append(p)
        if any_fill:
            out.append((fill_all, "fillonly"))
        for p in strokes:
            out.append((p, "line"))
        if not out:
            p = QPainterPath(); p.addRect(-w / 2, -h / 2, w, h)
            out.append((p, "hit"))
        elif any_fill:
            out.append((fill_all, "hit"))
        return out
    return fn


def geom_def(geom, name="Forma", label="center", ports=None, style=None, category="custom", text="", size=None):
    import json as _json
    key = _json.dumps([geom, label, ports, size, style, text if size else None], sort_keys=True, separators=(",", ":"))
    sid = "geom:" + hashlib.sha1(key.encode()).hexdigest()[:16]
    d = REGISTRY.get(sid)
    if d is None:
        pts = [tuple(p[:2]) + (tuple(p[2]),) for p in ports] if ports else PORTS4
        d = ShapeDef(sid, name, category, kind="path", path=_geom_path_fn(geom), size=tuple(size or (96, 64)), ports=pts,
                     label=label, style=style or {}, text=text)
        d.geom = geom
        d.gports = ports
        REGISTRY[sid] = d
    return d


def default_text(sdef):
    return sdef.text


# Connector presets: name -> style overrides
CONNECTOR_PRESETS = [
    ("default", "Seta (padrão)", {"start": "none", "end": "arrow", "dash": "solid"}),
    ("line", "Linha simples", {"start": "none", "end": "none", "dash": "solid"}),
    ("both", "Seta dupla", {"start": "arrow", "end": "arrow", "dash": "solid"}),
    ("dashed", "Seta tracejada", {"start": "none", "end": "arrow", "dash": "dash"}),
    ("inherit", "UML: Herança", {"start": "none", "end": "triangle", "dash": "solid", "routing": "orthogonal"}),
    ("realize", "UML: Realização", {"start": "none", "end": "triangle", "dash": "dash"}),
    ("assoc", "UML: Associação", {"start": "none", "end": "none", "dash": "solid"}),
    ("assoc_dir", "UML: Associação direcionada", {"start": "none", "end": "open", "dash": "solid"}),
    ("dep", "UML: Dependência", {"start": "none", "end": "open", "dash": "dash"}),
    ("aggr", "UML: Agregação", {"start": "diamond", "end": "none", "dash": "solid"}),
    ("comp", "UML: Composição", {"start": "diamond_filled", "end": "none", "dash": "solid"}),
]
PRESET_MAP = {k: v for k, _, v in CONNECTOR_PRESETS}

ARROWS = [("none", "Nenhuma"), ("arrow", "Seta cheia"), ("open", "Seta aberta"), ("triangle", "Triângulo vazado"),
          ("diamond", "Losango vazado"), ("diamond_filled", "Losango cheio"), ("circle", "Círculo"), ("circle_filled", "Círculo cheio")]
