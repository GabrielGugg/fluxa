"""Microsoft Visio file support.

Reads .vsdx/.vsdm/.vstx/.vstm (drawings and templates) and .vssx/.vssm (stencils);
writes .vsdx/.vsdm/.vstx/.vstm and .vssx.  Legacy binary formats (.vsd/.vdw/.vss/.vst)
are detected and reported as unsupported.

Visio units are inches with the y axis pointing up; Fluxa uses 96 units per inch with y down.
"""
import base64
import math
import os
import posixpath
import re
import uuid
import zipfile
from xml.etree import ElementTree as ET


def escape(s, entities=None):
    s = str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for k, v in (entities or {}).items():
        s = s.replace(k, v)
    return s

NS = "http://schemas.microsoft.com/office/visio/2012/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PNS = "http://schemas.openxmlformats.org/package/2006/relationships"
CTNS = "http://schemas.openxmlformats.org/package/2006/content-types"
R_DOC = "http://schemas.microsoft.com/visio/2010/relationships/document"
R_PAGES = "http://schemas.microsoft.com/visio/2010/relationships/pages"
R_PAGE = "http://schemas.microsoft.com/visio/2010/relationships/page"
R_MASTERS = "http://schemas.microsoft.com/visio/2010/relationships/masters"
R_MASTER = "http://schemas.microsoft.com/visio/2010/relationships/master"
R_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
R_VBA = "http://schemas.microsoft.com/office/2006/relationships/vbaProject"
PX = 96.0

# extension -> (kind, macro, main content type)
FORMATS = {
    ".vsdx": ("drawing", False, "application/vnd.ms-visio.drawing.main+xml"),
    ".vsdm": ("drawing", True, "application/vnd.ms-visio.drawing.macroEnabled.main+xml"),
    ".vstx": ("template", False, "application/vnd.ms-visio.template.main+xml"),
    ".vstm": ("template", True, "application/vnd.ms-visio.template.macroEnabled.main+xml"),
    ".vssx": ("stencil", False, "application/vnd.ms-visio.stencil.main+xml"),
    ".vssm": ("stencil", True, "application/vnd.ms-visio.stencil.macroEnabled.main+xml"),
}
LEGACY = {".vsd": "Desenho Visio 2003–2010 (binário)", ".vdw": "Desenho Web do Visio (binário)",
          ".vss": "Estêncil Visio 2003–2010 (binário)", ".vst": "Modelo Visio 2003–2010 (binário)",
          ".vdx": "Desenho XML do Visio 2003–2010"}
VISIO_EXTS = tuple(FORMATS) + tuple(LEGACY)

PALETTE = ["#000000", "#FFFFFF", "#FF0000", "#00FF00", "#0000FF", "#FFFF00", "#FF00FF", "#00FFFF",
           "#800000", "#008000", "#000080", "#808000", "#800080", "#008080", "#C0C0C0", "#E6E6E6",
           "#CDCDCD", "#B3B3B3", "#9A9A9A", "#808080", "#666666", "#4D4D4D", "#333333", "#1A1A1A"]

LINE_CELLS = {"LineWeight", "LineColor", "LinePattern", "BeginArrow", "EndArrow", "BeginArrowSize",
              "EndArrowSize", "Rounding", "LineCap", "LineColorTrans"}
FILL_CELLS = {"FillForegnd", "FillBkgnd", "FillPattern", "FillForegndTrans", "ShdwPattern", "ShapeShdwShow"}


class LegacyFormatError(Exception):
    pass


def q(tag):
    return "{%s}%s" % (NS, tag)


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


# =================================================================== sheet model
class Row:
    __slots__ = ("t", "cells", "deleted")

    def __init__(self, t=None):
        self.t = t
        self.cells = {}
        self.deleted = False


class Section:
    __slots__ = ("cells", "rows", "deleted")

    def __init__(self):
        self.cells = {}
        self.rows = {}
        self.deleted = False


class Sheet:
    def __init__(self, el=None):
        self.attrs = dict(el.attrib) if el is not None else {}
        self.cells = {}
        self.sections = {}
        self.text = None
        self.text_el = None
        self.children = []
        self.foreign = None
        self.parent = None
        if el is not None:
            self._parse(el)

    def _parse(self, el):
        for ch in el:
            tag = ch.tag.split("}")[-1]
            if tag == "Cell":
                self.cells[ch.get("N")] = (ch.get("V"), ch.get("F"), ch.get("U"))
            elif tag == "Section":
                key = (ch.get("N"), ch.get("IX"))
                sec = Section()
                sec.deleted = ch.get("Del") == "1"
                for r in ch:
                    rt = r.tag.split("}")[-1]
                    if rt == "Cell":
                        sec.cells[r.get("N")] = (r.get("V"), r.get("F"), r.get("U"))
                    elif rt == "Row":
                        row = Row(r.get("T"))
                        row.deleted = r.get("Del") == "1"
                        for c in r:
                            if c.tag.split("}")[-1] == "Cell":
                                row.cells[c.get("N")] = (c.get("V"), c.get("F"), c.get("U"))
                        rk = r.get("IX") if r.get("IX") is not None else r.get("N")
                        sec.rows[rk] = row
                self.sections[key] = sec
            elif tag == "Text":
                self.text_el = ch
                self.text = "".join(ch.itertext())
            elif tag == "Shapes":
                for s in ch:
                    if s.tag.split("}")[-1] == "Shape":
                        sh = Sheet(s)
                        sh.parent = self
                        self.children.append(sh)
            elif tag == "ForeignData":
                rel = None
                for r in ch:
                    if r.tag.split("}")[-1] == "Rel":
                        rel = r.get("{%s}id" % RNS)
                self.foreign = {"type": ch.get("ForeignType"), "comp": ch.get("CompressionType"), "rel": rel,
                                "inline": (ch.text or "").strip()}

    @property
    def id(self):
        return self.attrs.get("ID")


