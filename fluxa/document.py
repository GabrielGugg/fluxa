"""Serialization (save/load, clipboard) and export."""
import json

from PySide6.QtCore import QRectF, QSizeF, QMarginsF, Qt, QPointF
from PySide6.QtGui import QImage, QPainter, QPdfWriter, QPageSize, QColor, QPageLayout
from PySide6.QtSvg import QSvgGenerator

from . import shapes as S
from .items import ConnectorItem, ShapeItem, UmlClassItem, create_shape, new_id

FILE_VERSION = 1


def sdef_for(d):
    if d.get("geom") is not None:
        return S.geom_def(d["geom"], d.get("name", "Forma"), d.get("glabel", "center"), d.get("gports"))
    sdef = S.REGISTRY.get(d.get("shape"))
    if sdef is None:
        key = d.get("svg")
        if key and key in S.SVG_DATA:
            sdef = S.ShapeDef(d["shape"], d.get("name", "SVG"), "custom", kind="svg", size=(64, 64),
                              label=d.get("glabel", "below"), svg_key=key, style={"fill": "none", "stroke": "none"})
            S.REGISTRY[sdef.sid] = sdef
        else:
            sdef = S.REGISTRY["rect"]
    return sdef


def shape_from_dict(d, new_ids=False):
    sdef = sdef_for(d)
    kw = dict(w=d.get("w"), h=d.get("h"), style=d.get("style"), text=d.get("text", ""),
              iid=new_id() if new_ids else d.get("id"))
    if sdef.kind == "uml_class":
        kw["attrs"] = d.get("attrs", "")
        kw["methods"] = d.get("methods", "")
    it = create_shape(sdef, **kw)
    it.group = d.get("group")
    it.data = dict(d.get("data") or {})
    it.setPos(d.get("x", 0), d.get("y", 0))
    it.setRotation(d.get("rot", 0))
    it.setZValue(d.get("z", 0))
    return it


def items_from_dicts(dicts, new_ids=False, offset=(0, 0)):
    """Create items from dicts. Returns list of items (shapes then connectors, not yet in a scene)."""
    idmap = {}
    shapes = []
    groups = {}
    for d in dicts:
        if d.get("type") == "shape":
            it = shape_from_dict(d, new_ids)
            it.moveBy(*offset)
            if new_ids and it.group:
                it.group = groups.setdefault(it.group, new_id())
            idmap[d["id"]] = it
            shapes.append(it)
    conns = []
    for d in dicts:
        if d.get("type") != "connector":
            continue
        c = ConnectorItem(iid=new_id() if new_ids else d.get("id"))
        st = json.loads(json.dumps(d))
        for end in ("src", "dst"):
            st.setdefault(end, {})
            st[end]["x"] = st[end].get("x", 0) + offset[0]
            st[end]["y"] = st[end].get("y", 0) + offset[1]
        if st.get("manual"):
            st["manual"] = [[x + offset[0], y + offset[1]] for x, y in st["manual"]]
        if new_ids and st.get("group"):
            st["group"] = groups.setdefault(st["group"], new_id())
        lookup = {k: v for k, v in idmap.items()}
        c._pending = (st, lookup)
        conns.append(c)
    return shapes + conns


def finalize_connectors(items):
    for c in items:
        if isinstance(c, ConnectorItem) and hasattr(c, "_pending"):
            st, lookup = c._pending
            del c._pending
            c.set_state(st, lookup)


def collect_resources(items):
    res = {}
    for it in items:
        if isinstance(it, ShapeItem) and it.sdef.kind == "svg" and it.sdef.svg_key in S.SVG_DATA:
            res[it.sdef.svg_key] = S.SVG_DATA[it.sdef.svg_key].decode("utf-8", "replace")
    return res


def register_resources(res):
    for k, v in (res or {}).items():
        if k not in S.SVG_DATA:
            S.SVG_DATA[k] = v.encode("utf-8")


def serialize_items(items):
    shapes = [i for i in items if isinstance(i, ShapeItem)]
    conns = [i for i in items if isinstance(i, ConnectorItem)]
    shapes.sort(key=lambda i: i.zValue())
    return [i.to_dict() for i in shapes] + [c.to_dict() for c in conns]


def save_document(path, pages, extras=None):
    all_items = []
    data = {"app": "Fluxa", "version": FILE_VERSION, "pages": []}
    if extras:
        data["extras"] = extras
    for sc in pages:
        its = sc.diagram_items()
        all_items += its
        data["pages"].append({"name": sc.name, "items": serialize_items(its)})
    data["resources"] = collect_resources(all_items)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    import os
    os.replace(tmp, path)


def load_document(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if data.get("app") != "Fluxa":
        raise ValueError("Arquivo não é um diagrama Fluxa.")
    register_resources(data.get("resources"))
    return data


# ------------------------------------------------------------------ export
def export_scene(scene, path, fmt, scale=2.0, transparent=False):
    items = scene.diagram_items()
    if not items:
        raise ValueError("A página está vazia.")
    rect = QRectF()
    for it in items:
        rect = rect.united(it.sceneBoundingRect())
        for ch in it.childItems():
            if ch.isVisible():
                rect = rect.united(ch.sceneBoundingRect())
    rect = rect.adjusted(-20, -20, 20, 20)
    sel = scene.selectedItems()
    scene.begin_export()
    try:
        if fmt == "png":
            img = QImage(int(rect.width() * scale), int(rect.height() * scale), QImage.Format_ARGB32)
            img.fill(Qt.transparent if transparent else QColor("white"))
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.TextAntialiasing)
            scene.render(p, QRectF(0, 0, img.width(), img.height()), rect)
            p.end()
            if not img.save(path, "PNG"):
                raise IOError("Não foi possível salvar a imagem.")
        elif fmt == "svg":
            gen = QSvgGenerator()
            gen.setFileName(path)
            gen.setSize(rect.size().toSize())
            gen.setViewBox(QRectF(0, 0, rect.width(), rect.height()))
            gen.setTitle("Diagrama Fluxa")
            p = QPainter(gen)
            p.setRenderHint(QPainter.Antialiasing)
            scene.render(p, QRectF(0, 0, rect.width(), rect.height()), rect)
            p.end()
        elif fmt == "pdf":
            w = QPdfWriter(path)
            w.setResolution(96)
            mm = 25.4 / 96
            w.setPageSize(QPageSize(QSizeF(rect.width() * mm, rect.height() * mm), QPageSize.Millimeter))
            w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
            p = QPainter(w)
            p.setRenderHint(QPainter.Antialiasing)
            vp = p.viewport()
            scene.render(p, QRectF(vp), rect)
            p.end()
    finally:
        scene.end_export(sel)


def render_image(scene, items, scale=2.0):
    rect = QRectF()
    for it in items:
        rect = rect.united(it.sceneBoundingRect())
    if rect.isEmpty():
        return None
    rect = rect.adjusted(-10, -10, 10, 10)
    img = QImage(int(rect.width() * scale), int(rect.height() * scale), QImage.Format_ARGB32)
    img.fill(QColor("white"))
    sel = scene.selectedItems()
    scene.begin_export()
    hidden = [i for i in scene.diagram_items() if i not in items and i.isVisible()]
    for i in hidden:
        i.setVisible(False)
    try:
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        scene.render(p, QRectF(0, 0, img.width(), img.height()), rect)
        p.end()
    finally:
        for i in hidden:
            i.setVisible(True)
        scene.end_export(sel)
    return img
