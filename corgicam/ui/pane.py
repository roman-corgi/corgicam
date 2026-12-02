"""Panes: several images side by side (DS9's tiled frames).

A :class:`ViewPane` is one view: a caption bar (file name and slice, the layer drop-down, a close
button) over an :class:`ImageCanvas` (whose slice slider the pane feeds for cubes), and the state of what it shows (``frame``, ``layer``, ``slice``). Two panes may
show the same file at different layers or slices; the layer and slice live here, not in the Frame.
:class:`PaneGrid` tiles the panes (grid, one row or one column). The viewer window keeps one pane
*current*: the toolbar, readout, panner, colour bar and cuts follow it, and it gets an accent border
when there is more than one pane.
"""
from __future__ import annotations

import math

from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import cgi, compass, instrument
from ..core.session import DisplaySettings, Frame
from .canvas import ImageCanvas
from .widgets.themed import ElidedLabel


class ViewPane(QtWidgets.QFrame):
    activated = QtCore.Signal(object)          # the pane was clicked or focused
    close_requested = QtCore.Signal(object)
    layer_requested = QtCore.Signal(object, str)   # (pane, layer name) picked in the pane's drop-down

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("role", "pane")
        self.setProperty("current", False)
        self.frame: Frame | None = None
        self.layer: str = "sci"                # kind or name; resolved by Frame.layer_named
        self.slice: int = 0
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        self.bar = QtWidgets.QFrame()
        self.bar.setProperty("role", "pane_bar")
        bl = QtWidgets.QHBoxLayout(self.bar)
        bl.setContentsMargins(6, 0, 2, 0)
        bl.setSpacing(4)
        self.caption = ElidedLabel("", mode=QtCore.Qt.TextElideMode.ElideMiddle)
        self.caption.setProperty("role", "pane_caption")
        self.layer_combo = QtWidgets.QComboBox()
        self.layer_combo.setProperty("role", "pane_layer")
        self.layer_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.layer_combo.setMaxVisibleItems(30)
        self.layer_combo.setToolTip("image extension shown in this pane: SCI, ERR, DQ or an extra image HDU")
        self.layer_combo.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.layer_combo.currentTextChanged.connect(lambda name: name and self.layer_requested.emit(self, name))
        self.close_btn = QtWidgets.QToolButton()
        self.close_btn.setProperty("role", "pane_close")
        self.close_btn.setText("✕")
        self.close_btn.setAutoRaise(True)
        self.close_btn.setToolTip("remove this pane")
        self.close_btn.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.close_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(lambda: self.close_requested.emit(self))
        bl.addWidget(self.caption, 1)
        bl.addWidget(self.layer_combo)
        bl.addWidget(self.close_btn)
        self.canvas = ImageCanvas()
        lay.addWidget(self.bar)
        lay.addWidget(self.canvas, 1)
        self.canvas.installEventFilter(self)
        self.bar.installEventFilter(self)

    # ------------------------------------------------------------------ chrome
    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Type.MouseButtonPress, QtCore.QEvent.Type.FocusIn):
            self.activated.emit(self)
        return False

    def set_current(self, on: bool) -> None:
        if self.property("current") == bool(on):
            return
        self.setProperty("current", bool(on))
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def set_closable(self, on: bool) -> None:
        self.close_btn.setVisible(on)

    # ------------------------------------------------------------------ state
    def layer_obj(self):
        if self.frame is None or not self.frame.loaded:
            return None
        return self.frame.layer_named(self.layer)

    def plane(self):
        return self.canvas.plane

    def plane_of(self, kind: str):
        """The matching ERR/DQ plane for what is shown, or None."""
        if self.frame is None or not self.frame.loaded:
            return None
        return self.frame.plane_of_at(kind, self.layer, self.slice)

    def limits(self, display: DisplaySettings) -> tuple[float, float]:
        if self.frame is None or not self.frame.loaded:
            return (0.0, 1.0)
        return self.frame.limits_at(self.layer, self.slice, display, self.limit_region(display))

    _CANVAS = object()          # limit_region: "use the canvas's working dict" (None means "the file has none")

    def limit_region(self, display: DisplaySettings, shape: tuple[int, int] | None = None, working=_CANVAS) -> tuple | None:
        """The region ``display.limit_region`` asks for, as ``stats.region_values`` takes it, from this pane's box or
        working-angle overlay; None (the whole plane) when there is none. ``shape`` is the plane the limits are for (a
        box drawn on a plane of another shape is dropped) and ``working`` the overlay dict when it is not the canvas's yet."""
        kind = display.limit_region
        if kind == "box":
            b = self.canvas.box()
            if b is None:
                return None
            plane = self.canvas.plane
            if shape is not None and (plane is None or plane.shape != tuple(shape)):
                return None
            return ("box", *b)
        if kind == "IWA/OWA":
            w = self.canvas.working if working is ViewPane._CANVAS else working
            if not w:
                return None
            return ("annulus", w["cx"], w["cy"], w["iwa"], w["owa"], w.get("bowtie"), bool(w.get("rotated")))
        return None

    def star(self):
        plane = self.canvas.plane
        if self.frame is None or plane is None:
            return None
        return cgi.star_location(self.frame.header, plane.shape)

    def layer_text(self) -> str:
        lay = self.layer_obj()
        if lay is None:
            return ""
        return lay.name + (f" · {lay.slice_label(self.slice)}  ({self.slice + 1}/{lay.n_slices})" if lay.is_cube else "")

    def title(self) -> str:
        """Caption: the file name and, for a cube, the slice (the layer is the drop-down beside it)."""
        if self.frame is None:
            return ""
        lay = self.layer_obj()
        if lay is not None and lay.is_cube:
            return f"{self.frame.name} · {lay.slice_label(self.slice)}  ({self.slice + 1}/{lay.n_slices})"
        return self.frame.name

    def _fill_layers(self, frame: Frame | None) -> None:
        names = [lay.name for lay in frame.file.layers] if frame is not None and frame.loaded else []
        combo = self.layer_combo
        combo.blockSignals(True)
        if names != [combo.itemText(i) for i in range(combo.count())]:
            combo.clear()
            combo.addItems(names)
        combo.setCurrentText(self.layer)
        combo.setVisible(bool(names))
        combo.blockSignals(False)

    def present(self, frame: Frame | None, layer: str | None = None, slice_: int | None = None,
             display: DisplaySettings | None = None, keep_view: bool = False) -> bool:
        """Show ``frame`` (already loaded) at ``layer``/``slice_`` (defaults: what the pane showed). False if unreadable."""
        if layer is None:
            prev = self.layer_obj()
            layer = (prev.derived or prev.name) if prev is not None else self.layer   # a derived plane carries over by role
        self.frame = frame
        if frame is None or not frame.loaded:
            self.canvas.set_plane(None, 0, 1)
            self.canvas.set_slices("", [], 1, 0)
            self.canvas.set_compass(None, None)
            self.canvas.set_working(None)
            self.caption.setFullText(frame.name + "  (unreadable)" if frame is not None else "")
            self.caption.setToolTip(frame.error or "" if frame is not None else "")
            self._fill_layers(None)
            return False
        lay = frame.layer_named(layer)
        if lay is None:
            self.canvas.set_plane(None, 0, 1)
            self.canvas.set_slices("", [], 1, 0)
            self.caption.setFullText(frame.name + "  (no image)")
            return False
        self.layer = lay.name
        self.slice = max(0, min(slice_ if slice_ is not None else self.slice, lay.n_slices - 1))
        plane = lay.plane(self.slice)
        display = display or self.canvas.display
        star = cgi.star_location(frame.header, plane.shape)
        at = (star.x, star.y) if star else ((plane.shape[1] - 1) / 2, (plane.shape[0] - 1) / 2)
        working = instrument.dark_hole_pixels(frame.header, at)
        lo, hi = frame.limits_at(self.layer, self.slice, display, self.limit_region(display, plane.shape, working))
        dq = frame.plane_of_at("dq", self.layer, self.slice) if lay.kind != "dq" else None
        self.canvas.set_display(display)
        self.canvas.auto_cmap = cgi.default_cmap(frame.header)
        self.canvas.set_plane(plane, lo, hi, dq, keep_view=keep_view)
        self.canvas.set_slices(lay.slice_axis, lay.slice_labels, lay.n_slices, self.slice)
        self.canvas.set_star((star.x, star.y) if star else None)
        self.canvas.set_compass(compass.sky_axes(frame.wcs(), *at), compass.detector_axes(lay.header))   # northup's HISTORY line is in the extension header
        self.canvas.set_overlays(regions=cgi.detector_regions(plane.shape))
        self.canvas.set_working(working)
        self.caption.setFullText(self.title())
        self.caption.setToolTip(frame.path)
        self._fill_layers(frame)
        return True


