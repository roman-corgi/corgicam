"""The calibration card: how a corgidrp calibration product is shown when pixels are the wrong picture.

:class:`CalibrationView` lays out a :class:`~corgicam.core.calib.CalCard`: the title, its headline values in large
type, a facts grid, the explanation, then any curves (:class:`CurvesPlot`), scatter maps (:class:`ScatterMap`) and
tables. A :class:`~corgicam.ui.pane.ViewPane` shows it in place of the image canvas for products that are not images
(k gain, flux calibration, detector parameters, …) and a one-line banner over the image for those that are (darks,
flats, bad-pixel maps, noise maps).
"""
from __future__ import annotations

import numpy as np
from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import stats
from ..core import stretch as st
from ..core.calib import CalCard, Curves, Scatter, Table, Vectors
from .panels import KeyValueGrid


def _series_colours(pal, n: int) -> list[QtGui.QColor]:
    """Distinct line colours: the palette's accents first, then samples of the Roman blue map."""
    base = [pal.primary if not theming.is_dark(pal.bg) else pal.secondary, pal.action, pal.ok, pal.warn, pal.err, pal.secondary]
    cols = [QtGui.QColor(c) for c in base[:n]]
    if n > len(cols):
        lut = st.lut("roman2", False)
        for t in np.linspace(0.25, 0.95, n - len(cols)):
            r, g, b = lut[int(t * 255)]
            cols.append(QtGui.QColor(int(r), int(g), int(b)))
    return cols


class _Axes:
    """Pixel mapping and tick drawing shared by the two plots."""

    def __init__(self, widget: QtWidgets.QWidget, p: QtGui.QPainter, x0, x1, y0, y1, log_x=False, log_y=False, ml=56, mr=12, mt=20, mb=34):
        self.p, self.fm = p, p.fontMetrics()
        self.plot = QtCore.QRectF(ml, mt, max(10, widget.width() - ml - mr), max(10, widget.height() - mt - mb))
        self.log_x, self.log_y = log_x, log_y
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1

    def sx(self, v):
        return self.plot.left() + (v - self.x0) / (self.x1 - self.x0) * self.plot.width()

    def sy(self, v):
        return self.plot.bottom() - (v - self.y0) / (self.y1 - self.y0) * self.plot.height()

    def frame(self, pal, xlabel: str, ylabel: str, title: str) -> None:
        p, fm = self.p, self.fm
        p.setPen(QtGui.QColor(pal.muted))
        p.drawText(QtCore.QPointF(self.plot.left(), 14), title)
        p.setPen(QtGui.QPen(QtGui.QColor(pal.line), 1))
        p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.drawRect(self.plot)
        p.setPen(QtGui.QColor(pal.muted))
        for t in np.linspace(self.y0, self.y1, 4):
            lab = stats.fmt(10 ** t if self.log_y else t, 4)
            p.drawText(QtCore.QRectF(0, self.sy(t) - 8, self.plot.left() - 4, 16),
                       QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, lab)
        for t in np.linspace(self.x0, self.x1, 5 if self.plot.width() > 360 else 3):
            lab = stats.fmt(10 ** t if self.log_x else t, 4)
            tw = fm.horizontalAdvance(lab)
            p.drawText(QtCore.QPointF(min(self.plot.right() + 10 - tw, max(0, self.sx(t) - tw / 2)), self.plot.bottom() + fm.ascent() + 3), lab)
        if xlabel:
            p.drawText(QtCore.QPointF(self.plot.right() - fm.horizontalAdvance(xlabel), self.plot.bottom() + 2 * fm.ascent() + 6), xlabel)
        if ylabel:
            p.drawText(QtCore.QPointF(self.plot.left() + 4, self.plot.top() + fm.ascent() + 2), ylabel)