# =================================================================== reader
class VisioReader:
    def __init__(self, path):
        self.path = path
        ext = os.path.splitext(path)[1].lower()
        if ext in LEGACY:
            raise LegacyFormatError(LEGACY[ext])
        self.ext = ext
        try:
            self.zip = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise LegacyFormatError("arquivo binário antigo ou corrompido (não é um pacote .vsdx)")
        self.names = set(self.zip.namelist())
        self.report = {"pages": 0, "shapes": 0, "connectors": 0, "images": 0, "groups": 0,
                       "approx": [], "lost": [], "info": []}
        self._approx = {}
        self._lost = {}
        self.vba = None
        self.styles = {}
        self.colors = {}
        self.masters = {}     # master id -> {"name":..., "shapes": {id: Sheet}, "top": [Sheet]}
        self._load()

    # ---- package helpers
    def _xml(self, name):
        return ET.fromstring(self.zip.read(name))

    def _rels(self, part):
        d, b = posixpath.split(part)
        rp = posixpath.join(d, "_rels", b + ".rels")
        out = {}
        if rp in self.names:
            for r in self._xml(rp):
                tgt = r.get("Target")
                if r.get("TargetMode") == "External":
                    continue
                full = posixpath.normpath(posixpath.join(d, tgt)) if not tgt.startswith("/") else tgt.lstrip("/")
                out[r.get("Id")] = (r.get("Type"), full)
        return out

    def _first(self, rels, typ):
        for rid, (t, tgt) in rels.items():
            if t == typ:
                return tgt
        return None

    def approx(self, key, msg):
        self._approx[key] = msg

    def lost(self, key, msg):
        self._lost[key] = msg

    def _load(self):
        root = self._rels("")
        root_rels = {}
        if "_rels/.rels" in self.names:
            for r in self._xml("_rels/.rels"):
                root_rels[r.get("Id")] = (r.get("Type"), r.get("Target").lstrip("/"))
        self.doc_part = self._first(root_rels, R_DOC) or "visio/document.xml"
        if self.doc_part not in self.names:
            raise ValueError("Pacote Visio inválido: documento principal não encontrado.")
        self.doc_rels = self._rels(self.doc_part)
        doc = self._xml(self.doc_part)
        for el in doc:
            tag = el.tag.split("}")[-1]
            if tag == "Colors":
                for c in el:
                    self.colors[int(c.get("IX", "0"))] = c.get("RGB")
            elif tag == "StyleSheets":
                for s in el:
                    self.styles[s.get("ID")] = Sheet(s)
        vba = self._first(self.doc_rels, R_VBA)
        if vba and vba in self.names:
            self.vba = self.zip.read(vba)
        for t, tgt in self.doc_rels.values():
            if "theme" in t:
                self.report["info"].append("Tema do Visio aplicado (cores resolvidas para os valores atuais).")
            if t.endswith("/comments"):
                self.lost("comments", "Comentários do Visio")
            if t.endswith("/recordsets") or "dataconnections" in t.lower():
                self.lost("data", "Conexões de dados externas (recordsets)")
        mp = self._first(self.doc_rels, R_MASTERS)
        if mp and mp in self.names:
            self._load_masters(mp)

    def _load_masters(self, mp):
        rels = self._rels(mp)
        for m in self._xml(mp):
            if m.tag.split("}")[-1] != "Master":
                continue
            rel = None
            for ch in m:
                if ch.tag.split("}")[-1] == "Rel":
                    rel = ch.get("{%s}id" % RNS)
            info = {"name": m.get("NameU") or m.get("Name") or "Mestre", "shapes": {}, "top": [],
                    "hidden": m.get("Hidden") == "1", "part": None}
            if rel and rel in rels:
                part = rels[rel][1]
                info["part"] = part
                if part in self.names:
                    mc = self._xml(part)
                    for el in mc:
                        if el.tag.split("}")[-1] == "Shapes":
                            for s in el:
                                sh = Sheet(s)
                                info["top"].append(sh)
                    stack = list(info["top"])
                    while stack:
                        s = stack.pop()
                        info["shapes"][s.id] = s
                        stack.extend(s.children)
            self.masters[m.get("ID")] = info

    # ---- inheritance
    def master_of(self, sh, inst_master=None):
        """Master shape that `sh` inherits from (or None)."""
        mid = sh.attrs.get("Master") or inst_master
        if mid is None or mid not in self.masters:
            return None
        m = self.masters[mid]
        ms = sh.attrs.get("MasterShape")
        if ms is not None:
            return m["shapes"].get(ms)
        if sh.attrs.get("Master") and m["top"]:
            return m["top"][0]
        return None

    def cell(self, sh, name, inst_master=None, default=None):
        c = self._cell(sh, name, inst_master, 0)
        if c is None:
            return default
        return c

    def _cell(self, sh, name, inst_master, depth):
        if sh is None or depth > 12:
            return None
        if name in sh.cells:
            v = sh.cells[name][0]
            if v is not None and v != "Themed":
                return v
        ms = self.master_of(sh, inst_master)
        if ms is not None:
            v = self._cell(ms, name, None, depth + 1)
            if v is not None:
                return v
        cat = "LineStyle" if name in LINE_CELLS else "FillStyle" if name in FILL_CELLS else "TextStyle"
        sid = sh.attrs.get(cat)
        if sid is None and ms is not None:
            sid = ms.attrs.get(cat)
        seen = 0
        while sid is not None and sid in self.styles and seen < 12:
            st = self.styles[sid]
            if name in st.cells and st.cells[name][0] not in (None, "Themed"):
                return st.cells[name][0]
            sid = st.attrs.get(cat)
            seen += 1
        return None

    def num(self, sh, name, inst_master=None, default=0.0):
        return _f(self.cell(sh, name, inst_master), default)

    def sections(self, sh, name, inst_master=None):
        """Merged sections (master + local) of a given name, ordered by IX."""
        chain = []
        s = sh
        im = inst_master
        depth = 0
        while s is not None and depth < 12:
            chain.append(s)
            s = self.master_of(s, im)
            im = None
            depth += 1
        merged = {}
        for s in reversed(chain):
            for (n, ix), sec in s.sections.items():
                if n != name:
                    continue
                if sec.deleted:
                    merged.pop(ix, None)
                    continue
                cur = merged.setdefault(ix, Section())
                cur.cells.update(sec.cells)
                for rk, row in sec.rows.items():
                    if row.deleted:
                        cur.rows.pop(rk, None)
                        continue
                    r = cur.rows.setdefault(rk, Row(row.t))
                    if row.t:
                        r.t = row.t
                    r.cells.update(row.cells)
        def k(ix):
            try:
                return int(ix)
            except (TypeError, ValueError):
                return 0
        return [merged[ix] for ix in sorted(merged, key=k)]

    def row0(self, sh, secname, im=None):
        secs = self.sections(sh, secname, im)
        for sec in secs:
            rows = sorted(sec.rows.items(), key=lambda kv: _f(kv[0], 0))
            if rows:
                return rows[0][1].cells
        # fall back to the text style sheet
        sid = sh.attrs.get("TextStyle")
        seen = 0
        while sid is not None and sid in self.styles and seen < 12:
            st = self.styles[sid]
            for (n, ix), sec in st.sections.items():
                if n == secname and sec.rows:
                    return list(sec.rows.values())[0].cells
            sid = st.attrs.get("TextStyle")
            seen += 1
        return {}

    def text_of(self, sh, im=None):
        s = sh
        depth = 0
        while s is not None and depth < 12:
            if s.text is not None:
                return s.text
            s = self.master_of(s, im if depth == 0 else None)
            depth += 1
        return ""

    def color(self, v, default=None):
        if v is None:
            return default
        v = str(v).strip()
        if v.startswith("#") and len(v) in (4, 7):
            if len(v) == 4:
                v = "#" + "".join(ch * 2 for ch in v[1:])
            return v.upper()
        m = re.match(r"RGB\((\d+),\s*(\d+),\s*(\d+)\)", v, re.I)
        if m:
            return "#%02X%02X%02X" % tuple(int(x) for x in m.groups())
        try:
            i = int(float(v))
        except ValueError:
            return default
        if i in self.colors:
            return self.colors[i]
        if 0 <= i < len(PALETTE):
            return PALETTE[i]
        return default

    # ---- reading pages
    def read(self):
        """Returns Fluxa document data: {"pages": [...], "resources": {...}}."""
        pp = self._first(self.doc_rels, R_PAGES)
        pages = []
        self.resources = {}
        if pp and pp in self.names:
            rels = self._rels(pp)
            for p in self._xml(pp):
                if p.tag.split("}")[-1] != "Page":
                    continue
                rel = None
                psheet = None
                for ch in p:
                    t = ch.tag.split("}")[-1]
                    if t == "Rel":
                        rel = ch.get("{%s}id" % RNS)
                    elif t == "PageSheet":
                        psheet = Sheet(ch)
                name = p.get("Name") or p.get("NameU") or "Página"
                if p.get("Background") == "1":
                    name = "Fundo - " + name
                    self.report["info"].append(f"Página de fundo “{name[8:]}” importada como página comum.")
                ph = _f(psheet.cells.get("PageHeight", (11,))[0], 11) if psheet else 11.0
                pw = _f(psheet.cells.get("PageWidth", (8.5,))[0], 8.5) if psheet else 8.5
                items = []
                if rel and rel in rels and rels[rel][1] in self.names:
                    items = self._read_page(rels[rel][1], pw, ph)
                pages.append({"name": name, "items": items})
        self.report["pages"] = len(pages)
        if self.vba:
            self.report["info"].append("Macros VBA encontradas: são preservadas ao salvar como .vsdm/.vstm, "
                                       "mas o Fluxa não as executa.")
        self.report["approx"] = list(self._approx.values())
        self.report["lost"] = list(self._lost.values())
        return {"app": "Fluxa", "version": 1, "pages": pages, "resources": self.resources}

    def _read_page(self, part, pw, ph):
        el = self._xml(part)
        self.page_rels = self._rels(part)
        self.page_h = ph
        shapes = []
        connects = []
        for ch in el:
            t = ch.tag.split("}")[-1]
            if t == "Shapes":
                for s in ch:
                    if s.tag.split("}")[-1] == "Shape":
                        shapes.append(Sheet(s))
            elif t == "Connects":
                for c in ch:
                    connects.append(dict(c.attrib))
        self.items = []
        self.by_vid = {}        # visio id -> fluxa dict
        self.conn_vids = {}     # visio id of 1-D shape -> fluxa connector dict
        self.z = 0
        ident = (1, 0, 0, 1, 0, 0)
        for sh in shapes:
            self._shape(sh, ident, None, None)
        self._apply_connects(connects)
        return self.items

    # ---- transforms (a, b, c, d, e, f): x' = a*x + c*y + e ; y' = b*x + d*y + f
    @staticmethod
    def _mul(m, n):
        a, b, c, d, e, f = m
        a2, b2, c2, d2, e2, f2 = n
        return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2,
                a * e2 + c * f2 + e, b * e2 + d * f2 + f)

    @staticmethod
    def _apply(m, x, y):
        a, b, c, d, e, f = m
        return a * x + c * y + e, b * x + d * y + f

    def _local(self, sh, im):
        px, py = self.num(sh, "PinX", im), self.num(sh, "PinY", im)
        lx, ly = self.num(sh, "LocPinX", im), self.num(sh, "LocPinY", im)
        ang = self.num(sh, "Angle", im)
        fx = -1 if self.num(sh, "FlipX", im) else 1
        fy = -1 if self.num(sh, "FlipY", im) else 1
        ca, sa = math.cos(ang), math.sin(ang)
        rot = (ca, sa, -sa, ca, 0, 0)
        m = (1, 0, 0, 1, px, py)
        m = self._mul(m, rot)
        m = self._mul(m, (fx, 0, 0, fy, 0, 0))
        m = self._mul(m, (1, 0, 0, 1, -lx, -ly))
        return m

    def to_fluxa(self, x, y):
        return x * PX, (self.page_h - y) * PX

    # ---- shapes
    def _shape(self, sh, parent_m, gid, inst_master):
        im = sh.attrs.get("Master") or inst_master
        typ = sh.attrs.get("Type", "Shape")
        m = self._mul(parent_m, self._local(sh, im))
        if sh.attrs.get("Del") == "1":
            return
        is_1d = self.cell(sh, "BeginX", im) is not None and self.cell(sh, "EndX", im) is not None and typ != "Group"
        if self.sections(sh, "Property", im):
            self.lost("props", "Dados da forma (preservados como dados do Fluxa; fórmulas não)")
        if self.sections(sh, "Hyperlink", im):
            self.lost("links", "Hiperlinks de formas")
        if self.num(sh, "FillGradientEnabled", im):
            self.approx("grad", "Gradientes convertidos para cor sólida")
        if self.num(sh, "ShapeShdwShow", im) or self.num(sh, "ShdwPattern", im):
            self.approx("shadow", "Sombras de formas ignoradas")
        if is_1d:
            self._connector(sh, parent_m, gid, im)
            return
        if typ == "Group":
            self.report["groups"] += 1
            g = uuid.uuid4().hex[:12] if gid is None else gid
            # group's own geometry/text, if any
            if self._has_visible_geometry(sh, im) or self.text_of(sh, im).strip():
                self._plain(sh, m, g, im)
            for ch in sh.children:
                self._shape(ch, m, g, im)
            return
        if typ == "Foreign" or sh.foreign:
            self._foreign(sh, m, gid, im)
            return
        if typ == "Guide":
            return
        self._plain(sh, m, gid, im)

    def _has_visible_geometry(self, sh, im):
        for sec in self.sections(sh, "Geometry", im):
            if not _f(sec.cells.get("NoShow", ("0",))[0]) and sec.rows:
                return True
        return False

    def _box(self, sh, m, im):
        """Fluxa centre, size, rotation and mirror flag for a 2-D shape."""
        w, h = self.num(sh, "Width", im), self.num(sh, "Height", im)
        cx, cy = self._apply(m, w / 2, h / 2)
        a, b, c, d = m[0], m[1], m[2], m[3]
        det = a * d - b * c
        mirror = det < 0
        if mirror:
            a, b = -a, -b
        ang = math.atan2(b, a)
        sx = math.hypot(a, b) or 1
        sy = math.hypot(c, d) or 1
        fx, fy = self.to_fluxa(cx, cy)
        return fx, fy, abs(w) * sx, abs(h) * sy, -math.degrees(ang), mirror

    def _style(self, sh, im):
        st = {}
        fp = self.num(sh, "FillPattern", im, 1)
        fill = self.color(self.cell(sh, "FillForegnd", im), "#FFFFFF")
        st["fill"] = "none" if fp == 0 else fill
        lp = self.num(sh, "LinePattern", im, 1)
        st["stroke"] = "none" if lp == 0 else self.color(self.cell(sh, "LineColor", im), "#000000")
        st["width"] = round(max(0.25, self.num(sh, "LineWeight", im, 0.01) * PX), 2)
        st["dash"] = {1: "solid", 2: "dash", 3: "dot", 4: "dashdot"}.get(int(lp), "dash") if lp else "solid"
        ch = self.row0(sh, "Character", im)
        font = ch.get("Font", (None,))[0]
        if font and font not in ("Themed",) and not font.replace(".", "").isdigit():
            st["font"] = font
        size = _f(ch.get("Size", ("0.1111",))[0], 0.1111) * 72
        st["size"] = round(max(5.0, min(96.0, size)), 1)
        st["text_color"] = self.color(ch.get("Color", (None,))[0], "#000000")
        style = int(_f(ch.get("Style", ("0",))[0]))
        st["bold"] = bool(style & 1)
        st["italic"] = bool(style & 2)
        ta = self.cell(sh, "TxtAngle", im)
        if ta is not None and abs(_f(ta)) > 0.01:
            st["text_angle"] = round(-math.degrees(_f(ta)), 2)
        pa = self.row0(sh, "Paragraph", im)
        st["align"] = {0: "left", 2: "right"}.get(int(_f(pa.get("HorzAlign", ("1",))[0], 1)), "center")
        return st

    def _ports(self, sh, im, w, h, mirror):
        default = [[0.0, -0.5, [0, -1]], [0.5, 0.0, [1, 0]], [0.0, 0.5, [0, 1]], [-0.5, 0.0, [-1, 0]]]
        nrows = sum(len(sec.rows) for sec in self.sections(sh, "Connection", im))
        ports = [] if nrows >= 4 else default
        self._conn_rows = {}
        for sec in self.sections(sh, "Connection", im):
            for n, (rk, row) in enumerate(sorted(sec.rows.items(), key=lambda kv: _f(kv[0], 0) if str(kv[0]).isdigit() else 0)):
                x, y = _f(row.cells.get("X", (0,))[0]), _f(row.cells.get("Y", (0,))[0])
                nx = x / w if w else 0.5
                ny = 1 - (y / h if h else 0.5)
                if mirror:
                    nx = 1 - nx
                rx, ry = nx - .5, ny - .5
                if abs(rx) >= abs(ry):
                    d = [1, 0] if rx >= 0 else [-1, 0]
                else:
                    d = [0, 1] if ry >= 0 else [0, -1]
                self._conn_rows[n] = len(ports)
                self._conn_rows[str(rk)] = len(ports)
                ports.append([round(rx, 5), round(ry, 5), d])
        return ports

    def _geometry(self, sh, im, w, h, mirror):
        paths = []
        for sec in self.sections(sh, "Geometry", im):
            if _f(sec.cells.get("NoShow", ("0",))[0]):
                continue
            nofill = bool(_f(sec.cells.get("NoFill", ("0",))[0]))
            noline = bool(_f(sec.cells.get("NoLine", ("0",))[0]))
            subs = self._build_paths(sec, w, h)
            for d, closed in subs:
                norm = []
                for c in d:
                    if c[0] == "E":
                        cx, cy, rx, ry = c[1:]
                        nx = cx / w if w else .5
                        norm.append(["E", round(1 - nx if mirror else nx, 6), round(1 - (cy / h if h else .5), 6),
                                     round(rx / w if w else 0, 6), round(ry / h if h else 0, 6)])
                        continue
                    pts = []
                    for i in range(1, len(c), 2):
                        nx = c[i] / w if w else .5
                        ny = 1 - (c[i + 1] / h if h else .5)
                        if mirror:
                            nx = 1 - nx
                        pts += [round(nx, 6), round(ny, 6)]
                    norm.append([c[0]] + pts)
                if closed and norm and norm[-1][0] != "Z" and norm[0][0] != "E":
                    norm.append(["Z"])
                paths.append({"fill": not nofill, "line": not noline, "d": norm, "closed": closed})
        return {"paths": paths}

    def _build_paths(self, sec, w, h):
        """Returns [(cmds, closed)] in local inches. Arcs are approximated with short line runs."""
        out = []
        cur = None
        start = None
        cmds = []

        def flush():
            nonlocal cmds
            if cmds and len(cmds) > 1:
                closed = (abs(cur[0] - start[0]) < 1e-6 and abs(cur[1] - start[1]) < 1e-6)
                out.append((cmds, closed))
            elif cmds and cmds[0][0] == "E":
                out.append((cmds, True))
            cmds = []

        rows = sorted(sec.rows.items(), key=lambda kv: _f(kv[0], 0))
        for _, row in rows:
            t = row.t or ""
            c = {k: v[0] for k, v in row.cells.items()}
            X, Y = _f(c.get("X")), _f(c.get("Y"))
            if t.startswith("Rel"):
                X, Y = X * w, Y * h
            if t in ("MoveTo", "RelMoveTo"):
                flush()
                cur = start = (X, Y)
                cmds = [["M", X, Y]]
            elif cur is None:
                if t in ("Ellipse",):
                    pass
                else:
                    cur = start = (0.0, 0.0)
                    cmds = [["M", 0.0, 0.0]]
            if t in ("LineTo", "RelLineTo"):
                cmds.append(["L", X, Y]); cur = (X, Y)
            elif t == "ArcTo":
                for p in self._arc_to(cur, (X, Y), _f(c.get("A"))):
                    cmds.append(["L", p[0], p[1]])
                cur = (X, Y)
            elif t in ("EllipticalArcTo", "RelEllipticalArcTo"):
                A, B = _f(c.get("A")), _f(c.get("B"))
                if t.startswith("Rel"):
                    A, B = A * w, B * h
                for p in self._ell_arc_to(cur, (X, Y), (A, B), _f(c.get("C")), _f(c.get("D"), 1) or 1):
                    cmds.append(["L", p[0], p[1]])
                cur = (X, Y)
            elif t == "RelCubBezTo":
                cmds.append(["C", _f(c.get("A")) * w, _f(c.get("B")) * h, _f(c.get("C")) * w, _f(c.get("D")) * h, X, Y])
                cur = (X, Y)
            elif t == "RelQuadBezTo":
                qx, qy = _f(c.get("A")) * w, _f(c.get("B")) * h
                x0, y0 = cur
                cmds.append(["C", x0 + 2 / 3 * (qx - x0), y0 + 2 / 3 * (qy - y0), X + 2 / 3 * (qx - X), Y + 2 / 3 * (qy - Y), X, Y])
                cur = (X, Y)
            elif t == "PolylineTo":
                pts = self._polyline(c.get("A") or row.cells.get("A", (None, None))[1], w, h)
                for p in pts:
                    cmds.append(["L", p[0], p[1]])
                cmds.append(["L", X, Y]); cur = (X, Y)
                self.approx("poly", "Polilinhas convertidas ponto a ponto")
            elif t == "NURBSTo":
                f = row.cells.get("E", (None, None))
                pts = self._nurbs_ctrl(f[0] or f[1] or "", w, h)
                for p in pts:
                    cmds.append(["L", p[0], p[1]])
                cmds.append(["L", X, Y]); cur = (X, Y)
                self.approx("nurbs", "Curvas NURBS aproximadas por linhas")
            elif t in ("SplineStart", "SplineKnot"):
                cmds.append(["L", X, Y]); cur = (X, Y)
                self.approx("spline", "Splines aproximadas por linhas")
            elif t == "Ellipse":
                flush()
                A, B, C, D = _f(c.get("A")), _f(c.get("B")), _f(c.get("C")), _f(c.get("D"))
                rx = math.hypot(A - X, B - Y)
                ry = math.hypot(C - X, D - Y)
                if abs(B - Y) > 1e-6 and abs(A - X) < 1e-6:  # axes swapped
                    rx, ry = math.hypot(C - X, D - Y), math.hypot(A - X, B - Y)
                out.append(([["E", X, Y, rx, ry]], True))
                cur = None
            elif t == "InfiniteLine":
                self.approx("infline", "Linhas infinitas ignoradas")
        flush()
        return out

    @staticmethod
    def _arc_to(p0, p1, bow, n=14):
        if p0 is None or abs(bow) < 1e-9:
            return [p1]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(dx, dy)
        if L < 1e-9:
            return [p1]
        nx, ny = dy / L, -dx / L      # right-hand normal (y up)
        mx, my = (p0[0] + p1[0]) / 2 + nx * bow, (p0[1] + p1[1]) / 2 + ny * bow
        return VisioReader._three_point_arc(p0, (mx, my), p1, n)

    @staticmethod
    def _three_point_arc(a, m, b, n=14):
        ax, ay = a; bx, by = b; mx, my = m
        d = 2 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my))
        if abs(d) < 1e-12:
            return [b]
        ux = ((ax * ax + ay * ay) * (my - by) + (mx * mx + my * my) * (by - ay) + (bx * bx + by * by) * (ay - my)) / d
        uy = ((ax * ax + ay * ay) * (bx - mx) + (mx * mx + my * my) * (ax - bx) + (bx * bx + by * by) * (mx - ax)) / d
        r = math.hypot(ax - ux, ay - uy)
        t0 = math.atan2(ay - uy, ax - ux)
        tm = math.atan2(my - uy, mx - ux)
        t1 = math.atan2(by - uy, bx - ux)

        def norm(t):
            while t < t0:
                t += 2 * math.pi
            while t >= t0 + 2 * math.pi:
                t -= 2 * math.pi
            return t
        tm_, t1_ = norm(tm), norm(t1)
        if tm_ > t1_:            # go the other way round
            t1_ -= 2 * math.pi
        pts = []
        for i in range(1, n + 1):
            t = t0 + (t1_ - t0) * i / n
            pts.append((ux + r * math.cos(t), uy + r * math.sin(t)))
        pts[-1] = b
        return pts

    @staticmethod
    def _ell_arc_to(p0, p1, ctrl, angle, ratio, n=16):
        if p0 is None:
            return [p1]
        ca, sa = math.cos(-angle), math.sin(-angle)

        def fwd(p):
            x, y = p[0] * ca - p[1] * sa, p[0] * sa + p[1] * ca
            return (x / ratio, y)

        def back(p):
            x, y = p[0] * ratio, p[1]
            c2, s2 = math.cos(angle), math.sin(angle)
            return (x * c2 - y * s2, x * s2 + y * c2)
        pts = VisioReader._three_point_arc(fwd(p0), fwd(ctrl), fwd(p1), n)
        out = [back(p) for p in pts]
        out[-1] = p1
        return out

    @staticmethod
    def _formula_args(s, name):
        if not s:
            return []
        m = re.search(name + r"\s*\((.*)\)", s, re.I | re.S)
        if not m:
            return []
        vals = []
        for tok in m.group(1).split(","):
            vals.append(_f(tok.strip().strip("'\""), 0.0))
        return vals

    def _polyline(self, s, w, h):
        a = self._formula_args(s, "POLYLINE")
        if len(a) < 2:
            return []
        xt, yt = a[0], a[1]
        pts = []
        for i in range(2, len(a) - 1, 2):
            x = a[i] * (w if xt == 1 else 1)
            y = a[i + 1] * (h if yt == 1 else 1)
            pts.append((x, y))
        return pts

    def _nurbs_ctrl(self, s, w, h):
        a = self._formula_args(s, "NURBS")
        if len(a) < 4:
            return []
        xt, yt = a[2], a[3]
        pts = []
        for i in range(4, len(a) - 3, 4):
            x = a[i] * (w if xt == 0 else 1)
            y = a[i + 1] * (h if yt == 0 else 1)
            pts.append((x, y))
        return pts

    def _text_label(self, sh, im, w, h):
        tw = self.cell(sh, "TxtWidth", im)
        if tw is None:
            return "center"
        tx, ty = self.num(sh, "TxtPinX", im, w / 2), self.num(sh, "TxtPinY", im, h / 2)
        th = self.num(sh, "TxtHeight", im, h)
        tly = self.num(sh, "TxtLocPinY", im, th / 2)
        top = ty - tly + th
        if top <= h * 0.15 and ty < h / 2:
            return "below"
        if abs(tx - w / 2) > w * 0.25 or abs(ty - h / 2) > h * 0.25:
            self.approx("txtpos", "Posição de blocos de texto deslocados aproximada (centro ou abaixo)")
        return "center"

    def _plain(self, sh, m, gid, im):
        fx, fy, w, h, rot, mirror = self._box(sh, m, im)
        lw, lh = self.num(sh, "Width", im), self.num(sh, "Height", im)
        geom = self._geometry(sh, im, lw, lh, mirror)
        text = self.text_of(sh, im).rstrip("\n")
        if not geom["paths"] and not text.strip():
            return
        ports = self._ports(sh, im, lw, lh, mirror)
        label = self._text_label(sh, im, lw, lh)
        name = sh.attrs.get("NameU") or sh.attrs.get("Name") or (self.masters.get(im, {}).get("name") if im else None) or "Forma"
        name = re.sub(r"\.\d+$", "", name)
        st = self._style(sh, im)
        if not geom["paths"]:
            st["fill"], st["stroke"] = "none", "none"
        d = {"type": "shape", "id": uuid.uuid4().hex[:12], "shape": "geom", "geom": geom, "gports": ports,
             "glabel": label, "name": name, "x": round(fx, 2), "y": round(fy, 2), "w": round(max(w * PX, 2), 2),
             "h": round(max(h * PX, 2), 2), "rot": round(rot, 3), "z": self.z, "style": st, "text": text, "group": gid}
        data = self._shape_data(sh, im)
        if data:
            d["data"] = data
        self.z += 1
        self.items.append(d)
        self.by_vid[sh.id] = (d, dict(self._conn_rows))
        self.report["shapes"] += 1

    def _shape_data(self, sh, im):
        out = {}
        for sec in self.sections(sh, "Property", im):
            for rk, row in sec.rows.items():
                label = row.cells.get("Label", (None,))[0] or str(rk)
                val = row.cells.get("Value", (None,))[0]
                if val is not None:
                    out[label] = val
        return out

    def _foreign(self, sh, m, gid, im):
        fx, fy, w, h, rot, mirror = self._box(sh, m, im)
        fd = sh.foreign
        s = sh
        if fd is None:
            ms = self.master_of(sh, im)
            fd = ms.foreign if ms is not None else None
        data, mime = None, None
        if fd:
            comp = (fd.get("comp") or "").upper()
            mime = {"PNG": "image/png", "JPEG": "image/jpeg", "GIF": "image/gif", "TIFF": None,
                    "BMP": "image/bmp"}.get(comp)
            rel = fd.get("rel")
            rels = self.page_rels
            if rel and rel in rels and rels[rel][1] in self.names:
                data = self.zip.read(rels[rel][1])
                ext = rels[rel][1].rsplit(".", 1)[-1].lower()
                mime = mime or {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif",
                                "bmp": "image/bmp", "svg": "image/svg+xml"}.get(ext)
            elif fd.get("inline"):
                try:
                    data = base64.b64decode(fd["inline"])
                except Exception:
                    data = None
        text = self.text_of(sh, im).rstrip("\n")
        if data and mime and mime != "image/svg+xml":
            b64 = base64.b64encode(data).decode()
            svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                   f'viewBox="0 0 {w * PX:.2f} {h * PX:.2f}" preserveAspectRatio="none">'
                   f'<image width="{w * PX:.2f}" height="{h * PX:.2f}" preserveAspectRatio="none" '
                   f'xlink:href="data:{mime};base64,{b64}"/></svg>')
            key = self._resource(svg)
        elif data and mime == "image/svg+xml":
            key = self._resource(data.decode("utf-8", "replace"))
        else:
            self.approx("emf", "Imagens EMF/WMF/objetos OLE substituídos por um retângulo marcado")
            ph = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><rect x="1" y="1" width="98" height="58" '
                  'fill="#F1F5F9" stroke="#94A3B8" stroke-dasharray="4 3"/><text x="50" y="35" font-size="11" '
                  'text-anchor="middle" fill="#64748B">objeto</text></svg>')
            key = self._resource(ph)
        rowmap = {}
        n = 0
        for sec in self.sections(sh, "Connection", im):
            for rk, row in sorted(sec.rows.items(), key=lambda kv: _f(kv[0], 0) if str(kv[0]).isdigit() else 0):
                lw, lh = self.num(sh, "Width", im) or 1, self.num(sh, "Height", im) or 1
                rx = _f(row.cells.get("X", (0,))[0]) / lw - .5
                ry = .5 - _f(row.cells.get("Y", (0,))[0]) / lh
                cand = [(0, -.5), (.5, 0), (0, .5), (-.5, 0)]
                rowmap[n] = rowmap[str(rk)] = min(range(4), key=lambda i: (cand[i][0] - rx) ** 2 + (cand[i][1] - ry) ** 2)
                n += 1
        lw0, lh0 = self.num(sh, "Width", im), self.num(sh, "Height", im)
        d = {"type": "shape", "id": uuid.uuid4().hex[:12], "shape": "img:" + key, "svg": key,
             "glabel": self._text_label(sh, im, lw0, lh0) if text.strip() else "below",
             "name": sh.attrs.get("NameU") or "Imagem", "x": round(fx, 2), "y": round(fy, 2), "w": round(w * PX, 2),
             "h": round(h * PX, 2), "rot": round(rot, 3), "z": self.z, "group": gid, "text": text,
             "style": dict(self._style(sh, im), fill="none", stroke="none")}
        self.z += 1
        self.items.append(d)
        self.by_vid[sh.id] = (d, rowmap)
        self.report["images"] += 1

    def _resource(self, svg):
        import hashlib
        key = "sha:" + hashlib.sha1(svg.encode()).hexdigest()[:16]
        self.resources[key] = svg
        return key

    # ---- connectors / 1-D shapes
    def _connector(self, sh, parent_m, gid, im):
        bx, by = self._apply(parent_m, self.num(sh, "BeginX", im), self.num(sh, "BeginY", im))
        ex, ey = self._apply(parent_m, self.num(sh, "EndX", im), self.num(sh, "EndY", im))
        m = self._mul(parent_m, self._local(sh, im))
        w, h = self.num(sh, "Width", im), self.num(sh, "Height", im)
        pts = []
        curved = False
        for sec in self.sections(sh, "Geometry", im):
            if _f(sec.cells.get("NoShow", ("0",))[0]):
                continue
            for cmds, _closed in self._build_paths(sec, w, h):
                for c in cmds:
                    if c[0] == "C":
                        curved = True
                    if c[0] in ("M", "L", "C"):
                        pts.append(self._apply(m, c[-2], c[-1]))
            if any(r.t in ("ArcTo", "EllipticalArcTo", "NURBSTo", "RelCubBezTo", "RelEllipticalArcTo")
                   for r in sec.rows.values()):
                curved = True
            break
        if len(pts) < 2:
            pts = [(bx, by), (ex, ey)]
        fp = [self.to_fluxa(x, y) for x, y in pts]
        clean = [fp[0]]
        for p in fp[1:]:
            if abs(p[0] - clean[-1][0]) > 0.3 or abs(p[1] - clean[-1][1]) > 0.3:
                clean.append(p)
        if len(clean) < 2:
            clean = [self.to_fluxa(bx, by), self.to_fluxa(ex, ey)]
        ortho = all(abs(a[0] - b[0]) < 0.6 or abs(a[1] - b[1]) < 0.6 for a, b in zip(clean, clean[1:]))
        if curved and len(clean) > 2:
            routing = "curved"
            self.approx("curvecon", "Conectores curvos refeitos como curva automática")
        elif ortho:
            routing = "orthogonal"
        else:
            routing = "straight"
            if len(clean) > 2:
                self.approx("polycon", "Conectores com vários segmentos diagonais simplificados para reta")
        st = self._style(sh, im)
        style = {"stroke": st["stroke"] if st["stroke"] != "none" else "#000000", "width": st["width"],
                 "dash": st["dash"], "routing": routing,
                 "start": arrow_from_visio(self.num(sh, "BeginArrow", im)),
                 "end": arrow_from_visio(self.num(sh, "EndArrow", im)),
                 "text_color": st["text_color"], "size": st["size"], "bold": st["bold"], "italic": st["italic"]}
        if "font" in st:
            style["font"] = st["font"]
        text = self.text_of(sh, im).rstrip("\n")
        d = {"type": "connector", "id": uuid.uuid4().hex[:12], "style": style, "text": text, "start_text": "",
             "end_text": "", "bend": 0.0, "z": self.z, "group": gid, "chosen": [None, None],
             "manual": [[round(x, 2), round(y, 2)] for x, y in clean[1:-1]] if (routing == "orthogonal" and len(clean) > 2) else None,
             "src": {"id": None, "port": None, "x": round(clean[0][0], 2), "y": round(clean[0][1], 2)},
             "dst": {"id": None, "port": None, "x": round(clean[-1][0], 2), "y": round(clean[-1][1], 2)}}
        self.z += 1
        self.items.append(d)
        self.conn_vids[sh.id] = d
        self.report["connectors"] += 1

    def _apply_connects(self, connects):
        for c in connects:
            fs, ts = c.get("FromSheet"), c.get("ToSheet")
            fcell, tcell = c.get("FromCell", ""), c.get("ToCell", "")
            conn, target, end_cell, to_cell = None, None, None, None
            if fs in self.conn_vids and ts in self.by_vid:
                conn, target, end_cell, to_cell = self.conn_vids[fs], ts, fcell, tcell
            elif ts in self.conn_vids and fs in self.by_vid:
                conn, target, end_cell, to_cell = self.conn_vids[ts], fs, tcell, fcell
            if conn is None:
                continue
            if end_cell.startswith("Begin"):
                end = "src"
            elif end_cell.startswith("End"):
                end = "dst"
            else:
                continue
            tdict, rowmap = self.by_vid[target]
            port = None
            mm = re.match(r"Connections\.(?:Row_)?(\w+?)\.?X$|Connections\.X(\d+)", to_cell)
            if mm:
                key = mm.group(1) or mm.group(2)
                if mm.group(2):
                    port = rowmap.get(int(mm.group(2)) - 1)
                else:
                    port = rowmap.get(key)
            if port is None and to_cell != "PinX":
                port = self._nearest_port(tdict, conn[end]["x"], conn[end]["y"])
            conn[end]["id"] = tdict["id"]
            if conn.get("manual") is not None and port is None:
                port = self._nearest_port(tdict, conn[end]["x"], conn[end]["y"])
            conn[end]["port"] = port

    @staticmethod
    def _nearest_port(sd, x, y):
        ports = sd.get("gports")
        if not ports:
            return None
        best, bd = None, 1e18
        ang = math.radians(sd.get("rot", 0))
        ca, sa = math.cos(ang), math.sin(ang)
        for i, p in enumerate(ports):
            lx, ly = p[0] * sd["w"], p[1] * sd["h"]
            px = sd["x"] + lx * ca - ly * sa
            py = sd["y"] + lx * sa + ly * ca
            dd = (px - x) ** 2 + (py - y) ** 2
            if dd < bd:
                best, bd = i, dd
        return best

    # ---- stencils
    def masters_as_shapes(self):
        """Every visible master rendered as a Fluxa item list (for stencil import)."""
        out = []
        self.resources = {}
        self.page_rels = {}
        for mid, info in self.masters.items():
            if info["hidden"] or not info["top"]:
                continue
            part = info["part"]
            if part:
                self.page_rels = self._rels(part)
            self.items, self.by_vid, self.conn_vids, self.z = [], {}, {}, 0
            # master coordinates: use a local page so the shape sits at its pin
            self.page_h = 0.0
            ident = (1, 0, 0, 1, 0, 0)
            for sh in info["top"]:
                self._shape(sh, ident, None, None)
            if self.items:
                out.append((info["name"], self.items, dict(self.resources)))
        return out


