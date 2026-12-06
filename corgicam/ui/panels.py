"""The small panels around the canvas: readout strip, panner, magnifier, colour bar, cuts plot, statistics, frame list."""
from __future__ import annotations

import math
import os

import numpy as np
from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import cgi, instrument, stats
from ..core import stretch as st
from . import render
from .widgets.themed import ElidedLabel


# --------------------------------------------------------------------------- readout grid
class KeyValueGrid(QtWidgets.QWidget):
    """Two columns of labels; ``set(key, value)`` creates rows on demand, in insertion order."""

    def __init__(self, parent=None, keys: list[str] | None = None, mono: bool = True):
        super().__init__(parent)
        self.setProperty("role", "readout")
        self._grid = QtWidgets.QGridLayout(self)
        self._grid.setContentsMargins(6, 4, 6, 4)
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(1)
        self._grid.setColumnStretch(1, 1)
        self._rows: dict[str, tuple[QtWidgets.QLabel, QtWidgets.QLabel]] = {}
        self._mono = mono
        for k in keys or []:
            self._row(k)

    def _row(self, key: str) -> tuple[QtWidgets.QLabel, QtWidgets.QLabel]:
        if key in self._rows:
            return self._rows[key]
        k = QtWidgets.QLabel(key)
        k.setProperty("role", "readout_key")
        v = QtWidgets.QLabel("")
        v.setProperty("role", "readout_value" if self._mono else "value")
        v.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        v.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        r = len(self._rows)
        self._grid.addWidget(k, r, 0, QtCore.Qt.AlignmentFlag.AlignTop)
        self._grid.addWidget(v, r, 1)
        self._rows[key] = (k, v)
        return self._rows[key]

    def set(self, key: str, value: str, tooltip: str | None = None) -> None:
        _k, v = self._row(key)
        if v.text() != value:
            v.setText(value)
        if tooltip is not None:
            v.setToolTip(tooltip)

    def clear_values(self) -> None:
        for _k, v in self._rows.values():
            v.setText("")

    def set_visible(self, key: str, visible: bool) -> None:
        if key in self._rows:
            for w in self._rows[key]:
                w.setVisible(visible)


class _Field(QtWidgets.QWidget):
    """One key/value pair of the readout strip, placed by :class:`ReadoutStrip` into a column grid.

    ``key`` and ``value`` are the two labels (the strip adds them to its grid itself; this widget only
    groups them for the ``fields`` API and is never shown). ``width`` is the value column's fixed
    minimum so the strip never jumps as numbers change; ``stretch`` values elide.
    """

    def __init__(self, key: str, min_width: int = 60, stretch: bool = False, parent=None):
        super().__init__(parent)
        self.key = QtWidgets.QLabel(key, self)
        self.key.setProperty("role", "readout_key")
        self.key.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self._elided = stretch
        self.value = ElidedLabel("", self, mode=QtCore.Qt.TextElideMode.ElideRight) if stretch else QtWidgets.QLabel("", self)
        self.value.setProperty("role", "readout_value")
        self.value.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.value.setMinimumWidth(min_width)
        self.value.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.hide()

    def set(self, text: str, tooltip: str | None = None) -> None:
        if self._elided:
            if self.value.fullText() != text:
                self.value.setFullText(text)
        elif self.value.text() != text:
            self.value.setText(text)
        if tooltip is not None:
            self.value.setToolTip(tooltip)

    def text(self) -> str:
        return self.value.fullText() if self._elided else self.value.text()

    def set_visible(self, on: bool) -> None:
        self.key.setVisible(on)
        self.value.setVisible(on)


class ReadoutStrip(QtWidgets.QFrame):
    """DS9's info panel ("Info"), beside the panner and magnifier above the image: three blocks of key/value rows.

    * identity: target, data level, coronagraph mode, visit type and frame size (:func:`instrument.identity`);
      the file name, often long, is ``file_label``, which the window puts on the section's title bar where it
      has the width; the old object, layer and WCS fields are kept hidden so ``texts()`` still reports them;
    * cursor: x, y, the value, ERR and DQ (decoded corgidrp flags) under the pointer;
    * geometry from the reference point (the star, or a point set with ``R``): Δx, Δy, r in px / mas / λ/D, PA, and what the reference is.

    Keys are right-aligned and muted, values sit in the data font in columns of fixed width, so nothing
    moves as the cursor travels. The zoom lives on the image itself and the file name on the bar;
    ``fields["zoom"]`` and ``fields["file"]`` are kept (hidden) so ``texts()`` reports them.
    """

    # (key, name, value column width: a sample string measured in the data font, elided)
    BLOCKS = (
        (("Target", "target", "0" * 3, True), ("Level", "level", "", True), ("Mode", "mode", "", True), ("Visit", "visit", "", True),
         ("Frame", "frame", "", True)),
        (("X", "x", "-12345.6789012", False), ("Y", "y", "", False), ("Value", "value", "", False), ("ERR", "err", "", False), ("DQ", "dq", "", True)),
        (("Δx", "dx", "8888.8 px  8888 mas  88.88 λ/D", False), ("Δy", "dy", "", False), ("r", "r", "", False), ("PA", "pa", "", False), ("from", "ref", "", True)),
    )
    STRETCH = (1, 0, 0)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("role", "readout")
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(12)
        self.fields: dict[str, _Field] = {}
        self._grids: list[QtWidgets.QGridLayout] = []
        for i, (block, stretch) in enumerate(zip(self.BLOCKS, self.STRETCH)):
            if i:
                rule = QtWidgets.QFrame()
                rule.setProperty("role", "readout_rule")
                rule.setFixedWidth(1)
                lay.addWidget(rule)
            grid = QtWidgets.QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(1)
            grid.setColumnStretch(1, 1)
            for row, (key, name, _sample, elided) in enumerate(block):
                f = _Field(key, 0, elided, parent=self)
                self.fields[name] = f
                grid.addWidget(f.key, row, 0)
                grid.addWidget(f.value, row, 1)
            grid.setRowStretch(len(block), 1)
            self._grids.append(grid)
            box = QtWidgets.QWidget()
            box.setLayout(grid)
            box.setProperty("role", "readout_block")
            if not stretch:
                box.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Preferred)
            lay.addWidget(box, stretch)
        # elided values in a fixed block take exactly their column width (Ignored policy would collapse them)
        for name in ("dq", "ref"):
            self.fields[name].value.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Preferred)
        self.apply_theme_text(theming.current_theme())
        # the zoom is drawn on the image and the file name sits on the section bar; the fields stay for the API
        self.fields["zoom"] = _Field("Zoom", 0, False, parent=self)
        self.fields["zoom"].set_visible(False)
        self.fields["file"] = _Field("File", 0, True, parent=self)
        self.fields["file"].set_visible(False)
        for key, name in (("Object", "object"), ("Layer", "layer"), ("WCS", "wcs")):   # retired from the panel, kept for texts()
            self.fields[name] = _Field(key, 0, True, parent=self)
            self.fields[name].set_visible(False)
        self.file_label = ElidedLabel("", mode=QtCore.Qt.TextElideMode.ElideMiddle)
        self.file_label.setProperty("role", "readout_file")
        # an explicit minimum overrides the fields' minimums: the strip may be squeezed (and clip) when a
        # dock window is snapped into a narrow viewer; without this Qt refuses the dock for lack of room
        self.setMinimumWidth(320)
        self.one_based = False
        self.reference: tuple[float, float] | None = None     # None: the star (or the image centre)
        self.fields["x"].value.setToolTip("0-based numpy coordinates (arr[y, x]); the Overlay panel's 1-based toggle switches")
        self.fields["y"].value.setToolTip(self.fields["x"].value.toolTip())
        self.fields["dx"].value.setToolTip("offset from the reference point in pixels (R sets it at the cursor; the Overlay panel's 'Δ from the star' button resets it)")
        self.fields["dy"].value.setToolTip(self.fields["dx"].value.toolTip())
        self.fields["pa"].value.setToolTip("position angle from +y toward -x (east of north when north is up)")
        self.fields["ref"].key.setToolTip("Δx, Δy, r and PA are measured from this point")

    def apply_theme_text(self, theme) -> None:
        """Column widths from sample strings in the theme's data font (called again by ``decorate_tree`` on a theme change)."""
        f = QtGui.QFont(theming.theme_fonts(theme)["data"])
        f.setPixelSize(theme.type.size)
        fm = QtGui.QFontMetrics(f)
        for block in self.BLOCKS:
            width = fm.horizontalAdvance(block[0][2]) + 2
            for _key, name, _sample, _elided in block:
                v = self.fields[name].value
                v.setMinimumWidth(width)
                if v.sizePolicy().horizontalPolicy() == QtWidgets.QSizePolicy.Policy.Fixed:
                    v.setFixedWidth(width)

    def set_reference(self, ref: tuple[float, float] | None) -> None:
        self.reference = ref

    def _reference(self, star, plane) -> tuple[float, float, str] | None:
        if self.reference is not None:
            return (self.reference[0], self.reference[1], "point")
        if star is not None:
            return (star.x, star.y, "star")
        if plane is not None:
            return ((plane.shape[1] - 1) / 2, (plane.shape[0] - 1) / 2, "centre")
        return None

    def show_frame(self, frame, title: str, layer_text: str, shape: tuple[int, int] | None = None) -> None:
        self.fields["file"].set(frame.name if frame else "", frame.path if frame else "")
        self.file_label.setFullText(frame.name if frame else "")
        self.file_label.setToolTip(frame.path if frame else "")
        self.fields["object"].set(title, title)
        self.fields["layer"].set(layer_text, layer_text)
        rows = instrument.identity(frame.header, shape) if frame is not None and frame.loaded else []
        for name, value, tip in rows:
            self.fields[name].set(value, tip)
        if not rows:
            for name in ("target", "level", "mode", "visit", "frame"):
                self.fields[name].set("" if frame is None else (title if name == "target" else ""), "")

    def show_cursor(self, frame, x: int, y: int, plane, err_plane, dq_plane, star, header) -> None:
        if x < 0 or plane is None:
            for k in ("x", "y", "value", "err", "dq", "dx", "dy", "r", "pa", "wcs"):
                self.fields[k].set("")
            return
        off = 1 if self.one_based else 0
        self.fields["x"].set(str(x + off))
        self.fields["y"].set(str(y + off))
        self.fields["value"].set(stats.fmt(float(plane[y, x])))
        self.fields["err"].set(stats.fmt(float(err_plane[y, x])) if err_plane is not None else "-")
        if dq_plane is not None:
            dv = int(dq_plane[y, x])
            self.fields["dq"].set(f"{dv}  {cgi.dq_summary(dv)}" if dv else "0")
        else:
            self.fields["dq"].set("-")
        ref = self._reference(star, plane)
        if ref is None:
            for k in ("dx", "dy", "ref", "r", "pa"):
                self.fields[k].set("-")
        else:
            rx, ry, src = ref
            self.fields["ref"].set(src, f"reference at ({rx + off:.1f}, {ry + off:.1f})")
            sep = cgi.separation(x, y, cgi.StarInfo(rx, ry, src), header)
            self.fields["dx"].set(f"{sep['dx']:+.1f}")
            self.fields["dy"].set(f"{sep['dy']:+.1f}")
            txt = f"{sep['r_pix']:.1f} px  {sep['r_mas']:.0f} mas"
            if "r_lod" in sep:
                txt += f"  {sep['r_lod']:.2f} λ/D"
            self.fields["r"].set(txt, f"plate scale {cgi.platescale_mas(header)[0]} mas/px ({cgi.platescale_mas(header)[1]})")
            self.fields["pa"].set(f"{sep['pa_deg']:.1f}°", f"θ = {sep['theta_deg']:.1f}° counter-clockwise from +x")
        wcs = frame.wcs() if frame is not None else None
        if wcs is None:
            self.fields["wcs"].set("-")
        else:
            try:
                ra, dec = wcs.wcs_pix2world([[x, y]], 0)[0]
                self.fields["wcs"].set(f"{ra:.6f}  {dec:+.6f}", "RA, Dec (deg) from the extension header WCS")
            except Exception:  # noqa: BLE001
                self.fields["wcs"].set("-")

    def show_zoom(self, text: str) -> None:
        self.fields["zoom"].set(text)

    def texts(self) -> dict[str, str]:
        return {k: f.text() for k, f in self.fields.items()}


