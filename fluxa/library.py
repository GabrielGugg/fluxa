"""Shape library panel and custom SVG packs."""
import math
import os
import re
import shutil

from PySide6.QtCore import Qt, QSize, QMimeData, QPoint, QRectF, QStandardPaths, QUrl
from PySide6.QtGui import QDrag, QIcon, QPixmap, QPainter, QDesktopServices
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QScrollArea, QListWidget,
                               QListWidgetItem, QToolButton, QMenu, QFrame, QLabel, QStyleOptionGraphicsItem,
                               QSizePolicy, QMessageBox)

from . import shapes as S
from .items import create_shape
from .view import MIME_SHAPE
from .icons import icon

ICON = 36
_icon_cache = {}


def packs_dir():
    base = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    d = os.path.join(base, "packs")
    os.makedirs(d, exist_ok=True)
    return d


def svg_default_size(data, maxs=64.0):
    r = QSvgRenderer(data)
    if not r.isValid():
        return None
    vb = r.viewBoxF()
    w, h = (vb.width(), vb.height()) if vb.width() > 0 and vb.height() > 0 else (r.defaultSize().width(), r.defaultSize().height())
    if w <= 0 or h <= 0:
        w = h = maxs
    k = maxs / max(w, h)
    return (max(16.0, round(w * k)), max(16.0, round(h * k)))


def make_svg_def(sid, name, data, category="custom"):
    size = svg_default_size(data, 56.0)
    if size is None:
        return None
    key = S.register_svg(data)
    d = S.ShapeDef(sid, name, category, kind="svg", size=size, label="below", svg_key=key,
                   style={"fill": "none", "stroke": "none"}, text=name)
    S.REGISTRY[sid] = d
    return d


def load_packs():
    """Register every pack in the packs folder. Returns [(pack_name, [sid,...])]."""
    out = []
    root = packs_dir()
    for name in sorted(os.listdir(root), key=str.lower):
        folder = os.path.join(root, name)
        if not os.path.isdir(folder):
            continue
        sids = []
        for fn in sorted(os.listdir(folder), key=str.lower):
            if fn.lower().endswith(".fxshape"):
                sid = load_fxshape(os.path.join(folder, fn), name)
                if sid:
                    sids.append(sid)
                continue
            if not fn.lower().endswith(".svg"):
                continue
            try:
                with open(os.path.join(folder, fn), "rb") as f:
                    data = f.read()
            except OSError:
                continue
            sid = f"pack:{name}/{fn}"
            title = os.path.splitext(fn)[0].replace("_", " ").replace("-", " ")
            if make_svg_def(sid, title, data, "pack:" + name):
                sids.append(sid)
        out.append((name, sids))
    return out


def norm(t):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def load_fxshape(path, pack):
    """A single editable shape saved from a Visio stencil master."""
    import json
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        it = d["item"]
        style = {k: v for k, v in (it.get("style") or {}).items()}
        sdef = S.geom_def(it["geom"], d.get("name") or it.get("name") or "Forma", it.get("glabel", "center"),
                          it.get("gports"), style=style, category="pack:" + pack, text=it.get("text", ""),
                          size=(it.get("w", 96), it.get("h", 64)))
        return sdef.sid
    except Exception:
        return None


def import_stencil(path, pack):
    """Import every visible master of a Visio stencil (.vssx/.vssm or a drawing's masters) into a pack.
    Returns (count, notes)."""
    import json
    from .visio import VisioReader
    r = VisioReader(path)
    masters = r.masters_as_shapes()
    folder = os.path.join(packs_dir(), safe_name(pack))
    os.makedirs(folder, exist_ok=True)
    n = 0
    skipped = []
    for name, items, res in masters:
        base = safe_name(name)
        shapes = [i for i in items if i.get("type") == "shape"]
        if not shapes:
            skipped.append(name)   # 1-D masters (connectors/lines) are tools, not shapes
            continue
        if len(items) == 1 and shapes and shapes[0].get("geom") is not None:
            it = dict(shapes[0])
            target = os.path.join(folder, base + ".fxshape")
            k = 2
            while os.path.exists(target):
                target = os.path.join(folder, f"{base} ({k}).fxshape"); k += 1
            with open(target, "w", encoding="utf-8") as f:
                json.dump({"name": name, "item": it}, f, ensure_ascii=False)
            n += 1
        else:
            svg = render_items_svg(items, res)
            if svg:
                target = os.path.join(folder, base + ".svg")
                k = 2
                while os.path.exists(target):
                    target = os.path.join(folder, f"{base} ({k}).svg"); k += 1
                with open(target, "wb") as f:
                    f.write(svg)
                n += 1
    notes = list(r._approx.values())
    if skipped:
        notes.append("Mestres de conector/linha não importados (use a ferramenta Conector do Fluxa): " + ", ".join(skipped))
    if r.vba:
        notes.append("As macros do estêncil não são importadas.")
    return n, notes


