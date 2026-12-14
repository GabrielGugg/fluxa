import sys, os, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv); app.setApplicationName("FluxaTest")
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa import document as D
w = MainWindow()
for f in sys.argv[1:]:
    t = time.time(); w.open_path(f); app.processEvents()
    for i, pg in enumerate(w.pages):
        D.export_scene(pg, f"/tmp/re_{os.path.basename(f)}_{i}.png", "png", scale=1)
    print(f, len(w.pages[0].diagram_items()), f"{time.time()-t:.2f}s")
for p in w.pages: p.undo.setClean()
w._structure_dirty=False
