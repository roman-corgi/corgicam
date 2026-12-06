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
from ..core import calib, cgi, compass, instrument, throughput
from ..core.session import DisplaySettings, Frame
from .calib_view import CalibrationView
from .canvas import ImageCanvas
from .panels import ColorBar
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
        self.limits_from: "ViewPane | None" = None   # the scale lock: the pane whose display limits this one shows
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
        # calibration products: a banner over an image product, or the card in place of the image (ui/calib_view.py)
        self.banner = ElidedLabel("", mode=QtCore.Qt.TextElideMode.ElideRight)
        self.banner.setProperty("role", "cal_banner")
        self.banner.setVisible(False)
        self.card_view = CalibrationView()
        self.card_view.setVisible(False)
        lay.addWidget(self.bar)
        lay.addWidget(self.banner)
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.card_view, 1)
        # the pane's own colour bar (several panes: each shows its own limits and colour map)
        self.colorbar = ColorBar(self.canvas)
        self.colorbar.setProperty("role", "pane_colorbar")
        self.colorbar.setVisible(False)
        self.canvas.rendered.connect(self.colorbar.update)
        lay.addWidget(self.colorbar)
        self.canvas.installEventFilter(self)
        self.bar.installEventFilter(self)
        self.card_view.installEventFilter(self)
        self.card_view.viewport().installEventFilter(self)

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
        """The display limits shown: the scale lock's pane's (see :meth:`shared_limits`), else this pane's own."""
        if self.frame is None or not self.frame.loaded:
            return (0.0, 1.0)
        shared = self.shared_limits()
        if shared is not None:
            return shared
        return self.frame.limits_at(self.layer, self.slice, display, self.limit_region(display))

    def layer_role(self) -> str:
        """What the shown extension is, for sharing limits: sci, err, dq, a derivation (sum, diff, subtracted) or the
        extension's name."""
        lay = self.layer_obj()
        if lay is None:
            return ""
        return lay.derived or (lay.kind if lay.kind in ("sci", "err", "dq") else lay.name)

    def shared_limits(self) -> tuple[float, float] | None:
        """The limits of :attr:`limits_from` when it shows an image of the same extension (SCI beside SCI, not ERR
        beside SCI), so the panes compare on one scale; None otherwise."""
        src = self.limits_from
        if src is None or src is self or src.limits_from is not None or src.canvas.plane is None:
            return None
        if self.layer_role() != src.layer_role():
            return None
        return src.limits(src.display)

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
            if w.get("centres"):                             # a polarimetry frame: both beams' annuli
                return ("annuli", tuple(tuple(c) for c in w["centres"]), w["iwa"], w["owa"], w.get("bowtie"), bool(w.get("rotated")))
            return ("annulus", w["cx"], w["cy"], w["iwa"], w["owa"], w.get("bowtie"), bool(w.get("rotated")))
        return None

    def star(self):
        plane = self.canvas.plane
        if self.frame is None or plane is None:
            return None
        return cgi.star_location(self.frame.header, plane.shape)

    def stars(self) -> list:
        """Every image of the star (both beams of a polarimetry frame not yet split), as cgi.StarInfo."""
        plane = self.canvas.plane
        if self.frame is None or plane is None:
            return []
        return cgi.star_locations(self.frame.header, plane.shape)

    def star_near(self, x: float, y: float):
        """The star image nearest (x, y): the beam the cursor or a fit is on."""
        return cgi.nearest_star(self.stars(), x, y)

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
        """The extension drop-down: the file's image layers; an L4 file's KL_THRU and CT_THRU become one Throughput
        entry (core.throughput.LAYER_NAME), which shows their card instead of an image."""
        names = [lay.name for lay in frame.file.layers] if frame is not None and frame.loaded else []
        if names and throughput.describe(frame.file) is not None:
            names = [n for n in names if n.upper() not in throughput.EXTENSIONS] + [throughput.LAYER_NAME]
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
        if layer is None and self.layer == throughput.LAYER_NAME:
            layer = throughput.LAYER_NAME                    # stepping files stays on Throughput where there is one
        elif layer is None:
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
            self._show_card(None)
            return False
        if layer == throughput.LAYER_NAME:
            if self._show_throughput(frame, slice_):
                return True
            layer = "sci"                                    # this file has none: its image
        lay = frame.layer_named(layer)
        if lay is None:
            self.canvas.set_plane(None, 0, 1)
            self.canvas.set_slices("", [], 1, 0)
            self.caption.setFullText(frame.name + ("" if self._show_card(frame) else "  (no image)"))
            self.caption.setToolTip(frame.path)
            self._fill_layers(frame)
            return self.card is not None
        self.layer = lay.name
        self.slice = max(0, min(slice_ if slice_ is not None else self.slice, lay.n_slices - 1))
        plane = lay.plane(self.slice)
        display = display or self.canvas.display
        star = cgi.star_location(frame.header, plane.shape)
        at = (star.x, star.y) if star else ((plane.shape[1] - 1) / 2, (plane.shape[0] - 1) / 2)
        working = instrument.dark_hole_pixels(frame.header, at, plane.shape)
        lo, hi = self.shared_limits() or frame.limits_at(self.layer, self.slice, display, self.limit_region(display, plane.shape, working))
        dq = frame.plane_of_at("dq", self.layer, self.slice) if lay.kind != "dq" else None
        self.canvas.set_display(display)
        self.canvas.auto_cmap = cgi.default_cmap(frame.header)
        self.canvas.set_plane(plane, lo, hi, dq, keep_view=keep_view)
        self.canvas.set_slices(lay.slice_axis, lay.slice_labels, lay.n_slices, self.slice)
        self.canvas.set_star([(s.x, s.y) for s in cgi.star_locations(frame.header, plane.shape)] or None)
        self.canvas.set_compass(compass.sky_axes(frame.wcs(), *at), compass.detector_axes(lay.header))   # northup's HISTORY line is in the extension header
        self.canvas.set_overlays(regions=cgi.detector_regions(plane.shape))
        self.canvas.set_working(working)
        self.caption.setFullText(self.title())
        self.caption.setToolTip(frame.path)
        self._fill_layers(frame)
        self._show_card(frame)
        return True

    # ------------------------------------------------------------------ calibration products
    @property
    def card(self):
        """The calibration card of the pane's file (core.calib.CalCard), or None."""
        return self.card_view.card

    def shows_image(self) -> bool:
        """False while the calibration card stands in for the image."""
        return self.canvas.isVisibleTo(self) if self.frame is not None else True

    def shows_throughput(self) -> bool:
        """True while the pane shows an L4 file's throughput card (Throughput in the drop-down)."""
        return self.layer == throughput.LAYER_NAME and self.frame is not None and self.card_view.isVisibleTo(self)

    def _show_throughput(self, frame: Frame, slice_: int | None = None) -> bool:
        """Show ``frame``'s throughput card in place of the image (False when it has no KL_THRU). The SCI slice the
        pane is on (or ``slice_``) picks the KL mode drawn heavier, so the slice keys still move it."""
        info = throughput.describe(frame.file)
        if info is None:
            return False
        sci = frame.file.sci
        n = sci.n_slices if sci is not None else 1
        self.slice = max(0, min(slice_ if slice_ is not None else self.slice, n - 1))
        hl = self.slice if sci is not None and sci.is_cube and n == len(info.kl_modes) else None
        self.layer = throughput.LAYER_NAME
        self.canvas.set_plane(None, 0, 1)
        self.canvas.set_slices("", [], 1, 0)
        self.card_view.set_card(info.card_for(hl))
        self.canvas.setVisible(False)
        self.colorbar.setVisible(False)
        self.banner.setVisible(False)
        self.card_view.setVisible(True)
        self.caption.setFullText(frame.name + (f" · {info.kl_modes[hl]}" if hl is not None else ""))
        self.caption.setToolTip(frame.path)
        self._fill_layers(frame)
        return True

    def show_colorbar(self, on: bool) -> None:
        """The pane's own colour bar under the image (hidden while a calibration card stands in for the image)."""
        self._colorbar_wanted = on
        self.colorbar.setVisible(on and self.canvas.isVisibleTo(self))

    def _show_card(self, frame: Frame | None) -> bool:
        """Lay the file's calibration card out: a banner over an image product, the card in place of the canvas for a
        product that is not an image; nothing for science data. True when the file has a card."""
        card = calib.describe(frame.file) if frame is not None and frame.loaded else None
        if card is not self.card_view.card:
            self.card_view.set_card(card)
        as_image = card is None or card.image
        self.canvas.setVisible(as_image)
        self.card_view.setVisible(not as_image)
        self.colorbar.setVisible(as_image and getattr(self, "_colorbar_wanted", False))
        self.banner.setVisible(card is not None and card.image)
        if card is not None and card.image:
            self.banner.setFullText(card.banner())
            self.banner.setToolTip(card.note)
        return card is not None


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
