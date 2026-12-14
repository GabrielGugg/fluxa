"""Line icons rendered from inline SVG (no external files)."""
from PySide6.QtCore import QByteArray, Qt, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

_P = {
    "new": '<path d="M6 3H14L19 8V21H6Z M14 3V8H19"/>',
    "open": '<path d="M3 6H9L11 8H20V11 M3 6V19H19L22 11H6L3 19"/>',
    "save": '<path d="M5 4H16L20 8V20H5Z M8 4V9H15V4 M8 20V14H17V20"/>',
    "undo": '<path d="M8 5L3 10L8 15 M3 10H14A5 5 0 0 1 14 20H10"/>',
    "redo": '<path d="M16 5L21 10L16 15 M21 10H10A5 5 0 0 0 10 20H14"/>',
    "cut": '<circle cx="6" cy="18" r="3"/><circle cx="18" cy="18" r="3"/><path d="M8 16L18 4 M16 16L6 4"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5A1 1 0 0 0 15 4H5A1 1 0 0 0 4 5V15A1 1 0 0 0 5 16H8"/>',
    "paste": '<rect x="5" y="5" width="14" height="16" rx="2"/><rect x="9" y="3" width="6" height="4" rx="1"/>',
    "delete": '<path d="M4 7H20 M9 7V4H15V7 M6 7L7 20H17L18 7 M10 11V17 M14 11V17"/>',
    "pointer": '<path d="M6 3V18L10 14L13 20.5L15.5 19.4L12.6 13H18Z" fill="#334155"/>',
    "connector": '<path d="M5 18H11V6H17"/><circle cx="4" cy="18" r="2"/><path d="M16 3L20 6L16 9" fill="#334155"/>',
    "text": '<path d="M5 6V4H19V6 M12 4V20 M9 20H15"/>',
    "zoomin": '<circle cx="10" cy="10" r="6"/><path d="M15 15L21 21 M7 10H13 M10 7V13"/>',
    "zoomout": '<circle cx="10" cy="10" r="6"/><path d="M15 15L21 21 M7 10H13"/>',
    "fit": '<path d="M4 9V4H9 M15 4H20V9 M20 15V20H15 M9 20H4V15"/>',
    "grid": '<path d="M4 4H20V20H4Z M4 9.3H20 M4 14.6H20 M9.3 4V20 M14.6 4V20"/>',
    "snap": '<path d="M6 4V12A6 6 0 0 0 18 12V4H14V12A2 2 0 0 1 10 12V4Z M6 8H10 M14 8H18"/>',
    "al_left": '<path d="M4 3V21 M8 6H18V10H8Z M8 14H14V18H8Z"/>',
    "al_hcenter": '<path d="M12 3V21 M6 6H18V10H6Z M8 14H16V18H8Z"/>',
    "al_right": '<path d="M20 3V21 M6 6H16V10H6Z M10 14H16V18H10Z"/>',
    "al_top": '<path d="M3 4H21 M6 8V18H10V8Z M14 8V14H18V8Z"/>',
    "al_vcenter": '<path d="M3 12H21 M6 6V18H10V6Z M14 8V16H18V8Z"/>',
    "al_bottom": '<path d="M3 20H21 M6 6V16H10V6Z M14 10V16H18V10Z"/>',
    "dist_h": '<path d="M4 3V21 M20 3V21 M10 7H14V17H10Z"/>',
    "dist_v": '<path d="M3 4H21 M3 20H21 M7 10H17V14H7Z"/>',
    "front": '<rect x="4" y="4" width="10" height="10"/><rect x="10" y="10" width="10" height="10" fill="#334155"/>',
    "back": '<rect x="4" y="4" width="10" height="10" fill="#334155"/><rect x="10" y="10" width="10" height="10" fill="#FFFFFF"/>',
    "group": '<rect x="3" y="3" width="18" height="18" stroke-dasharray="3 2"/><rect x="6" y="6" width="6" height="6"/><rect x="12" y="12" width="6" height="6"/>',
    "ungroup": '<rect x="3" y="3" width="8" height="8"/><rect x="13" y="13" width="8" height="8"/>',
    "export": '<path d="M12 3V15 M7 10L12 15L17 10 M4 17V21H20V17"/>',
    "rotate": '<path d="M20 12A8 8 0 1 1 17 5.8 M20 3V8H15"/>',
    "plus": '<path d="M12 5V19 M5 12H19"/>',
    "bold": '<path d="M7 4H13A4 4 0 0 1 13 12H7Z M7 12H14A4 4 0 0 1 14 20H7Z" stroke-width="2.4"/>',
    "italic": '<path d="M10 4H18 M6 20H14 M15 4L9 20"/>',
    "a_left": '<path d="M4 6H20 M4 10H14 M4 14H20 M4 18H14"/>',
    "a_center": '<path d="M4 6H20 M7 10H17 M4 14H20 M7 18H17"/>',
    "a_right": '<path d="M4 6H20 M10 10H20 M4 14H20 M10 18H20"/>',
    "library": '<rect x="4" y="4" width="7" height="7"/><circle cx="17.5" cy="7.5" r="3.5"/><path d="M4 20L7.5 13L11 20Z"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
}

_cache = {}


def icon(name, color="#334155"):
    key = (name, color)
    if key in _cache:
        return _cache[key]
    body = _P.get(name, "")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" '
           'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">%s</svg>') % (color, body.replace("#334155", color))
    r = QSvgRenderer(QByteArray(svg.encode()))
    ic = QIcon()
    for s in (16, 20, 24, 32, 48):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        r.render(p, QRectF(0, 0, s, s))
        p.end()
        ic.addPixmap(pm)
    _cache[key] = ic
    return ic


APP_ICON_SVG = b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect x="2" y="2" width="60" height="60" rx="14" fill="#2563EB"/>
<rect x="11" y="12" width="20" height="14" rx="3" fill="#FFFFFF"/>
<path d="M44 34 L54 44 L44 54 L34 44 Z" fill="#FFFFFF"/>
<path d="M21 26 V44 H34" fill="none" stroke="#BFDBFE" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M31 19 H44 V34" fill="none" stroke="#BFDBFE" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>'''


def app_icon():
    r = QSvgRenderer(QByteArray(APP_ICON_SVG))
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        r.render(p, QRectF(0, 0, s, s))
        p.end()
        ic.addPixmap(pm)
    return ic
