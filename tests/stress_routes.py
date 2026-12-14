import sys, os, random
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtWidgets import QApplication; app=QApplication(sys.argv); app.setApplicationName('FluxaTest')
from fluxa import shapes as S; S.build_builtin()
from fluxa.window import MainWindow
from fluxa.commands import AddCommand
from fluxa.items import ConnectorItem
w=MainWindow()
random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else 1)
tot=bad=0; fails=[]
for trial in range(40):
    sc=w.scene
    for it in sc.diagram_items(): sc.removeItem(it)
    shapes=[]
    for k in range(7):
        sid=random.choice(['uml_class','fc_process','fc_decision','net_server','net_switch'])
        for _ in range(30):
            p=QPointF(random.randrange(0,900,10), random.randrange(0,600,10))
            s=sc.new_shape(sid,p); r=s.sceneBoundingRect().adjusted(-25,-25,25,25)
            if any(r.intersects(o.sceneBoundingRect()) for o in shapes): sc.removeItem(s); continue
            shapes.append(s); break
    for k in range(8):
        a,b=random.sample(shapes,2)
        sp=random.choice([None, random.randrange(len(a.ports()))]); dp=random.choice([None, random.randrange(len(b.ports()))])
        c=sc.new_connector(a,sp,None,b,dp,None,style=dict(S.PRESET_MAP['default'])); sc.undo.push(AddCommand(sc,[c]))
        r=QRectF(min(q.x() for q in c._pts),min(q.y() for q in c._pts),max(q.x() for q in c._pts)-min(q.x() for q in c._pts)+1,max(q.y() for q in c._pts)-min(q.y() for q in c._pts)+1)
        h=c._hits(c._pts,c._obstacles(r),a,b); tot+=1
        if h:
            bad+=1; fails.append((trial,a.sdef.sid,sp,b.sdef.sid,dp,h))
    sc.undo.clear()
print('connectors',tot,'with hits',bad)
for f in fails[:8]: print(f)
w._structure_dirty=False
