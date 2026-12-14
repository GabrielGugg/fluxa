import sys, os, shutil, tempfile, zipfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox, QInputDialog
app = QApplication(sys.argv); app.setApplicationName("FluxaVisioTest"); app.setOrganizationName("FluxaVisioTest")
# non-interactive dialogs
msgs = []
QMessageBox.warning = staticmethod(lambda *a, **k: msgs.append(("warn", a[1], a[2])) or QMessageBox.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: msgs.append(("info", a[1], a[2])) or QMessageBox.Ok)
QMessageBox.critical = staticmethod(lambda *a, **k: msgs.append(("crit", a[1], a[2])) or QMessageBox.Ok)
QInputDialog.getText = staticmethod(lambda *a, **k: ("Pacote Teste", True))
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa import visio as V
from fluxa.items import ShapeItem
from PySide6.QtCore import Qt, QPointF
d = "tests/visio_samples"
w = MainWindow(); w.show(); app.processEvents()
tmp = tempfile.mkdtemp()
# 1 open vsdx -> compat mode
ok = w.open_path(os.path.join(d, "recursos.vsdx")); app.processEvents()
print("open vsdx", ok, w.doc_format, w.banner.isVisible(), "[Modo" in w.windowTitle(), len(w.pages))
# smart shapes blocked
n0 = len(w.scene.diagram_items()); w.add_shape("uml_class", QPointF(0, 0)); w.add_shape("lane_h", QPointF(0, 0))
print("smart blocked:", len(w.scene.diagram_items()) == n0)
dis = []
for sec in w.library.sections:
    for i in range(sec.list.count()):
        it = sec.list.item(i)
        if not (it.flags() & Qt.ItemIsEnabled): dis.append(it.text())
print("disabled in library:", dis)
w.add_shape("fc_process", QPointF(50, 50)); print("normal shape ok:", len(w.scene.diagram_items()) == n0 + 1)
# 2 save back as vsdx (confirm dialog auto -> visio)
w.confirm_compat_save = lambda: "visio"
out = os.path.join(tmp, "recursos.vsdx"); w.path = out
print("save vsdx:", w.save(), os.path.exists(out), zipfile.is_zipfile(out))
r = V.VisioReader(out); dd = r.read(); print("reopen counts", r.report["shapes"], r.report["connectors"], r.report["images"], "data kept:",
      any(i.get("data") for p in dd["pages"] for i in p["items"]))
# 3 vsdm keeps VBA
w.open_path(os.path.join(d, "macros.vsdm")); print("vsdm vba:", w.vba is not None, w.doc_format)
out2 = os.path.join(tmp, "m.vsdm"); w.path = out2; w.save()
print("vba preserved:", "visio/vbaProject.bin" in zipfile.ZipFile(out2).namelist(),
      zipfile.ZipFile(out2).read("visio/vbaProject.bin") == zipfile.ZipFile(os.path.join(d, "macros.vsdm")).read("visio/vbaProject.bin"))
out3 = os.path.join(tmp, "m.vsdx"); w._write(out3); print("vsdx drops vba:", "visio/vbaProject.bin" not in zipfile.ZipFile(out3).namelist())
out4 = os.path.join(tmp, "m.fluxa"); w._write(out4); w.open_path(out4); print("fluxa keeps vba:", w.vba is not None, w.doc_format)
# 4 template -> untitled
w.open_path(os.path.join(d, "modelo.vstx")); print("template:", w.path, w.doc_format)
# 5 stencil -> pack
msgs.clear(); w.open_path(os.path.join(d, "estencil.vssx")); app.processEvents()
pk = [sid for sid, sd in S.REGISTRY.items() if sd.category == "pack:Pacote Teste"]
print("stencil pack shapes:", len(pk), [S.REGISTRY[s].name for s in pk], msgs[-1][1] if msgs else "")
# 6 legacy
msgs.clear(); w.open_path(os.path.join(d, "antigo.vsd")); print("legacy msg:", msgs and msgs[-1][1])
# 7 pack -> vssx -> pack
from fluxa.library import export_pack_stencil, import_stencil
vs = os.path.join(tmp, "pack.vssx"); print("export pack warn:", export_pack_stencil("Pacote Teste", vs))
print("reimport stencil:", import_stencil(vs, "Reimportado"))
# 8 converter
from fluxa.converter import convert_file
for f in sorted(os.listdir(d)):
    r = convert_file(os.path.join(d, f), tmp, True)
    print("convert", f, "->", r["status"], r.get("shapes"), r.get("connectors"))
# 9 fluxa -> vsdx -> converter
w.new_document(ask=False); w._compat_ack = True
print("ALL DONE")
for p in w.pages: p.undo.setClean()
w._structure_dirty = False
shutil.rmtree(tmp)