class CurvesPlot(QtWidgets.QWidget):
    """Several series on shared axes, with a legend; log axes optional (the non-linearity curves, a PTC, a spectrum)."""

    def __init__(self, curves: Curves, parent=None):
        super().__init__(parent)
        self.curves = curves
        self.setMinimumHeight(190)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setToolTip("\n".join(s.label for s in curves.series) if len(curves.series) > 1 else "")

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        theme = theming.current_theme()
        pal = theme.palette
        p.fillRect(self.rect(), QtGui.QColor(pal.surface))
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        c = self.curves
        tfx = (lambda v: np.log10(v)) if c.log_x else (lambda v: v)
        tfy = (lambda v: np.log10(v)) if c.log_y else (lambda v: v)
        pts = []
        for s in c.series:
            x, y = np.asarray(s.x, dtype=float), np.asarray(s.y, dtype=float)
            ok = np.isfinite(x) & np.isfinite(y)
            if c.log_x:
                ok &= x > 0
            if c.log_y:
                ok &= y > 0
            pts.append((tfx(x[ok]), tfy(y[ok])))
        allx = np.concatenate([x for x, _y in pts]) if pts else np.array([])
        ally = np.concatenate([y for _x, y in pts]) if pts else np.array([])
        if allx.size < 2:
            p.setPen(QtGui.QColor(pal.muted))
            p.drawText(self.rect(), int(QtCore.Qt.AlignmentFlag.AlignCenter), f"{c.title}: nothing to plot")
            p.end()
            return
        x0, x1 = float(allx.min()), float(allx.max())
        y0, y1 = float(ally.min()), float(ally.max())
        if c.marker_y is not None:
            y0, y1 = min(y0, c.marker_y), max(y1, c.marker_y)
        if x1 <= x0:
            x1 = x0 + 1
        if y1 <= y0:                                       # a flat curve sits in the middle
            half = abs(y0) * 0.5 if y0 else 1.0
            y0, y1 = y0 - half, y1 + half
        pad = (y1 - y0) * 0.06
        ax = _Axes(self, p, x0, x1, y0 - pad, y1 + pad, c.log_x, c.log_y)
        ax.frame(pal, c.xlabel, c.ylabel, c.title)
        p.setClipRect(ax.plot.adjusted(0, -1, 1, 1))
        if c.marker_y is not None:
            p.setPen(QtGui.QPen(QtGui.QColor(pal.muted), 1, QtCore.Qt.PenStyle.DotLine))
            p.drawLine(QtCore.QPointF(ax.plot.left(), ax.sy(c.marker_y)), QtCore.QPointF(ax.plot.right(), ax.sy(c.marker_y)))
        for xv, lab in c.vlines:
            xt = tfx(xv) if (not c.log_x or xv > 0) else None
            if xt is None or not (x0 <= xt <= x1):
                continue
            p.setPen(QtGui.QPen(QtGui.QColor(pal.muted), 1, QtCore.Qt.PenStyle.DotLine))
            p.drawLine(QtCore.QPointF(ax.sx(xt), ax.plot.top()), QtCore.QPointF(ax.sx(xt), ax.plot.bottom()))
            p.setPen(QtGui.QColor(pal.muted))
            p.drawText(QtCore.QPointF(ax.sx(xt) + 3, ax.plot.bottom() - 4), lab)
        cols = _series_colours(pal, len(c.series))
        order = list(range(len(pts)))
        if c.highlight is not None and 0 <= c.highlight < len(pts):
            order.remove(c.highlight)
            order.append(c.highlight)                       # the highlighted series on top
        for k in order:
            (x, y), col = pts[k], QtGui.QColor(cols[k])
            if x.size == 0:
                continue
            heavy = c.highlight is not None and k == c.highlight
            if c.highlight is not None and not heavy:
                col.setAlpha(110)
            path = QtGui.QPainterPath()
            path.moveTo(ax.sx(x[0]), ax.sy(y[0]))
            for xi, yi in zip(x[1:], y[1:]):
                path.lineTo(ax.sx(xi), ax.sy(yi))
            p.setPen(QtGui.QPen(col, 2.6 if heavy else 1.4))
            p.drawPath(path)
            if x.size < 40:
                p.setBrush(col)
                for xi, yi in zip(x, y):
                    p.drawEllipse(QtCore.QPointF(ax.sx(xi), ax.sy(yi)), 2.0, 2.0)
                p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        p.setClipping(False)
        # legend on the title line, right-aligned, for a few series
        if 1 < len(c.series) <= 8:
            fm = p.fontMetrics()
            ly = 14
            lx = ax.plot.right()
            for s, col in reversed(list(zip(c.series, cols))):
                tw = fm.horizontalAdvance(s.label)
                lx -= tw
                p.setPen(QtGui.QColor(pal.muted))
                p.drawText(QtCore.QPointF(lx, ly), s.label)
                lx -= 20
                p.setPen(QtGui.QPen(col, 2))
                p.drawLine(QtCore.QPointF(lx, ly - fm.ascent() / 2), QtCore.QPointF(lx + 14, ly - fm.ascent() / 2))
                lx -= 12
        p.end()


