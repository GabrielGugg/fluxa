"""Application entry point."""
import os
import sys
import traceback

from PySide6.QtCore import Qt, QStandardPaths, QTranslator, QLibraryInfo, QLocale
from PySide6.QtGui import QPalette, QColor, QFont
from PySide6.QtWidgets import QApplication, QMessageBox, QStyleFactory

from . import shapes as S

STYLE = """
QMainWindow, QDockWidget { background: #F8FAFC; }
QToolBar { background: #FFFFFF; border: none; border-bottom: 1px solid #E2E8F0; spacing: 2px; padding: 3px 6px; }
QToolBar QToolButton { border: 1px solid transparent; border-radius: 6px; padding: 3px; }
QToolBar QToolButton:hover { background: #EFF6FF; border-color: #DBEAFE; }
QToolBar QToolButton:checked { background: #DBEAFE; border-color: #93C5FD; }
QToolBar QToolButton:disabled { opacity: 0.4; }
QToolBar::separator { width: 1px; background: #E2E8F0; margin: 4px 5px; }
QDockWidget::title { background: #F1F5F9; padding: 6px 8px; font-weight: 600; color: #334155; border-bottom: 1px solid #E2E8F0; }
QToolButton#sectionHeader { border: none; background: #F1F5F9; padding: 6px 4px; font-weight: 600; color: #1E293B; text-align: left; border-radius: 4px; }
QToolButton#sectionHeader:hover { background: #E2E8F0; }
QListWidget { background: transparent; outline: none; }
QListWidget::item { border-radius: 6px; color: #334155; padding: 2px; }
QListWidget::item:hover { background: #EFF6FF; }
QListWidget::item:selected { background: #DBEAFE; color: #1E3A8A; }
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QFontComboBox { border: 1px solid #CBD5E1; border-radius: 5px; padding: 3px 6px; background: white; min-height: 20px; }
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color: #3B82F6; }
QComboBox { combobox-popup: 0; }
QComboBox QAbstractItemView { border: 1px solid #CBD5E1; background: white; selection-background-color: #DBEAFE; selection-color: #1E3A8A; outline: none; }
QFrame#propSection { border-bottom: 1px solid #E2E8F0; background: #FFFFFF; }
QLabel#propTitle { font-weight: 700; color: #475569; text-transform: uppercase; font-size: 8pt; letter-spacing: 1px; }
QLabel#propHeader { padding: 10px; background: #F8FAFC; border-bottom: 1px solid #E2E8F0; color: #0F172A; }
QLabel#hint { color: #64748B; }
QWidget#compatBanner { background: #FEF3C7; border-bottom: 1px solid #F59E0B; }
QWidget#compatBanner QLabel { color: #78350F; }
QWidget#compatBanner QToolButton { border: 1px solid #D97706; border-radius: 5px; padding: 3px 8px; background: #FFFBEB; color: #78350F; }
QWidget#pageBar { background: #F1F5F9; border-top: 1px solid #E2E8F0; }
QTabBar::tab { padding: 5px 14px; border: none; color: #475569; background: transparent; }
QTabBar::tab:selected { background: #FFFFFF; color: #1E3A8A; font-weight: 600; border-bottom: 2px solid #2563EB; }
QTabBar::tab:hover:!selected { background: #E2E8F0; }
QStatusBar { background: #F8FAFC; border-top: 1px solid #E2E8F0; color: #475569; }
QStatusBar QLabel { padding: 0 8px; }
QMenu { background: white; border: 1px solid #CBD5E1; padding: 4px; }
QMenu::item { padding: 5px 24px 5px 24px; border-radius: 4px; }
QMenu::item:selected { background: #DBEAFE; color: #1E3A8A; }
QMenu::separator { height: 1px; background: #E2E8F0; margin: 4px 6px; }
QPushButton { border: 1px solid #CBD5E1; border-radius: 5px; padding: 4px 10px; background: white; }
QPushButton:hover { background: #EFF6FF; }
QScrollArea { background: transparent; }
"""


def _log_path():
    d = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "erros.log")


def install_excepthook():
    shown = {"n": 0}

    def hook(et, ev, tb):
        txt = "".join(traceback.format_exception(et, ev, tb))
        try:
            with open(_log_path(), "a", encoding="utf-8") as f:
                f.write(txt + "\n")
        except Exception:
            pass
        sys.stderr.write(txt)
        if shown["n"] < 3 and QApplication.instance() is not None:
            shown["n"] += 1
            QMessageBox.warning(None, "Fluxa", "Ocorreu um erro inesperado, mas o aplicativo continua funcionando.\n"
                                "Recomenda-se salvar o trabalho.\n\n" + str(ev))
    sys.excepthook = hook


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Fluxa.Diagramas.1")
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Fluxa")
    app.setOrganizationName("Fluxa")
    app.setApplicationDisplayName("Fluxa")
    tr = QTranslator(app)
    if tr.load(QLocale("pt_BR"), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(tr)
    app.setStyle(QStyleFactory.create("Fusion"))
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor("#F8FAFC"))
    pal.setColor(QPalette.Base, QColor("#FFFFFF"))
    pal.setColor(QPalette.Highlight, QColor("#2563EB"))
    pal.setColor(QPalette.Button, QColor("#FFFFFF"))
    pal.setColor(QPalette.Text, QColor("#0F172A"))
    pal.setColor(QPalette.WindowText, QColor("#0F172A"))
    pal.setColor(QPalette.ButtonText, QColor("#0F172A"))
    app.setPalette(pal)
    if sys.platform == "win32":
        app.setFont(QFont("Segoe UI", 9))
    app.setStyleSheet(STYLE)
    install_excepthook()
    S.build_builtin()
    from .window import MainWindow
    w = MainWindow()
    if "--geometry-full" in sys.argv:
        scr = app.primaryScreen().availableGeometry()
        w.setGeometry(scr)
    w.show()
    if sys.platform == "win32" or not w.settings.value("geometry"):
        if not w.settings.value("geometry"):
            w.showMaximized()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args and os.path.exists(args[0]):
        w.open_path(args[0])
        from PySide6.QtCore import QTimer
        QTimer.singleShot(400, w.view.fit)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
