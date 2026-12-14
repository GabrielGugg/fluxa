# PyInstaller spec — build with:  pyinstaller Fluxa.spec
# Produces dist/Fluxa/Fluxa.exe (one-folder build: starts faster than one-file on older PCs)
import os
block_cipher = None
EXCLUDES = [
    "tkinter", "unittest", "pydoc", "doctest", "xmlrpc", "sqlite3",
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtConcurrent", "PySide6.QtDBus",
    "PySide6.QtXml", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtUiTools", "PySide6.QtMultimedia",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSvgWidgets",
]
a = Analysis(["run_fluxa.py"], pathex=["."], binaries=[], datas=[], hiddenimports=["PySide6.QtSvg"],
             hookspath=[], runtime_hooks=[], excludes=EXCLUDES, cipher=block_cipher, noarchive=False)
# drop heavy Qt DLLs that a widgets-only app never loads
DROP = ("Qt6Quick", "Qt6Qml", "Qt6Network", "Qt6OpenGL", "Qt6Pdf", "Qt6VirtualKeyboard", "opengl32sw", "Qt6Designer")
a.binaries = [b for b in a.binaries if not any(d.lower() in os.path.basename(b[0]).lower() for d in DROP)]
a.datas = [d for d in a.datas if not (("translations" in d[0].replace("\\", "/")) and not os.path.basename(d[0]).startswith(("qtbase_pt", "qt_pt")))]
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Fluxa", debug=False, strip=False, upx=False,
          console=False, icon="assets/fluxa.ico")
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="Fluxa")
