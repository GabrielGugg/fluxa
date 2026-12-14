import sys, os, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv); app.setApplicationName("FluxaTest")
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa.commands import AddCommand
from fluxa import document as D
w = MainWindow(); sc = w.scene
def sh(sid, x, y, t=""): return sc.new_shape(sid, QPointF(x, y), text=t)
def con(a, b, ap=None, bp=None):
    c = sc.new_connector(a, ap, None, b, bp, None); sc.undo.push(AddCommand(sc, [c])); return c
a = sh("fc_process", 100, 100, "A"); b = sh("fc_process", 500, 100, "B"); m = sh("fc_process", 300, 100, "Obstáculo")
con(a, b, 1, 3)
d = sh("fc_decision", 100, 300, "D"); e = sh("fc_process", 100, 150 + 300, "E")
con(d, a, 2, None)  # bottom port of D to A above: must go around D
D.export_scene(sc, "/tmp/route.png", "png", scale=1)
# perf
w.add_page(); sc = w.scene
import random; random.seed(1)
items = [sh("fc_process", (i % 10) * 180, (i // 10) * 140, str(i)) for i in range(60)]
for i in range(80):
    con(random.choice(items), random.choice(items))
t = time.time()
for k in range(20):
    items[25].moveBy(3, 2)
print("move w/ connectors: %.1f ms/step" % ((time.time() - t) / 20 * 1000), len(items[25].connectors))
t = time.time()
for c in [i for i in sc.diagram_items() if hasattr(i, "update_path")]: c.update_path()
print("full reroute 80 conns: %.0f ms" % ((time.time() - t) * 1000))
D.export_scene(sc, "/tmp/route2.png", "png", scale=0.6)
for p in w.pages: p.undo.setClean()
w._structure_dirty=False
t = time.time(); sc.reroute_all(); print("reroute_all check: %.0f ms" % ((time.time() - t) * 1000))
