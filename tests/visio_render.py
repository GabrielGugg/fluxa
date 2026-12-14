import sys, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv); app.setApplicationName("FluxaTest")
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa import document as D
from fluxa.visio import VisioReader
w = MainWindow()
for f in sys.argv[1:]:
    r = VisioReader(f); data = r.read()
    D.register_resources(data.get("resources"))
    w._load_data(data)
    for i, pg in enumerate(w.pages):
        if pg.diagram_items():
            D.export_scene(pg, f"/tmp/vr_{os.path.basename(f)}_{i}.png", "png", scale=1)
    print(f, r.report)
for p in w.pages: p.undo.setClean()
w._structure_dirty = False