class ScatterMap(QtWidgets.QWidget):
    """Points at (x, y), coloured by a value on the Roman map with a small colour bar (core throughput, ND filter OD,
    trap positions); equal axes for pixel maps."""

    def __init__(self, scatter: Scatter, parent=None):
        super().__init__(parent)
        self.scatter = scatter
        self.setMinimumHeight(330 if scatter.equal else 220)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        theme = theming.current_theme()
        pal = theme.palette
        p.fillRect(self.rect(), QtGui.QColor(pal.surface))
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        s = self.scatter
        x, y = np.asarray(s.x, dtype=float), np.asarray(s.y, dtype=float)
        c = None if s.c is None else np.asarray(s.c, dtype=float)
        ok = np.isfinite(x) & np.isfinite(y)
        if c is not None:
            ok &= np.isfinite(c)
        if ok.sum() == 0:
            p.setPen(QtGui.QColor(pal.muted))
            p.drawText(self.rect(), int(QtCore.Qt.AlignmentFlag.AlignCenter), f"{s.title}: nothing to plot")
            p.end()
            return
        x, y = x[ok], y[ok]
        c = None if c is None else c[ok]
        x0, x1, y0, y1 = float(x.min()), float(x.max()), float(y.min()), float(y.max())
        if s.centre is not None:
            x0, x1, y0, y1 = min(x0, s.centre[0]), max(x1, s.centre[0]), min(y0, s.centre[1]), max(y1, s.centre[1])
        if x1 <= x0:
            x0, x1 = x0 - 1, x1 + 1
        if y1 <= y0:
            y0, y1 = y0 - 1, y1 + 1
        padx, pady = (x1 - x0) * 0.06, (y1 - y0) * 0.06
        x0, x1, y0, y1 = x0 - padx, x1 + padx, y0 - pady, y1 + pady
        mr = 84 if c is not None else 12
        ax = _Axes(self, p, x0, x1, y0, y1, mr=mr)
        if s.equal:                                     # same scale on both axes: shrink the plot to the data's aspect
            k = min(ax.plot.width() / (x1 - x0), ax.plot.height() / (y1 - y0))
            w, h = (x1 - x0) * k, (y1 - y0) * k
            ax.plot = QtCore.QRectF(ax.plot.left(), ax.plot.top() + 0.5 * (ax.plot.height() - h), w, h)
        ax.frame(pal, s.xlabel, s.ylabel, s.title)
        p.setClipRect(ax.plot.adjusted(0, -1, 1, 1))
        lut = st.lut("roman2", False)
        if c is not None:
            lo, hi = float(c.min()), float(c.max())
            if hi <= lo:
                hi = lo + 1
            idx = ((c - lo) / (hi - lo) * 255).astype(int)
        line = QtGui.QColor(pal.primary if not theming.is_dark(pal.bg) else pal.secondary)
        r = 3.5 if x.size < 400 else 2.0
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        for i in range(x.size):
            if c is not None:
                rr, gg, bb = lut[idx[i]]
                p.setBrush(QtGui.QColor(int(rr), int(gg), int(bb)))
            else:
                p.setBrush(line)
            p.drawEllipse(QtCore.QPointF(ax.sx(x[i]), ax.sy(y[i])), r, r)
        if s.centre is not None:
            p.setPen(QtGui.QPen(QtGui.QColor(pal.action), 1.2))
            cxp, cyp = ax.sx(s.centre[0]), ax.sy(s.centre[1])
            p.drawLine(QtCore.QPointF(cxp - 7, cyp), QtCore.QPointF(cxp + 7, cyp))
            p.drawLine(QtCore.QPointF(cxp, cyp - 7), QtCore.QPointF(cxp, cyp + 7))
        p.setClipping(False)
        if c is not None:                              # colour bar at the right
            _colour_bar(p, pal, lut, QtCore.QRectF(ax.plot.right() + 10, ax.plot.top(), 10, ax.plot.height()), lo, hi, s.clabel)
        p.end()


def _colour_bar(p: QtGui.QPainter, pal, lut, rect: QtCore.QRectF, lo: float, hi: float, label: str) -> None:
    """A vertical colour bar with its end values and a label under it."""
    img = QtGui.QImage(1, 256, QtGui.QImage.Format.Format_RGB32)
    for j in range(256):
        rr, gg, bb = lut[255 - j]
        img.setPixel(0, j, QtGui.qRgb(int(rr), int(gg), int(bb)))
    p.drawImage(rect, img)
    p.setPen(QtGui.QPen(QtGui.QColor(pal.line), 1))
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.drawRect(rect)
    p.setPen(QtGui.QColor(pal.muted))
    fm = p.fontMetrics()
    p.drawText(QtCore.QPointF(rect.right() + 4, rect.top() + fm.ascent()), stats.fmt(hi, 2))
    p.drawText(QtCore.QPointF(rect.right() + 4, rect.bottom()), stats.fmt(lo, 2))
    if label:
        p.drawText(QtCore.QPointF(rect.left(), rect.bottom() + fm.ascent() + 4), label)