# --------------------------------------------------------------------------- panner / magnifier
class Panner(QtWidgets.QWidget):
    """Thumbnail of the whole image with the visible area outlined; click or drag to recentre."""

    recentre = QtCore.Signal(float, float)

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self._thumb: QtGui.QPixmap | None = None
        self._thumb_key = None
        self.setMinimumSize(120, 100)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        canvas.view_changed.connect(self.update)

    def set_canvas(self, canvas) -> None:
        """Follow another pane's canvas."""
        if canvas is self.canvas:
            return
        try:
            self.canvas.view_changed.disconnect(self.update)
        except (RuntimeError, TypeError):
            pass
        self.canvas = canvas
        canvas.view_changed.connect(self.update)
        self.update()
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

    def _geometry(self):
        """(scale, ox, oy) of the thumbnail within the widget, in rotated/flipped screen orientation."""
        v = self.canvas.view
        ny, nx = v.image_shape
        w, h = v.rotated_extent(nx, ny)
        s = min((self.width() - 8) / w, (self.height() - 8) / h)
        return s, (self.width() - w * s) / 2, (self.height() - h * s) / 2, w, h

    def _to_widget(self, x: float, y: float) -> tuple[float, float]:
        """Image coordinates -> widget coordinates (same orientation as the canvas)."""
        v = self.canvas.view
        t = v.copy()
        s, ox, oy, w, h = self._geometry()
        t.set_viewport(int(w * s), int(h * s))
        t.zoom = s
        t.centre_on_image()
        sx, sy = t.image_to_screen(x, y)
        return (sx + ox, sy + oy)

    def _from_widget(self, wx: float, wy: float) -> tuple[float, float]:
        v = self.canvas.view
        t = v.copy()
        s, ox, oy, w, h = self._geometry()
        t.set_viewport(int(w * s), int(h * s))
        t.zoom = s
        t.centre_on_image()
        return t.screen_to_image(wx - ox, wy - oy)

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), self.canvas.background_color())
        img = self.canvas.rendered_image()
        if img is None:
            p.end()
            return
        v = self.canvas.view
        key = (img.cacheKey(), v.rotation, v.flip_x, v.flip_y, self.width(), self.height())
        if key != self._thumb_key:
            s, ox, oy, w, h = self._geometry()
            t = v.copy()
            t.set_viewport(max(1, int(w * s)), max(1, int(h * s)))
            t.zoom = s
            t.centre_on_image()
            pm = QtGui.QPixmap(max(1, int(w * s)), max(1, int(h * s)))
            pm.fill(QtCore.Qt.GlobalColor.transparent)
            q = QtGui.QPainter(pm)
            q.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
            m11, m12, m21, m22, dx, dy = t.array_affine()
            q.setTransform(QtGui.QTransform(m11, m12, m21, m22, dx, dy))
            q.drawImage(0, 0, img)
            q.end()
            self._thumb, self._thumb_key = pm, key
        s, ox, oy, w, h = self._geometry()
        p.drawPixmap(QtCore.QPointF(ox, oy), self._thumb)
        x0, y0, x1, y1 = v.visible_image_rect()
        pts = [self._to_widget(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        pen = QtGui.QPen(QtGui.QColor(theming.current_theme().palette.action), 1.5)
        p.setPen(pen)
        p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(*q) for q in pts]))
        p.end()

    def mousePressEvent(self, event):
        self._go(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self._go(event)

    def _go(self, event) -> None:
        if self.canvas.plane is None:
            return
        pos = event.position() if hasattr(event, "position") else QtCore.QPointF(event.pos())
        x, y = self._from_widget(pos.x(), pos.y())
        self.recentre.emit(x, y)


class Magnifier(QtWidgets.QWidget):
    """A zoomed view around the cursor with a centre crosshair (DS9's magnifier)."""

    def __init__(self, canvas, parent=None, radius: int = 7):
        super().__init__(parent)
        self.canvas = canvas
        self.radius = radius
        self._pixel: tuple[int, int] | None = None
        self.setMinimumSize(120, 100)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)


    def set_canvas(self, canvas) -> None:
        if canvas is not self.canvas:
            self.canvas = canvas
            self.update()
    def set_pixel(self, x: int, y: int) -> None:
        self._pixel = None if x < 0 else (x, y)
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), self.canvas.background_color())
        img = self.canvas.rendered_image()
        if img is None or self._pixel is None:
            p.end()
            return
        x, y = self._pixel
        n = 2 * self.radius + 1
        scale = min(self.width(), self.height()) / n
        # the same orientation as the canvas: a ViewTransform centred on the pixel at the magnifier's zoom
        t = self.canvas.view.copy()
        t.set_viewport(self.width(), self.height())
        t.zoom = scale
        t.centre_on(x, y)
        m11, m12, m21, m22, dx, dy = t.array_affine()
        p.save()
        p.setTransform(QtGui.QTransform(m11, m12, m21, m22, dx, dy))
        p.drawImage(0, 0, img)
        p.restore()
        pen = QtGui.QPen(QtGui.QColor(theming.current_theme().palette.secondary), 1.0)
        p.setPen(pen)
        cx, cy = self.width() / 2, self.height() / 2
        p.drawRect(QtCore.QRectF(cx - scale / 2, cy - scale / 2, scale, scale))
        p.drawLine(QtCore.QPointF(cx, 0), QtCore.QPointF(cx, cy - scale / 2))
        p.drawLine(QtCore.QPointF(cx, cy + scale / 2), QtCore.QPointF(cx, self.height()))
        p.drawLine(QtCore.QPointF(0, cy), QtCore.QPointF(cx - scale / 2, cy))
        p.drawLine(QtCore.QPointF(cx + scale / 2, cy), QtCore.QPointF(self.width(), cy))
        p.end()


