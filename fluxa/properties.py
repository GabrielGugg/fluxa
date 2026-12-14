"""Context-sensitive properties panel."""
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QPixmap, QIcon, QPainter
from PySide6.QtWidgets import (QWidget, QScrollArea, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QToolButton,
                               QDoubleSpinBox, QSpinBox, QComboBox, QCheckBox, QLineEdit, QColorDialog, QFrame,
                               QButtonGroup, QGridLayout, QPushButton, QFontComboBox)

from . import shapes as S
from .items import ShapeItem, ConnectorItem
from .icons import icon

SWATCHES = ["#FFFFFF", "#E0ECFF", "#DCFCE7", "#FEF9C3", "#FFE4E6", "#F3E8FF", "#FFEDD5", "#E5E7EB",
            "#3B82F6", "#16A34A", "#F59E0B", "#DC2626", "#7C3AED", "#1E3A8A", "#334155", "#111827"]
DASH_ITEMS = [("solid", "Contínua"), ("dash", "Tracejada"), ("dot", "Pontilhada"), ("dashdot", "Traço-ponto")]
ROUTING_ITEMS = [("orthogonal", "Ortogonal (cotovelo)"), ("straight", "Reta"), ("curved", "Curva")]


def color_icon(c, size=16):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if c and c != "none":
        p.setBrush(QColor(c))
        p.setPen(QColor("#94A3B8"))
        p.drawRoundedRect(1, 1, size - 2, size - 2, 3, 3)
    else:
        p.setPen(QColor("#94A3B8"))
        p.setBrush(QColor("white"))
        p.drawRoundedRect(1, 1, size - 2, size - 2, 3, 3)
        p.setPen(QColor("#DC2626"))
        p.drawLine(3, size - 3, size - 3, 3)
    p.end()
    return QIcon(pm)


def is_dark(c):
    q = QColor(c)
    return (0.299 * q.red() + 0.587 * q.green() + 0.114 * q.blue()) < 140


class ColorButton(QToolButton):
    def __init__(self, cb, allow_none=False):
        super().__init__()
        self.cb = cb
        self.color = "#000000"
        self.allow_none = allow_none
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setMinimumWidth(110)
        self.clicked.connect(self.pick)

    def set_color(self, c):
        self.color = c
        self.setIcon(color_icon(c))
        self.setText("Nenhum" if (not c or c == "none") else c.upper())

    def pick(self):
        init = QColor(self.color) if self.color and self.color != "none" else QColor("white")
        c = QColorDialog.getColor(init, self, "Escolher cor")
        if c.isValid():
            self.set_color(c.name())
            self.cb(c.name())


def section(title):
    box = QFrame()
    box.setObjectName("propSection")
    v = QVBoxLayout(box)
    v.setContentsMargins(10, 8, 10, 10)
    v.setSpacing(6)
    lab = QLabel(title)
    lab.setObjectName("propTitle")
    v.addWidget(lab)
    form = QFormLayout()
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    form.setHorizontalSpacing(8)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    form.setVerticalSpacing(6)
    v.addLayout(form)
    return box, form


from PySide6.QtCore import QObject, QEvent


class _WheelGuard(QObject):
    """Ignore mouse-wheel on unfocused fields so scrolling the panel never changes values."""
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Wheel and not obj.hasFocus():
            ev.ignore()
            return True
        return False