class VectorMap(QtWidgets.QWidget):
    """Arrows on a grid (the astrometric distortion map): each arrow points the way a position moves, its length
    scaled so the longest is just under the grid spacing, coloured by magnitude; a reference arrow gives the scale."""

    def __init__(self, vectors: Vectors, parent=None):
        super().__init__(parent)
        self.vectors = vectors
        self.setMinimumHeight(380)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)

    @staticmethod
    def _arrow(p: QtGui.QPainter, x0: float, y0: float, x1: float, y1: float) -> None:
        p.drawLine(QtCore.QPointF(x0, y0), QtCore.QPointF(x1, y1))
        L = np.hypot(x1 - x0, y1 - y0)
        if L < 2:
            return
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        h = min(6.0, 0.4 * L)
        head = QtGui.QPolygonF([QtCore.QPointF(x1, y1), QtCore.QPointF(x1 - h * ux + 0.5 * h * uy, y1 - h * uy - 0.5 * h * ux),
                                QtCore.QPointF(x1 - h * ux - 0.5 * h * uy, y1 - h * uy + 0.5 * h * ux)])
        p.drawPolygon(head)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        theme = theming.current_theme()
        pal = theme.palette
        p.fillRect(self.rect(), QtGui.QColor(pal.surface))
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        v = self.vectors
        x, y, dx, dy = (np.asarray(a, dtype=float) for a in (v.x, v.y, v.dx, v.dy))
        ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(dx) & np.isfinite(dy)
        if ok.sum() == 0:
            p.setPen(QtGui.QColor(pal.muted))
            p.drawText(self.rect(), int(QtCore.Qt.AlignmentFlag.AlignCenter), f"{v.title}: nothing to plot")
            p.end()
            return
        x, y, dx, dy = x[ok], y[ok], dx[ok], dy[ok]
        mag = np.hypot(dx, dy)
        x0, x1, y0, y1 = v.extent if v.extent else (float(x.min()), float(x.max()), float(y.min()), float(y.max()))
        ax = _Axes(self, p, x0, x1, y0, y1, mr=84, mb=48)
        k = min(ax.plot.width() / (x1 - x0), ax.plot.height() / (y1 - y0))      # equal axes, square for a square frame
        w, h = (x1 - x0) * k, (y1 - y0) * k
        ax.plot = QtCore.QRectF(ax.plot.left(), ax.plot.top() + 0.5 * (ax.plot.height() - h), w, h)
        ax.frame(pal, v.xlabel, v.ylabel, v.title)
        xs = np.unique(x)
        spacing_px = (xs[1] - xs[0]) * k if xs.size > 1 else 30.0
        longest = float(mag.max()) if mag.max() > 0 else 1.0
        scale = 0.85 * spacing_px / longest                                    # screen px per unit of distortion
        lut = st.lut("roman2", False)
        lo, hi = 0.0, longest
        idx = np.clip((mag / hi * 255).astype(int), 0, 255)
        p.setClipRect(ax.plot.adjusted(-2, -2, 2, 2))
        for i in range(x.size):
            rr, gg, bb = lut[idx[i]]
            col = QtGui.QColor(int(rr), int(gg), int(bb))
            p.setPen(QtGui.QPen(col, 1.3))
            p.setBrush(col)
            sx, sy = ax.sx(x[i]), ax.sy(y[i])
            p.drawEllipse(QtCore.QPointF(sx, sy), 1.2, 1.2)
            self._arrow(p, sx, sy, sx + dx[i] * scale, sy - dy[i] * scale)   # image y up on screen
        p.setClipping(False)
        _colour_bar(p, pal, lut, QtCore.QRectF(ax.plot.right() + 10, ax.plot.top(), 10, ax.plot.height()), lo, hi, f"|Δ| ({v.unit})")
        # the reference arrow under the plot, left
        fm = p.fontMetrics()
        ref = 10 ** np.floor(np.log10(longest)) if longest > 0 else 1.0
        if ref * scale < 18:
            ref *= 5 if ref * 5 * scale < spacing_px * 2 else 2
        ry = self.height() - 6
        rx = ax.plot.left()
        p.setPen(QtGui.QPen(QtGui.QColor(pal.text), 1.3))
        p.setBrush(QtGui.QColor(pal.text))
        self._arrow(p, rx, ry - fm.ascent() / 2, rx + ref * scale, ry - fm.ascent() / 2)
        p.setPen(QtGui.QColor(pal.muted))
        p.drawText(QtCore.QPointF(rx + ref * scale + 8, ry), f"= {stats.fmt(float(ref), 3)} {v.unit}")
        p.end()


