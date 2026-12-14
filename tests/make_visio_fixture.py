"""Builds a feature-rich .vsdx/.vsdm/.vstx by hand, mimicking Visio's own XML (masters, styles,
groups, arcs, connection points, glue, images, shape data, background page, VBA)."""
import zipfile, base64, sys, os
NS = "http://schemas.microsoft.com/office/visio/2012/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
import zlib, struct
def _png(w=16, h=16):
    raw = b"".join(b"\0" + bytes((255 if (x // 4 + y // 4) % 2 else 40, 120, 200) * 1 for x in range(w) for _ in ()) +
                   b"".join(bytes((230 if (x // 4 + y // 4) % 2 else 30, 90, 200)) for x in range(w)) for y in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
PNG = _png()
def cell(n, v, f=None):
    return f'<Cell N="{n}" V="{v}"' + (f' F="{f}"' if f else "") + "/>"
def rect_geom(ix=0, nofill=0):
    return (f'<Section N="Geometry" IX="{ix}">' + cell("NoFill", nofill) + cell("NoLine", 0) +
            '<Row T="RelMoveTo" IX="1">' + cell("X", 0) + cell("Y", 0) + '</Row>'
            '<Row T="RelLineTo" IX="2">' + cell("X", 1) + cell("Y", 0) + '</Row>'
            '<Row T="RelLineTo" IX="3">' + cell("X", 1) + cell("Y", 1) + '</Row>'
            '<Row T="RelLineTo" IX="4">' + cell("X", 0) + cell("Y", 1) + '</Row>'
            '<Row T="RelLineTo" IX="5">' + cell("X", 0) + cell("Y", 0) + '</Row></Section>')
def xform(px, py, w, h, ang=0, fx=0):
    return (cell("PinX", px) + cell("PinY", py) + cell("Width", w) + cell("Height", h) + cell("LocPinX", w / 2, "Width*0.5")
            + cell("LocPinY", h / 2, "Height*0.5") + cell("Angle", ang) + cell("FlipX", fx) + cell("FlipY", 0))
def conn_points(w, h):
    s = '<Section N="Connection">'
    for i, (x, y) in enumerate(((w / 2, 0), (w, h / 2), (w / 2, h), (0, h / 2))):
        s += f'<Row IX="{i}">' + cell("X", x) + cell("Y", y) + cell("DirX", 0) + cell("DirY", 0) + cell("Type", 0) + '</Row>'
    return s + '</Section>'

master1 = (f'<MasterContents xmlns="{NS}" xmlns:r="{RNS}"><Shapes><Shape ID="5" Type="Shape" LineStyle="3" FillStyle="3" TextStyle="3">'
           + xform(0.75, 0.375, 1.5, 0.75) + cell("FillForegnd", "#5B9BD5", "THEMEVAL()") + cell("LineColor", "#41719C")
           + '<Section N="Character"><Row IX="0">' + cell("Color", "#FFFFFF") + cell("Size", "0.1388888888888889") + cell("Style", 1) + '</Row></Section>'
           + conn_points(1.5, 0.75) + rect_geom() + '<Text>Processo</Text></Shape></Shapes></MasterContents>')
# decision master: diamond
dec_geom = ('<Section N="Geometry" IX="0">' + cell("NoFill", 0) + cell("NoLine", 0)
            + '<Row T="MoveTo" IX="1">' + cell("X", 0.75, "Width*0.5") + cell("Y", 0) + '</Row>'
            + '<Row T="LineTo" IX="2">' + cell("X", 1.5) + cell("Y", 0.5) + '</Row>'
            + '<Row T="LineTo" IX="3">' + cell("X", 0.75) + cell("Y", 1) + '</Row>'
            + '<Row T="LineTo" IX="4">' + cell("X", 0) + cell("Y", 0.5) + '</Row>'
            + '<Row T="LineTo" IX="5">' + cell("X", 0.75) + cell("Y", 0) + '</Row></Section>')
master2 = (f'<MasterContents xmlns="{NS}" xmlns:r="{RNS}"><Shapes><Shape ID="5" Type="Shape" LineStyle="3" FillStyle="3" TextStyle="3">'
           + xform(0.75, 0.5, 1.5, 1) + cell("FillForegnd", "#FFC000") + conn_points(1.5, 1) + dec_geom + '<Text>Decisão</Text></Shape></Shapes></MasterContents>')
# dynamic connector master
master3 = (f'<MasterContents xmlns="{NS}" xmlns:r="{RNS}"><Shapes><Shape ID="5" Type="Shape" LineStyle="3" FillStyle="3" TextStyle="3">'
           + cell("BeginX", 0) + cell("BeginY", 0) + cell("EndX", 1) + cell("EndY", 0) + cell("EndArrow", 13)
           + cell("LineColor", "#404040") + cell("LineWeight", "0.01388888888888889") + '</Shape></Shapes></MasterContents>')

shapes = []
# 1,2: master instances (inherit geometry/colours); 2 overrides text
shapes.append('<Shape ID="1" Type="Shape" Master="1">' + cell("PinX", 1.5) + cell("PinY", 9) + '<Text>Receber <cp IX="0"/>pedido</Text></Shape>')
shapes.append('<Shape ID="2" Type="Shape" Master="2">' + cell("PinX", 4) + cell("PinY", 9) + '<Text>OK?</Text></Shape>')
# 3: plain shape with arcs, ellipse, polyline, local style, rotation 30°, flipX, shape data, hyperlink
arc_geom = ('<Section N="Geometry" IX="0">' + cell("NoFill", 0) + cell("NoLine", 0)
            + '<Row T="MoveTo" IX="1">' + cell("X", 0) + cell("Y", 0) + '</Row>'
            + '<Row T="LineTo" IX="2">' + cell("X", 1) + cell("Y", 0) + '</Row>'
            + '<Row T="ArcTo" IX="3">' + cell("X", 1) + cell("Y", 1) + cell("A", 0.3) + '</Row>'
            + '<Row T="EllipticalArcTo" IX="4">' + cell("X", 0) + cell("Y", 1) + cell("A", 0.5) + cell("B", 1.25) + cell("C", 0) + cell("D", 1) + '</Row>'
            + '<Row T="PolylineTo" IX="5">' + cell("X", 0) + cell("Y", 0) + '<Cell N="A" V="POLYLINE(0, 0, -0.1,0.7, -0.1,0.3)" F="POLYLINE(0, 0, -0.1,0.7, -0.1,0.3)"/></Row></Section>'
            + '<Section N="Geometry" IX="1">' + cell("NoFill", 0) + cell("NoLine", 0)
            + '<Row T="Ellipse" IX="1">' + cell("X", 0.5) + cell("Y", 0.5) + cell("A", 0.7) + cell("B", 0.5) + cell("C", 0.5) + cell("D", 0.65) + '</Row></Section>')
shapes.append('<Shape ID="3" Type="Shape" LineStyle="3" FillStyle="3" TextStyle="3">' + xform(1.5, 6.5, 1, 1, 0.5235987756, 1)
              + cell("FillForegnd", "4") + cell("LineWeight", "0.02083333333333333") + cell("LinePattern", 2)
              + '<Section N="Property"><Row N="Dono">' + cell("Value", "Ana") + cell("Label", "Responsável") + '</Row></Section>'
              + '<Section N="Hyperlink"><Row N="Row_1">' + cell("Address", "https://example.com") + '</Row></Section>'
              + arc_geom + '<Text>Arcos</Text></Shape>')
# 4: group with two rotated children and its own text
shapes.append('<Shape ID="4" Type="Group" LineStyle="3" FillStyle="3" TextStyle="3">' + xform(4.5, 6.5, 2, 1, 0.2617993878)
              + '<Shapes>'
              + '<Shape ID="5" Type="Shape" LineStyle="3" FillStyle="3" TextStyle="3">' + xform(0.5, 0.5, 0.8, 0.8) + cell("FillForegnd", "#C00000") + rect_geom() + '<Text>A</Text></Shape>'
              + '<Shape ID="6" Type="Shape" LineStyle="3" FillStyle="3" TextStyle="3">' + xform(1.5, 0.5, 0.8, 0.8, 0.7853981634) + cell("FillForegnd", "#00B050") + rect_geom() + '<Text>B</Text></Shape>'
              + '</Shapes></Shape>')
# 7: foreign image
shapes.append('<Shape ID="7" Type="Foreign" LineStyle="3" FillStyle="3" TextStyle="3">' + xform(6.5, 9, 0.8, 0.8)
              + cell("ImgWidth", 0.8) + cell("ImgHeight", 0.8)
              + '<ForeignData ForeignType="Bitmap" CompressionType="PNG"><Rel r:id="rId2"/></ForeignData><Text>Logo</Text></Shape>')
# 8: dynamic connector 1 -> 2 glued to connection point 2 (right side) and PinX
shapes.append('<Shape ID="8" Type="Shape" Master="3">' + cell("BeginX", 2.25) + cell("BeginY", 9) + cell("EndX", 3.25) + cell("EndY", 9)
              + cell("PinX", 2.75) + cell("PinY", 9) + cell("Width", 1) + cell("Height", 0)
              + '<Section N="Geometry" IX="0">' + cell("NoFill", 1)
              + '<Row T="MoveTo" IX="1">' + cell("X", 0) + cell("Y", 0) + '</Row><Row T="LineTo" IX="2">' + cell("X", 1) + cell("Y", 0) + '</Row></Section>'
              + '<Text>envia</Text></Shape>')
# 9: elbow connector 2 -> 3 with 3 segments (absolute local coords), hollow diamond begin
shapes.append('<Shape ID="9" Type="Shape" Master="3">' + cell("BeginX", 4) + cell("BeginY", 8.5) + cell("EndX", 2) + cell("EndY", 6.5)
              + cell("PinX", 3) + cell("PinY", 7.5) + cell("Width", -2) + cell("Height", -2) + cell("LocPinX", -1) + cell("LocPinY", -1)
              + cell("BeginArrow", 22) + cell("EndArrow", 17)
              + '<Section N="Geometry" IX="0">' + cell("NoFill", 1)
              + '<Row T="MoveTo" IX="1">' + cell("X", 0) + cell("Y", 0) + '</Row>'
              + '<Row T="LineTo" IX="2">' + cell("X", 0) + cell("Y", -1) + '</Row>'
              + '<Row T="LineTo" IX="3">' + cell("X", -2) + cell("Y", -1) + '</Row>'
              + '<Row T="LineTo" IX="4">' + cell("X", -2) + cell("Y", -2) + '</Row></Section></Shape>')
connects = ('<Connects><Connect FromSheet="8" FromCell="BeginX" FromPart="9" ToSheet="1" ToCell="Connections.X2" ToPart="101"/>'
            '<Connect FromSheet="8" FromCell="EndX" FromPart="12" ToSheet="2" ToCell="PinX" ToPart="3"/>'
            '<Connect FromSheet="9" FromCell="BeginX" FromPart="9" ToSheet="2" ToCell="Connections.X1" ToPart="100"/>'
            '<Connect FromSheet="9" FromCell="EndX" FromPart="12" ToSheet="3" ToCell="PinX" ToPart="3"/></Connects>')
page1 = f'<PageContents xmlns="{NS}" xmlns:r="{RNS}"><Shapes>' + "".join(shapes) + '</Shapes>' + connects + '</PageContents>'
page2 = (f'<PageContents xmlns="{NS}" xmlns:r="{RNS}"><Shapes><Shape ID="1" Type="Shape" Master="1">' + cell("PinX", 2) + cell("PinY", 2)
         + '<Text>Rodapé</Text></Shape></Shapes></PageContents>')
style = lambda i, name, extra="": f'<StyleSheet ID="{i}" NameU="{name}" LineStyle="0" FillStyle="0" TextStyle="0">' + extra + '</StyleSheet>'
document = (f'<VisioDocument xmlns="{NS}" xmlns:r="{RNS}"><DocumentSettings TopPage="0"/><Colors><ColorEntry IX="24" RGB="#7F7F7F"/></Colors><StyleSheets>'
            '<StyleSheet ID="0" NameU="No Style">' + cell("LineWeight", "0.01041666666666667") + cell("LineColor", 0) + cell("LinePattern", 1)
            + cell("FillForegnd", 1) + cell("FillPattern", 1) + '<Section N="Character"><Row IX="0">' + cell("Font", "Calibri") + cell("Color", 0)
            + cell("Size", "0.1666666666666667") + cell("Style", 0) + '</Row></Section><Section N="Paragraph"><Row IX="0">' + cell("HorzAlign", 1) + '</Row></Section></StyleSheet>'
            + style(3, "Normal", cell("LineColor", "#2F5597")) + '</StyleSheets></VisioDocument>')
pages = (f'<Pages xmlns="{NS}" xmlns:r="{RNS}"><Page ID="0" NameU="Fluxo" Name="Fluxo"><PageSheet>' + cell("PageWidth", 8.5) + cell("PageHeight", 11)
         + '</PageSheet><Rel r:id="rId1"/></Page><Page ID="4" NameU="Fundo" Name="Fundo" Background="1"><PageSheet>' + cell("PageWidth", 8.5) + cell("PageHeight", 11)
         + '</PageSheet><Rel r:id="rId2"/></Page></Pages>')
masters = (f'<Masters xmlns="{NS}" xmlns:r="{RNS}"><Master ID="1" NameU="Processo" Name="Processo"><Rel r:id="rId1"/></Master>'
           '<Master ID="2" NameU="Decisão" Name="Decisão"><Rel r:id="rId2"/></Master>'
           '<Master ID="3" NameU="Dynamic connector" Name="Conector dinâmico"><Rel r:id="rId3"/></Master></Masters>')
def rels(lst):
    return '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="{i}" Type="{t}" Target="{g}"/>' for i, t, g in lst) + '</Relationships>'
V = "http://schemas.microsoft.com/visio/2010/relationships/"
def build(path, main_ct, vba=False):
    with zipfile.ZipFile(path, "w") as z:
        ov = [("/visio/document.xml", main_ct), ("/visio/pages/pages.xml", "application/vnd.ms-visio.pages+xml"),
              ("/visio/pages/page1.xml", "application/vnd.ms-visio.page+xml"), ("/visio/pages/page2.xml", "application/vnd.ms-visio.page+xml"),
              ("/visio/masters/masters.xml", "application/vnd.ms-visio.masters+xml")] + [
              (f"/visio/masters/master{i}.xml", "application/vnd.ms-visio.master+xml") for i in (1, 2, 3)]
        ct = '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
        ct += "".join(f'<Override PartName="{p}" ContentType="{t}"/>' for p, t in ov) + "</Types>"
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels([("rId1", V + "document", "visio/document.xml")]))
        dr = [("rId1", V + "pages", "pages/pages.xml"), ("rId2", V + "masters", "masters/masters.xml")]
        if vba:
            dr.append(("rId3", "http://schemas.microsoft.com/office/2006/relationships/vbaProject", "vbaProject.bin"))
            z.writestr("visio/vbaProject.bin", b"\xd0\xcf\x11\xe0FAKE-VBA-PROJECT")
        z.writestr("visio/_rels/document.xml.rels", rels(dr))
        z.writestr("visio/document.xml", document)
        z.writestr("visio/pages/pages.xml", pages)
        z.writestr("visio/pages/_rels/pages.xml.rels", rels([("rId1", V + "page", "page1.xml"), ("rId2", V + "page", "page2.xml")]))
        z.writestr("visio/pages/page1.xml", page1)
        z.writestr("visio/pages/page2.xml", page2)
        z.writestr("visio/pages/_rels/page1.xml.rels", rels([("rId1", V + "master", "../masters/master1.xml"),
                                                             ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image", "../media/image1.png")]))
        z.writestr("visio/media/image1.png", PNG)
        z.writestr("visio/masters/masters.xml", masters)
        z.writestr("visio/masters/_rels/masters.xml.rels", rels([(f"rId{i}", V + "master", f"master{i}.xml") for i in (1, 2, 3)]))
        for i, m in ((1, master1), (2, master2), (3, master3)):
            z.writestr(f"visio/masters/master{i}.xml", m)
out = sys.argv[1] if len(sys.argv) > 1 else "tests/visio_samples"
os.makedirs(out, exist_ok=True)
build(os.path.join(out, "recursos.vsdx"), "application/vnd.ms-visio.drawing.main+xml")
_p1 = page1
page1 = page1.replace(xform(1.5, 6.5, 1, 1, 0.5235987756, 1), xform(1.5, 6.5, 1, 1, 0, 0))
build(os.path.join(out, "arcos_simples.vsdx"), "application/vnd.ms-visio.drawing.main+xml")
page1 = _p1.replace(xform(1.5, 6.5, 1, 1, 0.5235987756, 1), xform(1.5, 6.5, 1, 1, 0, 1))
build(os.path.join(out, "arcos_flip.vsdx"), "application/vnd.ms-visio.drawing.main+xml")
page1 = _p1.replace(xform(1.5, 6.5, 1, 1, 0.5235987756, 1), xform(1.5, 6.5, 1, 1, 0.5235987756, 0))
build(os.path.join(out, "arcos_rot.vsdx"), "application/vnd.ms-visio.drawing.main+xml")
page1 = _p1
build(os.path.join(out, "macros.vsdm"), "application/vnd.ms-visio.drawing.macroEnabled.main+xml", vba=True)
build(os.path.join(out, "modelo.vstx"), "application/vnd.ms-visio.template.main+xml")
build(os.path.join(out, "estencil.vssx"), "application/vnd.ms-visio.stencil.main+xml")
open(os.path.join(out, "antigo.vsd"), "wb").write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 512)
open(os.path.join(out, "web.vdw"), "wb").write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 512)
print("ok")
