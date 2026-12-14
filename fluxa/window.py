"""Main window."""
import base64
import json
import os
import traceback

from PySide6.QtCore import Qt, QSettings, QTimer, QMimeData, QStandardPaths, QPointF, QSize
from PySide6.QtGui import QAction, QKeySequence, QUndoGroup, QActionGroup, QGuiApplication
from PySide6.QtWidgets import (QMainWindow, QDockWidget, QToolBar, QWidget, QVBoxLayout, QTabBar, QHBoxLayout,
                               QToolButton, QFileDialog, QMessageBox, QInputDialog, QLabel, QComboBox, QMenu,
                               QApplication, QSizePolicy)

from . import shapes as S
from . import document as D
from . import visio as V
from .icons import icon, app_icon
from .items import ShapeItem, ConnectorItem
from .library import LibraryPanel, import_svgs, make_svg_def, packs_dir
from .properties import PropertiesPanel
from .scene import DiagramScene
from .view import DiagramView

MIME = "application/x-fluxa-items"
FILTER = "Diagramas Fluxa (*.fluxa)"
OPEN_FILTER = ("Todos os diagramas (*.fluxa *.vsdx *.vsdm *.vstx *.vstm *.vssx *.vssm *.vsd *.vdw *.vss *.vst *.vdx);;"
               "Diagramas Fluxa (*.fluxa);;Desenhos do Visio (*.vsdx *.vsdm);;Modelos do Visio (*.vstx *.vstm);;"
               "Estênceis do Visio (*.vssx *.vssm);;Visio antigo (*.vsd *.vdw *.vss *.vst *.vdx);;Todos os arquivos (*)")
SAVE_FILTERS = [("Diagrama Fluxa (*.fluxa)", ".fluxa"), ("Desenho do Visio (*.vsdx)", ".vsdx"),
                ("Desenho do Visio com macros (*.vsdm)", ".vsdm"), ("Modelo do Visio (*.vstx)", ".vstx"),
                ("Modelo do Visio com macros (*.vstm)", ".vstm")]
FORMAT_NAMES = {".vsdx": "Desenho do Visio (.vsdx)", ".vsdm": "Desenho do Visio com macros (.vsdm)",
                ".vstx": "Modelo do Visio (.vstx)", ".vstm": "Modelo do Visio com macros (.vstm)"}
SMART_KINDS = ("uml_class", "container", "lane_h", "lane_v")