def render_items_svg(items, resources):
    """Render Fluxa item dicts to an SVG (used for composite stencil masters)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF
    from PySide6.QtGui import QPainter
    from PySide6.QtSvg import QSvgGenerator
    from .scene import DiagramScene
    from . import document as D
    D.register_resources(resources)
    sc = DiagramScene("tmp")
    sc.show_grid = False
    objs = D.items_from_dicts(items, new_ids=True)
    for it in objs:
        if not hasattr(it, "ends"):
            sc.add_item(it)
    D.finalize_connectors(objs)
    for it in objs:
        if hasattr(it, "ends"):
            sc.add_item(it)
    rect = QRectF()
    for it in sc.diagram_items():
        rect = rect.united(it.sceneBoundingRect())
    if rect.isEmpty():
        return None
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    gen = QSvgGenerator()
    gen.setOutputDevice(buf)
    gen.setSize(rect.size().toSize())
    gen.setViewBox(QRectF(0, 0, rect.width(), rect.height()))
    p = QPainter(gen)
    p.setRenderHint(QPainter.Antialiasing)
    sc.begin_export()
    sc.render(p, QRectF(0, 0, rect.width(), rect.height()), rect)
    p.end()
    return bytes(ba)


def export_pack_stencil(pack, path):
    """Write the shapes of a library pack as a Visio stencil (.vssx/.vssm)."""
    from .items import create_shape
    from .visio import VisioWriter
    items = []
    for name, sids in load_packs():
        if name == pack:
            for sid in sids:
                sdef = S.REGISTRY[sid]
                items.append((sdef.name, create_shape(sdef)))
    if not items:
        raise ValueError("O pacote está vazio.")
    w = VisioWriter(os.path.splitext(path)[1].lower())
    w.img_n = 0
    return w.write_stencil(path, items, title=pack)


def safe_name(n):
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", n).strip().strip(".")
    return n or "Pacote"


def import_svgs(pack, files):
    """Copy svg files into a pack. Returns (ok_count, failed_names)."""
    folder = os.path.join(packs_dir(), safe_name(pack))
    os.makedirs(folder, exist_ok=True)
    ok, bad = 0, []
    for f in files:
        try:
            with open(f, "rb") as fh:
                data = fh.read()
        except OSError:
            bad.append(os.path.basename(f)); continue
        if not QSvgRenderer(data).isValid():
            bad.append(os.path.basename(f)); continue
        base = safe_name(os.path.basename(f))
        target = os.path.join(folder, base)
        stem, ext = os.path.splitext(base)
        n = 2
        while os.path.exists(target):
            target = os.path.join(folder, f"{stem} ({n}){ext}")
            n += 1
        shutil.copyfile(f, target)
        ok += 1
    return ok, bad


def shape_icon(sid):
    if sid in _icon_cache:
        return _icon_cache[sid]
    sdef = S.REGISTRY[sid]
    pm = QPixmap(ICON * 2, ICON * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    if sdef.kind == "svg":
        from .items import svg_renderer
        w, h = sdef.size
        k = (ICON - 4) / max(w, h)
        r = QRectF((ICON - w * k) / 2, (ICON - h * k) / 2, w * k, h * k)
        svg_renderer(sdef.svg_key).render(p, r)
    else:
        it = create_shape(sdef, text="")
        if sdef.kind == "text":
            it.style["stroke"] = "#94A3B8"
        w, h = it.w, it.h
        k = (ICON - 4) / max(w, h)
        p.translate(ICON / 2, ICON / 2)
        p.scale(k, k)
        if sdef.kind == "text":
            p.scale(1 / k, 1 / k)
            from PySide6.QtGui import QFont, QColor
            f = QFont(); f.setPointSize(14); f.setBold(True)
            p.setFont(f); p.setPen(QColor("#334155"))
            p.drawText(QRectF(-ICON / 2, -ICON / 2, ICON, ICON), Qt.AlignCenter, "Aa")
        else:
            it.style["width"] = max(1.0, 1.4 / k)
            it.paint(p, QStyleOptionGraphicsItem(), None)
    p.end()
    ic = QIcon(pm)
    _icon_cache[sid] = ic
    return ic


class ShapeList(QListWidget):
    GRID = QSize(72, 74)

    def __init__(self, panel, sids):
        super().__init__()
        self.panel = panel
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(ICON, ICON))
        self.setGridSize(self.GRID)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setWrapping(True)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragOnly)
        self.setSelectionMode(QListWidget.SingleSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        f = self.font(); f.setPointSizeF(max(7.0, f.pointSizeF() - 1)); self.setFont(f)
        for sid in sids:
            self.add_sid(sid)
        self.itemDoubleClicked.connect(lambda it: panel.window.add_shape_center(it.data(Qt.UserRole)))

    def add_sid(self, sid):
        sdef = S.REGISTRY[sid]
        it = QListWidgetItem(shape_icon(sid), sdef.name)
        it.setData(Qt.UserRole, sid)
        it.setToolTip(f"{sdef.name}\nArraste para a página ou dê duplo clique para inserir")
        it.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.addItem(it)

    def set_disabled_kinds(self, kinds):
        for i in range(self.count()):
            it = self.item(i)
            sdef = S.REGISTRY.get(it.data(Qt.UserRole))
            off = sdef is not None and sdef.kind in kinds
            flags = it.flags()
            it.setFlags((flags & ~Qt.ItemIsEnabled) if off else (flags | Qt.ItemIsEnabled))
            it.setToolTip(f"{sdef.name}\nIndisponível no modo de compatibilidade do Visio (recurso exclusivo do .fluxa)"
                          if off else f"{sdef.name}\nArraste para a página ou dê duplo clique para inserir")

    def startDrag(self, actions):
        it = self.currentItem()
        if it is None or not (it.flags() & Qt.ItemIsEnabled):
            return
        md = QMimeData()
        md.setData(MIME_SHAPE, it.data(Qt.UserRole).encode())
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.setPixmap(it.icon().pixmap(ICON, ICON))
        drag.setHotSpot(QPoint(ICON // 2, ICON // 2))
        drag.exec(Qt.CopyAction)

    def visible_count(self):
        return sum(1 for i in range(self.count()) if not self.item(i).isHidden())

    def adjust_height(self):
        w = self.viewport().width() or self.width()
        cols = max(1, w // self.GRID.width())
        rows = math.ceil(self.visible_count() / cols)
        self.setFixedHeight(rows * self.GRID.height() + 6)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.adjust_height()

    def contextMenuEvent(self, e):
        it = self.itemAt(e.pos())
        m = QMenu(self)
        if it is not None:
            sid = it.data(Qt.UserRole)
            m.addAction("Inserir na página", lambda: self.panel.window.add_shape_center(sid))
            if sid.startswith("pack:"):
                m.addAction("Remover do pacote", lambda: self.panel.remove_pack_item(sid))
        if self.property("pack"):
            m.addSeparator()
            self.panel.pack_menu_actions(m, self.property("pack"))
        if not m.isEmpty():
            m.exec(e.globalPos())


class Section(QWidget):
    def __init__(self, panel, title, sids, pack=None):
        super().__init__()
        self.pack = pack
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.btn = QToolButton()
        self.btn.setText(title)
        self.btn.setCheckable(True)
        self.btn.setChecked(True)
        self.btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn.setArrowType(Qt.DownArrow)
        self.btn.setObjectName("sectionHeader")
        self.btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn.toggled.connect(self._toggle)
        lay.addWidget(self.btn)
        self.list = ShapeList(panel, sids)
        if pack:
            self.list.setProperty("pack", pack)
            self.btn.setContextMenuPolicy(Qt.CustomContextMenu)
            self.btn.customContextMenuRequested.connect(
                lambda pos: self._pack_menu(panel, pos))
        lay.addWidget(self.list)
        if pack and not sids:
            self.empty = QLabel("  Pacote vazio — clique direito para adicionar SVGs")
            self.empty.setObjectName("hint")
            lay.addWidget(self.empty)

    def _pack_menu(self, panel, pos):
        m = QMenu(self)
        panel.pack_menu_actions(m, self.pack)
        m.exec(self.btn.mapToGlobal(pos))

    def _toggle(self, on):
        self.list.setVisible(on)
        self.btn.setArrowType(Qt.DownArrow if on else Qt.RightArrow)

    def filter(self, text):
        n = 0
        for i in range(self.list.count()):
            it = self.list.item(i)
            sdef = S.REGISTRY.get(it.data(Qt.UserRole))
            ok = (not text) or (sdef is not None and all(t in norm(sdef.tags) for t in norm(text).split()))
            it.setHidden(not ok)
            n += ok
        self.list.doItemsLayout()
        self.setVisible(n > 0 or not text)
        if text and n:
            self.btn.setChecked(True)
        self.list.adjust_height()


class LibraryPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Pesquisar formas…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        top.addWidget(self.search)
        self.imp = QToolButton()
        self.imp.setIcon(icon("plus"))
        self.imp.setToolTip("Importar SVGs personalizados")
        self.imp.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self.imp)
        m.addAction("Importar arquivos SVG como pacote…", window.import_svg_pack)
        m.addAction("Importar pasta de SVGs como pacote…", window.import_svg_folder)
        m.addSeparator()
        m.addAction("Abrir pasta de pacotes", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(packs_dir())))
        m.addAction("Recarregar pacotes", self.rebuild)
        self.imp.setMenu(m)
        top.addWidget(self.imp)
        lay.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll)
        self.sections = []
        self.rebuild()

    def set_disabled_kinds(self, kinds):
        self._disabled = tuple(kinds)
        for sec in self.sections:
            sec.list.set_disabled_kinds(self._disabled)

    def rebuild(self):
        packs = load_packs()
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.sections = []
        for cid, title, sids, _ in S.CATEGORIES:
            sec = Section(self, title, sids)
            v.addWidget(sec)
            self.sections.append(sec)
        for name, sids in packs:
            sec = Section(self, "★ " + name, sids, pack=name)
            v.addWidget(sec)
            self.sections.append(sec)
        v.addStretch(1)
        self.scroll.setWidget(w)
        self.apply_filter(self.search.text())
        self.set_disabled_kinds(getattr(self, "_disabled", ()))

    def apply_filter(self, text):
        t = text.strip().lower()
        for s in self.sections:
            s.filter(t)

    def pack_menu_actions(self, m, pack):
        m.addAction(f"Adicionar SVGs ao pacote “{pack}”…", lambda: self.window.import_svg_pack(pack))
        m.addAction("Exportar como estêncil do Visio (.vssx)…", lambda: self.window.export_pack_as_stencil(pack))
        m.addAction("Abrir pasta do pacote", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(os.path.join(packs_dir(), pack))))
        m.addAction("Remover pacote…", lambda: self.remove_pack(pack))

    def remove_pack(self, pack):
        if QMessageBox.question(self, "Remover pacote",
                                f"Remover o pacote “{pack}” da biblioteca?\n\nDiagramas que já usam estes "
                                "ícones continuam funcionando (o SVG fica salvo dentro do arquivo).") != QMessageBox.Yes:
            return
        shutil.rmtree(os.path.join(packs_dir(), pack), ignore_errors=True)
        self.rebuild()

    def remove_pack_item(self, sid):
        pack, fn = sid[5:].split("/", 1)
        try:
            os.remove(os.path.join(packs_dir(), pack, fn))
        except OSError:
            pass
        self.rebuild()
