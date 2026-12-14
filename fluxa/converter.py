"""Batch converter: Visio files -> .fluxa (and stencils -> library packs)."""
import base64
import datetime
import json
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget, QTableWidgetItem,
                               QFileDialog, QLabel, QCheckBox, QLineEdit, QHeaderView, QApplication, QMessageBox,
                               QAbstractItemView)

from . import visio as V

EXTS = V.VISIO_EXTS


def convert_file(src, outdir, stencils_to_library=True):
    """Convert one file. Returns a result dict (never raises)."""
    name = os.path.basename(src)
    ext = os.path.splitext(src)[1].lower()
    res = {"file": name, "status": "", "detail": "", "out": "", "shapes": 0, "connectors": 0}
    try:
        kind, detail = V.detect(src)
        if kind == "legacy":
            res["status"] = "Não suportado"
            res["detail"] = f"{detail}: salve como .vsdx no Visio e converta de novo."
            return res
        if kind != "visio":
            res["status"] = "Ignorado"
            res["detail"] = "Não é um arquivo do Visio."
            return res
        if V.FORMATS[ext][0] == "stencil":
            if not stencils_to_library:
                res["status"] = "Ignorado"
                res["detail"] = "Estêncil (importação para a biblioteca desativada)."
                return res
            from .library import import_stencil
            n, notes = import_stencil(src, os.path.splitext(name)[0])
            res["status"] = "Importado para a biblioteca"
            res["shapes"] = n
            res["detail"] = "; ".join(notes) or f"{n} formas no pacote “{os.path.splitext(name)[0]}”."
            return res
        r = V.VisioReader(src)
        data = r.read()
        if r.vba:
            data["extras"] = {"vba": base64.b64encode(r.vba).decode()}
        out = os.path.join(outdir, os.path.splitext(name)[0] + ".fluxa")
        n = 2
        while os.path.exists(out):
            out = os.path.join(outdir, f"{os.path.splitext(name)[0]} ({n}).fluxa")
            n += 1
        with open(out + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(out + ".tmp", out)
        rep = r.report
        res.update(status="Convertido" if not (rep["approx"] or rep["lost"]) else "Convertido com observações",
                   out=out, shapes=rep["shapes"] + rep["images"], connectors=rep["connectors"])
        notes = rep["approx"] + ["Não reproduzido: " + x for x in rep["lost"]] + rep["info"]
        res["detail"] = "; ".join(notes) or "Conversão fiel."
        res["report"] = rep
    except V.LegacyFormatError as ex:
        res["status"] = "Não suportado"
        res["detail"] = str(ex)
    except Exception as ex:
        res["status"] = "Erro"
        res["detail"] = str(ex)
    return res


class ConverterDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle("Converter arquivos do Visio para Fluxa")
        self.resize(860, 480)
        lay = QVBoxLayout(self)
        intro = QLabel("Converte desenhos e modelos do Visio (.vsdx, .vsdm, .vstx, .vstm) em diagramas .fluxa "
                       "editáveis, mantendo formas, textos, cores, conectores ligados, imagens e páginas. "
                       "Estênceis (.vssx, .vssm) viram pacotes da biblioteca. Formatos binários antigos "
                       "(.vsd, .vdw) são listados como não suportados.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        b1 = QPushButton("Adicionar arquivos…"); b1.clicked.connect(self.add_files)
        b2 = QPushButton("Adicionar pasta…"); b2.clicked.connect(self.add_folder)
        b3 = QPushButton("Limpar"); b3.clicked.connect(self.clear)
        row.addWidget(b1); row.addWidget(b2); row.addWidget(b3); row.addStretch(1)
        lay.addLayout(row)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Arquivo", "Situação", "Formas", "Conectores", "Detalhes"])
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.cellDoubleClicked.connect(self.open_row)
        lay.addWidget(self.table, 1)
        orow = QHBoxLayout()
        orow.addWidget(QLabel("Pasta de destino:"))
        self.outdir = QLineEdit()
        self.outdir.setPlaceholderText("Mesma pasta de cada arquivo")
        orow.addWidget(self.outdir, 1)
        bo = QPushButton("Escolher…"); bo.clicked.connect(self.pick_out)
        orow.addWidget(bo)
        lay.addLayout(orow)
        self.chk_st = QCheckBox("Importar estênceis para a biblioteca")
        self.chk_st.setChecked(True)
        lay.addWidget(self.chk_st)
        brow = QHBoxLayout()
        self.status = QLabel("")
        brow.addWidget(self.status, 1)
        self.b_rep = QPushButton("Salvar relatório…"); self.b_rep.clicked.connect(self.save_report); self.b_rep.setEnabled(False)
        self.b_go = QPushButton("Converter"); self.b_go.clicked.connect(self.run); self.b_go.setDefault(True)
        bc = QPushButton("Fechar"); bc.clicked.connect(self.accept)
        brow.addWidget(self.b_rep); brow.addWidget(self.b_go); brow.addWidget(bc)
        lay.addLayout(brow)
        self.files = []
        self.results = []

    def _add(self, paths):
        for p in paths:
            if p not in self.files:
                self.files.append(p)
                r = self.table.rowCount()
                self.table.insertRow(r)
                self.table.setItem(r, 0, QTableWidgetItem(os.path.basename(p)))
                self.table.item(r, 0).setToolTip(p)
                for c in range(1, 5):
                    self.table.setItem(r, c, QTableWidgetItem("" if c != 1 else "Pendente"))
        self.status.setText(f"{len(self.files)} arquivo(s) na lista")

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Arquivos do Visio", self.window.settings.value("lastDir", ""),
                                                "Arquivos do Visio (" + " ".join("*" + e for e in EXTS) + ")")
        self._add(paths)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta com arquivos do Visio", self.window.settings.value("lastDir", ""))
        if not d:
            return
        found = []
        for root, _, names in os.walk(d):
            for n in sorted(names):
                if os.path.splitext(n)[1].lower() in EXTS:
                    found.append(os.path.join(root, n))
        if not found:
            QMessageBox.information(self, "Converter", "Nenhum arquivo do Visio encontrado nessa pasta.")
        self._add(found)

    def clear(self):
        self.files = []
        self.results = []
        self.table.setRowCount(0)
        self.status.setText("")

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Pasta de destino", self.outdir.text() or "")
        if d:
            self.outdir.setText(d)

    def run(self):
        if not self.files:
            self.add_files()
            if not self.files:
                return
        self.b_go.setEnabled(False)
        self.results = []
        ok = 0
        for i, f in enumerate(self.files):
            self.table.item(i, 1).setText("Convertendo…")
            QApplication.processEvents()
            out = self.outdir.text().strip() or os.path.dirname(f)
            os.makedirs(out, exist_ok=True)
            r = convert_file(f, out, self.chk_st.isChecked())
            r["path"] = f
            self.results.append(r)
            self.table.item(i, 1).setText(r["status"])
            self.table.item(i, 2).setText(str(r.get("shapes", "")))
            self.table.item(i, 3).setText(str(r.get("connectors", "")))
            self.table.item(i, 4).setText(r["detail"])
            self.table.item(i, 4).setToolTip(r["detail"] + (f"\n\nSaída: {r['out']}" if r.get("out") else ""))
            if r["status"].startswith(("Convertido", "Importado")):
                ok += 1
        if any(r["status"] == "Importado para a biblioteca" for r in self.results):
            self.window.library.rebuild()
        self.status.setText(f"Concluído: {ok} de {len(self.files)} arquivo(s). Dê duplo clique numa linha para abrir.")
        self.b_go.setEnabled(True)
        self.b_rep.setEnabled(True)

    def open_row(self, row, col):
        if row < len(self.results) and self.results[row].get("out"):
            if self.window.maybe_save():
                self.window.open_path(self.results[row]["out"])
                self.accept()

    def save_report(self):
        path, _ = QFileDialog.getSaveFileName(self, "Salvar relatório", "relatorio-conversao.txt", "Texto (*.txt)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"Relatório de conversão Visio → Fluxa — {datetime.datetime.now():%d/%m/%Y %H:%M}\n\n")
            for r in self.results:
                f.write(f"{r['path']}\n  Situação: {r['status']}\n  Formas: {r.get('shapes', '')}  "
                        f"Conectores: {r.get('connectors', '')}\n  Saída: {r.get('out', '-')}\n  Detalhes: {r['detail']}\n\n")