# --------------------------------------------------------------------------- colour bar
class ColorBar(QtWidgets.QWidget):
    """Horizontal colour bar with tick values in data units for the current stretch."""

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.setFixedHeight(34)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)


    def set_canvas(self, canvas) -> None:
        if canvas is not self.canvas:
            self.canvas = canvas
            self.update()
    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        theme = theming.current_theme()
        p.fillRect(self.rect(), QtGui.QColor(theme.palette.surface))
        if self.canvas.plane is None:
            p.end()
            return
        margin = 44
        w = max(10, self.width() - 2 * margin)
        bar = QtCore.QRectF(margin, 4, w, 12)
        p.drawImage(bar, render.colorbar_image(self.canvas.lut()))
        p.setPen(QtGui.QPen(QtGui.QColor(theme.palette.line), 1))
        p.drawRect(bar)
        lo, hi = self.canvas.limits()
        kind = self.canvas.display.stretch
        fm = p.fontMetrics()
        p.setPen(QtGui.QColor(theme.palette.text))
        ticks = np.linspace(0, 1, 5)
        for i, t in enumerate(ticks):
            x = margin + t * w
            frac = float(st.inverse_stretch(np.array(t), kind))
            val = lo + frac * (hi - lo)
            label = stats.fmt(val, 4)
            tw = fm.horizontalAdvance(label)
            tx = x - tw / 2
            tx = max(2, min(self.width() - tw - 2, tx))
            p.drawLine(QtCore.QPointF(x, 16), QtCore.QPointF(x, 19))
            p.drawText(QtCore.QPointF(tx, 31), label)
        p.end()


# --------------------------------------------------------------------------- cuts plot
#: line colours for several series on one plot (one per pane, by the pane's place in the grid): the Okabe-Ito set,
#: told apart with colour-blindness and legible on light and dark surfaces
SERIES_COLOURS = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#882255", "#999933", "#AA4499")


