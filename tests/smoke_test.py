import sys, os, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QPointF, QPoint
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
app = QApplication(sys.argv)
app.setApplicationName("FluxaTest"); app.setOrganizationName("FluxaTest")
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa.items import ConnectorItem, ShapeItem
from fluxa import document as D
w = MainWindow(); w.resize(1366, 768); w.show(); app.processEvents()
sc = w.scene; v = w.view
def vp(pt):  # scene -> viewport point
    return v.mapFromScene(pt)
a = w.add_shape("fc_process", QPointF(100, 100))
b = w.add_shape("fc_decision", QPointF(400, 100))
assert len(sc.diagram_items()) == 2
# connect via ports drag using QTest
v.centerOn(250, 100); app.processEvents()
QTest.mouseMove(v.viewport(), vp(a.center_scene())); app.processEvents()
p1 = vp(a.port_scene(1)); p2 = vp(b.center_scene())
QTest.mouseMove(v.viewport(), p1); app.processEvents()
QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, p1)
for i in range(1, 11):
    QTest.mouseMove(v.viewport(), p1 + (p2 - p1) * i / 10); app.processEvents()
QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, p2); app.processEvents()
conns = [i for i in sc.diagram_items() if isinstance(i, ConnectorItem)]
print("connectors:", len(conns), conns and (conns[0].ends['src'][0] is a, conns[0].ends['dst'][0] is b))
assert len(conns) == 1 and conns[0].ends['dst'][0] is b
c = conns[0]
# move b by dragging
before = c._pts[-1]
pb = vp(b.center_scene())
QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, pb)
for i in range(1, 6):
    QTest.mouseMove(v.viewport(), pb + QPoint(0, 20 * i)); app.processEvents()
QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, pb + QPoint(0, 100)); app.processEvents()
print("b moved to", b.pos(), "conn end", c._pts[-1], "was", before)
assert abs(b.pos().y() - 200) < 15
sc.undo.undo(); app.processEvents(); print("after undo", b.pos()); assert abs(b.pos().y() - 100) < 1
sc.undo.redo(); app.processEvents()
# ctrl drag duplicate
sc.clearSelection()
pa = vp(a.center_scene())
n0 = len(sc.diagram_items())
QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.ControlModifier, pa)
for i in range(1, 6):
    QTest.mouseMove(v.viewport(), pa + QPoint(0, 30 * i)); app.processEvents()
QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.ControlModifier, pa + QPoint(0, 150)); app.processEvents()
print("items after ctrl-drag", len(sc.diagram_items()), "a at", a.pos())
assert len(sc.diagram_items()) == n0 + 1 and abs(a.pos().y() - 100) < 1
# copy paste
sc.clearSelection(); a.setSelected(True); b.setSelected(True)
w.copy(); w.paste(); app.processEvents()
print("after paste", len(sc.diagram_items()))
assert len(sc.diagram_items()) == n0 + 1 + 3
# typing text
sc.clearSelection(); a.setSelected(True); v.setFocus()
QTest.keyClicks(v.viewport(), "Aprovar"); app.processEvents()
QTest.keyClick(v.viewport(), Qt.Key_Escape); app.processEvents()
print("a text:", repr(a.text)); assert a.text == "Aprovar"
sc.undo.undo(); print("undo text:", repr(a.text)); sc.undo.redo()
# quick connect
n = len(sc.diagram_items())
sc.quick_connect(b, 1, 0); app.processEvents()
print("quick connect +", len(sc.diagram_items()) - n); assert len(sc.diagram_items()) - n == 2
# resize via handle
sc.clearSelection(); a.setSelected(True); app.processEvents()
h = dict(sc.handle_points(a))[(1, 1)]
ph = vp(h); w0 = a.w
QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, ph)
for i in range(1, 6):
    QTest.mouseMove(v.viewport(), ph + QPoint(8 * i, 4 * i)); app.processEvents()
QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, ph + QPoint(40, 20)); app.processEvents()
print("resized", w0, "->", a.w, a.h); assert a.w > w0 + 20
# rotate
rp = vp(sc.rot_handle(a)); cc = vp(a.center_scene())
QTest.mousePress(v.viewport(), Qt.LeftButton, Qt.NoModifier, rp)
QTest.mouseMove(v.viewport(), rp + QPoint(30, 5)); app.processEvents()
QTest.mouseMove(v.viewport(), cc + QPoint(80, 0)); app.processEvents()
QTest.mouseRelease(v.viewport(), Qt.LeftButton, Qt.NoModifier, cc + QPoint(80, 0)); app.processEvents()
print("rotation", a.rotation()); assert abs(a.rotation() - 90) < 5
# uml
u = w.add_shape("uml_class", QPointF(100, 500))
u.attr_label.start_edit(); u.attr_label.setPlainText("- a: int\n- b: int\n- c: int\n- d: int"); u.attr_label.end_edit()
print("uml h", u.h)
# container contents move
cont = w.add_shape("lane_h", QPointF(600, 800))
inner = w.add_shape("fc_process", QPointF(500, 800))
print("contained:", [i.sdef.sid for i in cont.contained_items()])
assert inner in cont.contained_items()
# rubber band select
sc.clearSelection()
# save/load
tmp = tempfile.mktemp(suffix=".fluxa")
w.path = tmp; assert w.save()
n_items = len(sc.diagram_items())
w.add_page(); w.add_shape("net_server", QPointF(0, 0)); w.save()
w.open_path(tmp); app.processEvents()
print("pages", len(w.pages), "items p1", len(w.pages[0].diagram_items()), "expected", n_items)
assert len(w.pages) == 2 and len(w.pages[0].diagram_items()) == n_items
cs = [i for i in w.pages[0].diagram_items() if isinstance(i, ConnectorItem)]
assert all(c.ends['src'][0] is not None for c in cs)
for fmt in ("png", "svg", "pdf"):
    out = tmp + "." + fmt
    D.export_scene(w.pages[0], out, fmt); print(fmt, os.path.getsize(out))
# svg pack
from fluxa.library import import_svgs
svgf = tempfile.mktemp(suffix=".svg"); open(svgf, "w").write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 20"><rect width="10" height="20" fill="red"/></svg>')
print(import_svgs("TestePack", [svgf])); w.library.rebuild()
assert "pack:TestePack/" + os.path.basename(svgf) in S.REGISTRY
w.insert_svg_files([svgf], QPointF(0, 0))
v.fit(); app.processEvents()
w._structure_dirty = False
for p in w.pages: p.undo.setClean()
print("ALL OK")