class PropertiesPanel(QScrollArea):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self._upd = False
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        self.lay = QVBoxLayout(w)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        self.header = QLabel()
        self.header.setObjectName("propHeader")
        self.header.setWordWrap(True)
        self.lay.addWidget(self.header)
        self._build_text()
        self._build_fill()
        self._build_line()
        self._build_conn()
        self._build_geom()
        self._build_data()
        self._build_page()
        self.lay.addStretch(1)
        self.setWidget(w)
        self.setMinimumWidth(270)
        self._guard = _WheelGuard(self)
        for cls in (QDoubleSpinBox, QSpinBox, QComboBox):
            for wd in w.findChildren(cls):
                wd.setFocusPolicy(Qt.StrongFocus)
                wd.installEventFilter(self._guard)

    # ---------------------------------------------------------------- build
    def _build_text(self):
        box, f = section("Texto")
        self.font_combo = QFontComboBox()
        self.font_combo.setMaximumWidth(170)
        self.font_combo.setMinimumContentsLength(8)
        self.font_combo.currentFontChanged.connect(lambda fnt: self.apply_style("font", fnt.family()))
        f.addRow("Fonte", self.font_combo)
        row = QHBoxLayout()
        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(5, 96)
        self.size_spin.setDecimals(0)
        self.size_spin.setSuffix(" pt")
        self.size_spin.valueChanged.connect(lambda v: self.apply_style("size", v))
        row.addWidget(self.size_spin)
        self.bold_btn = QToolButton(); self.bold_btn.setIcon(icon("bold")); self.bold_btn.setCheckable(True)
        self.bold_btn.setToolTip("Negrito (Ctrl+B)")
        self.bold_btn.toggled.connect(lambda v: self.apply_style("bold", v))
        self.ital_btn = QToolButton(); self.ital_btn.setIcon(icon("italic")); self.ital_btn.setCheckable(True)
        self.ital_btn.setToolTip("Itálico (Ctrl+I)")
        self.ital_btn.toggled.connect(lambda v: self.apply_style("italic", v))
        row.addWidget(self.bold_btn); row.addWidget(self.ital_btn)
        f.addRow("Tamanho", row)
        arow = QHBoxLayout()
        self.align_btns = {}
        grp = QButtonGroup(self)
        for key, ic, tip in (("left", "a_left", "Alinhar à esquerda"), ("center", "a_center", "Centralizar"), ("right", "a_right", "Alinhar à direita")):
            b = QToolButton(); b.setIcon(icon(ic)); b.setCheckable(True); b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.apply_style("align", k))
            grp.addButton(b); arow.addWidget(b); self.align_btns[key] = b
        arow.addStretch(1)
        f.addRow("Alinhamento", arow)
        self.text_color = ColorButton(lambda c: self.apply_style("text_color", c))
        f.addRow("Cor do texto", self.text_color)
        self.sec_text = box
        self.lay.addWidget(box)

    def _build_fill(self):
        box, f = section("Preenchimento")
        self.fill_btn = ColorButton(lambda c: self.apply_fill(c))
        self.fill_none = QCheckBox("Sem preenchimento")
        self.fill_none.toggled.connect(lambda v: self.apply_fill("none" if v else "#FFFFFF"))
        f.addRow("Cor", self.fill_btn)
        f.addRow("", self.fill_none)
        grid = QGridLayout()
        grid.setSpacing(3)
        for i, c in enumerate(SWATCHES):
            b = QToolButton()
            b.setIcon(color_icon(c, 18))
            b.setIconSize(QSize(18, 18))
            b.setAutoRaise(True)
            b.setToolTip(c)
            b.clicked.connect(lambda _=False, col=c: self.apply_fill(col))
            grid.addWidget(b, i // 8, i % 8)
        f.addRow(grid)
        self.sec_fill = box
        self.lay.addWidget(box)

    def _build_line(self):
        box, f = section("Linha")
        self.line_btn = ColorButton(lambda c: self.apply_style("stroke", c))
        f.addRow("Cor", self.line_btn)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(0, 12)
        self.width_spin.setSingleStep(0.5)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" px")
        self.width_spin.valueChanged.connect(lambda v: self.apply_style("width", v))
        f.addRow("Espessura", self.width_spin)
        self.dash_combo = QComboBox()
        for k, t in DASH_ITEMS:
            self.dash_combo.addItem(t, k)
        self.dash_combo.currentIndexChanged.connect(lambda i: self.apply_style("dash", self.dash_combo.itemData(i)))
        f.addRow("Estilo", self.dash_combo)
        self.sec_line = box
        self.lay.addWidget(box)

    def _build_conn(self):
        box, f = section("Conector")
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Aplicar estilo…", None)
        for k, t, _ in S.CONNECTOR_PRESETS:
            self.preset_combo.addItem(t, k)
        self.preset_combo.activated.connect(self._preset)
        f.addRow("Estilo", self.preset_combo)
        self.route_combo = QComboBox()
        for k, t in ROUTING_ITEMS:
            self.route_combo.addItem(t, k)
        self.route_combo.currentIndexChanged.connect(lambda i: self.apply_style("routing", self.route_combo.itemData(i), conn_only=True))
        f.addRow("Traçado", self.route_combo)
        self.start_combo = QComboBox()
        self.end_combo = QComboBox()
        for k, t in S.ARROWS:
            self.start_combo.addItem(t, k)
            self.end_combo.addItem(t, k)
        self.start_combo.currentIndexChanged.connect(lambda i: self.apply_style("start", self.start_combo.itemData(i), conn_only=True))
        self.end_combo.currentIndexChanged.connect(lambda i: self.apply_style("end", self.end_combo.itemData(i), conn_only=True))
        f.addRow("Ponta inicial", self.start_combo)
        f.addRow("Ponta final", self.end_combo)
        self.ctext = QLineEdit(); self.ctext.setPlaceholderText("Rótulo do meio")
        self.cstart = QLineEdit(); self.cstart.setPlaceholderText("ex.: 1")
        self.cend = QLineEdit(); self.cend.setPlaceholderText("ex.: 0..*")
        self.ctext.editingFinished.connect(lambda: self.apply_conn_text("text", self.ctext.text()))
        self.cstart.editingFinished.connect(lambda: self.apply_conn_text("start_text", self.cstart.text()))
        self.cend.editingFinished.connect(lambda: self.apply_conn_text("end_text", self.cend.text()))
        f.addRow("Rótulo", self.ctext)
        f.addRow("Texto inicial", self.cstart)
        f.addRow("Texto final", self.cend)
        rev = QPushButton("Inverter direção")
        rev.clicked.connect(self.window.reverse_connectors)
        f.addRow("", rev)
        self.sec_conn = box
        self.lay.addWidget(box)

    def _build_geom(self):
        box, f = section("Posição e tamanho")
        self.geo = {}
        for key, label, lo, hi in (("x", "X", -100000, 100000), ("y", "Y", -100000, 100000), ("w", "Largura", 4, 20000),
                                   ("h", "Altura", 4, 20000), ("rot", "Rotação", -360, 360)):
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(0)
            sp.setKeyboardTracking(False)
            if key == "rot":
                sp.setSuffix("°")
            sp.valueChanged.connect(lambda v, k=key: self.apply_geom(k, v))
            f.addRow(label, sp)
            self.geo[key] = sp
        self.sec_geom = box
        self.lay.addWidget(box)

    def _build_data(self):
        box, f = section("Dados da forma")
        self.data_label = QLabel()
        self.data_label.setWordWrap(True)
        self.data_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f.addRow(self.data_label)
        self.sec_data = box
        self.lay.addWidget(box)

    def _build_page(self):
        box, f = section("Página")
        self.page_name = QLineEdit()
        self.page_name.editingFinished.connect(lambda: self.window.rename_page(self.page_name.text()))
        f.addRow("Nome", self.page_name)
        self.grid_chk = QCheckBox("Mostrar grade")
        self.snap_chk = QCheckBox("Encaixar na grade")
        self.guide_chk = QCheckBox("Guias inteligentes")
        self.grid_chk.toggled.connect(lambda v: self.window.set_grid(v))
        self.snap_chk.toggled.connect(lambda v: self.window.set_snap(v))
        self.guide_chk.toggled.connect(lambda v: self.window.set_guides(v))
        f.addRow(self.grid_chk)
        f.addRow(self.snap_chk)
        f.addRow(self.guide_chk)
        tips = QLabel(
            "<b>Dicas rápidas</b><br>"
            "• Arraste formas da biblioteca (ou duplo clique).<br>"
            "• Passe o mouse sobre uma forma: arraste de um <b>×</b> azul para conectar, "
            "ou clique numa <b>seta azul</b> para criar e conectar a próxima forma.<br>"
            "• Digite com uma forma selecionada para escrever nela; duplo clique edita.<br>"
            "• Ctrl+arrastar duplica · Shift+clique soma à seleção.<br>"
            "• Ctrl+roda = zoom · botão do meio ou Espaço+arrastar = mover a vista.<br>"
            "• Alt ao arrastar desliga o encaixe.")
        tips.setWordWrap(True)
        tips.setObjectName("hint")
        f.addRow(tips)
        self.sec_page = box
        self.lay.addWidget(box)

    # ---------------------------------------------------------------- refresh
    def scene(self):
        return self.window.scene

    def refresh(self):
        sc = self.scene()
        if sc is None:
            return
        self._upd = True
        try:
            sel = sc.selection()
            shapes = [i for i in sel if isinstance(i, ShapeItem)]
            conns = [i for i in sel if isinstance(i, ConnectorItem)]
            self.sec_page.setVisible(not sel)
            self.sec_data.setVisible(False)
            self.sec_text.setVisible(bool(sel))
            self.sec_line.setVisible(bool(sel))
            self.sec_fill.setVisible(bool(shapes))
            self.sec_conn.setVisible(bool(conns))
            self.sec_geom.setVisible(len(shapes) == 1 and not conns)
            dat = shapes[0].data if (len(shapes) == 1 and not conns) else {}
            self.sec_data.setVisible(bool(dat))
            if dat:
                from html import escape as _e
                self.data_label.setText("<br>".join(f"<b>{_e(str(k))}:</b> {_e(str(v))}" for k, v in dat.items()))
            if not sel:
                self.header.setText(f"<b>{sc.name}</b><br><span style='color:#64748B'>{len(sc.diagram_items())} objetos na página</span>")
                self.page_name.setText(sc.name)
                self.grid_chk.setChecked(sc.show_grid)
                self.snap_chk.setChecked(sc.snap)
                self.guide_chk.setChecked(sc.smart_guides)
                return
            if len(sel) == 1:
                it = sel[0]
                name = it.sdef.name if isinstance(it, ShapeItem) else "Conector"
                self.header.setText(f"<b>{name}</b>")
            else:
                self.header.setText(f"<b>{len(sel)} objetos selecionados</b>")
            st = sel[0].style
            self.font_combo.setCurrentFont(self.font_combo.currentFont().__class__(st.get("font", "Segoe UI")))
            self.size_spin.setValue(float(st.get("size", 10)))
            self.bold_btn.setChecked(bool(st.get("bold")))
            self.ital_btn.setChecked(bool(st.get("italic")))
            al = st.get("align", "center")
            for k, b in self.align_btns.items():
                b.setChecked(k == al)
            self.text_color.set_color(st.get("text_color", "#1F2937"))
            self.line_btn.set_color(st.get("stroke", "#334155"))
            self.width_spin.setValue(float(st.get("width", 1.5)))
            self.dash_combo.setCurrentIndex(max(0, self.dash_combo.findData(st.get("dash", "solid"))))
            if shapes:
                fill = shapes[0].style.get("fill", "none")
                self.fill_btn.set_color(fill)
                self.fill_none.setChecked(fill in (None, "none"))
            if conns:
                c = conns[0]
                cs = c.style
                self.route_combo.setCurrentIndex(max(0, self.route_combo.findData(cs.get("routing", "orthogonal"))))
                self.start_combo.setCurrentIndex(max(0, self.start_combo.findData(cs.get("start", "none"))))
                self.end_combo.setCurrentIndex(max(0, self.end_combo.findData(cs.get("end", "arrow"))))
                self.preset_combo.setCurrentIndex(0)
                self.ctext.setText(c.text)
                self.cstart.setText(c.start_text)
                self.cend.setText(c.end_text)
            if len(shapes) == 1 and not conns:
                it = shapes[0]
                self.geo["x"].setValue(it.pos().x() - it.w / 2)
                self.geo["y"].setValue(it.pos().y() - it.h / 2)
                self.geo["w"].setValue(it.w)
                self.geo["h"].setValue(it.h)
                self.geo["rot"].setValue(it.rotation())
                self.geo["rot"].setEnabled(not it.is_container())
        finally:
            self._upd = False

    # ---------------------------------------------------------------- apply
    def apply_style(self, key, value, conn_only=False):
        if self._upd:
            return
        sc = self.scene()
        items = sc.selection()
        if conn_only:
            items = [i for i in items if isinstance(i, ConnectorItem)]
        if not items:
            return

        def fn(i):
            st = i.get_state()
            st["style"][key] = value
            if key == "routing":
                st["manual"] = None
            i.set_state(st)
        sc.change_items(items, fn, "Alterar formatação", merge_key="style:" + key)
        self.refresh()

    def apply_fill(self, c):
        if self._upd:
            return
        sc = self.scene()
        items = [i for i in sc.selection() if isinstance(i, ShapeItem)]
        if not items:
            return

        def fn(i):
            st = i.get_state()
            st["style"]["fill"] = c
            if c not in (None, "none") and i.sdef.kind != "svg":
                st["style"]["text_color"] = "#FFFFFF" if is_dark(c) else "#1F2937"
            i.set_state(st)
        sc.change_items(items, fn, "Preenchimento")
        self.refresh()

    def _preset(self, idx):
        key = self.preset_combo.itemData(idx)
        if key is None or self._upd:
            return
        sc = self.scene()
        items = [i for i in sc.selection() if isinstance(i, ConnectorItem)]
        preset = S.PRESET_MAP[key]

        def fn(i):
            st = i.get_state()
            st["style"].update(preset)
            i.set_state(st)
        sc.change_items(items, fn, "Estilo do conector")
        self.refresh()

    def apply_conn_text(self, attr, txt):
        if self._upd:
            return
        sc = self.scene()
        items = [i for i in sc.selection() if isinstance(i, ConnectorItem)]

        def fn(i):
            st = i.get_state()
            st[attr] = txt
            i.set_state(st)
        sc.change_items(items, fn, "Rótulo do conector")

    def apply_geom(self, key, v):
        if self._upd:
            return
        sc = self.scene()
        items = [i for i in sc.selection() if isinstance(i, ShapeItem)]
        if len(items) != 1:
            return
        it = items[0]

        def fn(i):
            st = i.get_state()
            if key == "x":
                st["x"] = v + i.w / 2
            elif key == "y":
                st["y"] = v + i.h / 2
            elif key in ("w", "h"):
                left, top = i.pos().x() - i.w / 2, i.pos().y() - i.h / 2
                st[key] = v
                st["x"] = left + st["w"] / 2
                st["y"] = top + st["h"] / 2
            elif key == "rot":
                st["rot"] = v % 360
            i.set_state(st)
        extra = []
        if key in ("x", "y") and it.is_container():
            d0 = (v + it.w / 2 - it.pos().x()) if key == "x" else (v + it.h / 2 - it.pos().y())
            extra = it.contained_items()
            ex_set = set(extra)

            def fn2(i, f=fn):
                if i in ex_set:
                    i.moveBy(d0, 0) if key == "x" else i.moveBy(0, d0)
                else:
                    f(i)
            sc.change_items([it] + extra, fn2, "Posição/tamanho")
            self.refresh()
            return
        sc.change_items([it], fn, "Posição/tamanho", merge_key="geom:" + key)
        self.refresh()
