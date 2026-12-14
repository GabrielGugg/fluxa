"""Diagram scene: all mouse/keyboard interaction lives here."""
import math

from PySide6.QtCore import Qt, QPointF, QRectF, QLineF, Signal
from PySide6.QtGui import QPen, QColor, QBrush, QUndoStack, QPainterPath, QPolygonF
from PySide6.QtWidgets import QGraphicsScene, QApplication

from . import shapes as S
from .commands import AddCommand, RemoveCommand, StateCommand
from .items import (ShapeItem, ConnectorItem, ContainerItem, LabelItem, create_shape, ACCENT, rot)

GRID_MINOR = QColor("#EEF1F5")
GRID_MAJOR = QColor("#DDE3EA")
HANDLES = [(-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)]
CURSORS = {(-1, -1): Qt.SizeFDiagCursor, (1, 1): Qt.SizeFDiagCursor, (1, -1): Qt.SizeBDiagCursor,
           (-1, 1): Qt.SizeBDiagCursor, (0, -1): Qt.SizeVerCursor, (0, 1): Qt.SizeVerCursor,
           (-1, 0): Qt.SizeHorCursor, (1, 0): Qt.SizeHorCursor}
QC_DIRS = [("N", 0, -1), ("E", 1, 0), ("S", 0, 1), ("W", -1, 0)]