class ProfilePlot(QtWidgets.QWidget):
    """A small line plot (row/column cut, radial profile, histogram) drawn with QPainter.

    Besides the main series it can shade a band about it (``band=(lo, hi)``, the radial profile's ±1σ), draw further
    dashed series (``extra=[(label, y), ...]``) and mark radii or positions with labelled vertical lines
    (``vlines=[(x, label), ...]``, the IWA and OWA) and values with horizontal lines (``hlines=[y, ...]``, the radial
    profile's zero; drawn when inside the y range, which they do not widen; not in log y)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._x = np.array([])
        self._y = np.array([])
        self._title = ""
        self._xlabel = ""
        self._ylabel = ""
        self._marker: float | None = None
        self._band: tuple[np.ndarray, np.ndarray] | None = None
        self._extra: list[tuple[str, np.ndarray]] = []
        self._vlines: list[tuple[float, str]] = []
        self._hlines: list[float] = []
        self._series: list[tuple[str, np.ndarray, np.ndarray, str]] = []   # further solid series with their own x
        self._color: str | None = None
        self.xlim: tuple[float | None, float | None] = (None, None)   # fixed axis bounds; None is automatic
        self.ylim: tuple[float | None, float | None] = (None, None)
        self.log_y = False
        self.setMinimumHeight(110)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)

    def set_series(self, x, y, title: str = "", xlabel: str = "", marker: float | None = None, *, ylabel: str = "",
                   band=None, extra=(), vlines=(), hlines=(), series=(), color: str | None = None) -> None:
        """``series``: further solid lines ``(label, x, y, colour)`` with their own x (the other panes' radial profiles);
        ``color``: the main line's colour (the theme's by default)."""
        self._x = np.asarray(x, dtype=float)
        self._y = np.asarray(y, dtype=float)
        self._title, self._xlabel, self._ylabel, self._marker = title, xlabel, ylabel, marker
        self._band = None if band is None else (np.asarray(band[0], dtype=float), np.asarray(band[1], dtype=float))
        self._extra = [(str(lab), np.asarray(v, dtype=float)) for lab, v in extra]
        self._vlines = [(float(xv), str(lab)) for xv, lab in vlines]
        self._hlines = [float(yv) for yv in hlines]
        self._series = [(str(lab), np.asarray(sx_, dtype=float), np.asarray(sy_, dtype=float), str(col)) for lab, sx_, sy_, col in series]
        self._color = color
        self.update()

    def set_bounds(self, xlim=(None, None), ylim=(None, None)) -> None:
        """Fix the axis ranges (data units, also for log y); None leaves that end automatic."""
        self.xlim, self.ylim = tuple(xlim), tuple(ylim)
        self.update()

    def ranges(self) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """The x and y ranges drawn last ((x0, x1), (y0, y1)), y in data units; None before anything was drawn."""
        return getattr(self, "_ranges", None)

    def clear(self) -> None:
        self.set_series([], [], "", "")

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        theme = theming.current_theme()
        pal = theme.palette
        p.fillRect(self.rect(), QtGui.QColor(pal.surface))
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        fm = p.fontMetrics()
        ml, mr, mt, mb = 56, 10, 18, (34 if self._xlabel else 22)
        plot = QtCore.QRectF(ml, mt, max(10, self.width() - ml - mr), max(10, self.height() - mt - mb))
        p.setPen(QtGui.QColor(pal.muted))
        p.drawText(QtCore.QPointF(ml, 13), self._title)
        p.setPen(QtGui.QPen(QtGui.QColor(pal.line), 1))
        p.drawRect(plot)
        good = np.isfinite(self._x) & np.isfinite(self._y)
        if self.log_y:
            good &= self._y > 0
        if good.sum() < 2:
            p.end()
            return
        x, y = self._x[good], self._y[good]
        tf = (lambda v: np.log10(v)) if self.log_y else (lambda v: v)
        y = tf(y)
        x0, x1 = float(x.min()), float(x.max())
        y0, y1 = float(y.min()), float(y.max())
        for _lab, xs, ys, _col in self._series:                 # the other series widen both ranges
            ok = np.isfinite(xs) & np.isfinite(ys) & (ys > 0 if self.log_y else True)
            if ok.any():
                x0, x1 = min(x0, float(xs[ok].min())), max(x1, float(xs[ok].max()))
                y0, y1 = min(y0, float(tf(ys[ok]).min())), max(y1, float(tf(ys[ok]).max()))
        # the band and the extra series widen the y range
        others = []
        if self._band is not None and self._band[0].size == self._x.size:
            others += [self._band[0], self._band[1]]
        others += [v for _lab, v in self._extra if v.size == self._x.size]
        for v in others:
            ok = np.isfinite(v) & (v > 0 if self.log_y else True)
            if ok.any():
                y0, y1 = min(y0, float(tf(v[ok]).min())), max(y1, float(tf(v[ok]).max()))
        if x1 <= x0:
            x1 = x0 + 1
        if y1 <= y0:
            y1 = y0 + (abs(y0) if y0 else 1.0)
        pad = (y1 - y0) * 0.05
        y0, y1 = y0 - pad, y1 + pad
        # the user's bounds replace the automatic ones (a log axis ignores a bound <= 0)
        bx0, bx1 = self.xlim
        x0 = float(bx0) if bx0 is not None else x0
        x1 = float(bx1) if bx1 is not None else x1
        by0, by1 = self.ylim
        if by0 is not None and (not self.log_y or by0 > 0):
            y0 = float(tf(by0))
        if by1 is not None and (not self.log_y or by1 > 0):
            y1 = float(tf(by1))
        if x1 <= x0:
            x1 = x0 + 1
        if y1 <= y0:
            y1 = y0 + 1
        self._ranges = ((x0, x1), ((10 ** y0, 10 ** y1) if self.log_y else (y0, y1)))
        sx = lambda v: plot.left() + (v - x0) / (x1 - x0) * plot.width()  # noqa: E731
        sy = lambda v: plot.bottom() - (v - y0) / (y1 - y0) * plot.height()  # noqa: E731
        # ticks
        p.setPen(QtGui.QColor(pal.muted))
        for t in np.linspace(y0, y1, 4):
            lab = stats.fmt(10 ** t if self.log_y else t, 3)
            p.drawText(QtCore.QRectF(0, sy(t) - 8, ml - 4, 16), QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, lab)
        for t in np.linspace(x0, x1, 5):
            lab = stats.fmt(t, 4)
            tw = fm.horizontalAdvance(lab)
            p.drawText(QtCore.QPointF(min(self.width() - tw - 2, max(0, sx(t) - tw / 2)), plot.bottom() + fm.ascent() + 3), lab)
        if self._xlabel:                                   # under the ticks, right-aligned
            p.drawText(QtCore.QPointF(plot.right() - fm.horizontalAdvance(self._xlabel), self.height() - 4), self._xlabel)
        p.setClipRect(plot.adjusted(0, -1, 1, 1))
        line_col = QtGui.QColor(self._color or (pal.primary if not theming.is_dark(pal.bg) else pal.secondary))
        # the band (±1σ) behind everything
        if self._band is not None and self._band[0].size == self._x.size:
            lo_b, hi_b = self._band[0][good], self._band[1][good]
            ok = np.isfinite(lo_b) & np.isfinite(hi_b)
            if self.log_y:
                ok &= lo_b > 0
            if ok.sum() >= 2:
                poly = QtGui.QPolygonF()
                for xi, yi in zip(x[ok], tf(hi_b[ok])):
                    poly.append(QtCore.QPointF(sx(xi), sy(yi)))
                for xi, yi in zip(x[ok][::-1], tf(lo_b[ok])[::-1]):
                    poly.append(QtCore.QPointF(sx(xi), sy(yi)))
                fill = QtGui.QColor(line_col)
                fill.setAlpha(55)
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                p.setBrush(fill)
                p.drawPolygon(poly)
                p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        # horizontal reference lines (zero) under the data
        if not self.log_y:
            p.setPen(QtGui.QPen(QtGui.QColor(pal.muted), 1))
            for yv in self._hlines:
                if y0 <= yv <= y1:
                    p.drawLine(QtCore.QPointF(plot.left(), sy(yv)), QtCore.QPointF(plot.right(), sy(yv)))
        # the line
        path = QtGui.QPainterPath()
        path.moveTo(sx(x[0]), sy(y[0]))
        for xi, yi in zip(x[1:], y[1:]):
            path.lineTo(sx(xi), sy(yi))
        p.setPen(QtGui.QPen(line_col, 1.4))
        p.drawPath(path)
        # the other series, solid, each in its colour
        for _lab, xs, ys, col in self._series:
            ok = np.isfinite(xs) & np.isfinite(ys) & (ys > 0 if self.log_y else True)
            if ok.sum() < 2:
                continue
            sp = QtGui.QPainterPath()
            xo, yo = xs[ok], tf(ys[ok])
            sp.moveTo(sx(xo[0]), sy(yo[0]))
            for xi, yi in zip(xo[1:], yo[1:]):
                sp.lineTo(sx(xi), sy(yi))
            p.setPen(QtGui.QPen(QtGui.QColor(col), 1.4))
            p.drawPath(sp)
        # further series, dashed
        for _lab, v in self._extra:
            if v.size != self._x.size:
                continue
            ok = np.isfinite(v) & (v > 0 if self.log_y else True)
            xe, ye = self._x[good & ok], tf(v[good & ok])
            if xe.size < 2:
                continue
            path = QtGui.QPainterPath()
            path.moveTo(sx(xe[0]), sy(ye[0]))
            for xi, yi in zip(xe[1:], ye[1:]):
                path.lineTo(sx(xi), sy(yi))
            p.setPen(QtGui.QPen(QtGui.QColor(pal.action), 1.2, QtCore.Qt.PenStyle.DashLine))
            p.drawPath(path)
        if self._marker is not None and x0 <= self._marker <= x1:
            p.setPen(QtGui.QPen(QtGui.QColor(pal.action), 1, QtCore.Qt.PenStyle.DashLine))
            p.drawLine(QtCore.QPointF(sx(self._marker), plot.top()), QtCore.QPointF(sx(self._marker), plot.bottom()))
        for xv, lab in self._vlines:
            if not (x0 <= xv <= x1):
                continue
            p.setPen(QtGui.QPen(QtGui.QColor(pal.muted), 1, QtCore.Qt.PenStyle.DotLine))
            p.drawLine(QtCore.QPointF(sx(xv), plot.top()), QtCore.QPointF(sx(xv), plot.bottom()))
            p.setPen(QtGui.QColor(pal.muted))
            p.drawText(QtCore.QPointF(sx(xv) + 3, plot.bottom() - 4), lab)       # at the foot, clear of the legend
        p.setClipping(False)
        # legend, top right inside the plot
        entries = [(self._ylabel or "", line_col, QtCore.Qt.PenStyle.SolidLine)] if self._ylabel else []
        if self._band is not None and self._band[0].size == self._x.size:
            entries.append(("±1σ band", line_col, None))
        entries += [(lab, QtGui.QColor(pal.action), QtCore.Qt.PenStyle.DashLine) for lab, _v in self._extra]
        entries += [(lab, QtGui.QColor(col), QtCore.Qt.PenStyle.SolidLine) for lab, _x, _y, col in self._series]
        if self._series:                                    # many entries: one per line, top right, on a backing
            rows = [(fm.elidedText(lab, QtCore.Qt.TextElideMode.ElideMiddle, int(plot.width() * 0.75)), col, style)
                    for lab, col, style in entries]
            wmax = max(fm.horizontalAdvance(lab) for lab, _c, _s in rows) + 30
            lh = fm.height()
            box = QtCore.QRectF(plot.right() - wmax - 8, plot.top() + 3, wmax + 4, lh * len(rows) + 4)
            back = QtGui.QColor(pal.surface)
            back.setAlpha(210)
            p.fillRect(box, back)
            for k, (lab, col, style) in enumerate(rows):
                ly = box.top() + 2 + lh * k + fm.ascent()
                lx = box.left() + 4
                if style is None:
                    fill = QtGui.QColor(col)
                    fill.setAlpha(55)
                    p.fillRect(QtCore.QRectF(lx, ly - fm.ascent() / 2 - 4, 16, 8), fill)
                else:
                    p.setPen(QtGui.QPen(col, 1.6, style))
                    p.drawLine(QtCore.QPointF(lx, ly - fm.ascent() / 2), QtCore.QPointF(lx + 16, ly - fm.ascent() / 2))
                p.setPen(QtGui.QColor(pal.muted))
                p.drawText(QtCore.QPointF(lx + 22, ly), lab)
            entries = []
        if entries:
            lx = plot.right() - 6
            ly = plot.top() + fm.ascent() + 4
            for lab, col, style in entries:
                tw = fm.horizontalAdvance(lab)
                lx -= tw
                p.setPen(QtGui.QColor(pal.muted))
                p.drawText(QtCore.QPointF(lx, ly), lab)
                lx -= 22
                if style is None:
                    fill = QtGui.QColor(col)
                    fill.setAlpha(55)
                    p.fillRect(QtCore.QRectF(lx, ly - fm.ascent() / 2 - 4, 16, 8), fill)
                else:
                    p.setPen(QtGui.QPen(col, 1.4, style))
                    p.drawLine(QtCore.QPointF(lx, ly - fm.ascent() / 2), QtCore.QPointF(lx + 16, ly - fm.ascent() / 2))
                lx -= 12
        p.end()


class CutsPanel(QtWidgets.QWidget):
    """Mode chooser + ProfilePlot: row cut, column cut (following the cursor), radial profile about the star, histogram;
    the "Gaussian fit" mode shows :class:`FitImages` (the data cutout beside the model) in place of the plot.

    The radial profile is the azimuthal statistic in concentric annuli about the star (or the image centre): the
    annulus width is chosen in ``width`` and ``radial_show`` picks the mean with its ±1σ band, the mean or the std
    alone, or the median; the IWA and OWA are marked when the file's coronagraph is known."""

    MODES = ("row cut", "column cut", "radial profile", "histogram", "Gaussian fit")
    RADIAL_SHOW = ("mean ± std", "mean", "std", "median", "median ± std")

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        row = QtWidgets.QHBoxLayout()
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(self.MODES)
        self.logy = QtWidgets.QCheckBox("log y")
        self.freeze = QtWidgets.QCheckBox("freeze")
        self.freeze.setToolTip("stop the cut following the cursor (click on the image to move it)")
        row.addWidget(self.mode)
        row.addWidget(self.logy)
        row.addWidget(self.freeze)
        row.addStretch(1)
        lay.addLayout(row)
        # radial profile controls: the annulus width and which statistic to plot
        self.radial_row = QtWidgets.QWidget()
        rrow = QtWidgets.QHBoxLayout(self.radial_row)
        rrow.setContentsMargins(0, 0, 0, 0)
        rrow.setSpacing(6)
        self.radial_show = QtWidgets.QComboBox()
        self.radial_show.addItems(self.RADIAL_SHOW)
        self.radial_show.setToolTip("which annulus statistic is plotted; the band is ±1 standard deviation of the pixels in each annulus")
        self.width = QtWidgets.QDoubleSpinBox()
        self.width.setRange(0.5, 200.0)
        self.width.setSingleStep(0.5)
        self.width.setDecimals(1)
        self.width.setValue(1.0)
        self.width.setSuffix(" px")
        self.width.setToolTip("the width of each annulus, in pixels")
        self.width.setKeyboardTracking(False)
        rrow.addWidget(QtWidgets.QLabel("show"))
        rrow.addWidget(self.radial_show)
        rrow.addWidget(QtWidgets.QLabel("annulus width"))
        rrow.addWidget(self.width)
        self.all_panes = QtWidgets.QCheckBox("all panes")
        self.all_panes.setChecked(True)
        self.all_panes.setToolTip("a profile for every pane, each in its own colour (the current pane's carries the band "
                                  "and the IWA/OWA marks)")
        self.all_panes.setVisible(False)
        self.all_panes.toggled.connect(lambda _on: self.refresh())
        rrow.addWidget(self.all_panes)
        rrow.addStretch(1)
        self.radial_row.setVisible(False)
        lay.addWidget(self.radial_row)
        self.radial_show.currentTextChanged.connect(lambda _t: self.refresh())
        self.width.valueChanged.connect(lambda _v: self.refresh())
        # the plot's axis bounds: blank is automatic; kept per mode
        self.bounds_row = QtWidgets.QWidget()
        brow = QtWidgets.QHBoxLayout(self.bounds_row)
        brow.setContentsMargins(0, 0, 0, 0)
        brow.setSpacing(4)
        self.bound_edits: dict[str, QtWidgets.QLineEdit] = {}
        for axis in ("x", "y"):
            brow.addWidget(QtWidgets.QLabel(axis))
            for end in ("min", "max"):
                e = QtWidgets.QLineEdit()
                e.setPlaceholderText("auto")
                e.setValidator(QtGui.QDoubleValidator(e))
                e.setMaximumWidth(78)
                e.setToolTip(f"the plot's {axis} {end}imum; leave blank for automatic (Enter applies)")
                e.editingFinished.connect(self._bounds_edited)
                self.bound_edits[axis + end] = e
                brow.addWidget(e)
                if end == "min":
                    brow.addWidget(QtWidgets.QLabel("–"))
            brow.addSpacing(8)
        self.bounds_auto = QtWidgets.QPushButton("Auto")
        self.bounds_auto.setToolTip("clear the bounds: both axes automatic")
        self.bounds_auto.clicked.connect(self.clear_bounds)
        brow.addWidget(self.bounds_auto)
        brow.addStretch(1)
        lay.addWidget(self.bounds_row)
        self._bounds: dict[str, tuple[tuple, tuple]] = {}      # mode -> (xlim, ylim)
        self.plot = ProfilePlot()
        lay.addWidget(self.plot, 1)
        self.fit_view = FitImages()
        self.fit_view.setVisible(False)
        lay.addWidget(self.fit_view, 1)
        self.logy.toggled.connect(self._logy)
        self.mode.currentTextChanged.connect(lambda _t: self.refresh())
        self._plane = None
        self._pixel: tuple[int, int] | None = None
        self._star = None
        self._lo_hi = (0.0, 1.0)
        self._box = None
        self._working: dict | None = None
        self.radial: dict | None = None           # the current pane's last radial profile (core.stats.radial_profile)
        self.radials: list[dict] = []             # every pane's, in the order of set_panes (all panes on)
        self._radial_cache: dict[int, tuple] = {}  # id(plane) -> (plane, (xc, yc, rmax, dr), profile)
        self._panes: list[dict] = []              # set_panes: label, plane, star, colour index
        self._current_entry = -1

    def set_fit(self, data, model, origin, res, lut, stretch: str) -> None:
        """What fit mode shows (see :meth:`FitImages.set_fit`); ``data`` None clears it."""
        if data is None:
            self.fit_view.clear()
        else:
            self.fit_view.set_fit(data, model, origin, res, lut, stretch)

    def set_box(self, box) -> None:
        """The statistics box (x0, y0, x1, y1) or None: the histogram covers it when there is one."""
        self._box = box
        if self.mode.currentText() == "histogram":
            self.refresh()

    def _logy(self, on: bool) -> None:
        self.plot.log_y = on
        self.plot.update()

    def set_plane(self, plane, star, lo_hi, working: dict | None = None) -> None:
        """The plane the cuts are taken from, its star (a StarInfo or None), the display limits and, when known, the
        coronagraph's working angles (core.instrument.dark_hole_pixels) for the radial profile's IWA/OWA marks."""
        self._plane, self._star, self._lo_hi, self._working = plane, star, lo_hi, working
        self.refresh()

    def radial_centre(self) -> tuple[float, float, str] | None:
        """(x, y, source) the radial profile is taken about: the star, else the image centre."""
        if self._plane is None:
            return None
        if self._star is not None:
            return (self._star.x, self._star.y, self._star.source)
        return ((self._plane.shape[1] - 1) / 2, (self._plane.shape[0] - 1) / 2, "image centre")

    def _radial_profile(self, plane, xc: float, yc: float, rmax: float, dr: float) -> dict:
        """The radial profile of ``plane``, computed again only when the plane, its centre, the radius or the annulus
        width change: the display limits, the cursor and the colour map leave it alone."""
        key = (xc, yc, rmax, dr)
        hit = self._radial_cache.get(id(plane))
        if hit is not None and hit[0] is plane and hit[1] == key:
            return hit[2]
        prof = stats.radial_profile(plane, xc, yc, rmax=rmax, dr=dr)
        live = {id(e["plane"]) for e in self._panes} | {id(self._plane)}
        self._radial_cache = {k: v for k, v in self._radial_cache.items() if k in live}
        self._radial_cache[id(plane)] = (plane, key, prof)
        return prof

    @staticmethod
    def _centre_of(plane, star) -> tuple[float, float, str]:
        if star is not None:
            return (star.x, star.y, star.source)
        return ((plane.shape[1] - 1) / 2, (plane.shape[0] - 1) / 2, "image centre")

    def set_panes(self, entries: list[dict], current: int, refresh: bool = True) -> None:
        """Every pane's image for the radial profiles: dicts with ``label``, ``plane``, ``star`` (a StarInfo or None)
        and ``colour`` (the pane's place, an index into SERIES_COLOURS); ``current`` is the current pane's entry."""
        self._panes, self._current_entry = list(entries), current
        self.all_panes.setVisible(len(self._panes) > 1)
        if refresh and self.mode.currentText() == "radial profile":
            self.refresh()

    # ------------------------------------------------------------ axis bounds
    def _bounds_edited(self) -> None:
        def val(k):
            t = self.bound_edits[k].text().strip()
            try:
                return float(t) if t else None
            except ValueError:
                return None
        self._bounds[self.mode.currentText()] = ((val("xmin"), val("xmax")), (val("ymin"), val("ymax")))
        self._show_bounds()
        self.plot.update()

    def set_bounds(self, xlim=(None, None), ylim=(None, None), mode: str | None = None) -> None:
        """Fix the plot's axis ranges for ``mode`` (the current mode by default); None is automatic."""
        self._bounds[mode or self.mode.currentText()] = (tuple(xlim), tuple(ylim))
        self._show_bounds()

    def clear_bounds(self) -> None:
        self._bounds.pop(self.mode.currentText(), None)
        self._show_bounds()

    def _show_bounds(self) -> None:
        """The boxes and the plot take the current mode's bounds."""
        xlim, ylim = self._bounds.get(self.mode.currentText(), ((None, None), (None, None)))
        for k, v in (("xmin", xlim[0]), ("xmax", xlim[1]), ("ymin", ylim[0]), ("ymax", ylim[1])):
            e = self.bound_edits[k]
            if not e.hasFocus():
                e.setText("" if v is None else f"{v:.6g}")
        self.plot.set_bounds(xlim, ylim)

    def set_cursor(self, x: int, y: int, force: bool = False) -> None:
        if self.freeze.isChecked() and not force:
            return
        if x < 0:
            return
        self._pixel = (x, y)
        if self.mode.currentText() in ("row cut", "column cut"):
            self.refresh()

    def refresh(self) -> None:
        mode = self.mode.currentText()
        fitting = mode == "Gaussian fit"
        self.fit_view.setVisible(fitting)
        self.plot.setVisible(not fitting)
        self.radial_row.setVisible(mode == "radial profile")
        self.bounds_row.setVisible(not fitting)
        self._show_bounds()
        for w in (self.logy, self.freeze):
            w.setEnabled(not fitting)
        self.freeze.setEnabled(mode in ("row cut", "column cut"))
        if fitting:
            self.fit_view.update()
            return
        plane = self._plane
        if plane is None:
            self.plot.clear()
            return
        if mode == "row cut":
            if self._pixel is None:
                return
            x, y = self._pixel
            self.plot.set_series(np.arange(plane.shape[1]), stats.row_cut(plane, y), f"row y={y}", "x", marker=x)
        elif mode == "column cut":
            if self._pixel is None:
                return
            x, y = self._pixel
            self.plot.set_series(np.arange(plane.shape[0]), stats.col_cut(plane, x), f"column x={x}", "y", marker=y)
        elif mode == "radial profile":
            xc, yc, src = self.radial_centre()
            rmax = min(plane.shape) / 2
            dr = float(self.width.value())
            prof = self.radial = self._radial_profile(plane, xc, yc, rmax, dr)
            show = self.radial_show.currentText()
            key = show.split()[0]
            band = (prof[key] - prof["std"], prof[key] + prof["std"]) if show.endswith("± std") else None
            w = self._working or {}
            vlines = [(w[k], lab) for k, lab in (("iwa", "IWA"), ("owa", "OWA")) if w.get(k)]
            xlabel = "r (px)"
            if w.get("lod_px"):
                xlabel += f"   1 λ/D = {w['lod_px']:.2f} px"
            title = f"radial profile about ({xc:.1f}, {yc:.1f}) [{src}], annuli {dr:g} px wide"
            series, color, ylabel = [], None, key
            self.radials = [prof]
            if self.all_panes.isChecked() and len(self._panes) > 1:
                self.radials = []
                for k, e in enumerate(self._panes):
                    if k == self._current_entry:
                        self.radials.append(prof)
                        color = SERIES_COLOURS[e["colour"] % len(SERIES_COLOURS)]
                        ylabel = f"{e['label']} (current)"
                        continue
                    ex, ey, _src = self._centre_of(e["plane"], e["star"])
                    other = self._radial_profile(e["plane"], ex, ey, min(e["plane"].shape) / 2, dr)
                    self.radials.append(other)
                    series.append((e["label"], other["r"], other[key], SERIES_COLOURS[e["colour"] % len(SERIES_COLOURS)]))
                title = f"radial profiles ({key}) of {len(self._panes)} panes about each star, annuli {dr:g} px wide"
            self.plot.set_series(prof["r"], prof[key], title, xlabel, ylabel=ylabel, band=band, vlines=vlines,
                                 hlines=[0.0], series=series, color=color)
        else:
            lo, hi = self._lo_hi
            where = "whole plane"
            if self._box is not None:
                plane, (xa, ya, xb, yb) = stats.box(plane, *self._box)
                where = f"box x {xa}..{xb}, y {ya}..{yb}"
            counts, edges = st.histogram(plane, lo, hi, 128)
            self.plot.set_series(0.5 * (edges[1:] + edges[:-1]), counts, f"histogram of the {where} within display limits [{stats.fmt(lo, 4)}, {stats.fmt(hi, 4)}]", "value")


