"""Graphics items: shapes, containers, UML classes and connectors."""
import math
import uuid

from PySide6.QtCore import Qt, QPointF, QRectF, QLineF
from PySide6.QtGui import (QPainterPath, QPen, QBrush, QColor, QFont, QPainterPathStroker,
                           QTextOption, QPolygonF, QTextCursor)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QGraphicsItem, QGraphicsTextItem

from . import shapes as S

ACCENT = QColor("#2563EB")


def new_id():
    return uuid.uuid4().hex[:12]


DEFAULT_STYLE = dict(fill="#E0ECFF", stroke="#2B4C7E", width=1.5, dash="solid", text_color="#1F2937",
                     font="Segoe UI", size=10, bold=False, italic=False, align="center")
CONN_STYLE = dict(stroke="#334155", width=1.5, dash="solid", routing="orthogonal", start="none", end="arrow",
                  text_color="#1F2937", font="Segoe UI", size=9, bold=False, italic=False)
DASHES = {"solid": Qt.SolidLine, "dash": Qt.DashLine, "dot": Qt.DotLine, "dashdot": Qt.DashDotLine}

_renderers = {}


def svg_renderer(key):
    r = _renderers.get(key)
    if r is None:
        data = S.SVG_DATA.get(key)
        r = QSvgRenderer(data) if data else QSvgRenderer()
        _renderers[key] = r
    return r


def make_pen(color, width, dash="solid"):
    if not color or color == "none" or width <= 0:
        return QPen(Qt.NoPen)
    pen = QPen(QColor(color), width)
    st = DASHES.get(dash, Qt.SolidLine)
    pen.setStyle(st)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap if st == Qt.SolidLine else Qt.FlatCap)
    return pen


def make_font(st):
    f = QFont(st.get("font", "Segoe UI"))
    f.setPointSizeF(max(4.0, float(st.get("size", 10))))
    f.setBold(bool(st.get("bold")))
    f.setItalic(bool(st.get("italic")))
    return f