class DiagramScene(QGraphicsScene):
    status = Signal(str)
    mode_changed = Signal(str)
    content_changed = Signal()

    def __init__(self, name="Página 1", parent=None):
        super().__init__(parent)
        self.name = name
        self.undo = QUndoStack(self)
        self.items_by_id = {}
        self.grid = 10
        self.show_grid = True
        self.snap = True
        self.smart_guides = True
        self.mode = "select"
        self.conn_style = dict(S.PRESET_MAP["default"])
        self.editing_label = None
        self.hover = None
        self.hover_port = None
        self.drop_target = None
        self._drag = None
        self._guides = []
        self._rubber = None
        self._fg_rect = QRectF()
        self._exporting = False
        self._paste_n = 0
        self.setSceneRect(-1500, -1000, 5000, 3500)
        self.setBackgroundBrush(QColor("white"))
        self.selectionChanged.connect(self._sel_changed)

    # ================================================================ model helpers
    def diagram_items(self):
        return [i for i in self.items() if isinstance(i, (ShapeItem, ConnectorItem))]

    def add_item(self, it):
        if it.scene() is not self:
            self.addItem(it)
        self.items_by_id[it.id] = it
        if isinstance(it, ConnectorItem):
            it.link()
            it.update_path()
        else:
            it.update_connectors()

    def remove_item(self, it):
        if self.editing_label is not None and self.editing_label.owner is it:
            self.editing_label.end_edit()
        if isinstance(it, ConnectorItem):
            it.unlink()
        if it is self.hover:
            self.hover = None
        if it.scene() is self:
            it.setSelected(False)
            self.removeItem(it)
        self.items_by_id.pop(it.id, None)

    def reroute_all(self):
        conns = [i for i in self.items() if isinstance(i, ConnectorItem)]
        if len(conns) > 400:
            return
        for c in conns:
            if c.style.get("routing", "orthogonal") != "orthogonal" or len(c._pts) < 2:
                continue
            r = c._line.boundingRect()
            obs = c._obstacles(r.adjusted(150, 150, -150, -150) if r.width() > 300 else r)
            if c._hits(c._pts, obs, c.ends["src"][0], c.ends["dst"][0]):
                c.update_path()

    def after_change(self):
        self.reroute_all()
        r = self.itemsBoundingRect().adjusted(-1500, -1000, 1500, 1000)
        r = r.united(QRectF(-1500, -1000, 5000, 3500))
        if r != self.sceneRect():
            self.setSceneRect(r)
        self.fg_update()
        self.content_changed.emit()

    def push_state(self, items, before, after, text="Alterar", merge_key=None):
        self.undo.push(StateCommand(self, items, before, after, text, merge_key))

    def change_items(self, items, fn, text="Alterar", merge_key=None):
        """Apply fn(item) to items, recording undo."""
        items = [i for i in items if i.scene() is self]
        if not items:
            return
        before = [i.get_state() for i in items]
        for i in items:
            fn(i)
        after = [i.get_state() for i in items]
        if before != after:
            self.push_state(items, before, after, text, merge_key)

    def top_z(self):
        zs = [i.zValue() for i in self.diagram_items()]
        return (max(zs) + 1) if zs else 1

    def bottom_z(self):
        zs = [i.zValue() for i in self.diagram_items()]
        return (min(zs) - 1) if zs else 0

    def zoom(self):
        v = self.views()
        return v[0].transform().m11() if v else 1.0

    def selection(self):
        return [i for i in self.selectedItems() if isinstance(i, (ShapeItem, ConnectorItem))]

    def snap_pt(self, p, force=False):
        if (self.snap or force) and not (QApplication.keyboardModifiers() & Qt.AltModifier):
            g = self.grid
            return QPointF(round(p.x() / g) * g, round(p.y() / g) * g)
        return QPointF(p)

    def group_members(self, it):
        if it.group is None:
            return [it]
        return [i for i in self.diagram_items() if i.group == it.group]

    def set_mode(self, mode):
        if self.editing_label:
            self.editing_label.end_edit()
        self.mode = mode
        self.mode_changed.emit(mode)
        self._set_cursor(Qt.CrossCursor if mode in ("connect", "text") else Qt.ArrowCursor)

    def _set_cursor(self, c):
        for v in self.views():
            v.viewport().setCursor(c)

    def _sel_changed(self):
        self.fg_update()
        for it in self.selection():
            it.update()

    # ================================================================ creation
    def new_shape(self, sid, center, text=None, select=True, svg_def=None):
        sdef = svg_def or S.REGISTRY[sid]
        it = create_shape(sdef)
        if text is not None:
            it.text = text
            it.relayout()
        it.setPos(self.snap_pt(center))
        it.setZValue(self._container_z(it) if it.is_container() else self.top_z())
        self.undo.push(AddCommand(self, [it], "Adicionar " + sdef.name))
        if select:
            self.clearSelection()
            it.setSelected(True)
        return it

    def _container_z(self, it):
        c = it.pos()
        parents = [p for p in self.diagram_items() if isinstance(p, ContainerItem) and p is not it
                   and p.sceneBoundingRect().contains(c)]
        if not parents:
            return self.bottom_z()
        pz = max(p.zValue() for p in parents)
        above = [i.zValue() for i in self.diagram_items() if i.zValue() > pz and i is not it]
        nxt = min(above) if above else pz + 2
        return (pz + nxt) / 2

    def new_connector(self, src=None, src_port=None, src_pt=None, dst=None, dst_port=None, dst_pt=None, style=None):
        if style is None and src is not None and src.sdef.kind == "svg" and self.conn_style == S.PRESET_MAP["default"]:
            style = S.PRESET_MAP["line"]  # network/icon links default to plain lines
        c = ConnectorItem(style=style or self.conn_style)
        c.attach("src", src, src_port, src_pt)
        c.attach("dst", dst, dst_port, dst_pt)
        c.setZValue(self.top_z())
        return c

    # ================================================================ geometry helpers
    def _px(self, n):
        return n / max(0.05, self.zoom())

    def item_at(self, pos):
        for it in self.items(pos):
            if isinstance(it, LabelItem):
                it = it.owner
            if isinstance(it, (ShapeItem, ConnectorItem)) and it.isVisible():
                return it
        return None

    def shape_at(self, pos, exclude=()):
        for it in self.items(pos):
            if isinstance(it, LabelItem):
                it = it.owner
            if isinstance(it, ShapeItem) and it not in exclude and not it.is_container():
                return it
        for it in self.items(pos):
            if isinstance(it, ContainerItem) and it not in exclude:
                return it
        return None

    def single(self):
        s = self.selection()
        return s[0] if len(s) == 1 else None

    def handle_points(self, it):
        pts = []
        for hx, hy in HANDLES:
            pts.append(((hx, hy), it.mapToScene(QPointF(hx * it.w / 2, hy * it.h / 2))))
        return pts

    def rot_handle(self, it):
        return it.mapToScene(QPointF(it.w / 2 + self._px(16), -it.h / 2 - self._px(16)))

    def handle_hit(self, pos):
        it = self.single()
        tol = self._px(7)
        if isinstance(it, ShapeItem):
            if not it.is_container():
                rp = self.rot_handle(it)
                if QLineF(rp, pos).length() <= tol:
                    return ("rotate", it, None)
            for h, p in self.handle_points(it):
                if QLineF(p, pos).length() <= tol:
                    return ("resize", it, h)
        elif isinstance(it, ConnectorItem) and it is not getattr(self, "_fresh_conn", None):
            for end in ("src", "dst"):
                if QLineF(it.ends[end][2], pos).length() <= tol + self._px(2):
                    return ("endpoint", it, end)
        return None

    def connect_target(self, pos, exclude=()):
        """Shape (and port) a dragged connector end should glue to. Tolerant: snaps to shapes
        and connection points within a few pixels of the cursor."""
        tol = self._px(18)
        area = QRectF(pos.x() - tol, pos.y() - tol, 2 * tol, 2 * tol)
        cands = []
        for it in self.items(area):
            if isinstance(it, LabelItem):
                it = it.owner
            if isinstance(it, ShapeItem) and not it.is_container() and it.ports() and it not in exclude and it not in cands:
                cands.append(it)
        best_port, bd = None, self._px(10)
        for it in cands:
            for i in range(len(it.ports())):
                dd = QLineF(it.port_scene(i), pos).length()
                if dd <= bd:
                    best_port, bd = (it, i), dd
        if best_port:
            return best_port[0], best_port
        for it in cands:
            if it.shape().contains(it.mapFromScene(pos)) or it.sceneBoundingRect().contains(pos):
                return it, None
        bestd, best = 1e9, None
        for it in cands:
            r = it.sceneBoundingRect()
            dx = max(r.left() - pos.x(), 0, pos.x() - r.right())
            dy = max(r.top() - pos.y(), 0, pos.y() - r.bottom())
            dd = math.hypot(dx, dy)
            if dd < bestd:
                bestd, best = dd, it
        return best, None

    def port_hit(self, pos, shape=None):
        shapes = [shape] if shape else ([self.hover] if self.hover else [])
        tol = self._px(7)
        for s in shapes:
            if s is None or s.scene() is not self:
                continue
            for i in range(len(s.ports())):
                if QLineF(s.port_scene(i), pos).length() <= tol:
                    return s, i
        return None

    def qc_points(self, it):
        r = it.sceneBoundingRect()
        if it.sdef.label == "below":
            r = r.adjusted(0, 0, 0, it.label.boundingRect().height() if it.label.isVisible() else 0)
        off = self._px(16)
        c = r.center()
        return [(d, QPointF(c.x() + dx * (r.width() / 2 + off), c.y() + dy * (r.height() / 2 + off)), dx, dy)
                for d, dx, dy in QC_DIRS]

    def qc_hit(self, pos):
        it = self.hover
        if not self._qc_allowed(it):
            return None
        for d, p, dx, dy in self.qc_points(it):
            if QLineF(p, pos).length() <= self._px(9):
                return it, dx, dy
        return None

    def _qc_allowed(self, it):
        return (it is not None and it.scene() is self and isinstance(it, ShapeItem) and not it.is_container()
                and self.mode == "select" and self._drag is None and self.editing_label is None
                and it.sdef.kind != "text" and it.ports())

    # ================================================================ quick connect
    def quick_connect(self, src, dx, dy):
        gap = 60
        r = src.sceneBoundingRect()
        if src.sdef.label == "below" and src.label.isVisible():
            r = r.adjusted(0, 0, 0, src.label.boundingRect().height())
        c = r.center()
        sdef = src.sdef
        w, h = src.w, src.h
        if dx:
            nc = QPointF(c.x() + dx * (r.width() / 2 + gap + w / 2), src.center_scene().y())
        else:
            extra = src.label.boundingRect().height() if (sdef.label == "below" and dy > 0) else 0
            nc = QPointF(src.center_scene().x(), c.y() + dy * (r.height() / 2 + gap + h / 2) + extra * 0)
        # existing shape there?
        probe = QRectF(nc.x() - w / 2, nc.y() - h / 2, w, h)
        target = None
        for it in self.items(probe):
            if isinstance(it, LabelItem):
                it = it.owner
            if isinstance(it, ShapeItem) and it is not src and not it.is_container():
                target = it
                break
        self.undo.beginMacro("Conectar")
        if target is None:
            target = create_shape(sdef, w=w, h=h, style=dict(src.style), text="" if sdef.label != "below" else sdef.text)
            if hasattr(src, "attrs"):
                target.text = sdef.text
                target.relayout()
            target.setPos(self.snap_pt(nc) if src.rotation() == 0 else nc)
            target.setZValue(self.top_z())
            self.undo.push(AddCommand(self, [target], "Adicionar " + sdef.name))
        conn = self.new_connector(src, None, None, target, None, None)
        self.undo.push(AddCommand(self, [conn], "Conectar"))
        self.undo.endMacro()
        self.clearSelection()
        target.setSelected(True)
        self.hover = target
        self.fg_update()

    # ================================================================ mouse
    def mousePressEvent(self, e):
        pos = e.scenePos()
        if e.button() == Qt.MiddleButton:
            e.ignore()
            return
        lab = self.editing_label
        if lab is not None:
            if lab.sceneBoundingRect().contains(pos) and e.button() == Qt.LeftButton:
                super().mousePressEvent(e)
                return
            lab.end_edit()
        if e.button() == Qt.RightButton:
            it = self.item_at(pos)
            if it is not None and not it.isSelected():
                self.clearSelection()
                for m in self.group_members(it):
                    m.setSelected(True)
            elif it is None:
                self.clearSelection()
            e.accept()
            return
        if e.button() != Qt.LeftButton:
            return
        mods = e.modifiers()
        self._press = pos
        if self._drag is None:
            self._hover(pos)
        # handles
        h = self.handle_hit(pos)
        if h:
            kind, it, data = h
            if kind == "resize":
                ax = it.mapToScene(QPointF(-data[0] * it.w / 2, -data[1] * it.h / 2))
                self._drag = {"type": "resize", "item": it, "h": data, "anchor": ax, "before": it.get_state(),
                              "w0": it.w, "h0": it.h}
            elif kind == "rotate":
                self._drag = {"type": "rotate", "item": it, "before": it.get_state()}
            elif kind == "endpoint":
                before = it.get_state()
                other = "src" if data == "dst" else "dst"
                os_ = it.ends[other][0]
                if os_ is not None and it.ends[other][1] is None and it._chosen.get(other) is not None:
                    it.ends[other][1] = it._chosen[other]  # keep the other end where it is
                self._drag = {"type": "endpoint", "item": it, "end": data, "before": before}
            return
        # quick connect arrows
        q = self.qc_hit(pos)
        if q:
            self._drag = {"type": "qc", "args": q}
            return
        self._fresh_conn = None
        # ports -> new connector
        ph = self.port_hit(pos) if not (mods & (Qt.ControlModifier | Qt.ShiftModifier)) else None
        if ph and self.mode in ("select", "connect"):
            s, i = ph
            self._start_connect(s, i, pos)
            return
        it = self.item_at(pos)
        if self.mode == "connect" and isinstance(it, ShapeItem):
            self._start_connect(it, None, pos)
            return
        if self.mode == "connect" and it is None:
            self._start_connect(None, None, self.snap_pt(pos))
            return
        if self.mode == "text":
            if isinstance(it, (ShapeItem, ConnectorItem)) and not (isinstance(it, ShapeItem) and it.is_container() and it.sdef.kind != "text"):
                self.clearSelection(); it.setSelected(True)
                it.edit_label_at(pos)
            else:
                t = self.new_shape("text", pos + QPointF(60, 10), text="")
                t.label.start_edit()
            self.set_mode("select")
            return
        if it is not None:
            members = self.group_members(it)
            was_selected = it.isSelected()
            if mods & Qt.ShiftModifier:
                for m in members:
                    m.setSelected(not was_selected)
                if was_selected:
                    return
            elif mods & Qt.ControlModifier:
                for m in members:
                    m.setSelected(True)
            elif not was_selected:
                self.clearSelection()
                for m in members:
                    m.setSelected(True)
            self._drag = {"type": "pending", "item": it, "ctrl": bool(mods & Qt.ControlModifier),
                          "was_selected": was_selected, "shift": bool(mods & Qt.ShiftModifier)}
        else:
            if not (mods & (Qt.ShiftModifier | Qt.ControlModifier)):
                self.clearSelection()
            self._drag = {"type": "rubber", "add": bool(mods & (Qt.ShiftModifier | Qt.ControlModifier)),
                          "base": list(self.selectedItems())}
            self._rubber = QRectF(pos, pos)

    def _start_connect(self, shape, port, pos):
        if self.editing_label:
            self.editing_label.end_edit()
        c = self.new_connector(shape, port, pos if shape is None else None, None, None, pos)
        if shape is not None and port is None:
            c.ends["src"][2] = shape.center_scene()
        self.addItem(c)
        if shape is not None:
            shape.connectors.add(c)
        c.update_path()
        self.clearSelection()
        self._drag = {"type": "connect", "item": c}

    def mouseMoveEvent(self, e):
        pos = e.scenePos()
        if self.editing_label is not None and self._drag is None:
            super().mouseMoveEvent(e)
            return
        d = self._drag
        if d is None:
            self._hover(pos)
            return
        t = d["type"]
        if t == "qc":
            if QLineF(self._press, pos).length() < self._px(6):
                return
            src = d["args"][0]
            self._start_connect(src, None, pos)
            d = self._drag
            t = "connect"
        if t == "pending":
            if QLineF(self._press, pos).length() < self._px(4):
                return
            self._begin_move(d, pos)
            t = d["type"]
        if t == "move":
            self._do_move(d, pos)
        elif t == "resize":
            self._do_resize(d, pos, e.modifiers())
        elif t == "rotate":
            it = d["item"]
            c = it.center_scene()
            ang = math.degrees(math.atan2(pos.y() - c.y(), pos.x() - c.x())) + 90
            if e.modifiers() & Qt.ShiftModifier:
                ang = round(ang / 15) * 15
            else:
                for snap in (0, 90, 180, 270, 360, -90):
                    if abs(ang - snap) < 4:
                        ang = snap
            it.setRotation(ang % 360)
            self.status.emit(f"Rotação: {it.rotation():.0f}°")
            self.fg_update()
        elif t in ("connect", "endpoint"):
            c = d["item"]
            end = "dst" if t == "connect" else d["end"]
            other = c.ends["src" if end == "dst" else "dst"][0]
            target, ph = self.connect_target(pos, exclude=(other,) if t == "connect" else ())
            self.drop_target = target
            self.hover = target
            if target is None:
                c.attach(end, None, None, self.snap_pt(pos) if not ph else pos)
            elif ph:
                c.attach(end, target, ph[1])
            else:
                c.attach(end, target, None)
            if target is None:
                c.ends[end][2] = self.snap_pt(pos)
            c.update_path()
            self.fg_update()
        elif t == "segment":
            c = d["item"]
            full = [QPointF(p) for p in d["full"]]
            k = d["k"]
            a, b = full[k], full[k + 1]
            delta = pos - self._press
            if abs(a.x() - b.x()) < 0.5:
                nx = a.x() + delta.x()
                if self.snap:
                    nx = round(nx / self.grid) * self.grid
                full[k] = QPointF(nx, a.y()); full[k + 1] = QPointF(nx, b.y())
            else:
                ny = a.y() + delta.y()
                if self.snap:
                    ny = round(ny / self.grid) * self.grid
                full[k] = QPointF(a.x(), ny); full[k + 1] = QPointF(b.x(), ny)
            c.manual = full[1:-1]
            c.update_path()
            self.fg_update()
        elif t == "rubber":
            self._rubber = QRectF(self._press, pos).normalized()
            self.fg_update()

    def _hover(self, pos):
        old = self.hover
        ph = None
        # keep hover sticky while near quick-connect arrows
        if old is not None and old.scene() is self:
            r = old.sceneBoundingRect().adjusted(-self._px(24), -self._px(24), self._px(24), self._px(24))
            if old.sdef.label == "below":
                r = r.adjusted(0, 0, 0, old.label.boundingRect().height())
            if not r.contains(pos):
                old = None
        it = self.item_at(pos)
        new = it if isinstance(it, ShapeItem) and not it.is_container() else None
        if new is None and old is not None:
            new = old
        if new is not None and isinstance(new, ShapeItem) and new.is_container():
            new = None
        if new is not self.hover:
            self.hover = new
            self.fg_update()
        # cursor
        h = self.handle_hit(pos)
        if h:
            if h[0] == "resize":
                it2 = h[1]
                hv = h[2]
                cur = CURSORS[hv]
                if 22 < (it2.rotation() % 180) < 158:
                    cur = {Qt.SizeVerCursor: Qt.SizeHorCursor, Qt.SizeHorCursor: Qt.SizeVerCursor,
                           Qt.SizeFDiagCursor: Qt.SizeBDiagCursor, Qt.SizeBDiagCursor: Qt.SizeFDiagCursor}[cur]
                self._set_cursor(cur)
            else:
                self._set_cursor(Qt.PointingHandCursor if h[0] == "rotate" else Qt.CrossCursor)
            return
        if self.qc_hit(pos):
            self._set_cursor(Qt.PointingHandCursor)
            self.status.emit("Clique para adicionar e conectar uma forma nesta direção (ou arraste até outra forma)")
            self._hmsg = True
            return
        if self.port_hit(pos):
            self._set_cursor(Qt.CrossCursor)
            self.status.emit("Arraste a partir do ponto de conexão para criar um conector")
            self._hmsg = True
            return
        if getattr(self, "_hmsg", False):
            self._hmsg = False
            self.status.emit("")
        if self.mode != "select":
            self._set_cursor(Qt.CrossCursor)
            return
        self._set_cursor(Qt.SizeAllCursor if it is not None else Qt.ArrowCursor)

    # ---- moving
    def _begin_move(self, d, pos):
        it = d["item"]
        if isinstance(it, ConnectorItem) and len(self.selection()) == 1:
            c = it
            if c.ends["src"][0] is not None or c.ends["dst"][0] is not None:
                if c.style.get("routing", "orthogonal") == "orthogonal":
                    before = c.get_state()
                    segs, full = c.drag_segments()
                    best, bd = None, 1e9
                    for k, a, b in segs:
                        dd = QLineF(a, b).length()
                        mid = (a + b) / 2
                        # distance from press point to the segment
                        if abs(a.x() - b.x()) < 0.5:
                            lo, hi = sorted((a.y(), b.y()))
                            dd = abs(self._press.x() - a.x()) + max(0, lo - self._press.y(), self._press.y() - hi)
                        else:
                            lo, hi = sorted((a.x(), b.x()))
                            dd = abs(self._press.y() - a.y()) + max(0, lo - self._press.x(), self._press.x() - hi)
                        if dd < bd:
                            best, bd = k, dd
                    if best is not None and bd < self._px(14):
                        for end in ("src", "dst"):
                            if c.ends[end][0] is not None and c.ends[end][1] is None and c._chosen.get(end) is not None:
                                c.ends[end][1] = c._chosen[end]
                        d.update(type="segment", k=best, full=full, before=before)
                        return
                d["type"] = "none"
                return
        if d.get("ctrl"):
            self.undo.beginMacro("Duplicar")
            d["macro"] = True
            clones = self.duplicate_items(self.selection(), (0, 0), select=True)
            # make the clicked item the primary among clones (closest position)
            d["item"] = clones[0] if clones else it
            for cl in clones:
                if isinstance(cl, ShapeItem) and isinstance(it, ShapeItem) and cl.pos() == it.pos() and cl.sdef is it.sdef:
                    d["item"] = cl
                    break
            d["dup"] = True
        sel = self.selection()
        moving = []
        for s in sel:
            if isinstance(s, ShapeItem):
                moving.append(s)
        for s in list(moving):
            if s.is_container():
                for ch in s.contained_items():
                    if ch not in moving:
                        moving.append(ch)
        conns = []
        for s in sel:
            if isinstance(s, ConnectorItem):
                conns.append(s)
        # connectors whose free ends should follow
        mv_set = set(moving)
        for s in moving:
            for c in s.connectors:
                if c not in conns:
                    a, b = c.ends["src"][0], c.ends["dst"][0]
                    if (a is None or a in mv_set) and (b is None or b in mv_set) and (a is None or b is None):
                        conns.append(c)
        d["moving"] = moving
        d["conns"] = conns
        d["start"] = {m: QPointF(m.pos()) for m in moving}
        d["cstart"] = {c: (QPointF(c.ends["src"][2]), QPointF(c.ends["dst"][2])) for c in conns}
        d["before"] = [m.get_state() for m in moving] + [c.get_state() for c in conns]
        bbox = QRectF()
        for m in moving:
            if not (m in sel or m is d["item"]):
                continue
            bbox = bbox.united(m.sceneBoundingRect())
        if bbox.isNull():
            for c in conns:
                bbox = bbox.united(c.sceneBoundingRect())
        d["bbox"] = bbox
        prim = d["item"]
        d["ref"] = prim.sceneBoundingRect() if isinstance(prim, ShapeItem) else bbox
        if isinstance(prim, ShapeItem):
            d["ref"] = QRectF(prim.mapToScene(prim.local_rect().topLeft()), prim.mapToScene(prim.local_rect().bottomRight())).normalized() if prim.rotation() == 0 else prim.sceneBoundingRect()
        d["others"] = None
        d["type"] = "move"

    def _do_move(self, d, pos):
        delta = pos - self._press
        ref = d["ref"]
        guides = []
        # grid snap on primary's top-left
        if self.snap and not (QApplication.keyboardModifiers() & Qt.AltModifier):
            tl = ref.center() + delta
            g = self.grid
            snapped = QPointF(round(tl.x() / g) * g, round(tl.y() / g) * g)
            delta += snapped - tl
        if self.smart_guides and not (QApplication.keyboardModifiers() & Qt.AltModifier):
            delta, guides = self._apply_guides(d, delta)
        self._guides = guides
        for m, p0 in d["start"].items():
            m.setPos(p0 + delta)
        for c, (a, b) in d["cstart"].items():
            if c.ends["src"][0] is None:
                c.ends["src"][2] = a + delta
            if c.ends["dst"][0] is None:
                c.ends["dst"][2] = b + delta
            c.update_path()
        # drop highlight for containers
        self.status.emit(f"Δ {delta.x():.0f}, {delta.y():.0f}")
        self.fg_update()

    def _apply_guides(self, d, delta):
        if d["others"] is None:
            moving = set(d["moving"])
            vis = QRectF()
            for v in self.views():
                vis = vis.united(v.mapToScene(v.viewport().rect()).boundingRect())
            others = []
            for it in self.items(vis):
                if isinstance(it, ShapeItem) and it not in moving and not it.is_container():
                    r = it.sceneBoundingRect()
                    others.append(r)
                if len(others) > 300:
                    break
            d["others"] = others
        b = d["bbox"].translated(delta)
        tol = self._px(6)
        xs = [b.left(), b.center().x(), b.right()]
        ys = [b.top(), b.center().y(), b.bottom()]
        bestx = besty = None
        for r in d["others"]:
            for ox in (r.left(), r.center().x(), r.right()):
                for x in xs:
                    dd = ox - x
                    if abs(dd) <= tol and (bestx is None or abs(dd) < abs(bestx[0])):
                        bestx = (dd, ox, r)
            for oy in (r.top(), r.center().y(), r.bottom()):
                for y in ys:
                    dd = oy - y
                    if abs(dd) <= tol and (besty is None or abs(dd) < abs(besty[0])):
                        besty = (dd, oy, r)
        guides = []
        if bestx:
            delta = QPointF(delta.x() + bestx[0], delta.y())
        if besty:
            delta = QPointF(delta.x(), delta.y() + besty[0])
        b = d["bbox"].translated(delta)
        if bestx:
            r = bestx[2]
            guides.append(QLineF(bestx[1], min(r.top(), b.top()) - 10, bestx[1], max(r.bottom(), b.bottom()) + 10))
        if besty:
            r = besty[2]
            guides.append(QLineF(min(r.left(), b.left()) - 10, besty[1], max(r.right(), b.right()) + 10, besty[1]))
        return delta, guides

    def _do_resize(self, d, pos, mods):
        it = d["item"]
        hx, hy = d["h"]
        A = d["anchor"]
        ang = it.rotation()
        if ang == 0 and self.snap:
            pos = self.snap_pt(pos)
        v = rot(pos - A, -ang)
        w0, h0 = d["w0"], d["h0"]
        minw = 10.0
        nw = abs(v.x()) if hx else w0
        nh = abs(v.y()) if hy else h0
        nw, nh = max(minw, nw), max(minw, nh)
        if (mods & Qt.ShiftModifier) and hx and hy and w0 > 0 and h0 > 0:
            k = max(nw / w0, nh / h0)
            nw, nh = w0 * k, h0 * k
        sx = hx if hx else 0
        sy = hy if hy else 0
        # flip direction if user dragged past anchor
        if hx and v.x() * hx < 0:
            sx = -hx
        if hy and v.y() * hy < 0:
            sy = -hy
        c_local = QPointF(sx * nw / 2, sy * nh / 2)
        # center offset for axes that are not being resized: anchor is the center line there
        center = A + rot(c_local, ang)
        it.set_size(nw, nh)
        if hasattr(it, "attrs"):
            nh = it.h
            c_local = QPointF(sx * nw / 2, sy * nh / 2)
            center = A + rot(c_local, ang)
        it.setPos(center)
        self.status.emit(f"Tamanho: {it.w:.0f} × {it.h:.0f}")
        self.fg_update()

    def mouseReleaseEvent(self, e):
        d = self._drag
        self._drag = None
        if d is None:
            if self.editing_label is not None:
                super().mouseReleaseEvent(e)
            return
        t = d["type"]
        pos = e.scenePos()
        if t == "qc":
            src, dx, dy = d["args"]
            self.quick_connect(src, dx, dy)
        elif t == "pending":
            it = d["item"]
            if d["ctrl"] and d["was_selected"]:
                for m in self.group_members(it):
                    m.setSelected(False)
            elif not d["ctrl"] and not d["shift"] and d["was_selected"]:
                members = self.group_members(it)
                if len(self.selection()) > len(members):
                    self.clearSelection()
                    for m in members:
                        m.setSelected(True)
        elif t == "move":
            items = d["moving"] + d["conns"]
            after = [i.get_state() for i in items]
            if d.get("dup"):
                self.push_state(items, d["before"], after, "Mover cópia")
            elif after != d["before"]:
                self.push_state(items, d["before"], after, "Mover")
            self._guides = []
        elif t in ("resize", "rotate", "segment", "endpoint"):
            it = d["item"]
            if t == "endpoint":
                end = d["end"]
                shp = it.ends[end][0]
                if shp is not None and it.ends[end][1] is None and shp.ports():
                    it.ends[end][1] = min(range(len(shp.ports())), key=lambda i: QLineF(shp.port_scene(i), pos).length())
                it.update_path()
            after = it.get_state()
            if after != d["before"]:
                names = {"resize": "Redimensionar", "rotate": "Girar", "segment": "Ajustar traçado", "endpoint": "Reconectar"}
                self.push_state([it], [d["before"]], [after], names[t])
        elif t == "connect":
            c = d["item"]
            src_pt = c.ends["src"][2]
            if QLineF(src_pt, pos).length() < self._px(12) or (c.ends["dst"][0] is not None and c.ends["dst"][0] is c.ends["src"][0]):
                c.unlink()
                self.removeItem(c)
            else:
                self.removeItem(c)
                self.undo.push(AddCommand(self, [c], "Conectar"))
                self.clearSelection()
                c.setSelected(True)
                self._fresh_conn = c  # next drag from the same point starts a new link (fan-out)
                if self.mode == "connect" and not (e.modifiers() & Qt.ShiftModifier):
                    pass
        elif t == "rubber":
            r = self._rubber
            self._rubber = None
            if r is not None and r.width() > 2 and r.height() > 2:
                sel = set()
                for it in self.items(r, Qt.IntersectsItemBoundingRect):
                    if not isinstance(it, (ShapeItem, ConnectorItem)):
                        continue
                    if isinstance(it, ShapeItem):
                        lr = it.local_rect()
                        corners = [it.mapToScene(lr.topLeft()), it.mapToScene(lr.topRight()),
                                   it.mapToScene(lr.bottomLeft()), it.mapToScene(lr.bottomRight())]
                        inside = all(r.contains(c) for c in corners)
                    else:
                        inside = r.contains(it._line.boundingRect())
                    if inside:
                        for m in self.group_members(it):
                            sel.add(m)
                for it in sel:
                    it.setSelected(True)
        if d.get("macro"):
            self.undo.endMacro()
        self.hover = None
        self._hover(pos)
        self.drop_target = None
        self._guides = []
        self.status.emit("")
        self.fg_update()
        self.content_changed.emit()

    def mouseDoubleClickEvent(self, e):
        pos = e.scenePos()
        if self.editing_label is not None and self.editing_label.sceneBoundingRect().contains(pos):
            super().mouseDoubleClickEvent(e)
            return
        if e.button() != Qt.LeftButton:
            return
        it = self.item_at(pos)
        if it is None:
            return
        self._drag = None
        self.clearSelection()
        it.setSelected(True)
        it.edit_label_at(pos)

    def contextMenuEvent(self, e):
        e.ignore()

    # ================================================================ keyboard
    def keyPressEvent(self, e):
        if self.editing_label is not None:
            super().keyPressEvent(e)
            return
        k = e.key()
        mods = e.modifiers()
        sel = self.selection()
        if k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and sel:
            step = (self.grid if not (mods & Qt.ShiftModifier) else self.grid * 5) if self.snap else (1 if not (mods & Qt.ShiftModifier) else 10)
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(k, 0)
            dy = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(k, 0)
            self.nudge(sel, dx, dy)
            e.accept()
            return
        if k == Qt.Key_Escape:
            if self.mode != "select":
                self.set_mode("select")
            else:
                self.clearSelection()
            e.accept()
            return
        if k == Qt.Key_F2 or (k in (Qt.Key_Return, Qt.Key_Enter) and not mods):
            if len(sel) == 1:
                sel[0].edit_label_at(None)
                e.accept()
                return
        txt = e.text()
        if (len(sel) == 1 and txt and txt.isprintable() and not (mods & (Qt.ControlModifier | Qt.AltModifier))
                and k not in (Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_Tab)):
            sel[0].edit_label_at(None, initial=txt)
            e.accept()
            return
        super().keyPressEvent(e)

    def nudge(self, items, dx, dy):
        moving = [i for i in items if isinstance(i, ShapeItem)]
        for s in list(moving):
            if s.is_container():
                for ch in s.contained_items():
                    if ch not in moving:
                        moving.append(ch)
        conns = [i for i in items if isinstance(i, ConnectorItem)]

        def fn(i):
            if isinstance(i, ShapeItem):
                i.moveBy(dx, dy)
            else:
                for end in ("src", "dst"):
                    if i.ends[end][0] is None:
                        i.ends[end][2] = i.ends[end][2] + QPointF(dx, dy)
                i.update_path()
        self.change_items(moving + conns, fn, "Mover", merge_key="nudge")

    # ================================================================ clipboard / duplicate
    def duplicate_items(self, items, offset=(20, 20), select=True):
        from . import document as D
        items = self.with_connectors(items)
        data = D.serialize_items(items)
        new = D.items_from_dicts(data, new_ids=True, offset=offset)
        top = self.top_z()
        shapes = [i for i in new if isinstance(i, ShapeItem)]
        shapes.sort(key=lambda i: i.zValue())
        for n, i in enumerate(shapes):
            i.setZValue(top + n)
        D.finalize_connectors(new)
        for c in new:
            if isinstance(c, ConnectorItem):
                c.setZValue(top + len(shapes))
        self.undo.push(AddCommand(self, new, "Duplicar"))
        if select:
            self.clearSelection()
            for i in new:
                i.setSelected(True)
        return new

    def with_connectors(self, items):
        items = list(items)
        s = set(items)
        for it in list(items):
            for c in getattr(it, "connectors", ()):
                if c not in s and c.ends["src"][0] in s and c.ends["dst"][0] in s:
                    items.append(c)
                    s.add(c)
        return items

    def paste_data(self, data):
        from . import document as D
        D.register_resources(data.get("resources"))
        self._paste_n += 1
        off = 20 * self._paste_n
        new = D.items_from_dicts(data["items"], new_ids=True, offset=(off, off))
        top = self.top_z()
        shapes = [i for i in new if isinstance(i, ShapeItem)]
        shapes.sort(key=lambda i: i.zValue())
        for n, i in enumerate(shapes):
            i.setZValue(top + n)
        D.finalize_connectors(new)
        for c in new:
            if isinstance(c, ConnectorItem):
                c.setZValue(top + len(shapes))
        if new:
            self.undo.push(AddCommand(self, new, "Colar"))
            self.clearSelection()
            for i in new:
                i.setSelected(True)
        return new

    def delete_selection(self):
        sel = self.selection()
        if sel:
            self.undo.push(RemoveCommand(self, sel, "Excluir"))

    # ================================================================ arrange
    def bring(self, how):
        sel = self.selection()
        if not sel:
            return
        allz = sorted(self.diagram_items(), key=lambda i: i.zValue())
        others = [i for i in allz if i not in sel]
        sel_sorted = [i for i in allz if i in sel]
        if how == "front":
            order = others + sel_sorted
        elif how == "back":
            order = sel_sorted + others
        else:
            order = list(allz)
            rng = range(len(order) - 2, -1, -1) if how == "forward" else range(1, len(order))
            for idx in rng:
                it = order[idx]
                if it in sel:
                    j = idx + 1 if how == "forward" else idx - 1
                    if order[j] not in sel:
                        order[idx], order[j] = order[j], order[idx]
        zmap = {it: float(n) for n, it in enumerate(order)}
        names = {"front": "Trazer para frente", "back": "Enviar para trás", "forward": "Avançar", "backward": "Recuar"}
        self.change_items(list(zmap.keys()), lambda i: i.setZValue(zmap[i]), names[how])

    def align(self, how):
        sel = [i for i in self.selection() if isinstance(i, ShapeItem)]
        if len(sel) < 2:
            return
        rects = {i: i.sceneBoundingRect() for i in sel}
        u = QRectF()
        for r in rects.values():
            u = u.united(r)

        def fn(i):
            r = rects[i]
            dx = dy = 0
            if how == "left": dx = u.left() - r.left()
            elif how == "right": dx = u.right() - r.right()
            elif how == "hcenter": dx = u.center().x() - r.center().x()
            elif how == "top": dy = u.top() - r.top()
            elif how == "bottom": dy = u.bottom() - r.bottom()
            elif how == "vcenter": dy = u.center().y() - r.center().y()
            i.moveBy(dx, dy)
        self.change_items(sel, fn, "Alinhar")

    def distribute(self, axis):
        sel = [i for i in self.selection() if isinstance(i, ShapeItem)]
        if len(sel) < 3:
            return
        key = (lambda i: i.sceneBoundingRect().center().x()) if axis == "h" else (lambda i: i.sceneBoundingRect().center().y())
        sel.sort(key=key)
        first, last = key(sel[0]), key(sel[-1])
        step = (last - first) / (len(sel) - 1)
        targets = {i: first + n * step for n, i in enumerate(sel)}

        def fn(i):
            d = targets[i] - key(i)
            i.moveBy(d, 0) if axis == "h" else i.moveBy(0, d)
        self.change_items(sel, fn, "Distribuir")

    def same_size(self, which):
        sel = [i for i in self.selection() if isinstance(i, ShapeItem)]
        if len(sel) < 2:
            return
        ref = sel[0]
        for i in self.selectedItems():
            pass

        def fn(i):
            i.set_size(ref.w if which in ("w", "both") else i.w, ref.h if which in ("h", "both") else i.h)
        self.change_items(sel, fn, "Mesmo tamanho")

    def rotate_sel(self, deg):
        sel = [i for i in self.selection() if isinstance(i, ShapeItem) and not i.is_container()]
        self.change_items(sel, lambda i: i.setRotation((i.rotation() + deg) % 360), "Girar")

    def group_sel(self):
        from .items import new_id
        sel = self.selection()
        if len(sel) < 2:
            return
        gid = new_id()
        self.change_items(sel, lambda i: setattr(i, "group", gid), "Agrupar")

    def ungroup_sel(self):
        sel = [i for i in self.selection() if i.group is not None]
        self.change_items(sel, lambda i: setattr(i, "group", None), "Desagrupar")

    # ================================================================ drawing
    def begin_export(self):
        self._exporting = True
        self._saved_hover = self.hover
        self.hover = None
        self.clearSelection()

    def end_export(self, sel):
        self._exporting = False
        for i in sel:
            if i.scene() is self:
                i.setSelected(True)

    def drawBackground(self, p, rect):
        p.fillRect(rect, QColor("white"))
        if not self.show_grid or self._exporting:
            return
        z = self.zoom()
        g = self.grid
        step = g
        while step * z < 7:
            step *= 5
        major = step * 5 if step == g else step * 2
        left = math.floor(rect.left() / step) * step
        top = math.floor(rect.top() / step) * step
        minor_lines, major_lines = [], []
        x = left
        while x < rect.right():
            (major_lines if abs((x / major) - round(x / major)) < 1e-6 else minor_lines).append(QLineF(x, rect.top(), x, rect.bottom()))
            x += step
        y = top
        while y < rect.bottom():
            (major_lines if abs((y / major) - round(y / major)) < 1e-6 else minor_lines).append(QLineF(rect.left(), y, rect.right(), y))
            y += step
        p.setPen(QPen(GRID_MINOR, 0))
        p.drawLines(minor_lines)
        p.setPen(QPen(GRID_MAJOR, 0))
        p.drawLines(major_lines)

    def _foreground_rect(self):
        r = QRectF()
        px = self._px
        for it in self.selection():
            r = r.united(it.sceneBoundingRect().adjusted(-px(40), -px(40), px(40), px(40)))
        if self.hover is not None and self.hover.scene() is self:
            hb = self.hover.sceneBoundingRect()
            if self.hover.sdef.label == "below":
                hb = hb.adjusted(0, 0, 0, self.hover.label.boundingRect().height())
            r = r.united(hb.adjusted(-px(40), -px(40), px(40), px(40)))
        for g in self._guides:
            r = r.united(QRectF(g.p1(), g.p2()).normalized().adjusted(-2, -2, 2, 2))
        if self._rubber is not None:
            r = r.united(self._rubber.adjusted(-2, -2, 2, 2))
        return r

    def fg_update(self):
        nr = self._foreground_rect()
        self.update(self._fg_rect.united(nr))
        self._fg_rect = nr

    def drawForeground(self, p, rect):
        if self._exporting:
            return
        px = self._px
        z = self.zoom()
        # hover ports
        h = self.hover
        dt = self._drag.get("type") if self._drag else None
        if isinstance(h, ShapeItem) and h.scene() is self and (dt is None or dt in ("connect", "endpoint")):
            if self.drop_target is h:
                p.setPen(QPen(QColor("#16A34A"), 2 / z))
                p.setBrush(Qt.NoBrush)
                p.drawRect(h.sceneBoundingRect().adjusted(-px(3), -px(3), px(3), px(3)))
            p.setPen(QPen(ACCENT, 1.6 / z))
            s = px(4)
            for i in range(len(h.ports())):
                c = h.port_scene(i)
                p.drawLine(QLineF(c.x() - s, c.y() - s, c.x() + s, c.y() + s))
                p.drawLine(QLineF(c.x() - s, c.y() + s, c.x() + s, c.y() - s))
        # quick connect arrows
        if self._qc_allowed(h):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(37, 99, 235, 150))
            a = px(6)
            for d, c, dx, dy in self.qc_points(h):
                ux, uy = dx, dy
                pxv, pyv = -uy, ux
                tip = QPointF(c.x() + ux * a, c.y() + uy * a)
                l = QPointF(c.x() - ux * a * 0.6 + pxv * a, c.y() - uy * a * 0.6 + pyv * a)
                r = QPointF(c.x() - ux * a * 0.6 - pxv * a, c.y() - uy * a * 0.6 - pyv * a)
                p.drawPolygon(QPolygonF([tip, l, r]))
        # handles for single selection
        it = self.single()
        if isinstance(it, ShapeItem) and (self._drag is None or self._drag.get("type") in ("resize", "rotate", "pending")):
            poly = QPolygonF([it.mapToScene(it.local_rect().topLeft()), it.mapToScene(it.local_rect().topRight()),
                              it.mapToScene(it.local_rect().bottomRight()), it.mapToScene(it.local_rect().bottomLeft())])
            p.setPen(QPen(ACCENT, 1 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawPolygon(poly)
            s = px(4)
            p.setPen(QPen(ACCENT, 1.2 / z))
            p.setBrush(QColor("white"))
            for hv, pt in self.handle_points(it):
                p.drawRect(QRectF(pt.x() - s, pt.y() - s, 2 * s, 2 * s))
            if not it.is_container():
                rp = self.rot_handle(it)
                top = it.mapToScene(QPointF(it.w / 2, -it.h / 2))
                p.drawLine(QLineF(top, rp))
                p.setBrush(QColor("#DBEAFE"))
                p.drawEllipse(rp, s * 1.3, s * 1.3)
        elif isinstance(it, ConnectorItem):
            s = px(4.5)
            for end in ("src", "dst"):
                pt = it.ends[end][2]
                attached = it.ends[end][0] is not None
                p.setPen(QPen(QColor("#15803D") if attached else ACCENT, 1.4 / z))
                p.setBrush(QColor("#86EFAC") if attached else QColor("white"))
                p.drawRect(QRectF(pt.x() - s, pt.y() - s, 2 * s, 2 * s))
            if it.style.get("routing", "orthogonal") == "orthogonal" and (it.ends["src"][0] or it.ends["dst"][0]):
                segs, _ = it.drag_segments()
                p.setPen(QPen(ACCENT, 1.2 / z))
                p.setBrush(QColor("#FDE68A"))
                for k, a, b in segs:
                    if QLineF(a, b).length() > px(14):
                        p.drawEllipse((a + b) / 2, s * 0.8, s * 0.8)
        # group frames
        groups = {}
        for g in self.selection():
            if g.group is not None:
                groups.setdefault(g.group, QRectF())
                groups[g.group] = groups[g.group].united(g.sceneBoundingRect())
        if groups:
            p.setPen(QPen(QColor("#7C3AED"), 1.2 / z, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            for gr in groups.values():
                p.drawRect(gr.adjusted(-px(6), -px(6), px(6), px(6)))
        # guides
        if self._guides:
            p.setPen(QPen(QColor("#DB2777"), 1 / z, Qt.DashLine))
            for g in self._guides:
                p.drawLine(g)
        if self._rubber is not None:
            p.setPen(QPen(ACCENT, 1 / z))
            p.setBrush(QColor(37, 99, 235, 30))
            p.drawRect(self._rubber)