class FitImages(QtWidgets.QWidget):
    """Fit mode's view in the Cuts window: the pixels about the aperture beside the fitted Gaussian on the same grid,
    both on the pane's colour map and stretch with limits shared from the data, the aperture and the fitted centre
    drawn on each. ``set_fit`` takes what :func:`core.gaussfit.cutouts` returns."""

    TILE = 150
    GAP = 14

    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = None
        self._model = None
        self._origin = (0, 0)
        self._res: dict | None = None
        self._lut = None
        self._stretch = "linear"
        self.setMinimumHeight(self.TILE + 62)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)

    def set_fit(self, data, model, origin, res, lut, stretch: str) -> None:
        self._data, self._model, self._origin, self._res, self._lut, self._stretch = data, model, origin, res, lut, stretch
        self.update()

    def clear(self) -> None:
        self.set_fit(None, None, (0, 0), None, None, "linear")

    def tiles(self) -> list[tuple[str, np.ndarray]]:
        """(title, plane) for each tile drawn: the data, then the model when the fit succeeded."""
        if self._data is None or self._data.size == 0:
            return []
        out = [("data", self._data)]
        if self._model is not None and self._res is not None:
            out.append((f"model  FWHM {self._res['fwhm']:.2f} px", self._model))
        return out

    def _image(self, plane: np.ndarray, lo: float, hi: float) -> QtGui.QImage:
        idx = (st.normalise(plane, lo, hi, self._stretch) * 255.0 + 0.5).astype(np.uint8)
        lut = self._lut if self._lut is not None else st.lut("grey", False)
        return render.rgb_to_qimage(lut[idx])

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        theme = theming.current_theme()
        pal = theme.palette
        tiles = self.tiles()
        if not tiles:
            p.setPen(QtGui.QColor(pal.muted))
            rect = self.rect().adjusted(8, 8, -8, -8)
            p.drawText(rect, int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.TextFlag.TextWordWrap),
                       "Fit mode: drag a circle on the image (press at the centre, pull out to the radius; a click reuses the last "
                       "radius). The pixels inside it and the fitted Gaussian appear here side by side.")
            p.end()
            return
        finite = self._data[np.isfinite(self._data)]
        lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
        p.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, False)
        font = QtGui.QFont(theming.theme_fonts(theme)["ui"], max(8, theme.type.size - 1))
        p.setFont(font)
        x = 8
        top = 22
        x0, y0 = self._origin
        xc, yc, r = self._res["aperture"] if self._res else (0.0, 0.0, 0.0)
        for title, plane in tiles:
            h, w = plane.shape
            scale = self.TILE / max(h, w)
            tw, th = w * scale, h * scale
            target = QtCore.QRectF(x, top, tw, th)
            p.setPen(QtGui.QColor(pal.muted))
            p.drawText(QtCore.QRectF(x, 2, max(tw, 160), 18), int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter), title)
            p.drawImage(target, self._image(plane, lo, hi))
            p.setPen(QtGui.QPen(QtGui.QColor(pal.line), 1))
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawRect(target)
            if self._res:
                pen = QtGui.QPen(QtGui.QColor(pal.action), 1.2)
                p.setPen(pen)
                p.drawEllipse(QtCore.QPointF(x + (xc - x0 + 0.5) * scale, top + (yc - y0 + 0.5) * scale), r * scale, r * scale)
                if self._res.get("ok"):
                    fx, fy = x + (self._res["x"] - x0 + 0.5) * scale, top + (self._res["y"] - y0 + 0.5) * scale
                    p.drawLine(QtCore.QPointF(fx - 5, fy), QtCore.QPointF(fx + 5, fy))
                    p.drawLine(QtCore.QPointF(fx, fy - 5), QtCore.QPointF(fx, fy + 5))
            x += tw + self.GAP
        if self._res and not self._res.get("ok"):
            p.setPen(QtGui.QColor(pal.err))
            p.drawText(QtCore.QRectF(x, top, max(40, self.width() - x - 8), self.TILE), int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.TextFlag.TextWordWrap),
                       self._res.get("message", "fit failed"))
        p.setPen(QtGui.QColor(pal.muted))
        p.drawText(QtCore.QRectF(8, top + self.TILE + 4, self.width() - 16, 34), int(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.TextFlag.TextWordWrap),
                   f"both: {self._stretch}, limits {stats.fmt(lo, 4)} to {stats.fmt(hi, 4)} from the data; circle = aperture, + = fitted centre")
        p.end()


