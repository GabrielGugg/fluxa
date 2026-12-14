import sys, os, zipfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from xml.etree import ElementTree as ET
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv); app.setApplicationName("FluxaTest")
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa import document as D
from fluxa.visio import write_visio, VisioReader
w = MainWindow()
src = sys.argv[1] if len(sys.argv) > 1 else "exemplos/3-uml-restaurante.fluxa"
w.open_path(src)
out = "/tmp/rt_" + os.path.splitext(os.path.basename(src))[0] + ".vsdx"
warn = write_visio(out, w.pages)
print("warnings:", warn)
z = zipfile.ZipFile(out)
for n in z.namelist():
    if n.endswith(".xml") or n.endswith(".rels"):
        ET.fromstring(z.read(n))
print("parts ok:", len(z.namelist()))
for i, pg in enumerate(w.pages):
    D.export_scene(pg, f"/tmp/rt_orig_{i}.png", "png", scale=1)
r = VisioReader(out); data = r.read()
print("reimport:", r.report)
D.register_resources(data["resources"])
w._load_data(data)
for i, pg in enumerate(w.pages):
    D.export_scene(pg, f"/tmp/rt_back_{i}.png", "png", scale=1)
for p in w.pages: p.undo.setClean()
w._structure_dirty = False
