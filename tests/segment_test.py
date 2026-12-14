import sys, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QPointF, QPoint
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
app = QApplication(sys.argv); app.setApplicationName("FluxaTest")
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa.commands import AddCommand
from fluxa import document as D
w = MainWindow(); w.resize(1366, 768); w.show(); app.processEvents()
sc = w.scene; v = w.view
a = sc.new_shape("fc_process", QPointF(100, 100)); b = sc.new_shape("fc_process", QPointF(400, 300))
c = sc.new_connector(a, 1, None, b, 3, None); sc.undo.push(AddCommand(sc, [c]))
v.centerOn(250, 200); app.processEvents()
print("route", [(round(p.x()), round(p.y())) for p in c._pts])
sc.clearSelection(); c.setSelected(True); app.processEvents()
segs, full = c.drag_segments(); print("segs", [(k, (round(x.x()),round(x.y())), (round(y.x()),round(y.y()))) for k, x, y in segs])
k, x, y = segs[len(segs)//2]
m = (x + y) / 2; pm = v.mapFromScene(m)
QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, pm)
for i in range(1, 6): QTest.mouseMove(v.viewport(), pm + QPoint(10 * i, 10 * i)); app.processEvents()
QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, pm + QPoint(50, 50)); app.processEvents()
print("after drag", [(round(p.x()), round(p.y())) for p in c._pts], "manual", c.manual is not None)
r1 = [(round(p.x()), round(p.y())) for p in c._pts]
sc.change_items([b], lambda i: i.moveBy(40, 60), "mv"); print("after move b", [(round(p.x()), round(p.y())) for p in c._pts])
sc.undo.undo(); sc.undo.undo(); print("after 2 undos", [(round(p.x()), round(p.y())) for p in c._pts], c.manual)
sc.undo.redo(); D.save_document("/tmp/seg.fluxa", w.pages); w.open_path("/tmp/seg.fluxa")
cc = [i for i in w.scene.diagram_items() if hasattr(i, "manual")][0]
print("reopen", [(round(p.x()), round(p.y())) for p in cc._pts], "same", [(round(p.x()), round(p.y())) for p in cc._pts] == r1)
w._structure_dirty = False
for p in w.pages: p.undo.setClean()