def data_dir():
    d = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    os.makedirs(d, exist_ok=True)
    return d


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowIcon(app_icon())
        self.settings = QSettings()
        self.path = None
        self.doc_format = ".fluxa"
        self.vba = None
        self.import_report = None
        self._compat_ack = False
        self.pages = []
        self.scene = None
        self._structure_dirty = False
        self.undo_group = QUndoGroup(self)
        self.view = DiagramView(self)
        self.view.zoom_changed.connect(self._zoom_changed)
        self.view.mouse_moved.connect(lambda p: self.pos_label.setText(f"X {p.x():.0f}   Y {p.y():.0f}"))

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.banner = QWidget()
        self.banner.setObjectName("compatBanner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(10, 5, 6, 5)
        self.banner_label = QLabel()
        self.banner_label.setWordWrap(True)
        bl.addWidget(self.banner_label, 1)
        b1 = QToolButton(); b1.setText("Relatório da importação"); b1.clicked.connect(self.show_import_report)
        b2 = QToolButton(); b2.setText("Converter para .fluxa"); b2.clicked.connect(self.convert_current_to_fluxa)
        bl.addWidget(b1); bl.addWidget(b2)
        self.banner.setVisible(False)
        v.addWidget(self.banner)
        v.addWidget(self.view, 1)
        bar = QWidget()
        bar.setObjectName("pageBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(4, 0, 4, 0)
        h.setSpacing(2)
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabBarDoubleClicked.connect(lambda i: self.rename_page_dialog(i))
        self.tabs.tabMoved.connect(self._tab_moved)
        self.tabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self._tab_menu)
        h.addWidget(self.tabs)
        addp = QToolButton()
        addp.setIcon(icon("plus"))
        addp.setToolTip("Nova página")
        addp.setAutoRaise(True)
        addp.clicked.connect(self.add_page)
        h.addWidget(addp)
        h.addStretch(1)
        v.addWidget(bar)
        self.setCentralWidget(central)

        self.library = LibraryPanel(self)
        dl = QDockWidget("Formas", self)
        dl.setObjectName("dockLibrary")
        dl.setWidget(self.library)
        dl.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.LeftDockWidgetArea, dl)
        self.dock_lib = dl
        self.props = PropertiesPanel(self)
        dp = QDockWidget("Propriedades", self)
        dp.setObjectName("dockProps")
        dp.setWidget(self.props)
        dp.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(Qt.RightDockWidgetArea, dp)
        self.dock_props = dp
        dl.setMinimumWidth(250)
        dp.setMinimumWidth(285)
        QTimer.singleShot(0, lambda: self.resizeDocks([dl, dp], [262, 290], Qt.Horizontal))

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_status()
        self.new_document(ask=False)

        self.autosave = QTimer(self)
        self.autosave.timeout.connect(self._autosave)
        self.autosave.start(90_000)
        geo = self.settings.value("geometry")
        if geo:
            self.restoreGeometry(geo)
        st = self.settings.value("state")
        if st:
            self.restoreState(st)
        self._zoom_changed(self.view.zoom_level())
        QTimer.singleShot(300, self._check_recovery)

    # ================================================================ actions
    def act(self, text, slot, shortcut=None, ic=None, tip=None, checkable=False):
        a = QAction(text, self)
        if ic:
            a.setIcon(icon(ic))
        if shortcut:
            if isinstance(shortcut, (list, tuple)):
                a.setShortcuts([QKeySequence(s) for s in shortcut])
            else:
                a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        tt = tip or text.replace("&", "").replace("…", "")
        if shortcut:
            sc = shortcut[0] if isinstance(shortcut, (list, tuple)) else shortcut
            sc = QKeySequence(sc).toString(QKeySequence.NativeText)
            tt += f"  ({sc})"
        a.setToolTip(tt)
        a.setStatusTip(tip or "")
        if checkable:
            a.toggled.connect(slot)
        else:
            a.triggered.connect(lambda _=False: slot())
        self.addAction(a)
        return a

    def _build_actions(self):
        A = self.act
        self.a_new = A("&Novo", self.new_document, QKeySequence.New, "new")
        self.a_open = A("&Abrir…", self.open_dialog, QKeySequence.Open, "open")
        self.a_save = A("&Salvar", self.save, QKeySequence.Save, "save")
        self.a_saveas = A("Salvar &como…", self.save_as, "Ctrl+Shift+S")
        self.a_png = A("Exportar PNG…", lambda: self.export("png"), "Ctrl+E", "export")
        self.a_svg = A("Exportar SVG…", lambda: self.export("svg"))
        self.a_pdf = A("Exportar PDF…", lambda: self.export("pdf"))
        self.a_quit = A("Sair", self.close, "Ctrl+Q")
        self.a_close = A("Fechar diagrama", self.new_document, "Ctrl+W")
        self.a_convert = A("Converter arquivos do Visio…", self.open_converter)
        self.a_imp_stencil = A("Importar estêncil do Visio (.vssx)…", self.import_stencil_dialog)
        self.a_undo = self.undo_group.createUndoAction(self, "Desfazer")
        self.a_undo.setShortcut(QKeySequence.Undo)
        self.a_undo.setIcon(icon("undo"))
        self.a_undo.setToolTip("Desfazer (Ctrl+Z)")
        self.a_redo = self.undo_group.createRedoAction(self, "Refazer")
        self.a_redo.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.a_redo.setIcon(icon("redo"))
        self.a_redo.setToolTip("Refazer (Ctrl+Y)")
        self.addAction(self.a_undo)
        self.addAction(self.a_redo)
        self.a_cut = A("Recor&tar", self.cut, QKeySequence.Cut, "cut")
        self.a_copy = A("&Copiar", self.copy, QKeySequence.Copy, "copy")
        self.a_paste = A("C&olar", self.paste, QKeySequence.Paste, "paste")
        self.a_dup = A("&Duplicar", self.duplicate, "Ctrl+D")
        self.a_del = A("&Excluir", self.delete, [QKeySequence(Qt.Key_Delete), QKeySequence(Qt.Key_Backspace)], "delete")
        self.a_all = A("Selecionar &tudo", self.select_all, QKeySequence.SelectAll)
        self.a_edit_text = A("Editar texto", self.edit_text, "F2")

        self.mode_group = QActionGroup(self)
        self.a_pointer = A("Ponteiro", lambda: self.set_mode("select"), "Ctrl+1", "pointer", "Ferramenta ponteiro: selecionar e mover")
        self.a_text = A("Texto", lambda: self.set_mode("text"), "Ctrl+2", "text", "Ferramenta texto: clique para criar uma caixa de texto")
        self.a_conn = A("Conector", lambda: self.set_mode("connect"), "Ctrl+3", "connector", "Ferramenta conector: arraste de uma forma até outra")
        for a in (self.a_pointer, self.a_text, self.a_conn):
            a.setCheckable(True)
            self.mode_group.addAction(a)
        self.a_pointer.setChecked(True)

        self.a_zin = A("Ampliar", lambda: self.view.zoom_by(1.25), ["Ctrl++", "Ctrl+="], "zoomin")
        self.a_zout = A("Reduzir", lambda: self.view.zoom_by(0.8), "Ctrl+-", "zoomout")
        self.a_z100 = A("Zoom 100%", lambda: self.view.set_zoom(1.0), "Ctrl+Shift+0")
        self.a_fit = A("Ajustar à janela", self.view.fit, ["Ctrl+0", "Ctrl+Shift+W"], "fit")
        self.a_grid = A("Mostrar grade", self.set_grid, None, "grid", checkable=True)
        self.a_snap = A("Encaixar na grade", self.set_snap, None, "snap", checkable=True)
        self.a_guides = A("Guias inteligentes", self.set_guides, None, checkable=True)

        self.a_front = A("Trazer para a frente", lambda: self.scene.bring("front"), "Ctrl+Shift+F", "front")
        self.a_back = A("Enviar para trás", lambda: self.scene.bring("back"), "Ctrl+Shift+B", "back")
        self.a_fwd = A("Avançar", lambda: self.scene.bring("forward"), "Ctrl+]")
        self.a_bwd = A("Recuar", lambda: self.scene.bring("backward"), "Ctrl+[")
        self.a_group = A("Agrupar", lambda: self.scene.group_sel(), "Ctrl+G", "group")
        self.a_ungroup = A("Desagrupar", lambda: self.scene.ungroup_sel(), "Ctrl+Shift+G", "ungroup")
        self.a_rotr = A("Girar 90° à direita", lambda: self.scene.rotate_sel(90), "Ctrl+R", "rotate")
        self.a_rotl = A("Girar 90° à esquerda", lambda: self.scene.rotate_sel(-90), "Ctrl+L")
        self.a_bold = A("Negrito", lambda: self.toggle_style("bold"), "Ctrl+B")
        self.a_italic = A("Itálico", lambda: self.toggle_style("italic"), "Ctrl+I")
        self.align_actions = []
        for key, txt, ic in (("left", "Alinhar à esquerda", "al_left"), ("hcenter", "Alinhar ao centro", "al_hcenter"),
                             ("right", "Alinhar à direita", "al_right"), ("top", "Alinhar ao topo", "al_top"),
                             ("vcenter", "Alinhar ao meio", "al_vcenter"), ("bottom", "Alinhar à base", "al_bottom")):
            self.align_actions.append(A(txt, lambda k=key: self.scene.align(k), None, ic))
        self.a_dist_h = A("Distribuir horizontalmente", lambda: self.scene.distribute("h"), None, "dist_h")
        self.a_dist_v = A("Distribuir verticalmente", lambda: self.scene.distribute("v"), None, "dist_v")
        self.a_same_w = A("Mesma largura", lambda: self.scene.same_size("w"))
        self.a_same_h = A("Mesma altura", lambda: self.scene.same_size("h"))
        self.a_same = A("Mesmo tamanho", lambda: self.scene.same_size("both"))
        self.a_page_new = A("Nova página", self.add_page, None, "plus")
        self.a_page_ren = A("Renomear página…", lambda: self.rename_page_dialog(self.tabs.currentIndex()))
        self.a_page_del = A("Excluir página", self.delete_page)
        self.a_page_dup = A("Duplicar página", self.duplicate_page)
        self.a_imp_svg = A("Importar SVGs como pacote…", self.import_svg_pack, None, "library")
        self.a_imp_dir = A("Importar pasta de SVGs como pacote…", self.import_svg_folder)
        self.a_ins_svg = A("Inserir imagem SVG na página…", self.insert_svg_dialog)
        self.a_help = A("Atalhos e ajuda", self.show_help, "F1")
        self.a_about = A("Sobre o Fluxa", self.about)

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&Arquivo")
        m.addActions([self.a_new, self.a_open])
        self.recent_menu = m.addMenu("Abrir &recente")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        m.addActions([self.a_save, self.a_saveas])
        m.addSeparator()
        m.addActions([self.a_png, self.a_svg, self.a_pdf])
        m.addSeparator()
        m.addAction(self.a_convert)
        m.addSeparator()
        m.addActions([self.a_close, self.a_quit])
        m = mb.addMenu("&Editar")
        m.addActions([self.a_undo, self.a_redo])
        m.addSeparator()
        m.addActions([self.a_cut, self.a_copy, self.a_paste, self.a_dup, self.a_del])
        m.addSeparator()
        m.addActions([self.a_all, self.a_edit_text])
        m = mb.addMenu("&Exibir")
        m.addActions([self.a_zin, self.a_zout, self.a_z100, self.a_fit])
        m.addSeparator()
        m.addActions([self.a_grid, self.a_snap, self.a_guides])
        m.addSeparator()
        m.addAction(self.dock_lib.toggleViewAction())
        m.addAction(self.dock_props.toggleViewAction())
        m = mb.addMenu("&Inserir")
        m.addActions([self.a_pointer, self.a_text, self.a_conn])
        m.addSeparator()
        m.addAction(self.a_ins_svg)
        m = mb.addMenu("&Organizar")
        m.addActions([self.a_front, self.a_back, self.a_fwd, self.a_bwd])
        m.addSeparator()
        m.addActions([self.a_group, self.a_ungroup])
        m.addSeparator()
        al = m.addMenu("Alinhar")
        al.addActions(self.align_actions)
        ds = m.addMenu("Distribuir")
        ds.addActions([self.a_dist_h, self.a_dist_v])
        sz = m.addMenu("Tamanho")
        sz.addActions([self.a_same_w, self.a_same_h, self.a_same])
        m.addSeparator()
        m.addActions([self.a_rotr, self.a_rotl])
        m.addSeparator()
        m.addActions([self.a_bold, self.a_italic])
        m = mb.addMenu("&Página")
        m.addActions([self.a_page_new, self.a_page_dup, self.a_page_ren, self.a_page_del])
        m = mb.addMenu("&Biblioteca")
        m.addActions([self.a_imp_svg, self.a_imp_dir, self.a_imp_stencil])
        m.addAction("Abrir pasta de pacotes", lambda: __import__("PySide6.QtGui", fromlist=["QDesktopServices"]).QDesktopServices.openUrl(
            __import__("PySide6.QtCore", fromlist=["QUrl"]).QUrl.fromLocalFile(packs_dir())))
        m = mb.addMenu("Aj&uda")
        m.addActions([self.a_help, self.a_about])

    def _build_toolbar(self):
        tb = QToolBar("Ferramentas")
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        self.addToolBar(Qt.TopToolBarArea, tb)
        tb.addActions([self.a_new, self.a_open, self.a_save])
        tb.addSeparator()
        tb.addActions([self.a_undo, self.a_redo])
        tb.addSeparator()
        tb.addActions([self.a_cut, self.a_copy, self.a_paste, self.a_del])
        tb.addSeparator()
        tb.addActions([self.a_pointer, self.a_text, self.a_conn])
        self.preset_box = QComboBox()
        self.preset_box.setToolTip("Estilo dos novos conectores")
        for k, t, _ in S.CONNECTOR_PRESETS:
            self.preset_box.addItem(t, k)
        self.preset_box.currentIndexChanged.connect(self._preset_changed)
        self.preset_box.setFixedWidth(165)
        tb.addWidget(self.preset_box)
        tb.addSeparator()
        tb.addActions(self.align_actions[:3] + self.align_actions[3:])
        tb.addSeparator()
        tb.addActions([self.a_front, self.a_back, self.a_group, self.a_ungroup])
        tb.addSeparator()
        tb.addActions([self.a_zout])
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setInsertPolicy(QComboBox.NoInsert)
        for z in (25, 50, 75, 100, 125, 150, 200, 300, 400):
            self.zoom_box.addItem(f"{z}%", z / 100)
        self.zoom_box.setFixedWidth(78)
        self.zoom_box.activated.connect(lambda i: self.view.set_zoom(self.zoom_box.itemData(i)))
        self.zoom_box.lineEdit().returnPressed.connect(self._zoom_typed)
        tb.addWidget(self.zoom_box)
        tb.addActions([self.a_zin, self.a_fit])
        tb.addSeparator()
        tb.addActions([self.a_grid, self.a_snap])
        tb.addSeparator()
        tb.addAction(self.a_png)

    def _build_status(self):
        sb = self.statusBar()
        self.msg_label = QLabel()
        self.sel_label = QLabel()
        self.pos_label = QLabel()
        self.zoom_label = QLabel("100%")
        sb.addWidget(self.msg_label, 1)
        sb.addPermanentWidget(self.sel_label)
        sb.addPermanentWidget(self.pos_label)
        sb.addPermanentWidget(self.zoom_label)

    # ================================================================ pages
    def _make_scene(self, name):
        sc = DiagramScene(name, self)
        sc.grid_default = True
        sc.selectionChanged.connect(self._selection_changed)
        sc.content_changed.connect(self._content_changed)
        sc.status.connect(self.msg_label.setText)
        sc.mode_changed.connect(self._mode_changed)
        sc.undo.cleanChanged.connect(lambda _c: self._update_title())
        self.undo_group.addStack(sc.undo)
        return sc

    def add_page(self, name=None, activate=True):
        name = name or f"Página {len(self.pages) + 1}"
        sc = self._make_scene(name)
        if self.scene is not None:
            sc.show_grid, sc.snap, sc.smart_guides = self.scene.show_grid, self.scene.snap, self.scene.smart_guides
            sc.conn_style = dict(self.scene.conn_style)
        self.pages.append(sc)
        self.tabs.addTab(name)
        self._structure_dirty = True
        if activate:
            self.tabs.setCurrentIndex(len(self.pages) - 1)
        self._update_title()
        return sc

    def _tab_changed(self, i):
        if i < 0 or i >= len(self.pages):
            return
        if self.scene is not None and self.scene.editing_label:
            self.scene.editing_label.end_edit()
        sc = self.pages[i]
        old = self.scene
        self.scene = sc
        if old is not None:
            old.hover = None
        self.view.setScene(sc)
        self.view.resetCachedContent()
        self.undo_group.setActiveStack(sc.undo)
        self.a_grid.setChecked(sc.show_grid)
        self.a_snap.setChecked(sc.snap)
        self.a_guides.setChecked(sc.smart_guides)
        self._mode_changed(sc.mode)
        self._selection_changed()

    def _tab_moved(self, a, b):
        p = self.pages.pop(a)
        self.pages.insert(b, p)
        self._structure_dirty = True
        self._update_title()

    def _tab_menu(self, pos):
        i = self.tabs.tabAt(pos)
        m = QMenu(self)
        m.addAction(self.a_page_new)
        if i >= 0:
            self.tabs.setCurrentIndex(i)
            m.addAction(self.a_page_dup)
            m.addAction(self.a_page_ren)
            m.addAction(self.a_page_del)
        m.exec(self.tabs.mapToGlobal(pos))

    def rename_page_dialog(self, i):
        if i < 0:
            return
        name, ok = QInputDialog.getText(self, "Renomear página", "Nome da página:", text=self.pages[i].name)
        if ok and name.strip():
            self.tabs.setCurrentIndex(i)
            self.rename_page(name.strip())

    def rename_page(self, name):
        name = name.strip()
        if not name or self.scene is None or name == self.scene.name:
            return
        i = self.pages.index(self.scene)
        self.scene.name = name
        self.tabs.setTabText(i, name)
        self._structure_dirty = True
        self._update_title()
        self.props.refresh()

    def delete_page(self):
        if len(self.pages) <= 1:
            QMessageBox.information(self, "Excluir página", "O documento precisa ter pelo menos uma página.")
            return
        i = self.tabs.currentIndex()
        sc = self.pages[i]
        if sc.diagram_items() and QMessageBox.question(self, "Excluir página", f"Excluir a página “{sc.name}” e todo o seu conteúdo?") != QMessageBox.Yes:
            return
        self.pages.pop(i)
        self.undo_group.removeStack(sc.undo)
        self.scene = None
        self.tabs.removeTab(i)
        self._tab_changed(self.tabs.currentIndex())
        sc.deleteLater()
        self._structure_dirty = True
        self._update_title()

    def duplicate_page(self):
        src = self.scene
        data = D.serialize_items(src.diagram_items())
        sc = self.add_page(src.name + " (cópia)")
        items = D.items_from_dicts(data, new_ids=True)
        for it in items:
            if isinstance(it, ShapeItem):
                sc.add_item(it)
        D.finalize_connectors(items)
        for it in items:
            if isinstance(it, ConnectorItem):
                sc.add_item(it)
        sc.after_change()

    # ================================================================ document
    def is_dirty(self):
        try:
            return self._structure_dirty or any(not p.undo.isClean() for p in self.pages)
        except RuntimeError:
            return False

    def _update_title(self):
        if not hasattr(self, "tabs"):
            return
        try:
            self.windowTitle()
        except RuntimeError:
            return
        name = os.path.basename(self.path) if self.path else "Sem título"
        tag = "  [Modo de compatibilidade]" if self.doc_format != ".fluxa" else ""
        self.setWindowTitle(f"{name}{' •' if self.is_dirty() else ''}{tag} — Fluxa")

    def maybe_save(self):
        if not self.is_dirty():
            return True
        r = QMessageBox.question(self, "Fluxa", "Deseja salvar as alterações no diagrama?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def _clear_pages(self):
        if self.scene is not None and self.scene.editing_label:
            self.scene.editing_label.end_edit()
        self.view.setScene(None)
        self.scene = None
        for sc in self.pages:
            self.undo_group.removeStack(sc.undo)
            sc.deleteLater()
        self.pages = []
        while self.tabs.count():
            self.tabs.removeTab(0)

    def new_document(self, ask=True):
        if ask and not self.maybe_save():
            return
        self._clear_pages()
        self.path = None
        self.vba = None
        self.set_format(".fluxa", None)
        self.add_page("Página 1")
        self._structure_dirty = False
        self.view.set_zoom(1.0)
        self.view.centerOn(450, 300)
        self._update_title()

    def open_dialog(self):
        if not self.maybe_save():
            return
        start = self.settings.value("lastDir", QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))
        path, _ = QFileDialog.getOpenFileName(self, "Abrir diagrama", start, OPEN_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path):
        kind, detail = V.detect(path)
        if kind == "legacy":
            self.legacy_message(path, detail)
            return False
        if kind == "visio":
            return self.open_visio(path)
        try:
            data = D.load_document(path)
        except Exception as ex:
            QMessageBox.critical(self, "Abrir", f"Não foi possível abrir o arquivo:\n{ex}")
            return False
        self._load_data(data)
        extras = data.get("extras") or {}
        self.vba = base64.b64decode(extras["vba"]) if extras.get("vba") else None
        self.set_format(".fluxa", None)
        self.path = path
        self.settings.setValue("lastDir", os.path.dirname(path))
        self._add_recent(path)
        self._update_title()
        return True

    def _load_data(self, data):
        self._clear_pages()
        pages = data.get("pages") or [{"name": "Página 1", "items": []}]
        for pg in pages:
            sc = self.add_page(pg.get("name") or "Página", activate=False)
            items = D.items_from_dicts(pg.get("items", []))
            for it in items:
                if isinstance(it, ShapeItem):
                    sc.add_item(it)
            D.finalize_connectors(items)
            for it in items:
                if isinstance(it, ConnectorItem):
                    sc.add_item(it)
            sc.after_change()
            sc.undo.clear()
        self._structure_dirty = False
        self.tabs.setCurrentIndex(0)
        self._tab_changed(0)
        QTimer.singleShot(0, self.view.fit)

    def save(self):
        if not self.path:
            return self.save_as()
        if self.doc_format != ".fluxa" and not self._compat_ack:
            r = self.confirm_compat_save()
            if r == "fluxa":
                return self.save_as(prefer=".fluxa")
            if r != "visio":
                return False
        return self._write(self.path)

    def confirm_compat_save(self):
        lost = list((self.import_report or {}).get("lost", []))
        notes = ["Classes UML e raias são gravadas como grupos simples; ícones SVG viram imagens PNG."]
        txt = (f"Este documento será salvo como <b>{FORMAT_NAMES.get(self.doc_format, self.doc_format)}</b>.<br><br>"
               "Itens do arquivo original que o Fluxa não reproduz serão perdidos:<ul>"
               + "".join(f"<li>{x}</li>" for x in (lost or ["(nenhum detectado)"])) + "</ul>"
               + "".join(f"<p>{n}</p>" for n in notes)
               + "<p>Para editar com todos os recursos, salve uma cópia em .fluxa.</p>")
        box = QMessageBox(self)
        box.setWindowTitle("Salvar no formato do Visio")
        box.setIcon(QMessageBox.Information)
        box.setText(txt)
        bv = box.addButton("Salvar no formato do Visio", QMessageBox.AcceptRole)
        bf = box.addButton("Salvar cópia .fluxa…", QMessageBox.ActionRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is bv:
            self._compat_ack = True
            return "visio"
        if box.clickedButton() is bf:
            return "fluxa"
        return None

    def save_as(self, prefer=None):
        ext = prefer or self.doc_format or ".fluxa"
        base = os.path.splitext(self.path)[0] if self.path else os.path.join(self.settings.value(
            "lastDir", QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)), "Diagrama")
        filters = [f for f, e in SAVE_FILTERS]
        sel = next((f for f, e in SAVE_FILTERS if e == ext), filters[0])
        path, chosen = QFileDialog.getSaveFileName(self, "Salvar diagrama", base + ext, ";;".join(filters), sel)
        if not path:
            return False
        fext = dict(SAVE_FILTERS).get(chosen, ".fluxa")
        if os.path.splitext(path)[1].lower() not in [e for _, e in SAVE_FILTERS]:
            path += fext
        pext = os.path.splitext(path)[1].lower()
        if pext in (".vsdm", ".vstm") and not self.vba:
            self.msg_label.setText("Formato com macros escolhido, mas o documento não contém macros.")
        if pext in V.FORMATS:
            self._compat_ack = True
        if self._write(path):
            self.path = path
            self.settings.setValue("lastDir", os.path.dirname(path))
            self._add_recent(path)
            self._update_title()
            return True
        return False

    def _write(self, path):
        if self.scene is not None and self.scene.editing_label:
            self.scene.editing_label.end_edit()
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext in V.FORMATS:
                warns = V.write_visio(path, self.pages, self.vba, os.path.splitext(os.path.basename(path))[0])
                if warns:
                    self.msg_label.setToolTip("\n".join(warns))
            else:
                extras = {"vba": base64.b64encode(self.vba).decode()} if self.vba else None
                D.save_document(path, self.pages, extras)
        except Exception as ex:
            QMessageBox.critical(self, "Salvar", f"Não foi possível salvar:\n{ex}")
            return False
        if ext in V.FORMATS:
            self.set_format(".vsdx" if ext == ".vstx" else ".vsdm" if ext == ".vstm" else ext, self.import_report)
        else:
            self.set_format(".fluxa", None)
        for p in self.pages:
            p.undo.setClean()
        self._structure_dirty = False
        self._update_title()
        self.msg_label.setText(f"Salvo em {path}")
        self._remove_recovery()
        return True

    def _add_recent(self, path):
        rec = [p for p in (self.settings.value("recent") or []) if p != path]
        rec.insert(0, path)
        self.settings.setValue("recent", rec[:10])

    def _fill_recent(self):
        self.recent_menu.clear()
        rec = self.settings.value("recent") or []
        if isinstance(rec, str):
            rec = [rec]
        for p in rec:
            if os.path.exists(p):
                self.recent_menu.addAction(p, lambda path=p: self.maybe_save() and self.open_path(path))
        if self.recent_menu.isEmpty():
            a = self.recent_menu.addAction("(vazio)")
            a.setEnabled(False)

    def export(self, fmt):
        if self.scene is None or not self.scene.diagram_items():
            QMessageBox.information(self, "Exportar", "A página atual está vazia.")
            return
        base = os.path.splitext(self.path)[0] if self.path else os.path.join(
            self.settings.value("lastDir", QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)), "Diagrama")
        if len(self.pages) > 1:
            base += " - " + self.scene.name
        filt = {"png": "Imagem PNG (*.png)", "svg": "Imagem SVG (*.svg)", "pdf": "Documento PDF (*.pdf)"}[fmt]
        path, _ = QFileDialog.getSaveFileName(self, "Exportar página", base + "." + fmt, filt)
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        try:
            D.export_scene(self.scene, path, fmt)
            self.msg_label.setText(f"Exportado: {path}")
        except Exception as ex:
            QMessageBox.critical(self, "Exportar", f"Falha ao exportar:\n{ex}")

    # ---- autosave / recovery
    def _recovery_path(self):
        return os.path.join(data_dir(), "recuperacao.fluxa")

    def _autosave(self):
        if not self.is_dirty() or self.scene is None or self.scene._drag is not None:
            return
        try:
            D.save_document(self._recovery_path(), self.pages)
            with open(self._recovery_path() + ".info", "w", encoding="utf-8") as f:
                json.dump({"path": self.path}, f)
        except Exception:
            pass

    def _remove_recovery(self):
        for p in (self._recovery_path(), self._recovery_path() + ".info"):
            try:
                os.remove(p)
            except OSError:
                pass

    def _check_recovery(self):
        p = self._recovery_path()
        if not os.path.exists(p):
            return
        if QMessageBox.question(self, "Recuperação",
                                "O Fluxa foi fechado inesperadamente. Deseja recuperar o último diagrama salvo automaticamente?") == QMessageBox.Yes:
            try:
                data = D.load_document(p)
                self._load_data(data)
                info = {}
                try:
                    with open(p + ".info", encoding="utf-8") as f:
                        info = json.load(f)
                except Exception:
                    pass
                self.path = info.get("path")
                self._structure_dirty = True
                self._update_title()
            except Exception as ex:
                QMessageBox.warning(self, "Recuperação", f"Não foi possível recuperar: {ex}")
        self._remove_recovery()

    def closeEvent(self, e):
        if not self.maybe_save():
            e.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState())
        self._remove_recovery()
        e.accept()

    # ================================================================ editing
    def add_shape(self, sid, pos):
        if sid not in S.REGISTRY or self.scene is None:
            return
        if self.doc_format != ".fluxa" and S.REGISTRY[sid].kind in SMART_KINDS:
            self.msg_label.setText("Esta forma é exclusiva do Fluxa e está desativada no modo de compatibilidade.")
            return
        sc = self.scene
        if sc.editing_label:
            sc.editing_label.end_edit()
        it = sc.new_shape(sid, pos)
        self.view.setFocus()
        return it

    def add_shape_center(self, sid):
        c = self.view.mapToScene(self.view.viewport().rect().center())
        sel = self.scene.selection()
        # place new shapes in a cascade so repeated inserts don't overlap
        n = getattr(self, "_cascade", 0)
        last = getattr(self, "_cascade_pos", None)
        if last is not None and (last - c).manhattanLength() < 1:
            n += 1
        else:
            n = 0
        self._cascade, self._cascade_pos = n, c
        off = (n % 8) * 30
        self.add_shape(sid, QPointF(c.x() + off, c.y() + off))

    def insert_svg_files(self, files, pos):
        n = 0
        for f in files:
            try:
                with open(f, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            name = os.path.splitext(os.path.basename(f))[0]
            sdef = make_svg_def("svg:" + S.register_svg(data), name, data)
            if sdef is None:
                continue
            self.scene.new_shape(sdef.sid, QPointF(pos.x() + n * 20, pos.y() + n * 20), svg_def=sdef)
            n += 1
        if n == 0 and files:
            QMessageBox.warning(self, "SVG", "Nenhum arquivo SVG válido foi encontrado.")

    def insert_svg_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Inserir SVG", self.settings.value("svgDir", ""), "Imagens SVG (*.svg)")
        if files:
            self.settings.setValue("svgDir", os.path.dirname(files[0]))
            self.insert_svg_files(files, self.view.mapToScene(self.view.viewport().rect().center()))

    def import_svg_pack(self, pack=None):
        files, _ = QFileDialog.getOpenFileNames(self, "Escolha os arquivos SVG do pacote", self.settings.value("svgDir", ""),
                                                "Imagens SVG (*.svg)")
        if not files:
            return
        self.settings.setValue("svgDir", os.path.dirname(files[0]))
        self._import_files(files, pack)

    def import_svg_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Escolha a pasta com arquivos SVG", self.settings.value("svgDir", ""))
        if not folder:
            return
        files = [os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.lower().endswith(".svg")]
        if not files:
            QMessageBox.information(self, "Importar", "A pasta não contém arquivos .svg.")
            return
        name, ok = QInputDialog.getText(self, "Pacote de formas", "Nome do pacote:", text=os.path.basename(folder.rstrip("/\\")))
        if ok and name.strip():
            self._import_files(files, name.strip())

    def _import_files(self, files, pack):
        if not pack:
            existing = sorted(d for d in os.listdir(packs_dir()) if os.path.isdir(os.path.join(packs_dir(), d)))
            pack, ok = QInputDialog.getItem(self, "Pacote de formas", "Nome do pacote (novo ou existente):",
                                            existing or ["Meu pacote"], 0, True)
            if not ok or not pack.strip():
                return
        ok, bad = import_svgs(pack.strip(), files)
        self.library.rebuild()
        msg = f"{ok} ícone(s) importado(s) para o pacote “{pack}”."
        if bad:
            msg += "\n\nIgnorados (SVG inválido): " + ", ".join(bad[:10])
        QMessageBox.information(self, "Importar SVG", msg)

    def set_mode(self, mode):
        if self.scene:
            self.scene.set_mode(mode)

    def _mode_changed(self, mode):
        {"select": self.a_pointer, "text": self.a_text, "connect": self.a_conn}[mode].setChecked(True)
        self.msg_label.setText({"select": "", "text": "Clique na página para criar um texto (Esc cancela)",
                                "connect": "Arraste de uma forma até outra para conectar (Esc volta ao ponteiro)"}[mode])

    def _preset_changed(self, i):
        key = self.preset_box.itemData(i)
        for sc in self.pages:
            sc.conn_style = dict(S.PRESET_MAP[key])

    def set_grid(self, v):
        if self.scene:
            self.scene.show_grid = v
            self.view.resetCachedContent()
            self.scene.update()
            self.a_grid.setChecked(v)
            self.props.refresh()

    def set_snap(self, v):
        if self.scene:
            self.scene.snap = v
            self.a_snap.setChecked(v)
            self.props.refresh()

    def set_guides(self, v):
        if self.scene:
            self.scene.smart_guides = v
            self.a_guides.setChecked(v)
            self.props.refresh()

    def _editing(self):
        return self.scene is not None and self.scene.editing_label is not None

    def copy(self):
        if self._editing():
            return
        sel = self.scene.selection()
        if not sel:
            return
        items = self.scene.with_connectors(sel)
        data = {"items": D.serialize_items(items), "resources": D.collect_resources(items)}
        md = QMimeData()
        md.setData(MIME, json.dumps(data).encode("utf-8"))
        txt = "\n".join(i.text for i in items if getattr(i, "text", ""))
        if txt:
            md.setText(txt)
        try:
            img = D.render_image(self.scene, items)
            if img is not None:
                md.setImageData(img)
        except Exception:
            pass
        QGuiApplication.clipboard().setMimeData(md)
        self.scene._paste_n = 0

    def cut(self):
        if self._editing():
            return
        self.copy()
        self.scene.delete_selection()

    def paste(self):
        if self._editing():
            return
        md = QGuiApplication.clipboard().mimeData()
        if md is not None and md.hasFormat(MIME):
            try:
                data = json.loads(bytes(md.data(MIME)).decode("utf-8"))
            except Exception:
                return
            self.scene.paste_data(data)
        elif md is not None and md.hasText() and md.text().strip():
            c = self.view.mapToScene(self.view.viewport().rect().center())
            t = self.scene.new_shape("text", c, text=md.text().strip()[:2000])
            t.set_size(max(140, min(400, len(t.text) * 7)), t.h)
        self.view.setFocus()

    def duplicate(self):
        if self._editing():
            return
        sel = self.scene.selection()
        if sel:
            self.scene.duplicate_items(sel, (20, 20))

    def delete(self):
        if self._editing():
            return
        self.scene.delete_selection()

    def select_all(self):
        if self._editing():
            return
        for it in self.scene.diagram_items():
            it.setSelected(True)

    def edit_text(self):
        sel = self.scene.selection()
        if len(sel) == 1:
            sel[0].edit_label_at(None)

    def toggle_style(self, key):
        if self._editing():
            return
        sel = self.scene.selection()
        if not sel:
            return
        v = not bool(sel[0].style.get(key))
        self.props.apply_style(key, v)

    def reset_routes(self):
        sel = [i for i in self.scene.selection() if isinstance(i, ConnectorItem)]

        def fn(c):
            st = c.get_state()
            st["manual"] = None
            st["bend"] = 0.0
            c.set_state(st)
        self.scene.change_items(sel, fn, "Redefinir traçado")

    def reverse_connectors(self):
        sel = [i for i in self.scene.selection() if isinstance(i, ConnectorItem)]

        def fn(c):
            st = c.get_state()
            st["src"], st["dst"] = st["dst"], st["src"]
            st["start_text"], st["end_text"] = st["end_text"], st["start_text"]
            st["manual"] = None
            c.set_state(st)
        self.scene.change_items(sel, fn, "Inverter conector")

    def show_context_menu(self, gpos, spos):
        sc = self.scene
        sel = sc.selection()
        m = QMenu(self)
        if sel:
            m.addActions([self.a_cut, self.a_copy, self.a_dup, self.a_del])
            m.addSeparator()
            if len(sel) == 1:
                m.addAction(self.a_edit_text)
            m.addActions([self.a_front, self.a_back])
            if len(sel) > 1:
                m.addAction(self.a_group)
                al = m.addMenu("Alinhar")
                al.addActions(self.align_actions)
            if any(i.group for i in sel):
                m.addAction(self.a_ungroup)
            if any(isinstance(i, ShapeItem) for i in sel):
                m.addActions([self.a_rotr])
            if any(isinstance(i, ConnectorItem) for i in sel):
                st = m.addMenu("Estilo do conector")
                for k, t, preset in S.CONNECTOR_PRESETS:
                    st.addAction(t, lambda p=preset: self._apply_preset(p))
                rt = m.addMenu("Traçado")
                for k, t in (("orthogonal", "Ortogonal"), ("straight", "Reta"), ("curved", "Curva")):
                    rt.addAction(t, lambda kk=k: self.props.apply_style("routing", kk, conn_only=True))
                m.addAction("Inverter direção", self.reverse_connectors)
                m.addAction("Redefinir traçado automático", self.reset_routes)
        else:
            m.addAction(self.a_paste)
            m.addAction(self.a_all)
            m.addSeparator()
            m.addActions([self.a_grid, self.a_snap])
            m.addAction(self.a_fit)
        m.exec(gpos)

    def _apply_preset(self, preset):
        sel = [i for i in self.scene.selection() if isinstance(i, ConnectorItem)]

        def fn(c):
            st = c.get_state()
            st["style"].update(preset)
            c.set_state(st)
        self.scene.change_items(sel, fn, "Estilo do conector")
        self.props.refresh()

    # ================================================================ signals
    def _selection_changed(self):
        if self.scene is None:
            return
        sel = self.scene.selection()
        self.sel_label.setText(f"{len(sel)} selecionado(s)" if sel else "")
        has = bool(sel)
        for a in (self.a_cut, self.a_copy, self.a_dup, self.a_del, self.a_front, self.a_back):
            a.setEnabled(has)
        multi = len([i for i in sel if isinstance(i, ShapeItem)]) >= 2
        for a in self.align_actions + [self.a_same_w, self.a_same_h, self.a_same]:
            a.setEnabled(multi)
        three = len([i for i in sel if isinstance(i, ShapeItem)]) >= 3
        self.a_dist_h.setEnabled(three)
        self.a_dist_v.setEnabled(three)
        self.a_group.setEnabled(len(sel) >= 2)
        self.a_ungroup.setEnabled(any(i.group for i in sel))
        self.props.refresh()

    def _content_changed(self):
        self.props.refresh()
        self._update_title()

    def _zoom_changed(self, z):
        self.zoom_label.setText(f"{z * 100:.0f}%")
        self.zoom_box.lineEdit().setText(f"{z * 100:.0f}%")

    def _zoom_typed(self):
        t = self.zoom_box.lineEdit().text().replace("%", "").strip()
        try:
            self.view.set_zoom(float(t) / 100)
        except ValueError:
            pass
        self.view.setFocus()

    # ================================================================ Visio
    def set_format(self, ext, report):
        self.doc_format = ext
        self.import_report = report
        compat = ext != ".fluxa"
        self.banner.setVisible(compat)
        if compat:
            macro = " Macros VBA preservadas (não são executadas)." if self.vba else ""
            self.banner_label.setText(
                f"<b>Modo de compatibilidade</b> — {FORMAT_NAMES.get(ext, ext)}. Recursos exclusivos do Fluxa "
                f"(classes UML inteligentes, raias e contêineres) estão desativados para o arquivo continuar "
                f"compatível com o Visio.{macro}")
        self.library.set_disabled_kinds(SMART_KINDS if compat else ())
        if not compat:
            self._compat_ack = False
        self._update_title()

    def legacy_message(self, path, detail):
        QMessageBox.warning(self, "Formato antigo do Visio",
                            f"<b>{os.path.basename(path)}</b><br>{detail}.<br><br>"
                            "Esse formato é binário e fechado; o Fluxa não consegue lê-lo diretamente com fidelidade.<br><br>"
                            "<b>Como abrir:</b> no Visio (ou no Visio na Web / Visio Viewer com exportação), use "
                            "<i>Arquivo → Salvar como → Desenho do Visio (*.vsdx)</i> e abra o .vsdx no Fluxa. "
                            "O LibreOffice Draw (gratuito) também abre .vsd, mas salva apenas em formatos que perdem "
                            "as ligações dos conectores.")

    def open_visio(self, path):
        ext = os.path.splitext(path)[1].lower()
        kind = V.FORMATS[ext][0]
        if kind == "stencil":
            return self.import_stencil(path)
        try:
            reader = V.VisioReader(path)
            data = reader.read()
        except V.LegacyFormatError as ex:
            self.legacy_message(path, str(ex))
            return False
        except Exception as ex:
            QMessageBox.critical(self, "Abrir", f"Não foi possível ler o arquivo do Visio:\n{ex}")
            return False
        D.register_resources(data.get("resources"))
        self._load_data(data)
        self.vba = reader.vba
        if kind == "template":
            # like Visio: a template opens as a new, untitled drawing
            self.path = None
            self.set_format(".vsdm" if V.FORMATS[ext][1] else ".vsdx", reader.report)
            self._structure_dirty = True
        else:
            self.path = path
            self.set_format(ext, reader.report)
            self.settings.setValue("lastDir", os.path.dirname(path))
            self._add_recent(path)
        self._compat_ack = False
        self._update_title()
        r = reader.report
        self.msg_label.setText(f"Importado do Visio: {r['shapes']} formas, {r['connectors']} conectores, "
                               f"{r['images']} imagens, {r['pages']} página(s).")
        if r["approx"] or r["lost"]:
            QTimer.singleShot(50, self.show_import_report)
        return True

    def show_import_report(self):
        r = self.import_report
        if not r:
            QMessageBox.information(self, "Relatório", "Não há relatório de importação para este documento.")
            return
        html = report_html(r)
        QMessageBox.information(self, "Relatório da importação do Visio", html)

    def convert_current_to_fluxa(self):
        if self.save_as(prefer=".fluxa"):
            self.set_format(".fluxa", None)

    def import_stencil_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar estêncil do Visio", self.settings.value("lastDir", ""),
                                              "Estênceis do Visio (*.vssx *.vssm);;Desenhos do Visio (*.vsdx *.vsdm *.vstx *.vstm)")
        if path:
            self.import_stencil(path)

    def import_stencil(self, path):
        from .library import import_stencil
        name, ok = QInputDialog.getText(self, "Importar estêncil", "Nome do pacote na biblioteca:",
                                        text=os.path.splitext(os.path.basename(path))[0])
        if not ok or not name.strip():
            return False
        try:
            n, notes = import_stencil(path, name.strip())
        except V.LegacyFormatError as ex:
            self.legacy_message(path, str(ex))
            return False
        except Exception as ex:
            QMessageBox.critical(self, "Estêncil", f"Não foi possível importar o estêncil:\n{ex}")
            return False
        self.library.rebuild()
        msg = f"{n} forma(s) do estêncil foram adicionadas ao pacote “{name}” da biblioteca."
        if notes:
            msg += "\n\nObservações:\n• " + "\n• ".join(notes)
        QMessageBox.information(self, "Estêncil importado", msg)
        return True

    def export_pack_as_stencil(self, pack):
        from .library import export_pack_stencil
        path, _ = QFileDialog.getSaveFileName(self, "Exportar estêncil do Visio", pack + ".vssx",
                                              "Estêncil do Visio (*.vssx)")
        if not path:
            return
        if not path.lower().endswith(".vssx"):
            path += ".vssx"
        try:
            warns = export_pack_stencil(pack, path)
        except Exception as ex:
            QMessageBox.critical(self, "Exportar estêncil", f"Falha ao exportar:\n{ex}")
            return
        QMessageBox.information(self, "Estêncil exportado", f"Estêncil salvo em:\n{path}" +
                                ("\n\n• " + "\n• ".join(warns) if warns else ""))

    def open_converter(self):
        from .converter import ConverterDialog
        ConverterDialog(self).exec()

    # ================================================================ help
    def show_help(self):
        QMessageBox.information(self, "Atalhos do Fluxa", """<h3>Atalhos</h3>
<table cellspacing=4>
<tr><td><b>Ctrl+N / O / S</b></td><td>Novo / Abrir / Salvar</td></tr>
<tr><td><b>Ctrl+Z / Ctrl+Y</b></td><td>Desfazer / Refazer</td></tr>
<tr><td><b>Ctrl+C / X / V / D</b></td><td>Copiar / Recortar / Colar / Duplicar</td></tr>
<tr><td><b>Ctrl + arrastar</b></td><td>Duplicar objetos ao arrastar</td></tr>
<tr><td><b>Shift + clique</b></td><td>Adicionar/remover da seleção</td></tr>
<tr><td><b>Setas (Shift)</b></td><td>Mover seleção 10 px (50 px)</td></tr>
<tr><td><b>Ctrl+1 / 2 / 3</b></td><td>Ponteiro / Texto / Conector</td></tr>
<tr><td><b>F2, Enter ou digitar</b></td><td>Editar texto da forma selecionada</td></tr>
<tr><td><b>Esc</b></td><td>Termina edição / limpa seleção</td></tr>
<tr><td><b>Ctrl+G / Ctrl+Shift+G</b></td><td>Agrupar / Desagrupar</td></tr>
<tr><td><b>Ctrl+Shift+F / B</b></td><td>Trazer para frente / Enviar para trás</td></tr>
<tr><td><b>Ctrl+R / Ctrl+L</b></td><td>Girar 90°</td></tr>
<tr><td><b>Ctrl+roda, Ctrl+ +/-</b></td><td>Zoom; Ctrl+0 ajusta à janela</td></tr>
<tr><td><b>Botão do meio / Espaço+arrastar</b></td><td>Mover a vista</td></tr>
<tr><td><b>Shift ao redimensionar</b></td><td>Manter proporção; Shift ao girar: passos de 15°</td></tr>
<tr><td><b>Alt ao arrastar</b></td><td>Ignorar grade e guias</td></tr>
</table>
<h3>Conectar formas</h3>
<p>Passe o mouse sobre uma forma: arraste a partir de um <b>×</b> azul até outra forma,
ou clique numa <b>seta azul</b> para criar e conectar a próxima forma automaticamente.
Solte o conector no meio da forma para colagem dinâmica (escolhe o melhor lado sozinho).
Arraste o ponto amarelo de um conector selecionado para ajustar o cotovelo.</p>
<h3>Arquivos do Visio</h3>
<p>Abre .vsdx, .vsdm, .vstx e .vstm (modelos abrem como desenho novo) e salva nesses formatos. Ao abrir um arquivo do
Visio o Fluxa entra em <b>modo de compatibilidade</b>: recursos exclusivos (classes UML inteligentes, raias e
contêineres) ficam desativados. Macros VBA são preservadas, mas não executadas. Estênceis (.vssx/.vssm) viram pacotes
da biblioteca, e qualquer pacote pode ser exportado como .vssx. Para vários arquivos use
<b>Arquivo → Converter arquivos do Visio</b>. Os formatos binários antigos (.vsd, .vdw) precisam ser salvos como
.vsdx no Visio antes.</p>
<h3>Pacotes SVG</h3>
<p>Menu <b>Biblioteca</b> → Importar SVGs. Os ícones ficam disponíveis em todas as sessões e são
gravados dentro do arquivo .fluxa, que pode ser aberto em outro computador.</p>""")

    def about(self):
        QMessageBox.about(self, "Sobre o Fluxa", "<h3>Fluxa 1.0</h3><p>Editor leve de diagramas e fluxogramas.</p>"
                          "<p>Python + Qt (PySide6).</p>")


def report_html(r):
    parts = [f"<b>{r.get('pages', 0)}</b> página(s), <b>{r.get('shapes', 0)}</b> formas, "
             f"<b>{r.get('connectors', 0)}</b> conectores, <b>{r.get('images', 0)}</b> imagens, "
             f"<b>{r.get('groups', 0)}</b> grupos."]
    if r.get("approx"):
        parts.append("<p><b>Convertido de forma aproximada:</b></p><ul>" + "".join(f"<li>{x}</li>" for x in r["approx"]) + "</ul>")
    if r.get("lost"):
        parts.append("<p><b>Não reproduzido pelo Fluxa:</b></p><ul>" + "".join(f"<li>{x}</li>" for x in r["lost"]) + "</ul>")
    if r.get("info"):
        parts.append("<p><b>Observações:</b></p><ul>" + "".join(f"<li>{x}</li>" for x in r["info"]) + "</ul>")
    if not (r.get("approx") or r.get("lost")):
        parts.append("<p>Tudo foi convertido com fidelidade.</p>")
    return "".join(parts)