# =================================================================== arrowheads
# Visio line-end indexes (1-45) grouped by visual family (checked against libvisio's renderer).
_OPEN = {1, 3, 12, 27, 28, 43, 44, 45}
_HOLLOW_TRI = {14, 15, 16, 17, 18}
_CIRCLE = {20, 21, 29, 30, 31, 32, 33, 34, 41}
_CIRCLE_FILLED = {10, 11, 35, 36, 37, 38, 42}
_DIAMOND = {22}
_DIAMOND_FILLED = set()
_TICKS = {9, 23, 24, 25, 26}


def arrow_from_visio(v):
    v = int(v or 0)
    if v <= 0:
        return "none"
    if v in _OPEN:
        return "open"
    if v in _TICKS:
        return "none"
    if v in _HOLLOW_TRI:
        return "triangle"
    if v in _CIRCLE:
        return "circle"
    if v in _CIRCLE_FILLED:
        return "circle_filled"
    if v in _DIAMOND:
        return "diamond"
    if v in _DIAMOND_FILLED:
        return "diamond_filled"
    return "arrow"


ARROW_TO_VISIO = {"none": 0, "arrow": 13, "open": 1, "triangle": 17, "diamond": 22, "diamond_filled": 22,
                  "circle": 20, "circle_filled": 10}