def _table_widget(t: Table) -> QtWidgets.QTableWidget:
    w = QtWidgets.QTableWidget(len(t.cells), len(t.columns))
    w.setHorizontalHeaderLabels(t.columns)
    w.verticalHeader().setVisible(False)
    w.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
    w.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
    w.setAlternatingRowColors(True)
    w.setProperty("role", "data")
    for i, row in enumerate(t.cells):
        for j, text in enumerate(row):
            item = QtWidgets.QTableWidgetItem(str(text))
            item.setTextAlignment(int(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter))
            w.setItem(i, j, item)
    w.resizeColumnsToContents()
    w.horizontalHeader().setStretchLastSection(False)
    w.setSizeAdjustPolicy(QtWidgets.QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents)
    rows_h = w.horizontalHeader().height() + sum(w.rowHeight(i) for i in range(min(len(t.cells), 12))) + 6
    w.setMinimumHeight(min(rows_h, 320))
    w.setMaximumHeight(max(min(rows_h, 320), 60))
    w.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)
    return w


class CalibrationView(QtWidgets.QScrollArea):
    """A scrolling page for one :class:`CalCard`: title, big values, facts, note, then the plots and tables."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setProperty("role", "cal_view")
        self.card: CalCard | None = None
        self._body: QtWidgets.QWidget | None = None
        self.plots: list[QtWidgets.QWidget] = []
        self.tables: list[QtWidgets.QTableWidget] = []
        self.set_card(None)

    def set_card(self, card: CalCard | None) -> None:
        self.card = card
        body = QtWidgets.QWidget()
        body.setProperty("role", "cal_body")
        lay = QtWidgets.QVBoxLayout(body)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(8)
        self.plots, self.tables = [], []
        if card is not None:
            title = QtWidgets.QLabel(card.title)
            title.setProperty("role", "cal_title")
            title.setWordWrap(True)
            lay.addWidget(title)
            sub = QtWidgets.QLabel(f"{card.kind}  ·  {card.datatype}")
            sub.setProperty("role", "muted")
            lay.addWidget(sub)
            if card.big:
                row = QtWidgets.QHBoxLayout()
                row.setSpacing(28)
                for label, value, unit in card.big:
                    row.addWidget(self._big(label, value, unit))
                row.addStretch(1)
                lay.addLayout(row)
            if card.note:
                note = QtWidgets.QLabel(card.note)
                note.setProperty("role", "cal_note")
                note.setWordWrap(True)
                note.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
                lay.addWidget(note)
            if card.facts:
                grid = KeyValueGrid(mono=True)
                for label, value, tip in card.facts:
                    grid.set(label, value, tip)
                lay.addWidget(grid)
            for cv in card.curves:
                w = CurvesPlot(cv)
                self.plots.append(w)
                lay.addWidget(w)
            for sc in card.scatters:
                w = ScatterMap(sc)
                self.plots.append(w)
                lay.addWidget(w)
            for vf in card.vectors:
                w = VectorMap(vf)
                self.plots.append(w)
                lay.addWidget(w)
            for t in card.tables:
                cap = QtWidgets.QLabel(t.title + (f"  —  {t.note}" if t.note else ""))
                cap.setProperty("role", "muted")
                cap.setWordWrap(True)
                lay.addWidget(cap)
                w = _table_widget(t)
                self.tables.append(w)
                lay.addWidget(w, 0, QtCore.Qt.AlignmentFlag.AlignLeft)   # the table hugs its columns
        lay.addStretch(1)
        self.setWidget(body)
        self._body = body

    @staticmethod
    def _big(label: str, value: str, unit: str) -> QtWidgets.QWidget:
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        val = QtWidgets.QLabel(value if value else label)
        val.setProperty("role", "cal_big")
        val.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        cap = QtWidgets.QLabel((f"{label}  {unit}".strip() if value else unit) or "")
        cap.setProperty("role", "cal_biglabel")
        v.addWidget(val)
        v.addWidget(cap)
        return box

    def texts(self) -> list[str]:
        """Every label's text on the page, top to bottom (for tests)."""
        return [w.text() for w in self._body.findChildren(QtWidgets.QLabel)] if self._body else []
