"""Canvas view: zoom, pan, drag & drop."""
from PySide6.QtCore import Qt, Signal, QPointF
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGraphicsView, QFrame

MIME_SHAPE = "application/x-fluxa-shape"


class DiagramView(QGraphicsView):
    zoom_changed = Signal(float)
    mouse_moved = Signal(QPointF)

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)
        self.setCacheMode(QGraphicsView.CacheBackground)
        self.setOptimizationFlag(QGraphicsView.DontSavePainterState, True)
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._pan = None
        self._space = False

    # ------------------------------------------------------------------ zoom
    def zoom_level(self):
        return self.transform().m11()

    def set_zoom(self, z, under_mouse=False):
        z = max(0.1, min(8.0, z))
        cur = self.zoom_level()
        if abs(z - cur) < 1e-6:
            return
        if not under_mouse:
            self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.scale(z / cur, z / cur)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.zoom_changed.emit(self.zoom_level())
        sc = self.scene()
        if sc:
            sc.fg_update()

    def zoom_by(self, f):
        self.set_zoom(self.zoom_level() * f)

    def fit(self):
        sc = self.scene()
        if sc is None:
            return
        items = sc.diagram_items()
        if not items:
            self.set_zoom(1.0)
            self.centerOn(400, 300)
            return
        r = sc.itemsBoundingRect().adjusted(-40, -40, 40, 40)
        self.fitInView(r, Qt.KeepAspectRatio)
        z = self.zoom_level()
        if z > 1.5:
            self.set_zoom(1.5)
            self.centerOn(r.center())
        self.zoom_changed.emit(self.zoom_level())
        sc.fg_update()

    def wheelEvent(self, e):
        mods = e.modifiers()
        dy = e.angleDelta().y()
        if mods & Qt.ControlModifier:
            if dy:
                self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
                self.set_zoom(self.zoom_level() * (1.15 ** (dy / 120)), under_mouse=True)
            e.accept()
            return
        if mods & Qt.ShiftModifier:
            sb = self.horizontalScrollBar()
            sb.setValue(sb.value() - dy)
            e.accept()
            return
        super().wheelEvent(e)

    # ------------------------------------------------------------------ pan
    def mousePressEvent(self, e):
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self._space):
            self._pan = e.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            e.accept()
            return
        self.setFocus()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position() - self._pan
            self._pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            e.accept()
            return
        self.mouse_moved.emit(self.mapToScene(e.position().toPoint()))
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None and e.button() in (Qt.MiddleButton, Qt.LeftButton):
            self._pan = None
            self.viewport().setCursor(Qt.OpenHandCursor if self._space else Qt.ArrowCursor)
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        sc = self.scene()
        if e.key() == Qt.Key_Space and not e.isAutoRepeat() and (sc is None or sc.editing_label is None):
            self._space = True
            self.viewport().setCursor(Qt.OpenHandCursor)
            e.accept()
            return
        if e.key() == Qt.Key_Space and self._space:
            e.accept()
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat() and self._space:
            self._space = False
            self.viewport().setCursor(Qt.ArrowCursor)
            e.accept()
            return
        super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        self._space = False
        super().focusOutEvent(e)

    # ------------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e):
        md = e.mimeData()
        exts = (".svg", ".fluxa", ".vsdx", ".vsdm", ".vstx", ".vstm", ".vssx", ".vssm", ".vsd", ".vdw")
        if md.hasFormat(MIME_SHAPE) or (md.hasUrls() and any(u.toLocalFile().lower().endswith(exts) for u in md.urls())):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        e.accept()

    def dropEvent(self, e):
        md = e.mimeData()
        pos = self.mapToScene(e.position().toPoint())
        if md.hasFormat(MIME_SHAPE):
            sid = bytes(md.data(MIME_SHAPE)).decode()
            self.window.add_shape(sid, pos)
            e.acceptProposedAction()
        elif md.hasUrls():
            docs = [u.toLocalFile() for u in md.urls() if not u.toLocalFile().lower().endswith(".svg")]
            files = [u.toLocalFile() for u in md.urls() if u.toLocalFile().lower().endswith(".svg")]
            if files:
                self.window.insert_svg_files(files, pos)
            if docs and self.window.maybe_save():
                self.window.open_path(docs[0])
            e.acceptProposedAction()
        self.setFocus()

    def contextMenuEvent(self, e):
        self.window.show_context_menu(self.mapToGlobal(e.pos()), self.mapToScene(e.pos()))