# --------------------------------------------------------------------------- statistics
class StatsPanel(QtWidgets.QWidget):
    KEYS = ["Region", "n", "min", "max", "mean", "median", "std", "sum", "MAD", "centroid"]

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.hint = QtWidgets.QLabel("Box mode: drag a rectangle on the image (Esc clears it). Without a box, the whole plane.")
        self.hint.setWordWrap(True)
        self.hint.setProperty("role", "muted")
        lay.addWidget(self.hint)
        self.grid = KeyValueGrid(keys=self.KEYS)
        lay.addWidget(self.grid)
        lay.addStretch(1)

    def show_stats(self, plane, box) -> None:
        if plane is None:
            self.grid.clear_values()
            return
        if box is None:
            sub, region = plane, "whole plane"
            cen = None
        else:
            sub, (xa, ya, xb, yb) = stats.box(plane, *box)
            region = f"x {xa}..{xb}, y {ya}..{yb}  ({xb - xa + 1}x{yb - ya + 1})"
            cen = stats.centroid(plane, xa, ya, xb, yb)
        s = stats.region_stats(sub)
        self.grid.set("Region", region)
        for k, key in (("n", "n"), ("min", "min"), ("max", "max"), ("mean", "mean"), ("median", "median"), ("std", "std"), ("sum", "sum"), ("MAD", "mad")):
            self.grid.set(k, stats.fmt(s[key]))
        self.grid.set("centroid", f"{cen[0]:.2f}, {cen[1]:.2f}" if cen else "-")