def rot(v, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return QPointF(v.x() * c - v.y() * s, v.x() * s + v.y() * c)


# ======================================================================= label
class LabelItem(QGraphicsTextItem):
    """Editable text attached to an owner item. Clicks pass through unless editing."""

    def __init__(self, owner, key, parent):
        super().__init__(parent)
        self.owner = owner
        self.key = key
        self.bg = None
        self.editing = False
        self._before = None
        self.setAcceptedMouseButtons(Qt.NoButton)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.document().setDocumentMargin(2)
        self.document().contentsChanged.connect(self._changed)

    def _changed(self):
        if self.editing:
            self.owner.label_changed(self)

    def start_edit(self, initial=None):
        sc = self.scene()
        if sc is None:
            return
        if sc.editing_label is not None and sc.editing_label is not self:
            sc.editing_label.end_edit()
        self._before = self.owner.get_state()
        self.editing = True
        sc.editing_label = self
        sc.status.emit("Editando texto — Enter: nova linha · Esc, Ctrl+Enter ou clique fora: concluir")
        self.setVisible(True)
        self.setAcceptedMouseButtons(Qt.LeftButton)
        self.setTextInteractionFlags(Qt.TextEditorInteraction)
        if initial is not None:
            self.setPlainText(initial)
            self.owner.label_changed(self)
        self.setFocus(Qt.OtherFocusReason)
        cur = self.textCursor()
        if initial is None:
            cur.select(QTextCursor.Document)
        else:
            cur.movePosition(QTextCursor.End)
        self.setTextCursor(cur)
        self.update()

    def end_edit(self):
        if not self.editing:
            return
        self.editing = False
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.setAcceptedMouseButtons(Qt.NoButton)
        c = self.textCursor()
        c.clearSelection()
        self.setTextCursor(c)
        sc = self.scene()
        if sc is not None and sc.editing_label is self:
            sc.editing_label = None
            sc.status.emit("")
        self.owner.commit_label(self, self._before)
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if self.editing and e.reason() != Qt.PopupFocusReason:
            self.end_edit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape or (e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.ControlModifier):
            self.clearFocus()
            if self.editing:
                self.end_edit()
            return
        super().keyPressEvent(e)

    def paint(self, p, opt, w=None):
        if self.bg and (self.toPlainText() or self.editing):
            p.fillRect(self.boundingRect(), QColor(self.bg))
        if self.editing:
            p.setPen(QPen(ACCENT, 0, Qt.DotLine))
            p.drawRect(self.boundingRect())
        super().paint(p, opt, w)


def set_label_style(label, st, align="center", width=None):
    label.setFont(make_font(st))
    label.setDefaultTextColor(QColor(st.get("text_color", "#1F2937")))
    opt = QTextOption()
    opt.setAlignment({"left": Qt.AlignLeft, "right": Qt.AlignRight}.get(align, Qt.AlignHCenter))
    opt.setWrapMode(QTextOption.WordWrap)
    label.document().setDefaultTextOption(opt)
    if width is not None:
        label.setTextWidth(max(10.0, width))


# ======================================================================= shape
class ShapeItem(QGraphicsItem):
    kind = "shape"

    def __init__(self, sdef, w=None, h=None, style=None, text=None, iid=None):
        super().__init__()
        self.sdef = sdef
        self.id = iid or new_id()
        self.w = float(w or sdef.size[0])
        self.h = float(h or sdef.size[1])
        self.style = dict(DEFAULT_STYLE)
        self.style.update(sdef.style or {})
        if style:
            self.style.update(style)
        self.text = sdef.text if text is None else text
        self.group = None
        self.data = {}  # shape data (e.g. Visio "Dados da forma"), preserved on save
        self.connectors = set()
        self._paths = None
        self._hit = None
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(False)
        self.labels = []
        self._make_labels()
        self.relayout()

    # ---- labels
    def _make_labels(self):
        self.label = LabelItem(self, "text", self)
        self.labels = [self.label]

    def label_text(self, label):
        return self.text

    def set_label_text(self, label, txt):
        self.text = txt

    def relayout(self):
        st = self.style
        lab = self.label
        if self.sdef.label == "none" and not self.text and not lab.editing:
            lab.setVisible(False)
            return
        lab.setVisible(True)
        if lab.toPlainText() != self.text and not lab.editing:
            lab.setPlainText(self.text)
        if self.sdef.label == "below" or self.sdef.label == "none":
            tw = max(self.w * 2.2, 120.0)
            set_label_style(lab, st, st.get("align", "center"), tw)
            lab.setPos(-tw / 2, self.h / 2 + 2)
        else:
            ang = float(st.get("text_angle", 0) or 0)
            vertical = abs(abs(ang) - 90) < 1
            tw = max(20.0, (self.h if vertical else self.w) * self.sdef.text_ratio - 10)
            set_label_style(lab, st, st.get("align", "center"), tw)
            hh = lab.boundingRect().height()
            lab.setRotation(ang)
            if ang:
                # rotate the text block about the shape centre
                from PySide6.QtGui import QTransform
                c = QTransform().rotate(ang).map(QPointF(-tw / 2, -hh / 2))
                lab.setPos(c)
            else:
                lab.setPos(-tw / 2, -hh / 2)

    def label_changed(self, label):
        self.relayout_live(label)

    def relayout_live(self, label):
        if self.sdef.label in ("center",) and label is self.label:
            hh = label.boundingRect().height()
            label.setPos(label.pos().x(), -hh / 2)
        self.update()

    def commit_label(self, label, before):
        self.set_label_text(label, label.toPlainText())
        if self.sdef.kind not in ("svg",) and self.sdef.label == "center":
            self.relayout()
            need = label.boundingRect().height() + (4 if self.sdef.kind == "text" else 12)
            if need > self.h:
                self.set_size(self.w, need)
        self.relayout()
        sc = self.scene()
        if sc is not None and before is not None:
            after = self.get_state()
            if after != before:
                sc.push_state([self], [before], [after], "Editar texto")

    def edit_label_at(self, scene_pos=None, initial=None):
        self.label.start_edit(initial)

    # ---- geometry
    def set_size(self, w, h):
        self.prepareGeometryChange()
        self.w, self.h = max(4.0, w), max(4.0, h)
        self._paths = None
        self._hit = None
        self.relayout()
        self.update_connectors()
        self.update()

    def local_rect(self):
        return QRectF(-self.w / 2, -self.h / 2, self.w, self.h)

    def boundingRect(self):
        m = 4 + float(self.style.get("width", 1))
        return self.local_rect().adjusted(-m, -m, m, m)

    def paths(self):
        if self._paths is None:
            fn = self.sdef.path or S.rect
            self._paths = fn(self.w, self.h)
        return self._paths

    def shape(self):
        if self._hit is None:
            p = QPainterPath()
            if self.sdef.kind in ("svg", "text", "uml_class"):
                p.addRect(self.local_rect())
            else:
                for path, mode in self.paths():
                    if mode in ("fill", "solid", "hit", "fillonly"):
                        p.addPath(path)
                    elif mode == "line":
                        st = QPainterPathStroker(); st.setWidth(8)
                        p.addPath(st.createStroke(path))
                if p.isEmpty():
                    p.addRect(self.local_rect())
                st = QPainterPathStroker(); st.setWidth(6)
                p = p.united(st.createStroke(p)) if p.elementCount() < 400 else p
            self._hit = p
        return self._hit

    def paint(self, p, opt, w=None):
        st = self.style
        pen = make_pen(st.get("stroke"), float(st.get("width", 1.5)), st.get("dash", "solid"))
        fill = st.get("fill")
        brush = QBrush(QColor(fill)) if fill and fill != "none" else Qt.NoBrush
        if self.sdef.kind == "svg":
            svg_renderer(self.sdef.svg_key).render(p, self.local_rect())
        else:
            for path, mode in self.paths():
                if mode == "hit":
                    continue
                p.setPen(pen)
                if mode == "fillonly":
                    p.setPen(Qt.NoPen)
                    p.setBrush(brush)
                elif mode == "fill":
                    p.setBrush(brush)
                elif mode == "solid":
                    c = st.get("stroke") if st.get("stroke") not in (None, "none") else "#1F2937"
                    p.setBrush(QColor(c))
                else:
                    p.setBrush(Qt.NoBrush)
                p.drawPath(path)
        if self.sdef.kind == "text" and (self.isSelected() or not self.text):
            p.setPen(QPen(QColor("#94A3B8"), 0, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(self.local_rect())
        if self.isSelected():
            sc = self.scene()
            if sc is not None and len(sc.selectedItems()) > 1:
                p.setPen(QPen(ACCENT, 0, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(self.local_rect().adjusted(-2, -2, 2, 2))

    # ---- ports
    def ports(self):
        return self.sdef.ports

    def port_local(self, i):
        rx, ry, d = self.ports()[i][:3]
        if d == S.S and self.sdef.label == "below" and self.label.isVisible() and self.text:
            return QPointF(rx * self.w, self.h / 2 + self.label.boundingRect().height() + 2)
        return QPointF(rx * self.w, ry * self.h)

    def port_scene(self, i):
        return self.mapToScene(self.port_local(i))

    def port_dir(self, i):
        d = self.ports()[i][2]
        return rot(QPointF(*d), self.rotation())

    def port_usage(self, exclude=None):
        used = {}
        for c in self.connectors:
            if c is exclude:
                continue
            for end in ("src", "dst"):
                if c.ends[end][0] is self:
                    i = c.ends[end][1] if c.ends[end][1] is not None else c._chosen.get(end)
                    if i is not None:
                        used[i] = used.get(i, 0) + 1
        return used

    def best_port(self, target, exclude=None):
        best, bestd = None, 1e18
        c = self.sceneBoundingRect().center()
        used = self.port_usage(exclude)
        for i in range(min(4, len(self.ports()))):
            pt = self.port_scene(i)
            d = self.port_dir(i)
            v = target - pt
            dist = math.hypot(v.x(), v.y())
            facing = (v.x() * d.x() + v.y() * d.y())
            score = dist - facing * 0.6 + 50 * used.get(i, 0)
            to_c = target - c
            if facing < 0 and math.hypot(to_c.x(), to_c.y()) > 1:
                score += 400
            if score < bestd:
                best, bestd = i, score
        return best

    def center_scene(self):
        return self.mapToScene(QPointF(0, 0))

    # ---- connectors
    def itemChange(self, change, value):
        if change in (QGraphicsItem.ItemPositionHasChanged, QGraphicsItem.ItemRotationHasChanged,
                      QGraphicsItem.ItemTransformHasChanged):
            self.update_connectors()
        return super().itemChange(change, value)

    def update_connectors(self):
        for c in list(self.connectors):
            c.update_path()

    # ---- state
    def get_state(self):
        return {"x": round(self.pos().x(), 2), "y": round(self.pos().y(), 2), "w": round(self.w, 2),
                "h": round(self.h, 2), "rot": round(self.rotation(), 2), "z": self.zValue(),
                "style": dict(self.style), "text": self.text, "group": self.group}

    def set_state(self, st):
        self.prepareGeometryChange()
        self.style = dict(st["style"])
        self.text = st.get("text", "")
        self.group = st.get("group")
        self.w, self.h = st["w"], st["h"]
        self._paths = None
        self._hit = None
        self.setZValue(st.get("z", 0))
        self.setPos(st["x"], st["y"])
        self.setRotation(st.get("rot", 0))
        self.relayout()
        self.update_connectors()
        self.update()

    def to_dict(self):
        d = {"type": "shape", "id": self.id, "shape": self.sdef.sid}
        if getattr(self.sdef, "geom", None) is not None:
            d["geom"] = self.sdef.geom
            d["gports"] = self.sdef.gports
            d["glabel"] = self.sdef.label
            d["name"] = self.sdef.name
        if self.data:
            d["data"] = dict(self.data)
        if self.sdef.kind == "svg":
            d["svg"] = self.sdef.svg_key
            d["name"] = self.sdef.name
        d.update(self.get_state())
        return d

    def is_container(self):
        return False


# ======================================================================= container
class ContainerItem(ShapeItem):
    kind = "container"
    HEADER = 30

    def is_container(self):
        return True

    def header_rect(self):
        r = self.local_rect()
        if self.sdef.kind == "lane_h":
            return QRectF(r.left(), r.top(), self.HEADER, r.height())
        return QRectF(r.left(), r.top(), r.width(), self.HEADER)

    def body_rect(self):
        r = self.local_rect()
        if self.sdef.kind == "lane_h":
            return r.adjusted(self.HEADER, 0, 0, 0)
        return r.adjusted(0, self.HEADER, 0, 0)

    def relayout(self):
        st = self.style
        lab = self.label
        lab.setVisible(True)
        if lab.toPlainText() != self.text and not lab.editing:
            lab.setPlainText(self.text)
        hr = self.header_rect()
        if self.sdef.kind == "lane_h":
            tw = max(20.0, hr.height() - 8)
            set_label_style(lab, st, "center", tw)
            lab.setRotation(-90)
            hh = lab.boundingRect().height()
            lab.setPos(hr.center().x() - hh / 2, hr.center().y() + tw / 2)
        else:
            lab.setRotation(0)
            tw = max(20.0, hr.width() - 12)
            set_label_style(lab, st, st.get("align", "center") if self.sdef.kind == "lane_v" else "left", tw)
            hh = lab.boundingRect().height()
            lab.setPos(hr.left() + 6, hr.center().y() - hh / 2)

    def relayout_live(self, label):
        self.update()

    def shape(self):
        if self._hit is None:
            p = QPainterPath()
            p.addRect(self.header_rect())
            ring = QPainterPath(); ring.addRect(self.local_rect())
            s = QPainterPathStroker(); s.setWidth(10)
            p.addPath(s.createStroke(ring))
            self._hit = p
        return self._hit

    def paint(self, p, opt, w=None):
        st = self.style
        pen = make_pen(st.get("stroke"), float(st.get("width", 1.2)), st.get("dash", "solid"))
        fill = st.get("fill")
        r = self.local_rect()
        p.setPen(Qt.NoPen)
        if fill and fill != "none":
            p.setBrush(QColor(fill))
            p.drawRect(r)
            p.setBrush(QColor(fill).darker(108))
        else:
            p.setBrush(QColor(0, 0, 0, 12))
        p.drawRect(self.header_rect())
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        hr = self.header_rect()
        if self.sdef.kind == "lane_h":
            p.drawLine(hr.topRight(), hr.bottomRight())
        else:
            p.drawLine(hr.bottomLeft(), hr.bottomRight())
        if self.isSelected():
            sc = self.scene()
            if sc is not None and len(sc.selectedItems()) > 1:
                p.setPen(QPen(ACCENT, 0, Qt.DashLine))
                p.drawRect(r.adjusted(-2, -2, 2, 2))

    def contained_items(self):
        sc = self.scene()
        if sc is None:
            return []
        rect = self.sceneBoundingRect()
        out = []
        for it in sc.items(rect, Qt.IntersectsItemBoundingRect):
            if it is self or not isinstance(it, ShapeItem):
                continue
            if it.zValue() <= self.zValue():
                continue
            if rect.contains(it.sceneBoundingRect().center()):
                out.append(it)
        return out


# ======================================================================= UML class
class UmlClassItem(ShapeItem):
    kind = "uml"

    def __init__(self, sdef, w=None, h=None, style=None, text=None, iid=None, attrs=None, methods=None):
        if sdef.sid == "uml_enum":
            da, dm = "VALOR_A\nVALOR_B", ""
        elif sdef.sid == "uml_interface":
            da, dm = "", "+ operacao(): void"
        else:
            da, dm = "- id: int\n- nome: String", "+ getNome(): String"
        self.attrs = da if attrs is None else attrs
        self.methods = dm if methods is None else methods
        super().__init__(sdef, w, h, style, text, iid)

    def _make_labels(self):
        self.label = LabelItem(self, "text", self)
        self.attr_label = LabelItem(self, "attrs", self)
        self.meth_label = LabelItem(self, "methods", self)
        self.labels = [self.label, self.attr_label, self.meth_label]

    def label_text(self, label):
        return {"text": self.text, "attrs": self.attrs, "methods": self.methods}[label.key]

    def set_label_text(self, label, txt):
        setattr(self, {"text": "text", "attrs": "attrs", "methods": "methods"}[label.key], txt)

    def _sections(self):
        hn = max(28.0, self.label.boundingRect().height() + 4)
        ha = max(20.0, self.attr_label.boundingRect().height() + 2) if (self.attrs or self.attr_label.editing) else 14.0
        hm = max(20.0, self.meth_label.boundingRect().height() + 2) if (self.methods or self.meth_label.editing) else 14.0
        if self.sdef.sid == "uml_enum" and not self.methods and not self.meth_label.editing:
            hm = 0.0
        return hn, ha, hm

    def _set_h(self, nh):
        if abs(self.h - nh) < 0.01:
            return
        self.prepareGeometryChange()
        dy = (nh - self.h) / 2
        self.h = nh
        self._hit = None
        if abs(self.rotation()) < 0.01 and self.scene() is not None:
            self.setPos(self.pos().x(), self.pos().y() + dy)

    def relayout(self, fit=False):
        st = self.style
        tw = max(20.0, self.w - 8)
        bold = dict(st); bold["bold"] = True
        set_label_style(self.label, bold, "center", tw)
        set_label_style(self.attr_label, dict(st, italic=False), "left", tw)
        set_label_style(self.meth_label, dict(st, italic=False), "left", tw)
        for lab in self.labels:
            if not lab.editing and lab.toPlainText() != self.label_text(lab):
                lab.setPlainText(self.label_text(lab))
        hn, ha, hm = self._sections()
        need = hn + ha + hm
        if fit or self.h < need:
            self._set_h(need)
        self._place(hn, ha, hm)

    def _place(self, hn, ha, hm):
        top = -self.h / 2
        tw = max(20.0, self.w - 8)
        self.label.setPos(-tw / 2, top + (hn - self.label.boundingRect().height()) / 2)
        self.attr_label.setPos(-tw / 2, top + hn + 1)
        self.meth_label.setPos(-tw / 2, top + hn + ha + 1)
        self._secs = (hn, ha, hm)

    def relayout_live(self, label):
        hn, ha, hm = self._sections()
        need = hn + ha + hm
        if self.h < need:
            self._set_h(need)
            self.update_connectors()
        self._place(hn, ha, hm)
        self.update()

    def fit_width(self):
        from PySide6.QtGui import QFontMetricsF
        need = 0.0
        for lab in self.labels:
            fm = QFontMetricsF(lab.font())
            for line in lab.toPlainText().split("\n"):
                need = max(need, fm.horizontalAdvance(line) + 16)
        need = min(460.0, need)
        if need > self.w:
            self.prepareGeometryChange()
            dx = (need - self.w) / 2
            self.w = need
            self._hit = None
            if abs(self.rotation()) < 0.01:
                self.setPos(self.pos().x() + dx, self.pos().y())

    def commit_label(self, label, before):
        self.set_label_text(label, label.toPlainText())
        self.fit_width()
        self.relayout(fit=True)
        self.update_connectors()
        sc = self.scene()
        if sc is not None and before is not None:
            after = self.get_state()
            if after != before:
                sc.push_state([self], [before], [after], "Editar classe")

    def edit_label_at(self, scene_pos=None, initial=None):
        lab = self.label
        if scene_pos is not None:
            y = self.mapFromScene(scene_pos).y() + self.h / 2
            hn, ha, hm = getattr(self, "_secs", self._sections())
            if y > hn + ha:
                lab = self.meth_label
            elif y > hn:
                lab = self.attr_label
        lab.start_edit(initial)

    def paint(self, p, opt, w=None):
        st = self.style
        pen = make_pen(st.get("stroke"), float(st.get("width", 1.5)), st.get("dash", "solid"))
        fill = st.get("fill")
        r = self.local_rect()
        hn, ha, hm = getattr(self, "_secs", self._sections())
        p.setPen(Qt.NoPen)
        if fill and fill != "none":
            p.setBrush(QColor(fill)); p.drawRect(r)
            p.setBrush(QColor(fill).darker(106)); p.drawRect(QRectF(r.left(), r.top(), r.width(), hn))
        p.setPen(pen); p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        y1 = r.top() + hn
        y2 = y1 + ha
        p.drawLine(QPointF(r.left(), y1), QPointF(r.right(), y1))
        if y2 < r.bottom() - 1 and hm > 0:
            p.drawLine(QPointF(r.left(), y2), QPointF(r.right(), y2))
        if self.isSelected():
            sc = self.scene()
            if sc is not None and len(sc.selectedItems()) > 1:
                p.setPen(QPen(ACCENT, 0, Qt.DashLine))
                p.drawRect(r.adjusted(-2, -2, 2, 2))

    def set_size(self, w, h):
        self.prepareGeometryChange()
        self.w = max(40.0, w)
        self.h = max(4.0, h)
        self._hit = None
        self.relayout()
        self.update_connectors()
        self.update()

    def get_state(self):
        d = super().get_state()
        d["attrs"] = self.attrs
        d["methods"] = self.methods
        return d

    def set_state(self, st):
        self.attrs = st.get("attrs", "")
        self.methods = st.get("methods", "")
        super().set_state(st)


def create_shape(sdef, **kw):
    if sdef.kind in ("container", "lane_h", "lane_v"):
        return ContainerItem(sdef, **kw)
    if sdef.kind == "uml_class":
        return UmlClassItem(sdef, **kw)
    return ShapeItem(sdef, **kw)


# ======================================================================= connector
def _dominant(v):
    if abs(v.x()) >= abs(v.y()):
        return QPointF(1 if v.x() >= 0 else -1, 0)
    return QPointF(0, 1 if v.y() >= 0 else -1)


def _simplify(pts):
    out = []
    for p in pts:
        if out and abs(out[-1].x() - p.x()) < 0.01 and abs(out[-1].y() - p.y()) < 0.01:
            continue
        out.append(QPointF(p))
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        col = (abs(a.x() - b.x()) < 0.01 and abs(b.x() - c.x()) < 0.01) or (abs(a.y() - b.y()) < 0.01 and abs(b.y() - c.y()) < 0.01)
        same = ((b.x() - a.x()) * (c.x() - b.x()) + (b.y() - a.y()) * (c.y() - b.y())) >= 0
        if col and same:
            out.pop(i)
        else:
            i += 1
    return out


class ConnectorItem(QGraphicsItem):
    kind = "connector"

    def __init__(self, iid=None, style=None):
        super().__init__()
        self.id = iid or new_id()
        self.style = dict(CONN_STYLE)
        if style:
            self.style.update(style)
        self.ends = {"src": [None, None, QPointF()], "dst": [None, None, QPointF()]}  # shape, port, point
        self._chosen = {}
        self.manual = None  # interior points of a hand-edited orthogonal route
        self.text = ""
        self.start_text = ""
        self.end_text = ""
        self.bend = 0.0
        self.group = None
        self.mid_axis = None
        self._line = QPainterPath()
        self._heads = []
        self._pts = []
        self._bounds = QRectF()
        self._stroke = None
        self.setFlags(QGraphicsItem.ItemIsSelectable)
        self.label = LabelItem(self, "text", self)
        self.label.bg = "#FFFFFF"
        self.start_label = LabelItem(self, "start", self)
        self.end_label = LabelItem(self, "end", self)
        self.labels = [self.label, self.start_label, self.end_label]
        self.setZValue(0)
        self._apply_label_style()

    # ---- ends
    def shape_at(self, end):
        return self.ends[end][0]

    def attach(self, end, shape, port=None, point=None):
        old = self.ends[end][0]
        if old is not None and old is not shape:
            other = self.ends["dst" if end == "src" else "src"][0]
            if other is not old:
                old.connectors.discard(self)
        self.ends[end][0] = shape
        self.ends[end][1] = port
        if point is not None:
            self.ends[end][2] = QPointF(point)
        if shape is not None and self.scene() is not None:
            shape.connectors.add(self)

    def link(self):
        for end in ("src", "dst"):
            s = self.ends[end][0]
            if s is not None:
                s.connectors.add(self)

    def unlink(self):
        for end in ("src", "dst"):
            s = self.ends[end][0]
            if s is not None:
                s.connectors.discard(self)

    def end_info(self, end, other_ref):
        shape, port, pt = self.ends[end]
        if shape is not None and shape.scene() is not None and shape.ports():
            if port is None or port >= len(shape.ports()):
                i = shape.best_port(other_ref, self)
            else:
                i = port
            self._chosen[end] = i
            return shape.port_scene(i), shape.port_dir(i)
        if shape is not None and shape.scene() is not None:
            return shape.center_scene(), None
        return QPointF(pt), None

    def _ref(self, end):
        shape, port, pt = self.ends[end]
        if shape is not None and shape.scene() is not None:
            if port is not None and port < len(shape.ports()):
                return shape.port_scene(port)
            return shape.center_scene()
        return QPointF(pt)

    def endpoints(self):
        p1, d1 = self.end_info("src", self._ref("dst"))
        p2, d2 = self.end_info("dst", p1 if self.ends["dst"][0] is None else self._ref("src"))
        if self.ends["src"][0] is not None and self.ends["src"][1] is None:
            p1, d1 = self.end_info("src", p2)
        return p1, d1, p2, d2

    # ---- routing
    def update_path(self):
        p1, d1, p2, d2 = self.endpoints()
        # remember endpoint positions (used when an end becomes free)
        self.ends["src"][2] = QPointF(p1)
        self.ends["dst"][2] = QPointF(p2)
        routing = self.style.get("routing", "orthogonal")
        self.mid_axis = None
        path = QPainterPath()
        if routing == "straight" or (p1 - p2).manhattanLength() < 2:
            if routing == "straight":
                p1, p2 = self._straight_ends(p1, p2)
                self.ends["src"][2] = QPointF(p1)
                self.ends["dst"][2] = QPointF(p2)
            pts = [p1, p2]
            path.moveTo(p1); path.lineTo(p2)
            a_start, a_end = p2 - p1, p1 - p2
        elif routing == "curved":
            if d1 is None: d1 = _dominant(p2 - p1)
            if d2 is None: d2 = _dominant(p1 - p2)
            k = max(40.0, QLineF(p1, p2).length() / 3)
            c1 = p1 + d1 * k
            c2 = p2 + d2 * k
            path.moveTo(p1); path.cubicTo(c1, c2, p2)
            pts = [p1, path.pointAtPercent(0.5), p2]
            a_start, a_end = c1 - p1, c2 - p2
        else:
            pts = self._manual_route(p1, d1, p2, d2) if self.manual else self._route_ortho(p1, d1, p2, d2)
            p1, p2 = pts[0], pts[-1]
            self.ends["src"][2] = QPointF(p1)
            self.ends["dst"][2] = QPointF(p2)
            path.moveTo(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            a_start = pts[1] - pts[0] if len(pts) > 1 else QPointF(1, 0)
            a_end = pts[-2] - pts[-1] if len(pts) > 1 else QPointF(-1, 0)
        self._pts = pts
        heads = []
        heads.append(self._head(self.style.get("start", "none"), p1, a_start))
        heads.append(self._head(self.style.get("end", "none"), p2, a_end))
        self._heads = [h for h in heads if h]
        self.prepareGeometryChange()
        self._line = path
        self._stroke = None
        b = path.boundingRect()
        for h in self._heads:
            b = b.united(h[0].boundingRect())
        self._bounds = b.adjusted(-8, -8, 8, 8)
        self._place_labels()
        self.update()

    def _clip_rect(self, shape):
        r = shape.sceneBoundingRect()
        if abs(shape.rotation()) < 0.01:
            r = QRectF(shape.mapToScene(shape.local_rect().topLeft()), shape.mapToScene(shape.local_rect().bottomRight()))
        if shape.sdef.label == "below" and shape.label.isVisible() and shape.text:
            r = r.united(shape.label.sceneBoundingRect().adjusted(6, 0, -6, 0))
        return r.adjusted(-3, -3, 3, 3)

    @staticmethod
    def _clip(r, c, target):
        dx, dy = target.x() - c.x(), target.y() - c.y()
        if abs(dx) < 1e-9 and abs(dy) < 1e-9:
            return QPointF(c)
        ts = []
        if abs(dx) > 1e-9:
            ts += [(r.left() - c.x()) / dx, (r.right() - c.x()) / dx]
        if abs(dy) > 1e-9:
            ts += [(r.top() - c.y()) / dy, (r.bottom() - c.y()) / dy]
        t = min([t for t in ts if t > 0] or [0])
        return QPointF(c.x() + dx * t, c.y() + dy * t)

    def _straight_ends(self, p1, p2):
        """Straight links between dynamically glued shapes run centre-to-centre, clipped at the outline."""
        out = []
        for end, other, fallback in (("src", "dst", p1), ("dst", "src", p2)):
            shape, port, _ = self.ends[end]
            if shape is None or shape.scene() is None or port is not None:
                out.append(fallback)
                continue
            os_, op, opt = self.ends[other]
            if os_ is not None and os_.scene() is not None:
                ref = os_.port_scene(op) if (op is not None and op < len(os_.ports())) else self._clip_rect(os_).center()
            else:
                ref = QPointF(opt)
            r = self._clip_rect(shape)
            icon = shape.sceneBoundingRect().adjusted(1, 1, -1, -1)
            c0 = icon.center()
            q = self._clip(icon, c0, ref)
            if abs(q.y() - icon.bottom()) < 1.5 and shape.sdef.label == "below" and shape.label.isVisible() and shape.text:
                q = self._clip(r, c0, ref)  # leaving downwards: start below the label
            out.append(q)
        return out[0], out[1]

    @staticmethod
    def _orthogonalize(pts):
        out = [QPointF(pts[0])]
        for q in pts[1:]:
            a = out[-1]
            if abs(a.x() - q.x()) > 0.5 and abs(a.y() - q.y()) > 0.5:
                out.append(QPointF(q.x(), a.y()))
            out.append(QPointF(q))
        return _simplify(out)

    def _fixed_end(self, end):
        shape, port, pt = self.ends[end]
        if shape is not None and shape.scene() is not None and shape.ports():
            i = port if port is not None and port < len(shape.ports()) else self._chosen.get(end)
            if i is None or i >= len(shape.ports()):
                i = 0
            return shape.port_scene(i), shape.port_dir(i)
        return QPointF(pt), None

    def _manual_route(self, p1, d1, p2, d2):
        p1, d1 = self._fixed_end("src")
        p2, d2 = self._fixed_end("dst")
        inner = [QPointF(p) for p in self.manual]
        if d1 is not None:
            q = inner[0]
            q.setY(p1.y()) if abs(d1.x()) > 0.5 else q.setX(p1.x())
        if d2 is not None:
            q = inner[-1]
            q.setY(p2.y()) if abs(d2.x()) > 0.5 else q.setX(p2.x())
        self.mid_axis = None
        return self._orthogonalize([p1] + inner + [p2])

    def editable_route(self):
        """Route with explicit stub points, so every middle segment can be dragged."""
        if len(self._pts) < 2:
            return []
        p1, d1 = self._fixed_end("src")
        p2, d2 = self._fixed_end("dst")
        pts = [QPointF(p) for p in self._pts]
        full = [pts[0]]
        if d1 is not None:
            full.append(pts[0] + d1 * 18)
        full += pts[1:-1]
        if d2 is not None:
            full.append(pts[-1] + d2 * 18)
        full.append(pts[-1])
        return self._orthogonalize(full)

    def drag_segments(self):
        full = self.editable_route()
        return [(k, full[k], full[k + 1]) for k in range(1, len(full) - 2)], full

    def _port_opts(self, end):
        shape, port, pt = self.ends[end]
        if shape is not None and shape.scene() is not None and shape.ports():
            n = len(shape.ports())
            if port is not None and port < n:
                return [(port, shape.port_scene(port), shape.port_dir(port))]
            if self.bend and self._chosen.get(end) is not None and self._chosen[end] < n:
                i = self._chosen[end]
                return [(i, shape.port_scene(i), shape.port_dir(i))]
            return [(i, shape.port_scene(i), shape.port_dir(i)) for i in range(min(4, n))]
        if shape is not None and shape.scene() is not None:
            return [(None, shape.center_scene(), None)]
        return [(None, QPointF(pt), None)]

    def _obstacles(self, rect):
        sc = self.scene()
        if sc is None:
            return []
        obs = []
        for it in sc.items(rect.adjusted(-200, -200, 200, 200), Qt.IntersectsItemBoundingRect):
            if isinstance(it, ContainerItem):
                continue
            if isinstance(it, ShapeItem) and not it.is_container() and it.sdef.kind != "text" and it.isVisible():
                b = it.sceneBoundingRect()
                if it.sdef.label == "below" and it.label.isVisible() and it.text:
                    b = b.united(it.label.sceneBoundingRect())
                obs.append((it, b.adjusted(-2, -2, 2, 2)))
                if len(obs) > 60:
                    break
        return obs

    @staticmethod
    def _hits(pts, obs, src, dst):
        n = 0
        last = len(pts) - 2
        for k, (a, b) in enumerate(zip(pts, pts[1:])):
            x1, x2 = sorted((a.x(), b.x()))
            y1, y2 = sorted((a.y(), b.y()))
            for it, r in obs:
                if (it is src and k == 0) or (it is dst and k == last):
                    continue
                if it is src or it is dst:
                    r = it.sceneBoundingRect().adjusted(2, 2, -2, -2)
                if x2 > r.left() and x1 < r.right() and y2 > r.top() and y1 < r.bottom():
                    n += 1
        return n

    def _route_ortho(self, p1, d1, p2, d2):
        so, do = self._port_opts("src"), self._port_opts("dst")
        src, dst = self.ends["src"][0], self.ends["dst"][0]
        us = src.port_usage(self) if (src is not None and len(so) > 1) else {}
        ud = dst.port_usage(self) if (dst is not None and len(do) > 1) else {}
        xs_ = [p.x() for _, p, _ in so + do]
        ys_ = [p.y() for _, p, _ in so + do]
        area = QRectF(min(xs_), min(ys_), max(xs_) - min(xs_) + 1, max(ys_) - min(ys_) + 1)
        obs = self._obstacles(area)
        cands = []
        for i, a, da in so:
            for j, b, db in do:
                pen = 60 * us.get(i, 0) + 60 * ud.get(j, 0)
                if len(so) > 1 and i == self._chosen.get("src"):
                    pen -= 40
                if len(do) > 1 and j == self._chosen.get("dst"):
                    pen -= 40
                v = b - a
                if da is not None and v.x() * da.x() + v.y() * da.y() < -1:
                    pen += 120
                if db is not None and -(v.x() * db.x() + v.y() * db.y()) < -1:
                    pen += 120
                pts = self._ortho(a, da, b, db)
                L = sum(QLineF(x, y).length() for x, y in zip(pts, pts[1:]))
                h = self._hits(pts, obs, src, dst)
                cands.append([L + 18 * (len(pts) - 2) + pen + 1500 * h, h, i, j, a, da, b, db, pts, L, pen])
        segs = self._other_segments(area)
        if segs:
            for c in cands:
                ov = self._overlap(c[8], segs)
                c[0] += 3 * ov
                c[10] += 3 * ov
        cands.sort(key=lambda c: c[0])
        best = cands[0]
        if best[1] and self.bend:
            # a manual bend that would cut through a shape is ignored
            b0 = self.bend
            self.bend = 0.0
            try:
                return self._route_ortho(p1, d1, p2, d2)
            finally:
                self.bend = b0
        if best[1] and not self.bend:
            for c in cands[:8]:
                if best[1] == 0 and c[0] - 1500 * c[1] > best[0]:
                    break
                _, _, i, j, a, da, b, db, _, _, pen = c
                pts = self._astar(a, da, b, db, obs, src, dst)
                if pts:
                    h = self._hits(pts, obs, src, dst)
                    L = sum(QLineF(x, y).length() for x, y in zip(pts, pts[1:]))
                    cost = L + 18 * (len(pts) - 2) + pen + 1500 * h + (3 * self._overlap(pts, segs) if segs else 0)
                    if cost < best[0]:
                        best = [cost, h, i, j, a, da, b, db, pts, L, pen]
        if best[1] and not self.bend:
            for c in cands[:6]:
                _, _, i, j, a, da, b, db, _, _, pen = c
                for off in (40, -40, 80, -80, 140, -140, 220, -220):
                    pts = self._ortho(a, da, b, db, off)
                    h = self._hits(pts, obs, src, dst)
                    L = sum(QLineF(x, y).length() for x, y in zip(pts, pts[1:]))
                    cost = L + 18 * (len(pts) - 2) + pen + 1500 * h
                    if cost < best[0]:
                        best = [cost, h, i, j, a, da, b, db, pts, L, pen]
                    if h == 0:
                        break
        self._chosen["src"], self._chosen["dst"] = best[2], best[3]
        simple = self._ortho(best[4], best[5], best[6], best[7])
        if best[8] is not None and not self.bend:
            if [(round(p.x(), 1), round(p.y(), 1)) for p in simple] != [(round(p.x(), 1), round(p.y(), 1)) for p in best[8]]:
                self.mid_axis = None
            return best[8]
        return simple

    def _other_segments(self, area):
        sc = self.scene()
        if sc is None:
            return []
        out = []
        for it in sc.items(area.adjusted(-150, -150, 150, 150), Qt.IntersectsItemBoundingRect):
            if isinstance(it, ConnectorItem) and it is not self and it._pts:
                out.extend(zip(it._pts, it._pts[1:]))
                if len(out) > 200:
                    break
        return out

    @staticmethod
    def _overlap(pts, segs):
        tot = 0.0
        for a, b in zip(pts, pts[1:]):
            if abs(a.x() - b.x()) < 0.5:
                x = a.x(); y1, y2 = sorted((a.y(), b.y()))
                for c, d in segs:
                    if abs(c.x() - x) < 4 and abs(d.x() - x) < 4:
                        lo, hi = sorted((c.y(), d.y()))
                        tot += max(0.0, min(y2, hi) - max(y1, lo))
            elif abs(a.y() - b.y()) < 0.5:
                y = a.y(); x1, x2 = sorted((a.x(), b.x()))
                for c, d in segs:
                    if abs(c.y() - y) < 4 and abs(d.y() - y) < 4:
                        lo, hi = sorted((c.x(), d.x()))
                        tot += max(0.0, min(x2, hi) - max(x1, lo))
        return tot

    def _astar(self, p1, d1, p2, d2, obs, src=None, dst=None):
        """Orthogonal shortest path with bend penalty around obstacle rectangles (sparse grid)."""
        import heapq
        if d1 is None:
            d1 = _dominant(p2 - p1)
        if d2 is None:
            d2 = _dominant(p1 - p2)
        raw = [r for it, r in obs[:30] if it is not src and it is not dst]

        def stub_pt(p, d):
            for k in (18.0, 12.0, 7.0, 4.0):
                q = p + d * k
                if not any(r.contains(q) for r in raw):
                    return q
            return p + d * 4.0
        s = stub_pt(p1, d1)
        t = stub_pt(p2, d2)
        m = 12.0
        rects = []
        for it, r in obs[:30]:
            rr = r.adjusted(-m + 2, -m + 2, m - 2, m - 2)
            if it is src or it is dst:
                rr = it.sceneBoundingRect().adjusted(1, 1, -1, -1)  # endpoint: bare outline (no label/inflation)
            elif rr.contains(s) or rr.contains(t):
                rr = r.adjusted(1, 1, -1, -1)  # tight gap: keep the obstacle, just don't inflate it
                if rr.contains(s) or rr.contains(t):
                    continue
            rects.append(rr)
        xs = {s.x(), t.x(), (s.x() + t.x()) / 2}
        ys = {s.y(), t.y(), (s.y() + t.y()) / 2}
        for r in rects:
            xs.update((r.left() - 2, r.right() + 2))
            ys.update((r.top() - 2, r.bottom() + 2))
        xs, ys = sorted(xs), sorted(ys)
        if len(xs) * len(ys) > 8000:
            return None

        from bisect import bisect_left, bisect_right
        blocked = set()
        hblk = set()
        vblk = set()
        for r in rects:
            l, rt, tp, bt = r.left(), r.right(), r.top(), r.bottom()
            i0, i1 = bisect_right(xs, l), bisect_left(xs, rt)        # strictly inside columns
            j0, j1 = bisect_right(ys, tp), bisect_left(ys, bt)
            for i in range(i0, i1):
                for j in range(j0, j1):
                    blocked.add((i, j))
            # horizontal edges (i,i+1) on rows inside the rect whose span overlaps it
            for j in range(j0, j1):
                for i in range(max(0, i0 - 1), min(len(xs) - 1, i1)):
                    hblk.add((i, j))
            for i in range(i0, i1):
                for j in range(max(0, j0 - 1), min(len(ys) - 1, j1)):
                    vblk.add((i, j))

        xi = {x: i for i, x in enumerate(xs)}
        yi = {y: i for i, y in enumerate(ys)}
        start = (xi[s.x()], yi[s.y()])
        goal = (xi[t.x()], yi[t.y()])
        dirs = [(1, 0), (-1, 0), (0, 1), (0, -1)]
        sd = (int(round(d1.x())), int(round(d1.y())))
        gd = (-int(round(d2.x())), -int(round(d2.y())))
        BEND = 25.0
        best = {(start, sd): 0.0}
        prev = {}
        heap = [(abs(s.x() - t.x()) + abs(s.y() - t.y()), 0.0, start, sd)]
        end_state = None
        n = 0
        while heap:
            f, g, node, dr = heapq.heappop(heap)
            n += 1
            if n > 60000:
                return None
            if g > best.get((node, dr), 1e18):
                continue
            if node == goal:
                end_state = (node, dr)
                if dr != gd:
                    g += BEND
                break
            for nd in dirs:
                if nd[0] == -dr[0] and nd[1] == -dr[1]:
                    continue
                ni, nj = node[0] + nd[0], node[1] + nd[1]
                if not (0 <= ni < len(xs) and 0 <= nj < len(ys)):
                    continue
                if (ni, nj) in blocked:
                    continue
                if nd[1] == 0:
                    if (min(ni, node[0]), nj) in hblk:
                        continue
                elif (ni, min(nj, node[1])) in vblk:
                    continue
                x, y = xs[ni], ys[nj]
                px, py = xs[node[0]], ys[node[1]]
                ng = g + abs(x - px) + abs(y - py) + (BEND if nd != dr else 0)
                key = ((ni, nj), nd)
                if ng < best.get(key, 1e18):
                    best[key] = ng
                    prev[key] = (node, dr)
                    heapq.heappush(heap, (ng + abs(x - t.x()) + abs(y - t.y()), ng, (ni, nj), nd))
        if end_state is None:
            return None
        nodes = []
        st = end_state
        while st in prev:
            nodes.append(QPointF(xs[st[0][0]], ys[st[0][1]]))
            st = prev[st]
        nodes.append(QPointF(s))
        nodes.reverse()
        return _simplify([p1] + nodes + [p2])

    def _ortho(self, p1, d1, p2, d2, extra=0.0):
        bend0 = self.bend
        self.bend = bend0 + extra
        try:
            return self._ortho0(p1, d1, p2, d2)
        finally:
            self.bend = bend0

    def _ortho0(self, p1, d1, p2, d2):
        if d1 is None:
            d1 = _dominant(p2 - p1)
        if d2 is None:
            d2 = _dominant(p1 - p2)
        v = p2 - p1
        if abs(d1.x() + d2.x()) < 0.01 and abs(d1.y() + d2.y()) < 0.01 and (v.x() * d1.x() + v.y() * d1.y()) > 0:
            if (abs(d1.x()) > 0.5 and abs(v.y()) < 0.5) or (abs(d1.y()) > 0.5 and abs(v.x()) < 0.5):
                return [QPointF(p1), QPointF(p2)]
        gap = abs(v.x() * d1.x() + v.y() * d1.y())
        stub = 18.0 if (v.x() * d1.x() + v.y() * d1.y()) <= 0 else max(4.0, min(18.0, gap / 2 - 1))
        s = p1 + d1 * stub
        t = p2 + d2 * stub
        h1 = abs(d1.x()) > 0.5
        h2 = abs(d2.x()) > 0.5
        pts = [p1, s]
        if h1 and h2:
            mx = (s.x() + t.x()) / 2 + self.bend
            if d1.x() == d2.x():  # both facing same way: go around
                mx = (max(s.x(), t.x()) if d1.x() > 0 else min(s.x(), t.x())) + self.bend
            pts += [QPointF(mx, s.y()), QPointF(mx, t.y())]
            self.mid_axis = "x"
        elif not h1 and not h2:
            my = (s.y() + t.y()) / 2 + self.bend
            if d1.y() == d2.y():
                my = (max(s.y(), t.y()) if d1.y() > 0 else min(s.y(), t.y())) + self.bend
            pts += [QPointF(s.x(), my), QPointF(t.x(), my)]
            self.mid_axis = "y"
        else:
            c = QPointF(t.x(), s.y()) if h1 else QPointF(s.x(), t.y())
            ok1 = (c - s).x() * d1.x() + (c - s).y() * d1.y() >= -0.5
            ok2 = (c - t).x() * d2.x() + (c - t).y() * d2.y() >= -0.5
            if ok1 and ok2:
                pts.append(c)
            else:
                if h1:
                    my = (s.y() + t.y()) / 2 + self.bend
                    pts += [QPointF(s.x(), my), QPointF(t.x(), my)]
                    self.mid_axis = "y"
                else:
                    mx = (s.x() + t.x()) / 2 + self.bend
                    pts += [QPointF(mx, s.y()), QPointF(mx, t.y())]
                    self.mid_axis = "x"
        pts += [t, p2]
        return _simplify(pts)

    def _head(self, kind, tip, back):
        if not kind or kind == "none":
            return None
        L = math.hypot(back.x(), back.y())
        if L < 1e-6:
            return None
        ux, uy = back.x() / L, back.y() / L
        wdt = float(self.style.get("width", 1.5))
        size = 10 + wdt * 2
        half = size * 0.45
        px, py = -uy, ux
        base = QPointF(tip.x() + ux * size, tip.y() + uy * size)
        l = QPointF(base.x() + px * half, base.y() + py * half)
        r = QPointF(base.x() - px * half, base.y() - py * half)
        path = QPainterPath()
        if kind in ("arrow", "triangle"):
            path.addPolygon(QPolygonF([tip, l, r])); path.closeSubpath()
            return (path, kind == "arrow", True)
        if kind == "open":
            path.moveTo(l); path.lineTo(tip); path.lineTo(r)
            return (path, False, False)
        if kind in ("diamond", "diamond_filled"):
            far = QPointF(tip.x() + ux * size * 1.6, tip.y() + uy * size * 1.6)
            mid = QPointF(tip.x() + ux * size * 0.8, tip.y() + uy * size * 0.8)
            l2 = QPointF(mid.x() + px * half * 0.8, mid.y() + py * half * 0.8)
            r2 = QPointF(mid.x() - px * half * 0.8, mid.y() - py * half * 0.8)
            path.addPolygon(QPolygonF([tip, l2, far, r2])); path.closeSubpath()
            return (path, kind == "diamond_filled", True)
        if kind in ("circle", "circle_filled"):
            rr = size * 0.35
            path.addEllipse(QPointF(tip.x() + ux * rr, tip.y() + uy * rr), rr, rr)
            return (path, kind == "circle_filled", True)
        return None

    def _midpoint(self, frac=0.5):
        if not self._pts:
            return QPointF()
        if self.style.get("routing") == "curved":
            return self._line.pointAtPercent(frac)
        total = 0.0
        segs = []
        for a, b in zip(self._pts, self._pts[1:]):
            l = QLineF(a, b).length()
            segs.append((a, b, l)); total += l
        half = total * frac
        for a, b, l in segs:
            if half <= l and l > 0:
                t = half / l
                return QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)
            half -= l
        return self._pts[-1]

    def mid_segment_center(self):
        if self.mid_axis and len(self._pts) >= 4:
            # longest segment along the movable axis
            best, bl = None, -1
            segs = list(zip(self._pts, self._pts[1:]))
            if len(segs) > 2:
                segs = segs[1:-1]
            for a, b in segs:
                vertical = abs(a.x() - b.x()) < 0.01
                if (self.mid_axis == "x" and vertical) or (self.mid_axis == "y" and not vertical):
                    l = QLineF(a, b).length()
                    if l > bl:
                        best, bl = (a + b) / 2, l
            return best
        return None

    def _apply_label_style(self):
        st = self.style
        for lab in self.labels:
            set_label_style(lab, st, "center", None)
            lab.setTextWidth(-1)

    def _place_labels(self):
        lab = self.label
        if lab.toPlainText() != self.text and not lab.editing:
            lab.setPlainText(self.text)
        lab.setVisible(bool(self.text) or lab.editing)
        br = lab.boundingRect()
        m = self._midpoint()
        sc = self.scene()
        if sc is not None and lab.isVisible() and self.text:
            for frac in (0.5, 0.38, 0.62, 0.28, 0.72, 0.2, 0.8):
                q = self._midpoint(frac)
                rr = QRectF(q.x() - br.width() / 2, q.y() - br.height() / 2, br.width(), br.height())
                clash = False
                for it in sc.items(rr):
                    if isinstance(it, LabelItem):
                        it = it.owner if it.owner is not self else None
                    if isinstance(it, ShapeItem) and not it.is_container():
                        clash = True
                        break
                if not clash:
                    m = q
                    break
        lab.setPos(m.x() - br.width() / 2, m.y() - br.height() / 2)
        for lab, txt, idx in ((self.start_label, self.start_text, 0), (self.end_label, self.end_text, -1)):
            if lab.toPlainText() != txt and not lab.editing:
                lab.setPlainText(txt)
            lab.setVisible(bool(txt) or lab.editing)
            if len(self._pts) >= 2:
                a = self._pts[idx]
                b = self._pts[1] if idx == 0 else self._pts[-2]
                v = b - a
                L = math.hypot(v.x(), v.y()) or 1
                ux, uy = v.x() / L, v.y() / L
                br = lab.boundingRect()
                pt = QPointF(a.x() + ux * (18 + br.width() / 2 * abs(ux)) + (-uy) * 12,
                             a.y() + uy * (18 + br.height() / 2 * abs(uy)) + ux * 12)
                lab.setPos(pt.x() - br.width() / 2, pt.y() - br.height() / 2)

    def label_text(self, label):
        return {"text": self.text, "start": self.start_text, "end": self.end_text}[label.key]

    def label_changed(self, label):
        if label is self.label:
            self.text = label.toPlainText()
        self._place_labels()

    def commit_label(self, label, before):
        txt = label.toPlainText()
        if label.key == "text":
            self.text = txt
        elif label.key == "start":
            self.start_text = txt
        else:
            self.end_text = txt
        self._place_labels()
        sc = self.scene()
        if sc is not None and before is not None:
            after = self.get_state()
            if after != before:
                sc.push_state([self], [before], [after], "Editar rótulo")

    def edit_label_at(self, scene_pos=None, initial=None):
        if scene_pos is not None and len(self._pts) >= 2:
            for lab in (self.start_label, self.end_label):
                if lab.isVisible() and lab.sceneBoundingRect().contains(scene_pos):
                    lab.start_edit(initial)
                    return
        self.label.setVisible(True)
        self.label.start_edit(initial)

    # ---- painting
    def boundingRect(self):
        return self._bounds

    def shape(self):
        if self._stroke is None:
            s = QPainterPathStroker()
            s.setWidth(14 + float(self.style.get("width", 1.5)))
            p = s.createStroke(self._line)
            for h in self._heads:
                p.addPath(h[0])
            self._stroke = p
        return self._stroke

    def paint(self, p, opt, w=None):
        st = self.style
        color = st.get("stroke", "#334155")
        width = float(st.get("width", 1.5))
        if self.isSelected():
            p.setPen(QPen(QColor(37, 99, 235, 70), width + 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(self._line)
        pen = make_pen(color, width, st.get("dash", "solid"))
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(self._line)
        solid = make_pen(color, width, "solid")
        for path, filled, closed in self._heads:
            p.setPen(solid)
            if closed:
                p.setBrush(QColor(color) if filled else QColor("#FFFFFF"))
            else:
                p.setBrush(Qt.NoBrush)
            p.drawPath(path)

    # ---- state
    def get_state(self):
        d = {"style": dict(self.style), "text": self.text, "start_text": self.start_text, "end_text": self.end_text,
             "bend": round(self.bend, 2), "z": self.zValue(), "group": self.group,
             "chosen": [self._chosen.get("src"), self._chosen.get("dst")],
             "manual": [[round(p.x(), 2), round(p.y(), 2)] for p in self.manual] if self.manual else None}
        for end in ("src", "dst"):
            shape, port, pt = self.ends[end]
            d[end] = {"id": shape.id if shape is not None else None, "port": port,
                      "x": round(pt.x(), 2), "y": round(pt.y(), 2)}
        return d

    def set_state(self, st, lookup=None):
        self.style = dict(CONN_STYLE)
        self.style.update(st.get("style") or {})
        self.text = st.get("text", "")
        self.start_text = st.get("start_text", "")
        self.end_text = st.get("end_text", "")
        self.bend = st.get("bend", 0.0)
        self.group = st.get("group")
        self.setZValue(st.get("z", 0))
        man = st.get("manual")
        self.manual = [QPointF(x, y) for x, y in man] if man else None
        ch = st.get("chosen") or [None, None]
        self._chosen = {"src": ch[0], "dst": ch[1]}
        sc = self.scene()
        if lookup is None:
            lookup = sc.items_by_id if sc is not None else {}
        in_scene = sc is not None
        for end in ("src", "dst"):
            e = st.get(end) or {}
            shape = lookup.get(e["id"]) if e.get("id") else None
            old = self.ends[end][0]
            if old is not None and old is not shape:
                old.connectors.discard(self)
            self.ends[end] = [shape, e.get("port"), QPointF(e.get("x", 0), e.get("y", 0))]
            if shape is not None and in_scene:
                shape.connectors.add(self)
        self._apply_label_style()
        self.update_path()

    def to_dict(self):
        d = {"type": "connector", "id": self.id}
        d.update(self.get_state())
        return d

    def is_container(self):
        return False