class GroupOutline(QtWidgets.QWidget):
    """The current-pane box drawn around a group of panes at once (the pair view): a transparent widget over the
    panes, stroked in the theme's accent, that takes no mouse events."""

    WIDTH = 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        pen = QtGui.QPen(QtGui.QColor(theming.current_theme().palette.action), self.WIDTH)
        pen.setJoinStyle(QtCore.Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        half = self.WIDTH / 2
        painter.drawRect(QtCore.QRectF(self.rect()).adjusted(half, half, -half, -half))


class PaneGrid(QtWidgets.QWidget):
    """Tiles the panes: ``mode`` grid (near-square), row or column. ``group`` is a set of panes outlined together."""

    MODES = ("grid", "row", "column")
    MAX_PANES = 9

    def __init__(self, parent=None):
        super().__init__(parent)
        self.panes: list[ViewPane] = []
        self.group: list[ViewPane] = []
        self.mode = "grid"
        self._grid = QtWidgets.QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(4)
        self._used = (0, 0)
        self.outline = GroupOutline(self)

    def set_group(self, panes: list[ViewPane]) -> None:
        """Outline ``panes`` (two or more of this grid's panes) as one; an empty list removes the outline."""
        panes = [p for p in panes if p in self.panes]
        for p in self.group:
            p.removeEventFilter(self)
        self.group = panes if len(panes) > 1 else []
        for p in self.group:
            p.installEventFilter(self)
        self._place_outline()

    def eventFilter(self, obj, event):
        if obj in self.group and event.type() in (QtCore.QEvent.Type.Move, QtCore.QEvent.Type.Resize, QtCore.QEvent.Type.Show):
            self._place_outline()
        return super().eventFilter(obj, event)

    def _place_outline(self) -> None:
        if not self.group:
            self.outline.hide()
            return
        rect = QtCore.QRect()
        for p in self.group:
            rect = rect.united(p.geometry())
        self.outline.setGeometry(rect)
        self.outline.raise_()
        self.outline.show()
        self.outline.update()

    def columns(self, n: int | None = None) -> int:
        n = len(self.panes) if n is None else n
        if n <= 1:
            return 1
        if self.mode == "row":
            return n
        if self.mode == "column":
            return 1
        if n <= 3:
            return n
        if n == 4:
            return 2
        return int(math.ceil(math.sqrt(n)))

    def add(self, pane: ViewPane) -> None:
        self.panes.append(pane)
        pane.setParent(self)
        self.relayout()

    def remove(self, pane: ViewPane) -> None:
        if pane in self.panes:
            self.panes.remove(pane)
            self._grid.removeWidget(pane)
            pane.hide()
            pane.setParent(None)
            if pane in self.group:
                self.set_group([p for p in self.group if p is not pane])
            self.relayout()

    def set_mode(self, mode: str) -> None:
        if mode in self.MODES and mode != self.mode:
            self.mode = mode
            self.relayout()

    def relayout(self) -> None:
        for p in self.panes:
            self._grid.removeWidget(p)
        rows_used, cols_used = self._used
        for r in range(rows_used):
            self._grid.setRowStretch(r, 0)
        for c in range(cols_used):
            self._grid.setColumnStretch(c, 0)
        cols = self.columns()
        rows = 0
        for i, p in enumerate(self.panes):
            r, c = divmod(i, cols)
            self._grid.addWidget(p, r, c)
            p.show()
            rows = r + 1
        for r in range(rows):
            self._grid.setRowStretch(r, 1)
        for c in range(cols):
            self._grid.setColumnStretch(c, 1)
        self._used = (rows, cols)
        self._place_outline()