# --------------------------------------------------------------------------- gaussian fit
class FitPanel(QtWidgets.QWidget):
    """The 2D Gaussian fitted inside the fit-mode aperture (``core/gaussfit``); shown in the Cuts window."""

    KEYS = ["Aperture", "fit", "centre", "± centre", "Δ star", "r, PA", "FWHM", "± FWHM", "mean FWHM", "PA", "peak", "amplitude",
            "background", "flux", "residual"]

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.hint = QtWidgets.QLabel("Fit mode: drag a circle on the image (a click reuses the last radius; Esc clears it). "
                                     "An elliptical Gaussian plus a flat background is fitted to the pixels inside the circle.")
        self.hint.setWordWrap(True)
        self.hint.setProperty("role", "muted")
        lay.addWidget(self.hint)
        self.grid = KeyValueGrid(keys=self.KEYS)
        lay.addWidget(self.grid)
        lay.addStretch(1)
        self.result: dict | None = None

    def show_fit(self, res: dict | None, star=None, header=None) -> None:
        self.result = res
        g = self.grid
        g.clear_values()
        if not res:
            return
        xc, yc, r = res.get("aperture", (0.0, 0.0, 0.0))
        g.set("Aperture", f"{xc:.1f}, {yc:.1f}  r {r:.1f} px")
        if not res.get("ok"):
            g.set("fit", res.get("message", "failed"))
            return
        g.set("fit", f"ok, {res.get('n', 0)} px")
        g.set("centre", f"{res['x']:.2f}, {res['y']:.2f}", "0-based pixel coordinates of the fitted peak")
        g.set("± centre", f"{res['x_err']:.2f}, {res['y_err']:.2f}" if "x_err" in res else "-", "1σ from the fit covariance")
        sep = cgi.separation(res["x"], res["y"], star, header) if star is not None and header is not None else None
        if sep:
            g.set("Δ star", f"{sep['dx']:+.2f}, {sep['dy']:+.2f} px")
            text = f"{sep['r_mas']:.1f} mas"
            if "r_lod" in sep:
                text += f" = {sep['r_lod']:.2f} λ/D"
            g.set("r, PA", text + f",  PA {sep['pa_deg']:.1f}°")
        else:
            g.set("Δ star", "-")
            g.set("r, PA", "-")
        g.set("FWHM", f"{res['fwhm_x']:.2f} x {res['fwhm_y']:.2f} px", "along the major and minor axes")
        g.set("± FWHM", f"{res['fwhm_x_err']:.2f}, {res['fwhm_y_err']:.2f}" if "fwhm_x_err" in res else "-")
        mas, _src = cgi.platescale_mas(header) if header is not None else (None, "")
        mean = f"{res['fwhm']:.2f} px"
        if mas:
            mean += f" = {res['fwhm'] * mas:.1f} mas"
        g.set("mean FWHM", mean, "geometric mean of the two axes")
        g.set("PA", f"{res['theta_deg']:+.1f}°", "major axis, counter-clockwise from +x")
        g.set("peak", stats.fmt(res["peak"]), "amplitude + background")
        g.set("amplitude", stats.fmt(res["amp"]))
        g.set("background", stats.fmt(res["bg"]))
        g.set("flux", stats.fmt(res["flux"]), "volume of the Gaussian above the background (2π A σx σy)")
        g.set("residual", f"rms {stats.fmt(res['rms'])}")


# --------------------------------------------------------------------------- frame list
class _FileTree(QtWidgets.QTreeWidget):
    """The list itself: a right-click opens the menu for the row under the mouse without making it current
    (Qt would otherwise select it on the press, which shows it in the current pane). A group header drags up
    or down past the other headers (a plain press-and-move; the headers are not selectable, so Qt's own
    drag and drop is not used)."""

    def __init__(self, owner: "FrameList"):
        super().__init__()
        self._owner = owner
        self._dragging = None            # the header being moved
        self._moved = False

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            return                      # no selection change; contextMenuEvent follows
        item = self.itemAt(event.position().toPoint())
        if event.button() == QtCore.Qt.MouseButton.LeftButton and item is not None and item.parent() is None \
                and FrameList.row_of(item) < 0:
            self._dragging, self._moved = item, False
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            return                      # a header never becomes current; a click folds it, a move drags it
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        g = self._dragging
        if g is None:
            super().mouseMoveEvent(event)
            return
        pos = event.position().toPoint()
        target = self.itemAt(pos)
        if target is not None and target.parent() is not None:
            target = target.parent()
        if target is None or target is g:
            return
        rect = self.visualItemRect(target)
        src, dst = self.indexOfTopLevelItem(g), self.indexOfTopLevelItem(target)
        if (dst > src and pos.y() > rect.center().y()) or (dst < src and pos.y() < rect.center().y()):
            self._moved = True
            self._owner.move_group(src, dst)

    def mouseReleaseEvent(self, event):
        g, self._dragging = self._dragging, None
        if g is not None:
            self.unsetCursor()
            if not self._moved:
                g.setExpanded(not g.isExpanded())
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        item = self.itemAt(event.pos())
        row = FrameList.row_of(item)
        self._owner.show_context_menu(row, event.globalPos())
        event.accept()


