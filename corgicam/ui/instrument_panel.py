"""The instrument configuration of the shown file, drawn like corgisim_gui's Setup View strip.

:class:`OpticalTrainStrip` paints the eight mechanism cells from :func:`core.instrument.train_cells`;
:class:`InstrumentPanel` puts it beside a short facts list (:func:`core.instrument.summary`). The
panel updates lazily: ``set_header`` stores the header and only repaints while visible.
"""
from __future__ import annotations

from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import instrument
from . import glyphs


def _colors(theme) -> dict:
    p = theme.palette
    dark = theming.is_dark(p.bg)
    return {
        "line": p.text if not dark else p.muted,
        "fill": theming.mix(p.surface, p.secondary, 0.35) if not dark else theming.mix(p.surface, p.secondary, 0.45),
        "dark": p.primary if not dark else theming.mix(p.bg, "#000000", 0.5),
        "text": p.text, "muted": p.muted, "accent": p.action,
        "ok": p.ok, "warn": p.warn, "err": p.err,
        "surface": p.surface, "bg": p.bg, "line_soft": p.line, "secondary": p.secondary,
    }


class OpticalTrainStrip(QtWidgets.QWidget):
    """The row of mechanism cells; hovering a cell shows the keywords behind it."""

    CELL_W, CELL_H, GAP = 112, 150, 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cells: list[instrument.TrainCell] = []
        self._rects: list[QtCore.QRectF] = []
        self._hover = -1
        self.setMouseTracking(True)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(self.CELL_H + 8)

    def sizeHint(self):
        return QtCore.QSize(8 * self.CELL_W + 7 * self.GAP + 16, self.CELL_H + 8)

    @property
    def cells(self) -> list[instrument.TrainCell]:
        return list(self._cells)

    def set_cells(self, cells: list[instrument.TrainCell]) -> None:
        self._cells = list(cells)
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position() if hasattr(event, "position") else event.pos()
        idx = -1
        for i, r in enumerate(self._rects):
            if r.contains(QtCore.QPointF(pos)):
                idx = i
        if idx != self._hover:
            self._hover = idx
            cell = self._cells[idx] if idx >= 0 else None
            self.setToolTip((f"{cell.title}: {cell.name}\n{cell.detail}" + (f"\n\n{cell.tooltip}" if cell.tooltip else "")) if cell else "")
            self.update()

    def leaveEvent(self, event):
        self._hover = -1
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        theme = theming.current_theme()
        col = _colors(theme)
        fonts = theming.theme_fonts(theme)
        n = len(self._cells)
        self._rects = []
        if not n:
            p.setPen(QtGui.QColor(col["muted"]))
            p.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "no file shown")
            p.end()
            return
        avail = self.width() - 16
        cw = min(self.CELL_W, max(64, (avail - (n - 1) * self.GAP) // n))
        total = n * cw + (n - 1) * self.GAP
        x = (self.width() - total) / 2
        y = 4
        glyph_h = cw * 0.66
        title_font = QtGui.QFont(fonts["ui"], max(8, theme.type.size - 2))
        title_font.setWeight(QtGui.QFont.Weight.DemiBold)
        name_font = QtGui.QFont(fonts["data"], max(8, theme.type.size - 1))
        name_font.setWeight(QtGui.QFont.Weight.Bold)
        detail_font = QtGui.QFont(fonts["ui"], max(7, theme.type.size - 3))
        for i, cell in enumerate(self._cells):
            rect = QtCore.QRectF(x, y, cw, self.CELL_H)
            self._rects.append(rect)
            bg = QtGui.QColor(col["surface"])
            if i == self._hover:
                bg = QtGui.QColor(theming.mix(col["surface"], col["secondary"], 0.15))
            p.setPen(QtGui.QPen(QtGui.QColor(col["line_soft"]), 1))
            p.setBrush(bg)
            p.drawRoundedRect(rect, theme.shape.radius, theme.shape.radius)
            p.setPen(QtGui.QColor(col["muted"]))
            p.setFont(title_font)
            p.drawText(QtCore.QRectF(rect.left(), rect.top() + 4, cw, 16), QtCore.Qt.AlignmentFlag.AlignCenter,
                       theming.label_text(cell.title, theme) if theme.type.label_case != "upper" else cell.title.upper())
            grect = QtCore.QRectF(rect.left() + (cw - glyph_h) / 2, rect.top() + 22, glyph_h, glyph_h)
            gcol = dict(col)
            if cell.status in ("off", "missing"):
                gcol["fill"] = theming.mix(col["surface"], col["line_soft"], 0.5)
                gcol["accent"] = col["muted"]
            self._paint_glyph(p, grect, cell, gcol)
            p.setPen(QtGui.QColor(col["text"] if cell.status != "missing" else col["muted"]))
            nf = QtGui.QFont(name_font)
            while nf.pointSize() > 7 and QtGui.QFontMetrics(nf).horizontalAdvance(cell.name) > cw - 8:
                nf.setPointSize(nf.pointSize() - 1)
            p.setFont(nf)
            fm = QtGui.QFontMetrics(nf)
            name = fm.elidedText(cell.name, QtCore.Qt.TextElideMode.ElideMiddle, int(cw - 6))
            p.drawText(QtCore.QRectF(rect.left(), rect.top() + 24 + glyph_h, cw, 18), QtCore.Qt.AlignmentFlag.AlignCenter, name)
            p.setPen(QtGui.QColor(col["muted"]))
            p.setFont(detail_font)
            fm = QtGui.QFontMetrics(detail_font)
            for li, line in enumerate(cell.detail.split("\n")[:2]):
                detail = fm.elidedText(line, QtCore.Qt.TextElideMode.ElideRight, int(cw - 6))
                p.drawText(QtCore.QRectF(rect.left(), rect.top() + 42 + glyph_h + li * 13, cw, 14), QtCore.Qt.AlignmentFlag.AlignCenter, detail)
            if i < n - 1:
                glyphs.paint_arrow(p, rect.right() + 4, rect.right() + self.GAP - 4, rect.top() + 22 + glyph_h / 2, col)
            x += cw + self.GAP
        p.end()

    @staticmethod
    def _paint_glyph(p, rect, cell: instrument.TrainCell, col: dict) -> None:
        k = cell.key
        if k == "DM":
            glyphs.paint_dm(p, rect, col, active=cell.extra.get("active", True))
        elif k == "SPAM":
            glyphs.paint_spam(p, rect, cell.name, col)
        elif k == "FPAM":
            glyphs.paint_fpam(p, rect, cell.name, cell.extra.get("family", ""), cell.extra.get("rotated", False), col)
        elif k == "LSAM":
            glyphs.paint_lsam(p, rect, cell.name, col)
        elif k == "FSAM":
            glyphs.paint_fsam(p, rect, cell.name, col, cell.extra.get("radius_mas"), cell.extra.get("slit"))
        elif k == "CFAM":
            glyphs.paint_cfam(p, rect, cell.extra.get("filter"), col)
        elif k == "DPAM":
            glyphs.paint_dpam(p, rect, cell.name, col)
        elif k == "EXCAM":
            glyphs.paint_excam(p, rect, col, cell.extra.get("shape"), cell.extra.get("regions"))


class InstrumentPanel(QtWidgets.QWidget):
    """The strip with the optical facts (filter, λ/D, dark hole, DPAM, exposure) beside it, in one scroll area so a
    narrow viewer scrolls the whole row. ``set_header(header, shape)``; cheap when hidden."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._header = None
        self._shape = None
        self._dirty = False
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        self.strip = OpticalTrainStrip()
        # the strip keeps its full width; a narrow window gets a scroll bar under it instead of squeezed cells
        self.strip.setMinimumWidth(self.strip.sizeHint().width())
        self.body = QtWidgets.QWidget()
        body_lay = QtWidgets.QHBoxLayout(self.body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(12)
        body_lay.addWidget(self.strip)          # natural width; the facts follow, spare room stays at the right
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidget(self.body)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.scroll.setFixedHeight(self.strip.minimumHeight() + self.scroll.horizontalScrollBar().sizeHint().height())
        self.scroll.viewport().setAutoFillBackground(False)
        self.strip.setAutoFillBackground(False)
        self.body.setAutoFillBackground(False)
        lay.addWidget(self.scroll, 1)
        facts = QtWidgets.QWidget()
        facts.setProperty("role", "readout")
        self.facts = QtWidgets.QGridLayout(facts)
        self.facts.setContentsMargins(8, 4, 8, 4)
        self.facts.setHorizontalSpacing(10)
        self.facts.setVerticalSpacing(1)
        self.facts.setColumnStretch(1, 1)
        self.facts.setRowStretch(99, 1)      # rows stay at the top when there are few
        facts.setMinimumWidth(290)
        facts.setMaximumWidth(340)
        body_lay.addWidget(facts)
        body_lay.addStretch(1)
        self._fact_rows: list[tuple[QtWidgets.QLabel, QtWidgets.QLabel]] = []

    def set_header(self, header, shape: tuple[int, int] | None) -> None:
        self._header, self._shape = header, shape
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def refresh(self) -> None:
        self._dirty = False
        if self._header is None:
            self.strip.set_cells([])
            rows = []
        else:
            self.strip.set_cells(instrument.train_cells(self._header, self._shape))
            rows = instrument.summary(self._header, self._shape)
        while len(self._fact_rows) < len(rows):
            k = QtWidgets.QLabel("")
            k.setProperty("role", "readout_key")
            k.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignTop)
            v = QtWidgets.QLabel("")
            v.setProperty("role", "readout_value")
            v.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop)
            v.setWordWrap(True)
            v.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            r = len(self._fact_rows)
            self.facts.addWidget(k, r, 0)
            self.facts.addWidget(v, r, 1)
            self._fact_rows.append((k, v))
        for i, (k, v) in enumerate(self._fact_rows):
            if i < len(rows):
                k.setText(rows[i][0])
                v.setText(rows[i][1])
                k.setVisible(True)
                v.setVisible(True)
            else:
                k.setVisible(False)
                v.setVisible(False)
        self.strip.update()
