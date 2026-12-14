import sys, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication; app=QApplication(sys.argv); app.setApplicationName('FluxaTest')
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa.items import ConnectorItem
w=MainWindow()
for f in sys.argv[1:]:
    w.open_path(f); sc=w.scene; n=0
    for c in sc.diagram_items():
        if isinstance(c,ConnectorItem) and c.style.get('routing','orthogonal')=='orthogonal':
            r=QRectF(); import fluxa.items
            r=QRectF(min(p.x() for p in c._pts),min(p.y() for p in c._pts),max(p.x() for p in c._pts)-min(p.x() for p in c._pts)+1,max(p.y() for p in c._pts)-min(p.y() for p in c._pts)+1)
            h=c._hits(c._pts,c._obstacles(r),c.ends['src'][0],c.ends['dst'][0])
            if h:
                n+=1; print('  HIT', getattr(c.ends['src'][0],'text','')[:15], c.ends['src'][1], '->', getattr(c.ends['dst'][0],'text','')[:15], c.ends['dst'][1], [(round(p.x()),round(p.y())) for p in c._pts])
    print(os.path.basename(f), 'connectors with hits:', n)
w._structure_dirty=False
for p in w.pages: p.undo.setClean()
