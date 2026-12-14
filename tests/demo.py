"""Builds a sample diagram via the scene API and exports it (visual check)."""
import sys, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv); app.setApplicationName("FluxaTest")
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa.commands import AddCommand
from fluxa import document as D
w = MainWindow(); w.resize(1366, 768); w.show(); sc = w.scene
def sh(sid, x, y, t=None):
    it = sc.new_shape(sid, QPointF(x, y), text=t); return it
def con(a, b, txt="", style=None):
    c = sc.new_connector(a, None, None, b, None, None, style=dict(sc.conn_style, **(style or {})))
    c.text = txt; sc.undo.push(AddCommand(sc, [c])); return c
l1 = sh("lane_h", 450, 100, "Vendas"); l2 = sh("lane_h", 450, 260, "Financeiro")
s = sh("fc_terminator", 220, 100, "Início"); p = sh("fc_process", 400, 100, "Receber pedido")
d = sh("fc_decision", 400, 260, "Crédito OK?"); e = sh("fc_process", 620, 260, "Faturar"); f = sh("fc_document", 620, 100, "Nota fiscal")
con(s, p); con(p, d); con(d, e, "Sim"); con(e, f); x = con(d, s, "Não")
sc.clearSelection(); d.setSelected(True); sc.hover = p
w.page2 = w.add_page("UML"); sc = w.scene
a = sh("uml_class", 200, 100, "Pessoa"); b = sh("uml_class", 100, 330, "Cliente"); c = sh("uml_interface", 420, 330)
con(b, a, style=S.PRESET_MAP["inherit"]); k = con(b, c, style=S.PRESET_MAP["realize"])
m = con(a, c, style=S.PRESET_MAP["comp"]); m.start_text = "1"; m.end_text = "0..*"; m.update_path()
w.add_page("Rede"); sc = w.scene
z = sh("zone", 300, 200, "LAN 192.168.0.0/24")
r = sh("net_router", 300, 60, "Roteador"); sw = sh("net_switch", 300, 180); pc = sh("net_pc", 200, 280); sv = sh("net_server", 400, 280)
fw = sh("net_firewall", 300, -60); cl = sh("net_cloud", 300, -170, "Internet")
for a1, b1 in ((cl, fw), (fw, r), (r, sw), (sw, pc), (sw, sv)): con(a1, b1, style=S.PRESET_MAP["line"])
for i, pg in enumerate(w.pages):
    D.export_scene(pg, f"/tmp/demo{i}.png", "png", scale=1)
w.tabs.setCurrentIndex(0); w.view.fit(); app.processEvents()
w.grab().save("/tmp/demo_win.png")
D.save_document("/tmp/demo.fluxa", w.pages)
for p_ in w.pages: p_.undo.setClean()
w._structure_dirty = False
print("done")