def detect(path):
    """('fluxa'|'visio'|'legacy'|None, detail)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fluxa":
        return "fluxa", None
    if ext in FORMATS:
        return "visio", FORMATS[ext]
    if ext in LEGACY:
        return "legacy", LEGACY[ext]
    return None, None


# =================================================================== writer
def _attr(v):
    return escape(str(v), {'"': "&quot;", "'": "&apos;"})


def _num(v):
    s = "%.10g" % v
    return "0" if s == "-0" else s


class _Out:
    def __init__(self):
        self.parts = []

    def cell(self, n, v, u=None, f=None):
        a = f'<Cell N="{n}" V="{_attr(v if isinstance(v, str) else _num(v))}"'
        if u:
            a += f' U="{u}"'
        if f:
            a += f' F="{_attr(f)}"'
        self.parts.append(a + "/>")

    def raw(self, s):
        self.parts.append(s)

    def text(self):
        return "".join(self.parts)


def _hexcol(c, default="#000000"):
    if not c or c == "none":
        return default
    return c.upper()


class VisioWriter:
    def __init__(self, ext):
        self.ext = ext.lower()
        self.kind, self.macro, self.main_ct = FORMATS[self.ext]
        self.files = {}          # part name -> bytes
        self.overrides = {}      # part name -> content type
        self.defaults = {"rels": "application/vnd.openxmlformats-package.relationships+xml",
                         "xml": "application/xml"}
        self.warnings = {}

    def warn(self, k, msg):
        self.warnings[k] = msg

    # ---------------------------------------------------------------- shapes
    def _geom_sections(self, item, out):
        from .items import ShapeItem
        w, h = item.w, item.h
        if item.sdef.kind == "text":
            return
        idx = 0
        for path, mode in item.paths():
            if mode == "hit":
                continue
            out.raw(f'<Section N="Geometry" IX="{idx}">')
            out.cell("NoFill", 1 if mode == "line" else 0)
            out.cell("NoLine", 1 if mode == "fillonly" else 0)
            out.cell("NoShow", 0)
            out.cell("NoSnap", 0)
            row = 1
            n = path.elementCount()
            i = 0

            def rel(x, y):
                rx = (x + w / 2) / w if w else 0.5
                ry = 1 - ((y + h / 2) / h if h else 0.5)
                return rx, ry
            while i < n:
                e = path.elementAt(i)
                if e.isMoveTo():
                    x, y = rel(e.x, e.y)
                    out.raw(f'<Row T="RelMoveTo" IX="{row}">'); out.cell("X", x); out.cell("Y", y); out.raw("</Row>")
                    i += 1
                elif e.isLineTo():
                    x, y = rel(e.x, e.y)
                    out.raw(f'<Row T="RelLineTo" IX="{row}">'); out.cell("X", x); out.cell("Y", y); out.raw("</Row>")
                    i += 1
                elif e.isCurveTo() and i + 2 < n:
                    c1, c2, end = e, path.elementAt(i + 1), path.elementAt(i + 2)
                    a, b = rel(c1.x, c1.y)
                    c, d = rel(c2.x, c2.y)
                    x, y = rel(end.x, end.y)
                    out.raw(f'<Row T="RelCubBezTo" IX="{row}">')
                    out.cell("X", x); out.cell("Y", y); out.cell("A", a); out.cell("B", b); out.cell("C", c); out.cell("D", d)
                    out.raw("</Row>")
                    i += 3
                else:
                    i += 1
                row += 1
            out.raw("</Section>")
            idx += 1

    def _style_cells(self, st, out, shape=True):
        fill = st.get("fill")
        if shape:
            out.cell("FillForegnd", _hexcol(fill, "#FFFFFF"))
            out.cell("FillBkgnd", "#FFFFFF")
            out.cell("FillPattern", 0 if (not fill or fill == "none") else 1)
        stroke = st.get("stroke")
        out.cell("LineColor", _hexcol(stroke))
        out.cell("LinePattern", 0 if (not stroke or stroke == "none" or float(st.get("width", 1)) <= 0) else
                 {"solid": 1, "dash": 2, "dot": 3, "dashdot": 4}.get(st.get("dash", "solid"), 1))
        out.cell("LineWeight", max(0.0, float(st.get("width", 1.5))) / PX, "PT")

    def _text_sections(self, st, out, align=None):
        out.raw('<Section N="Character"><Row IX="0">')
        out.cell("Font", st.get("font", "Calibri"))
        out.cell("Color", _hexcol(st.get("text_color"), "#000000"))
        out.cell("Style", (1 if st.get("bold") else 0) | (2 if st.get("italic") else 0))
        out.cell("Size", float(st.get("size", 10)) / 72.0, "PT")
        out.raw('</Row></Section><Section N="Paragraph"><Row IX="0">')
        out.cell("HorzAlign", {"left": 0, "right": 2}.get(align or st.get("align", "center"), 1))
        out.raw("</Row></Section>")

    def _text(self, txt):
        return "<Text>" + escape(txt or "") + "</Text>"

    def _xf(self, x, y):
        return (x - self.ox) / PX, self.page_h - (y - self.oy) / PX

    def _shape_xml(self, item, sid, out, local=None):
        """Write one Fluxa shape. `local` = (pinx, piny) override for group children."""
        from .items import UmlClassItem, ContainerItem
        c = item.center_scene()
        px, py = self._xf(c.x(), c.y()) if local is None else local
        W, H = item.w / PX, item.h / PX
        ang = -math.radians(item.rotation())
        if isinstance(item, UmlClassItem):
            return self._uml_xml(item, sid, out, px, py, W, H, ang)
        if isinstance(item, ContainerItem):
            return self._container_xml(item, sid, out, px, py, W, H, ang)
        st = item.style
        foreign = item.sdef.kind == "svg"
        typ = "Foreign" if foreign else "Shape"
        name = _attr(item.sdef.name)
        out.raw(f'<Shape ID="{sid}" NameU="{name}" Name="{name}" Type="{typ}" LineStyle="0" FillStyle="0" TextStyle="0">')
        out.cell("PinX", px); out.cell("PinY", py); out.cell("Width", W); out.cell("Height", H)
        out.cell("LocPinX", W / 2, f="Width*0.5"); out.cell("LocPinY", H / 2, f="Height*0.5")
        out.cell("Angle", ang); out.cell("FlipX", 0); out.cell("FlipY", 0); out.cell("ObjType", 1)
        if foreign:
            out.cell("ImgOffsetX", 0); out.cell("ImgOffsetY", 0); out.cell("ImgWidth", W, f="Width*1")
            out.cell("ImgHeight", H, f="Height*1")
            self._style_cells(dict(st, fill="none", stroke="none"), out)
        elif item.sdef.kind == "text":
            self._style_cells(dict(st, fill="none", stroke="none"), out)
        else:
            sst = dict(st)
            modes = [m for _, m in item.paths() if m != "hit"]
            if modes and all(m == "solid" for m in modes):
                sst["fill"] = st.get("stroke")
            self._style_cells(sst, out)
        if item.sdef.label == "below" and item.text:
            th = max(0.25, item.label.boundingRect().height() / PX)
            tw = max(W * 2.2, 1.25)
            out.cell("TxtPinX", W / 2, f="Width*0.5"); out.cell("TxtPinY", -th / 2)
            out.cell("TxtWidth", tw); out.cell("TxtHeight", th)
            out.cell("TxtLocPinX", tw / 2, f="TxtWidth*0.5"); out.cell("TxtLocPinY", th / 2, f="TxtHeight*0.5")
        out.cell("VerticalAlign", 1)
        self._text_sections(st, out)
        self._connection_rows(item, out, W, H)
        if item.data:
            out.raw('<Section N="Property">')
            for k, v in item.data.items():
                rn = re.sub(r"[^A-Za-z0-9_]", "_", str(k)) or "Prop"
                out.raw(f'<Row N="{_attr(rn)}">'); out.cell("Value", str(v), "STR"); out.cell("Label", str(k)); out.raw("</Row>")
            out.raw("</Section>")
        if foreign:
            rid = self._image_for(item)
            out.raw(f'<ForeignData ForeignType="Bitmap" CompressionType="PNG"><Rel r:id="{rid}"/></ForeignData>')
            self.warn("svgimg", "Ícones SVG gravados como imagem PNG (o Visio não edita o desenho interno)")
        else:
            self._geom_sections(item, out)
        out.raw(self._text(item.text) + "</Shape>")
        self.ids[item] = sid
        return sid + 1

    def _connection_rows(self, item, out, W, H):
        ports = item.ports()
        if not ports:
            return
        out.raw('<Section N="Connection">')
        for i, p in enumerate(ports):
            rx, ry = p[0], p[1]
            out.raw(f'<Row IX="{i}">')
            out.cell("X", (rx + .5) * W, f=f"Width*{_num(rx + .5)}")
            out.cell("Y", (1 - (ry + .5)) * H, f=f"Height*{_num(1 - (ry + .5))}")
            out.cell("DirX", 0); out.cell("DirY", 0); out.cell("Type", 0); out.cell("AutoGen", 0)
            out.raw("</Row>")
        out.raw("</Section>")

    def _rect_child(self, out, sid, px, py, W, H, st, text, align="center", line=True, fill=None, txt_angle=None):
        st = {k: v for k, v in st.items() if k != "text_angle"}
        out.raw(f'<Shape ID="{sid}" Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">')
        out.cell("PinX", px); out.cell("PinY", py); out.cell("Width", W); out.cell("Height", H)
        out.cell("LocPinX", W / 2, f="Width*0.5"); out.cell("LocPinY", H / 2, f="Height*0.5")
        out.cell("Angle", 0)
        s2 = dict(st)
        if fill is not None:
            s2["fill"] = fill
        if not line:
            s2["stroke"] = "none"
        self._style_cells(s2, out)
        out.cell("VerticalAlign", 0 if align == "left" else 1)
        if txt_angle is not None:
            out.cell("TxtAngle", txt_angle)
            out.cell("TxtPinX", W / 2, f="Width*0.5"); out.cell("TxtPinY", H / 2, f="Height*0.5")
            out.cell("TxtWidth", H, f="Height*1"); out.cell("TxtHeight", W, f="Width*1")
            out.cell("TxtLocPinX", H / 2, f="TxtWidth*0.5"); out.cell("TxtLocPinY", W / 2, f="TxtHeight*0.5")
        out.cell("LeftMargin", 0.04, "PT"); out.cell("TopMargin", 0.02, "PT")
        self._text_sections(st, out, align)
        out.raw('<Section N="Geometry" IX="0">'); out.cell("NoFill", 0); out.cell("NoLine", 0 if line else 1)
        out.cell("NoShow", 0); out.cell("NoSnap", 0)
        for i, (t, x, y) in enumerate((("RelMoveTo", 0, 0), ("RelLineTo", 1, 0), ("RelLineTo", 1, 1),
                                        ("RelLineTo", 0, 1), ("RelLineTo", 0, 0)), 1):
            out.raw(f'<Row T="{t}" IX="{i}">'); out.cell("X", x); out.cell("Y", y); out.raw("</Row>")
        out.raw("</Section>" + self._text(text) + "</Shape>")

    def _group_open(self, item, sid, out, px, py, W, H, ang, name):
        out.raw(f'<Shape ID="{sid}" NameU="{_attr(name)}" Name="{_attr(name)}" Type="Group" LineStyle="0" FillStyle="0" TextStyle="0">')
        out.cell("PinX", px); out.cell("PinY", py); out.cell("Width", W); out.cell("Height", H)
        out.cell("LocPinX", W / 2, f="Width*0.5"); out.cell("LocPinY", H / 2, f="Height*0.5")
        out.cell("Angle", ang); out.cell("FlipX", 0); out.cell("FlipY", 0); out.cell("ObjType", 1)
        out.cell("FillPattern", 0); out.cell("LinePattern", 0)
        self._connection_rows(item, out, W, H)
        out.raw("<Shapes>")

    def _uml_xml(self, item, sid, out, px, py, W, H, ang):
        hn, ha, hm = getattr(item, "_secs", item._sections())
        self._group_open(item, sid, out, px, py, W, H, ang, item.sdef.name)
        gid = sid
        sid += 1
        st = dict(item.style)
        fill = st.get("fill")
        hdr = st.copy(); hdr["bold"] = True
        rows = [(hn, item.text, "center", hdr), (ha, item.attrs, "left", dict(st, italic=False)),
                (H * PX - hn - ha, item.methods, "left", dict(st, italic=False))]
        top = H
        for hh, txt, al, sst in rows:
            hh_in = max(hh, 0.0) / PX
            if hh_in <= 0:
                continue
            self._rect_child(out, sid, W / 2, top - hh_in / 2, W, hh_in, sst, txt, al)
            top -= hh_in
            sid += 1
        out.raw("</Shapes>" + self._text("") + "</Shape>")
        self.ids[item] = gid
        self.warn("uml", "Classes UML gravadas como grupos de 3 retângulos (sem ajuste automático no Visio)")
        return sid

    def _container_xml(self, item, sid, out, px, py, W, H, ang):
        self._group_open(item, sid, out, px, py, W, H, ang, item.sdef.name)
        gid = sid
        sid += 1
        st = dict(item.style)
        self._rect_child(out, sid, W / 2, H / 2, W, H, st, "")
        sid += 1
        hdr = item.HEADER / PX
        from PySide6.QtGui import QColor
        hfill = QColor(st.get("fill")).darker(108).name() if st.get("fill") not in (None, "none") else "#EEEEEE"
        if item.sdef.kind == "lane_h":
            self._rect_child(out, sid, hdr / 2, H / 2, hdr, H, st, item.text, fill=hfill, txt_angle=math.pi / 2)
        else:
            self._rect_child(out, sid, W / 2, H - hdr / 2, W, hdr, st, item.text,
                             "center" if item.sdef.kind == "lane_v" else "left", fill=hfill)
        sid += 1
        out.raw("</Shapes>" + self._text("") + "</Shape>")
        self.ids[item] = gid
        self.warn("cont", "Raias e contêineres gravados como grupos (no Visio não arrastam o conteúdo junto)")
        return sid

    def _image_for(self, item):
        from PySide6.QtCore import Qt, QRectF, QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QImage, QPainter
        from .items import svg_renderer
        scale = 3
        img = QImage(max(1, int(item.w * scale)), max(1, int(item.h * scale)), QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        svg_renderer(item.sdef.svg_key).render(p, QRectF(0, 0, img.width(), img.height()))
        p.end()
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        self.img_n += 1
        name = f"visio/media/image{self.img_n}.png"
        self.files[name] = bytes(ba)
        self.defaults["png"] = "image/png"
        rid = f"rId{len(self.page_rels) + 1}"
        self.page_rels.append((rid, R_IMAGE, f"../media/image{self.img_n}.png"))
        return rid

    def _diamond(self, out, sid, tip, nxt, st):
        """Filled UML composition diamond (Visio has no built-in filled diamond line end)."""
        size = (10 + float(st.get("width", 1.5)) * 2) / PX
        L, Wd = size * 1.6, size * 0.75
        ang = math.atan2(nxt[1] - tip[1], nxt[0] - tip[0])
        cx, cy = tip[0] + math.cos(ang) * L / 2, tip[1] + math.sin(ang) * L / 2
        col = _hexcol(st.get("stroke"), "#000000")
        out.raw(f'<Shape ID="{sid}" NameU="Losango composicao" Name="Losango composicao" Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">')
        out.cell("PinX", cx); out.cell("PinY", cy); out.cell("Width", L); out.cell("Height", Wd)
        out.cell("LocPinX", L / 2, f="Width*0.5"); out.cell("LocPinY", Wd / 2, f="Height*0.5")
        out.cell("Angle", ang)
        self._style_cells({"fill": col, "stroke": col, "width": st.get("width", 1.5)}, out)
        out.raw('<Section N="Geometry" IX="0">'); out.cell("NoFill", 0); out.cell("NoLine", 0); out.cell("NoShow", 0)
        for i, (t, x, y) in enumerate((("RelMoveTo", 0, .5), ("RelLineTo", .5, 1), ("RelLineTo", 1, .5),
                                        ("RelLineTo", .5, 0), ("RelLineTo", 0, .5)), 1):
            out.raw(f'<Row T="{t}" IX="{i}">'); out.cell("X", x); out.cell("Y", y); out.raw("</Row>")
        out.raw("</Section><Text/></Shape>")
        self.warn("diamond", "Losango cheio (composição UML) desenhado como forma separada na ponta do conector")
        return sid + 1

    def _label_shape(self, out, sid, x, y, text, st):
        px, py = self._xf(x, y)
        W = max(0.3, len(text) * float(st.get("size", 9)) * 0.55 / 72 + 0.1)
        H = float(st.get("size", 9)) * 1.6 / 72
        out.raw(f'<Shape ID="{sid}" Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">')
        out.cell("PinX", px); out.cell("PinY", py); out.cell("Width", W); out.cell("Height", H)
        out.cell("LocPinX", W / 2, f="Width*0.5"); out.cell("LocPinY", H / 2, f="Height*0.5")
        out.cell("FillPattern", 0); out.cell("LinePattern", 0)
        self._text_sections(st, out, "center")
        out.raw(self._text(text) + "</Shape>")

    def _connector_xml(self, c, sid, out):
        pts = [self._xf(p.x(), p.y()) for p in c._pts] if len(c._pts) >= 2 else None
        if pts is None:
            return sid
        if c.style.get("routing") == "curved":
            pts = []
            for i in range(17):
                p = c._line.pointAtPercent(i / 16)
                pts.append(self._xf(p.x(), p.y()))
        (bx, by), (ex, ey) = pts[0], pts[-1]
        ang = math.atan2(ey - by, ex - bx)
        L = math.hypot(ex - bx, ey - by)
        ca, sa = math.cos(ang), math.sin(ang)
        st = c.style
        out.raw(f'<Shape ID="{sid}" NameU="Dynamic connector" Name="Conector" Type="Shape" LineStyle="0" FillStyle="0" TextStyle="0">')
        out.cell("PinX", (bx + ex) / 2); out.cell("PinY", (by + ey) / 2)
        out.cell("Width", L); out.cell("Height", 0)
        out.cell("LocPinX", L / 2, f="Width*0.5"); out.cell("LocPinY", 0, f="Height*0.5")
        out.cell("Angle", ang); out.cell("FlipX", 0); out.cell("FlipY", 0)
        glue = {}
        for end in ("src", "dst"):
            shape = c.ends[end][0]
            if shape is not None and shape in self.ids and shape.ports():
                port = c.ends[end][1] if c.ends[end][1] is not None else c._chosen.get(end)
                if port is None or port >= len(shape.ports()):
                    p0 = c.ends[end][2]
                    port = min(range(len(shape.ports())), key=lambda i: (shape.port_scene(i) - p0).manhattanLength())
                glue[end] = (self.ids[shape], port)
        for end, cx, cy, xn in (("src", bx, by, "Begin"), ("dst", ex, ey, "End")):
            if end in glue:
                tid, port = glue[end]
                f = f"PAR(PNT(Sheet.{tid}!Connections.X{port + 1},Sheet.{tid}!Connections.Y{port + 1}))"
                out.cell(xn + "X", cx, f=f); out.cell(xn + "Y", cy, f=f)
            else:
                out.cell(xn + "X", cx); out.cell(xn + "Y", cy)
        for end, trig in (("src", "BegTrigger"), ("dst", "EndTrigger")):
            if end in glue:
                out.cell(trig, 2, f=f"_XFTRIGGER(Sheet.{glue[end][0]}!EventXFMod)")
        out.cell("ObjType", 2)
        route = st.get("routing", "orthogonal")
        out.cell("ShapeRouteStyle", {"orthogonal": 1, "straight": 2}.get(route, 1))
        out.cell("ConLineRouteExt", 2 if route == "curved" else 1)
        self._style_cells(dict(st, fill="none"), out, shape=False)
        out.cell("BeginArrow", ARROW_TO_VISIO.get(st.get("start", "none"), 0))
        out.cell("EndArrow", ARROW_TO_VISIO.get(st.get("end", "none"), 0))
        out.cell("BeginArrowSize", 2); out.cell("EndArrowSize", 2)
        if c.text:
            m = c.label.sceneBoundingRect().center()
            mx, my = self._xf(m.x(), m.y())
            vx, vy = mx - bx, my - by
            out.cell("TxtPinX", vx * ca + vy * sa); out.cell("TxtPinY", -vx * sa + vy * ca)
            out.cell("TxtWidth", max(0.5, c.label.boundingRect().width() / PX + 0.1))
            out.cell("TxtHeight", max(0.2, c.label.boundingRect().height() / PX))
            tw_ = max(0.5, c.label.boundingRect().width() / PX + 0.1)
            th_ = max(0.2, c.label.boundingRect().height() / PX)
            out.cell("TxtLocPinX", tw_ / 2, f="TxtWidth*0.5"); out.cell("TxtLocPinY", th_ / 2, f="TxtHeight*0.5")
            out.cell("TxtAngle", -ang)
            out.cell("TextBkgnd", "#FFFFFF")
        self._text_sections(st, out, "center")
        out.raw('<Section N="Geometry" IX="0">'); out.cell("NoFill", 1); out.cell("NoLine", 0)
        out.cell("NoShow", 0); out.cell("NoSnap", 0)
        for i, (x, y) in enumerate(pts, 1):
            vx, vy = x - bx, y - by
            lx, ly = vx * ca + vy * sa, -vx * sa + vy * ca
            out.raw(f'<Row T="{"MoveTo" if i == 1 else "LineTo"}" IX="{i}">'); out.cell("X", lx); out.cell("Y", ly); out.raw("</Row>")
        out.raw("</Section>" + self._text(c.text) + "</Shape>")
        self.connects += [(sid, end, glue[end]) for end in ("src", "dst") if end in glue]
        sid += 1
        for end, kind in (("src", st.get("start")), ("dst", st.get("end"))):
            if kind == "diamond_filled" and len(pts) >= 2:
                tip = pts[0] if end == "src" else pts[-1]
                nxt = pts[1] if end == "src" else pts[-2]
                sid = self._diamond(out, sid, tip, nxt, st)
        for lab, txt in ((c.start_label, c.start_text), (c.end_label, c.end_text)):
            if txt:
                r = lab.sceneBoundingRect().center()
                self._label_shape(out, sid, r.x(), r.y(), txt, st)
                sid += 1
                self.warn("mult", "Textos de multiplicidade gravados como caixas de texto separadas")
        return sid

    # ---------------------------------------------------------------- pages
    def page_xml(self, scene):
        from .items import ShapeItem, ConnectorItem
        from PySide6.QtCore import QRectF
        items = scene.diagram_items()
        rect = QRectF()
        for it in items:
            rect = rect.united(it.sceneBoundingRect())
            for ch in it.childItems():
                if ch.isVisible():
                    rect = rect.united(ch.sceneBoundingRect())
        if rect.isEmpty():
            rect = QRectF(0, 0, 8.5 * PX, 11 * PX)
        m = 0.5 * PX
        rect = rect.adjusted(-m, -m, m, m)
        self.ox, self.oy = rect.left(), rect.top()
        self.page_w, self.page_h = rect.width() / PX, rect.height() / PX
        self.ids = {}
        self.connects = []
        self.page_rels = []
        out = _Out()
        out.raw(f'<?xml version="1.0" encoding="utf-8"?><PageContents xmlns="{NS}" xmlns:r="{RNS}" xml:space="preserve"><Shapes>')
        sid = 1
        groups = set()
        for it in sorted(items, key=lambda i: i.zValue()):
            if it.group:
                groups.add(it.group)
            if isinstance(it, ShapeItem):
                sid = self._shape_xml(it, sid, out)
        for it in sorted(items, key=lambda i: i.zValue()):
            if isinstance(it, ConnectorItem):
                sid = self._connector_xml(it, sid, out)
        out.raw("</Shapes>")
        if groups:
            self.warn("groups", "Agrupamentos do Fluxa não viram grupos do Visio (as formas ficam soltas)")
        if self.connects:
            out.raw("<Connects>")
            for csid, end, (tid, port) in self.connects:
                fc, fp = ("BeginX", 9) if end == "src" else ("EndX", 12)
                out.raw(f'<Connect FromSheet="{csid}" FromCell="{fc}" FromPart="{fp}" ToSheet="{tid}" '
                        f'ToCell="Connections.X{port + 1}" ToPart="{100 + port}"/>')
            out.raw("</Connects>")
        out.raw("</PageContents>")
        return out.text().encode("utf-8"), list(self.page_rels)

    # ---------------------------------------------------------------- document
    def _document_xml(self):
        o = _Out()
        o.raw(f'<?xml version="1.0" encoding="utf-8"?><VisioDocument xmlns="{NS}" xmlns:r="{RNS}" xml:space="preserve">')
        top = ' TopPage="0"' if self.kind != "stencil" else ""
        o.raw(f'<DocumentSettings{top} DefaultTextStyle="0" DefaultLineStyle="0" DefaultFillStyle="0" DefaultGuideStyle="0">'
              '<GlueSettings>9</GlueSettings><SnapSettings>65847</SnapSettings><SnapExtensions>34</SnapExtensions>'
              '<SnapAngles/><DynamicGridEnabled>1</DynamicGridEnabled><ProtectStyles>0</ProtectStyles>'
              '<ProtectShapes>0</ProtectShapes><ProtectMasters>0</ProtectMasters><ProtectBkgnds>0</ProtectBkgnds>'
              '</DocumentSettings>')
        o.raw('<Colors><ColorEntry IX="24" RGB="#7F7F7F"/><ColorEntry IX="25" RGB="#FFFFFF"/></Colors>')
        o.raw('<FaceNames><FaceName NameU="Calibri"/><FaceName NameU="Segoe UI"/></FaceNames>')
        o.raw('<StyleSheets><StyleSheet ID="0" NameU="No Style" IsCustomNameU="1" Name="No Style" IsCustomName="1">')
        for n, v in (("EnableLineProps", 1), ("EnableFillProps", 1), ("EnableTextProps", 1), ("HideForApply", 0),
                     ("LineWeight", 0.01041666666666667), ("LineColor", 0), ("LinePattern", 1), ("Rounding", 0),
                     ("EndArrowSize", 2), ("BeginArrow", 0), ("EndArrow", 0), ("LineCap", 0), ("BeginArrowSize", 2),
                     ("LineColorTrans", 0), ("CompoundType", 0), ("FillForegnd", 1), ("FillBkgnd", 0),
                     ("FillPattern", 1), ("ShdwForegnd", 0), ("ShdwPattern", 0), ("FillForegndTrans", 0),
                     ("FillBkgndTrans", 0), ("ShdwForegndTrans", 0), ("ShapeShdwType", 0), ("ShapeShdwOffsetX", 0),
                     ("ShapeShdwOffsetY", 0), ("ShapeShdwShow", 0), ("LeftMargin", 0.0555555555555556),
                     ("RightMargin", 0.0555555555555556), ("TopMargin", 0.0555555555555556),
                     ("BottomMargin", 0.0555555555555556), ("VerticalAlign", 1), ("TextBkgnd", 0),
                     ("DefaultTabStop", 0.5), ("TextDirection", 0), ("TextBkgndTrans", 0), ("NoObjHandles", 0),
                     ("NonPrinting", 0), ("NoCtlHandles", 0), ("NoAlignBox", 0), ("UpdateAlignBox", 0),
                     ("HideText", 0), ("DynFeedback", 0), ("GlueType", 0), ("WalkPreference", 0),
                     ("BegTrigger", 0), ("EndTrigger", 0), ("ObjType", 0), ("Comment", ""), ("IsDropSource", 0),
                     ("NoLiveDynamics", 0), ("LocalizeMerge", 0), ("NoProofing", 0), ("Calendar", 0),
                     ("LangID", "pt-BR"), ("ShapeKeywords", ""), ("DropOnPageScale", 1)):
            o.cell(n, v)
        o.raw('<Section N="Character"><Row IX="0">')
        for n, v, u in (("Font", "Calibri", None), ("Color", 0, None), ("Style", 0, None), ("Case", 0, None),
                        ("Pos", 0, None), ("FontScale", 1, None), ("Size", 0.1666666666666667, None),
                        ("DblUnderline", 0, None), ("Overline", 0, None), ("Strikethru", 0, None),
                        ("DoubleStrikethrough", 0, None), ("Letterspace", 0, None), ("ColorTrans", 0, None),
                        ("AsianFont", 0, None), ("ComplexScriptFont", 0, None), ("ComplexScriptSize", -1, None),
                        ("LangID", "pt-BR", None)):
            o.cell(n, v, u)
        o.raw('</Row></Section><Section N="Paragraph"><Row IX="0">')
        for n, v in (("IndFirst", 0), ("IndLeft", 0), ("IndRight", 0), ("SpLine", -1.2), ("SpBefore", 0),
                     ("SpAfter", 0), ("HorzAlign", 1), ("Bullet", 0), ("BulletStr", ""), ("BulletFont", 0),
                     ("BulletFontSize", -1), ("TextPosAfterBullet", 0), ("Flags", 0)):
            o.cell(n, v)
        o.raw('</Row></Section></StyleSheet></StyleSheets>')
        o.raw('<DocumentSheet NameU="TheDoc" IsCustomNameU="1" Name="TheDoc" IsCustomName="1" LineStyle="0" FillStyle="0" TextStyle="0">')
        o.cell("OutputFormat", 0); o.cell("LockPreview", 0); o.cell("AddMarkup", 0); o.cell("ViewMarkup", 0)
        o.cell("DocLangID", "pt-BR")
        o.raw("</DocumentSheet></VisioDocument>")
        return o.text().encode("utf-8")

    def _page_sheet(self, w, h):
        o = _Out()
        o.raw('<PageSheet LineStyle="0" FillStyle="0" TextStyle="0">')
        o.cell("PageWidth", w); o.cell("PageHeight", h); o.cell("ShdwOffsetX", 0.125); o.cell("ShdwOffsetY", -0.125)
        o.cell("PageScale", 1, "IN"); o.cell("DrawingScale", 1, "IN"); o.cell("DrawingSizeType", 3)
        o.cell("DrawingScaleType", 0); o.cell("InhibitSnap", 0); o.cell("UIVisibility", 0)
        o.cell("ShdwType", 0); o.cell("ShdwObliqueAngle", 0); o.cell("ShdwScaleFactor", 1)
        o.cell("DrawingResizeType", 1); o.cell("PageShapeSplit", 1)
        o.raw("</PageSheet>")
        return o.text()

    def _rels_xml(self, rels):
        s = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{PNS}">'
        for rid, typ, tgt in rels:
            s += f'<Relationship Id="{rid}" Type="{typ}" Target="{_attr(tgt)}"/>'
        return (s + "</Relationships>").encode("utf-8")

    def _common(self, doc_rels, title):
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.files["docProps/core.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{escape(title)}</dc:title><dc:creator>Fluxa</dc:creator>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>').encode()
        self.files["docProps/app.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties '
            'xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
            'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
            '<Application>Microsoft Visio</Application><AppVersion>16.0000</AppVersion></Properties>').encode()
        self.overrides["docProps/core.xml"] = "application/vnd.openxmlformats-package.core-properties+xml"
        self.overrides["docProps/app.xml"] = "application/vnd.openxmlformats-officedocument.extended-properties+xml"
        self.files["_rels/.rels"] = self._rels_xml([
            ("rId1", R_DOC, "visio/document.xml"),
            ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml"),
            ("rId3", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties", "docProps/app.xml")])
        self.files["visio/document.xml"] = self._document_xml()
        self.overrides["visio/document.xml"] = self.main_ct
        self.files["visio/_rels/document.xml.rels"] = self._rels_xml(doc_rels)

    def _finish(self, path):
        ct = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="{CTNS}">'
        for ext, t in self.defaults.items():
            ct += f'<Default Extension="{ext}" ContentType="{t}"/>'
        for part, t in self.overrides.items():
            ct += f'<Override PartName="/{part}" ContentType="{t}"/>'
        ct += "</Types>"
        tmp = path + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", ct.encode("utf-8"))
            for name in ("_rels/.rels",):
                z.writestr(name, self.files[name])
            for name, data in self.files.items():
                if name != "_rels/.rels":
                    z.writestr(name, data)
        os.replace(tmp, path)

    def write_drawing(self, path, scenes, vba=None, title="Diagrama"):
        doc_rels = [("rId1", R_PAGES, "pages/pages.xml")]
        pages = []
        prels = []
        for n, sc in enumerate(scenes, 1):
            data, rels = self.page_xml(sc)
            self.files[f"visio/pages/page{n}.xml"] = data
            self.overrides[f"visio/pages/page{n}.xml"] = "application/vnd.ms-visio.page+xml"
            if rels:
                self.files[f"visio/pages/_rels/page{n}.xml.rels"] = self._rels_xml(rels)
            pages.append((n, sc.name, self.page_w, self.page_h))
            prels.append((f"rId{n}", R_PAGE, f"page{n}.xml"))
        px = f'<?xml version="1.0" encoding="utf-8"?><Pages xmlns="{NS}" xmlns:r="{RNS}" xml:space="preserve">'
        for n, name, w, h in pages:
            px += f'<Page ID="{n - 1}" NameU="{_attr(name)}" Name="{_attr(name)}" ViewScale="1" ViewCenterX="{_num(w / 2)}" ViewCenterY="{_num(h / 2)}">'
            px += self._page_sheet(w, h) + f'<Rel r:id="rId{n}"/></Page>'
        px += "</Pages>"
        self.files["visio/pages/pages.xml"] = px.encode("utf-8")
        self.overrides["visio/pages/pages.xml"] = "application/vnd.ms-visio.pages+xml"
        self.files["visio/pages/_rels/pages.xml.rels"] = self._rels_xml(prels)
        if vba is not None:
            if self.macro:
                self.files["visio/vbaProject.bin"] = vba
                self.overrides["visio/vbaProject.bin"] = "application/vnd.ms-office.vbaProject"
                doc_rels.append(("rId9", R_VBA, "vbaProject.bin"))
            else:
                self.warn("vba", "As macros VBA do arquivo original não podem ser gravadas neste formato e foram removidas")
        self._common(doc_rels, title)
        self._finish(path)
        return list(self.warnings.values())

    def write_stencil(self, path, items_per_master, vba=None, title="Estêncil"):
        """items_per_master: [(name, ShapeItem)] (items must be live, not necessarily in a scene)."""
        doc_rels = [("rId1", R_MASTERS, "masters/masters.xml")]
        mx = f'<?xml version="1.0" encoding="utf-8"?><Masters xmlns="{NS}" xmlns:r="{RNS}" xml:space="preserve">'
        mrels = []
        for n, (name, item) in enumerate(items_per_master, 1):
            W, H = item.w / PX, item.h / PX
            self.ox, self.oy = item.pos().x() - item.w / 2, item.pos().y() - item.h / 2
            self.page_w, self.page_h = W, H
            self.ids, self.connects, self.page_rels = {}, [], []
            self.img_n = getattr(self, "img_n", 0)
            out = _Out()
            out.raw(f'<?xml version="1.0" encoding="utf-8"?><MasterContents xmlns="{NS}" xmlns:r="{RNS}" xml:space="preserve"><Shapes>')
            self._shape_xml(item, 5, out, local=(W / 2, H / 2))
            out.raw("</Shapes></MasterContents>")
            part = f"visio/masters/master{n}.xml"
            self.files[part] = out.text().encode("utf-8")
            self.overrides[part] = "application/vnd.ms-visio.master+xml"
            if self.page_rels:
                self.files[f"visio/masters/_rels/master{n}.xml.rels"] = self._rels_xml(
                    [(rid, t, tgt) for rid, t, tgt in self.page_rels])
            uid = "{" + str(uuid.uuid4()).upper() + "}"
            mx += (f'<Master ID="{n}" NameU="{_attr(name)}" IsCustomNameU="1" Name="{_attr(name)}" IsCustomName="1" '
                   f'Prompt="" IconSize="1" AlignName="2" MatchByName="0" IconUpdate="1" UniqueID="{uid}" '
                   f'BaseID="{uid}" PatternFlags="0" Hidden="0" MasterType="2">')
            mx += self._page_sheet(W, H) + f'<Rel r:id="rId{n}"/></Master>'
            mrels.append((f"rId{n}", R_MASTER, f"master{n}.xml"))
        mx += "</Masters>"
        self.files["visio/masters/masters.xml"] = mx.encode("utf-8")
        self.overrides["visio/masters/masters.xml"] = "application/vnd.ms-visio.masters+xml"
        self.files["visio/masters/_rels/masters.xml.rels"] = self._rels_xml(mrels)
        if vba is not None and self.macro:
            self.files["visio/vbaProject.bin"] = vba
            self.overrides["visio/vbaProject.bin"] = "application/vnd.ms-office.vbaProject"
            doc_rels.append(("rId9", R_VBA, "vbaProject.bin"))
        self._common(doc_rels, title)
        self._finish(path)
        return list(self.warnings.values())


def write_visio(path, scenes, vba=None, title="Diagrama"):
    ext = os.path.splitext(path)[1].lower()
    w = VisioWriter(ext)
    w.img_n = 0
    if w.kind == "stencil":
        raise ValueError("Use write_stencil para estênceis.")
    return w.write_drawing(path, scenes, vba, title)