class FrameList(QtWidgets.QWidget):
    """The files in columns (name, level, mode, filter, DPAM, exposure, shape) with a filter box.

    The row above the list has **Open folder…** (``open_folder_requested``: the list then shows that
    folder only), **Add files…** (``add_files_requested``), **Clear** (``clear_requested``) and the folder the listed files are in.
    """

    COLUMNS = ("File", "Level", "Mode", "Filter", "DPAM", "Exp", "Shape")
    KEYS = ("name", "DATALVL", "LSAMNAME", "CFAMNAME", "DPAMNAME", "EXPTIME", "shape")
    #: the "Group by" choices: label -> (summary key, what a file without it is called, how a value reads as a header)
    GROUPS = {"no grouping": None, "visit": ("VISITID", "no visit ID", None), "target": ("TARGET", "no target", None),
              "level": ("DATALVL", "no level", None),
              "satellite spots": ("SATSPOTS", "SATSPOTS unset",
                                  lambda v: "satellite spots" if v.strip().upper() in ("1", "T", "TRUE") else "no satellite spots")}

    selected = QtCore.Signal(int)
    remove_requested = QtCore.Signal(list)
    open_folder_requested = QtCore.Signal()
    add_files_requested = QtCore.Signal()
    clear_requested = QtCore.Signal()
    tile_requested = QtCore.Signal(list)       # rows to show side by side
    open_in_pane_requested = QtCore.Signal(int)   # a row for a new pane
    subtract_requested = QtCore.Signal(int)    # a row to subtract from the current pane's image

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.folder_btn = QtWidgets.QPushButton("Open folder…")
        self.folder_btn.setProperty("role", "primary")
        self.folder_btn.setToolTip("show the FITS files of one folder (replaces the list)")
        self.folder_btn.clicked.connect(self.open_folder_requested)
        self.files_btn = QtWidgets.QPushButton("Add files…")
        self.files_btn.setToolTip("add files to the list")
        self.files_btn.clicked.connect(self.add_files_requested)
        self.clear_btn = QtWidgets.QPushButton("Clear")
        self.clear_btn.setToolTip("empty the list (closes every file; nothing is deleted)")
        self.clear_btn.clicked.connect(self.clear_requested)
        self.folder_label = ElidedLabel("", mode=QtCore.Qt.TextElideMode.ElideLeft)
        self.folder_label.setProperty("role", "hint")
        row.addWidget(self.folder_btn)
        row.addWidget(self.files_btn)
        row.addWidget(self.clear_btn)
        row.addWidget(self.folder_label, 1)
        lay.addLayout(row)
        frow = QtWidgets.QHBoxLayout()
        frow.setSpacing(6)
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("filter (name, level, filter...)")
        self.filter.setClearButtonEnabled(True)
        self.group_combo = QtWidgets.QComboBox()
        self.group_combo.addItems(list(self.GROUPS))
        self.group_combo.setToolTip("group the files under headers: by visit ID (VISITID), target, data level or the SATSPOTS flag")
        self.group_combo.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        group_label = QtWidgets.QLabel("Group by")
        group_label.setProperty("role", "hint")
        frow.addWidget(self.filter, 1)
        frow.addWidget(group_label)
        frow.addWidget(self.group_combo)
        lay.addLayout(frow)
        self.tree = _FileTree(self)
        self.tree.setColumnCount(len(self.COLUMNS))
        self.tree.setHeaderLabels(list(self.COLUMNS))
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.tree.setColumnWidth(0, 230)
        lay.addWidget(self.tree, 1)
        self.count = QtWidgets.QLabel("")
        self.count.setProperty("role", "hint")
        lay.addWidget(self.count)
        self.filter.textChanged.connect(self._apply_filter)
        self.group_combo.currentTextChanged.connect(lambda _t: self._regroup())
        self.tree.currentItemChanged.connect(self._on_current)
        self._block = False
        self._items: list[QtWidgets.QTreeWidgetItem] = []
        self._groups: list[QtWidgets.QTreeWidgetItem] = []
        self._frames = []
        self._group_order: dict[str, list[str]] = {}        # grouping -> header values as the user dragged them
        self.a_remove = QtGui.QAction("Remove from list", self)
        self.a_remove.setShortcut(QtGui.QKeySequence.StandardKey.Delete)
        self.a_remove.setShortcutContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.a_remove.triggered.connect(self._remove_selected)
        self.addAction(self.a_remove)
        self.tree.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.DefaultContextMenu)

    def context_rows(self, row: int) -> list[int]:
        """The rows a context action works on: the selection when the clicked row is in it, else that row."""
        sel = self.selected_rows()
        return sel if row in sel else ([row] if row >= 0 else sel)

    def show_context_menu(self, row: int, global_pos) -> None:
        menu = QtWidgets.QMenu(self)
        if row >= 0:
            a = menu.addAction("Show in the current pane")
            a.triggered.connect(lambda: self.selected.emit(row))
            a = menu.addAction("Open in a new pane")
            a.triggered.connect(lambda: self.open_in_pane_requested.emit(row))
            a = menu.addAction("Subtract from the current image")
            a.setToolTip("the current pane's image minus this file's matching plane, as a new extension of the current file")
            a.triggered.connect(lambda: self.subtract_requested.emit(row))
        rows = self.context_rows(row)
        a = menu.addAction(f"Show {len(rows)} files side by side" if len(rows) > 1 else "Show side by side")
        a.setEnabled(bool(rows))
        a.triggered.connect(lambda: self.tile_requested.emit(rows))
        menu.addSeparator()
        a = menu.addAction("Remove from list")
        a.setEnabled(bool(rows))
        a.triggered.connect(lambda: self.remove_requested.emit(rows))
        menu.popup(global_pos)

    @staticmethod
    def row_of(item) -> int:
        """The file row an item stands for, -1 for nothing or a group header."""
        if item is None:
            return -1
        v = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        return -1 if v is None else int(v)

    def group_by(self) -> str:
        return self.group_combo.currentText()

    def set_group_by(self, name: str) -> None:
        if name in self.GROUPS:
            self.group_combo.setCurrentText(name)

    @staticmethod
    def _group_value(summary: dict, spec) -> str:
        key, none_label, fmt = spec
        v = summary.get(key, "")
        return (fmt(v) if fmt else v) if v != "" else none_label

    def move_group(self, src: int, dst: int) -> None:
        """Move the group header at top-level index ``src`` to ``dst``; stepping and side-by-side follow the shown order."""
        n = self.tree.topLevelItemCount()
        if not (0 <= src < n and 0 <= dst < n) or src == dst:
            return
        cur = self.tree.currentItem()
        self._block = True                       # taking the header out drops the current item; put it back quietly
        g = self.tree.takeTopLevelItem(src)
        self.tree.insertTopLevelItem(dst, g)
        g.setExpanded(True)
        if cur is not None and self.row_of(cur) >= 0 and self.tree.currentItem() is not cur:
            self.tree.setCurrentItem(cur)
        self._block = False
        self._groups = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        self._group_order[self.group_by()] = [str(x.data(0, QtCore.Qt.ItemDataRole.UserRole + 1)) for x in self._groups]

    def _regroup(self) -> None:
        self.set_frames(self._frames, self.current_row())

    def set_frames(self, frames, current: int) -> None:
        self._frames = list(frames)
        self._block = True
        self.tree.clear()
        self._items = []
        self._groups = []
        spec = self.GROUPS.get(self.group_by())
        self.tree.setRootIsDecorated(spec is not None)
        parents: dict[str, QtWidgets.QTreeWidgetItem] = {}
        if spec is not None:
            key, none_label, fmt = spec
            values = [self._group_value(fr.summary, spec) for fr in frames]
            dragged = self._group_order.get(self.group_by(), [])
            order = sorted(set(values), key=lambda v: (0, dragged.index(v), "") if v in dragged else (1, v == none_label, v))   # as dragged, then new groups, files without the key last
            for v in order:
                n = values.count(v)
                g = QtWidgets.QTreeWidgetItem([f"{v}   ({n} file{'s' if n != 1 else ''})"])
                g.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled)                   # a header: not selectable, not a row
                g.setFirstColumnSpanned(True)
                font = g.font(0)
                font.setBold(True)
                g.setFont(0, font)
                g.setToolTip(0, (f"{key} = {v}" if v != none_label else f"files without {key}") + "\ndrag the header to move the group up or down")
                g.setData(0, QtCore.Qt.ItemDataRole.UserRole + 1, v)
                self.tree.addTopLevelItem(g)
                parents[v] = g
                self._groups.append(g)
        for i, fr in enumerate(frames):
            s = fr.summary
            cols = [fr.name if k == "name" else s.get(k, "") for k in self.KEYS]
            if s.get("EXPTIME"):
                try:
                    cols[5] = f"{float(s['EXPTIME']):g}"
                except ValueError:
                    pass
            it = QtWidgets.QTreeWidgetItem(cols)
            tip = fr.path
            if s.get("error"):
                tip += "\n" + s["error"]
                it.setText(1, "unreadable")
            it.setToolTip(0, tip)
            it.setData(0, QtCore.Qt.ItemDataRole.UserRole, i)
            if spec is not None:
                parents[self._group_value(s, spec)].addChild(it)
            else:
                self.tree.addTopLevelItem(it)
            self._items.append(it)
        for g in self._groups:
            g.setExpanded(True)
        for c in range(1, len(self.COLUMNS)):
            self.tree.resizeColumnToContents(c)
        dirs = sorted({os.path.dirname(fr.path) for fr in frames})
        self.folder_label.setFullText(dirs[0] if len(dirs) == 1 else (f"{len(dirs)} folders" if dirs else ""))
        self.folder_label.setToolTip("\n".join(dirs))
        self._block = False
        self._apply_filter(self.filter.text())
        self.set_current(current)
        self._update_count()

    def set_current(self, row: int) -> None:
        if 0 <= row < len(self._items) and self.tree.currentItem() is not self._items[row]:
            self._block = True
            self.tree.setCurrentItem(self._items[row])
            self.tree.scrollToItem(self._items[row])
            self._block = False
        self._update_count()

    def current_row(self) -> int:
        return self.row_of(self.tree.currentItem())

    def _update_count(self) -> None:
        n = len(self._items)
        cur = self.current_row()
        self.count.setText(f"{cur + 1} / {n}" if n and cur >= 0 else f"{n} files")

    def _apply_filter(self, text: str) -> None:
        t = text.strip().lower()
        for it in self._items:
            row = " ".join(it.text(c) for c in range(len(self.COLUMNS))).lower()
            it.setHidden(bool(t) and t not in row)
        for g in self._groups:                                     # a header goes with its files
            g.setHidden(all(g.child(i).isHidden() for i in range(g.childCount())))

    def _on_current(self, cur, _prev) -> None:
        self._update_count()
        row = self.row_of(cur)
        if not self._block and row >= 0:
            self.selected.emit(row)

    def _remove_selected(self) -> None:
        rows = sorted(self.selected_rows(), reverse=True)
        if rows:
            self.remove_requested.emit(rows)

    def selected_rows(self) -> list[int]:
        return sorted({self.row_of(it) for it in self.tree.selectedItems()} - {-1})

    def visible_rows(self) -> list[int]:
        """The rows on show, in the order the list shows them (groups as dragged)."""
        rows: list[int] = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for it in ([top] if self.row_of(top) >= 0 else [top.child(c) for c in range(top.childCount())]):
                if not it.isHidden():
                    rows.append(self.row_of(it))
        return rows
