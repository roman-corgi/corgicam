"""ImageCanvas: draws one plane through a ViewTransform with DS9-style mouse handling.

Left-drag pans (or, in box mode, drags a statistics box), middle-drag pans,
right-drag sets contrast and bias, the wheel zooms around the cursor and a
double-click centres on the point. Overlays: cursor crosshair, star marker,
detector regions of a full frame, DQ mask, the statistics box.
"""
from __future__ import annotations

import math

import numpy as np
from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import dqstyle
from ..core import stretch as st
from ..core.session import DisplaySettings
from ..core.transform import ViewTransform, zoom_label
from . import render

MODES = ("pan", "box", "fit")
ROSE_RADIUS = 34        # the compass roses' translucent disc (bottom corners)
ROSE_ARROW = 22
ROSE_INSET = 46
WORKING_RED = QtGui.QColor(255, 82, 70)        # IWA/OWA on the blue Band 1 map
WORKING_BLUE = QtGui.QColor(92, 176, 255)      # IWA/OWA on the red Band 4 map


class ZoomTools(QtWidgets.QFrame):
    """The zoom readout and − + Fit 1:1 on a translucent dark pill in the image's top-right corner.

    Styled by ``QFrame[role="canvas_tools"]`` / ``QToolButton[role="canvas_tool"]``: light text on a dark
    backing, legible over bright data; the buttons only show a backing when hovered.
    """

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setProperty("role", "canvas_tools")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(6, 1, 2, 1)
        lay.setSpacing(1)
        self.label = QtWidgets.QLabel("")
        self.label.setProperty("role", "canvas_tool_text")
        lay.addWidget(self.label)
        lay.addSpacing(6)
        self.buttons: dict[str, QtWidgets.QToolButton] = {}
        for text, tip, slot in (("−", "zoom out  (-)", canvas.zoom_out), ("+", "zoom in  (+)", canvas.zoom_in),
                                ("Fit", "zoom to fit  (0)", canvas.fit), ("1:1", "one screen pixel per image pixel  (1)", lambda: canvas.zoom_to(1.0))):
            b = QtWidgets.QToolButton()
            b.setProperty("role", "canvas_tool")
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
            b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            lay.addWidget(b)
            self.buttons[text] = b

    def set_text(self, text: str) -> None:
        if text != self.label.text():
            self.label.setText(text)


class ReadoutPill(QtWidgets.QFrame):
    """Cursor readout on a translucent pill in the image's top-left corner, shown while the top panels are folded."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setProperty("role", "canvas_tools")
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        self.label = QtWidgets.QLabel("")
        self.label.setProperty("role", "canvas_tool_text")
        lay.addWidget(self.label)
        self.hide()

    def place(self) -> None:
        """Top-left; below the zoom tools when the two pills would overlap."""
        canvas = self.parentWidget()
        y = 10
        tools = getattr(canvas, "tools", None)
        if tools is not None and 10 + self.width() + 8 > tools.x():
            y = tools.geometry().bottom() + 6
        self.move(10, y)

    def set_text(self, text: str) -> None:
        if text != self.label.text():
            self.label.setText(text)
            self.adjustSize()
            self.place()
        if self.isVisible() != bool(text):
            self.setVisible(bool(text))
            canvas = self.parentWidget()
            if canvas is not None and hasattr(canvas, "slicer"):
                canvas.slicer.relayout()          # the slice slider starts below the pill while it shows


class SliceSlider(QtWidgets.QWidget):
    """A cube's slice axis as a translucent vertical slider on the image's left edge (hidden for 2D layers).

    Painted by hand so it matches the other canvas pills: the axis name on top, a tick per slice, a knob at
    the current slice with its label on a tag beside it, and the position ("2/7") at the bottom. Drag the
    knob or click a tick to pick a slice, scroll to step; ``slice_requested`` carries the index. The tag
    sits outside the pill, so mouse events there are passed on to the canvas.
    """

    slice_requested = QtCore.Signal(int)

    PILL_W = 30
    MARGIN = 8
    KNOB_R = 6

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setMouseTracking(True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.axis = ""
        self.labels: list[str] = []
        self.index = 0
        self.suppressed = False                   # the pair view: the slices are side by side, no slider
        self.n = 1
        self._hover: int | None = None
        self._dragging = False
        self.hide()

    # ------------------------------------------------------------------ state
    def set_axis(self, axis: str, labels: list[str], n: int, index: int) -> None:
        """Show the slider for an axis of ``n`` slices (hidden when ``n`` < 2)."""
        self.axis, self.labels, self.n = axis or "slice", list(labels), max(1, int(n))
        self.index = max(0, min(int(index), self.n - 1))
        self._hover = None
        self.setVisible(self.n > 1 and not self.suppressed)
        self.relayout()
        self.update()

    def set_suppressed(self, on: bool) -> None:
        """Hide the slider whatever the axis (the pair view shows every slice in a pane of its own)."""
        if on != self.suppressed:
            self.suppressed = bool(on)
            self.setVisible(self.n > 1 and not self.suppressed)

    def set_index(self, index: int) -> None:
        index = max(0, min(int(index), self.n - 1))
        if index != self.index:
            self.index = index
            self.update()

    def label(self, i: int) -> str:
        return self.labels[i] if 0 <= i < len(self.labels) else str(i)

    # ------------------------------------------------------------------ geometry
    def _fonts(self) -> tuple[QtGui.QFont, QtGui.QFont]:
        theme = theming.current_theme()
        f = QtGui.QFont(theming.theme_fonts(theme)["data"])
        f.setPixelSize(theme.type.size)
        small = QtGui.QFont(f)
        small.setPixelSize(max(9, theme.type.size - 2))
        return f, small

    def preferred_height(self, available: int) -> int:
        f, small = self._fonts()
        text = QtGui.QFontMetrics(f).height() + QtGui.QFontMetrics(small).height()
        want = text + 40 + 22 * self.n          # 22 px per slice, so short cubes make a short slider
        return max(min(available, want), min(available, text + 120))

    def relayout(self) -> None:
        """Size to the canvas: the pill plus room for the widest label tag on its right."""
        canvas = self.parentWidget()
        if canvas is None:
            return
        f, small = self._fonts()
        fm, fms = QtGui.QFontMetrics(f), QtGui.QFontMetrics(small)
        tag_w = max([fm.horizontalAdvance(self.label(i)) for i in range(self.n)] or [0]) + 16
        pill_w = max(self.PILL_W, fms.horizontalAdvance(self.axis) + 12, fms.horizontalAdvance(f"{self.n}/{self.n}") + 12)
        self._pill_w = pill_w
        top = 10
        pill = getattr(canvas, "pill", None)
        if pill is not None and pill.isVisible():
            top = pill.geometry().bottom() + 8
        avail = canvas.height() - top - 10
        h = self.preferred_height(max(40, avail))
        self.resize(pill_w + 6 + tag_w, h)
        self.move(10, max(top, top + (avail - h) // 2))

    def pill_rect(self) -> QtCore.QRect:
        return QtCore.QRect(0, 0, getattr(self, "_pill_w", self.PILL_W), self.height())

    def _track(self) -> tuple[int, int, int]:
        """(x, y_top, y_bottom) of the track line."""
        f, small = self._fonts()
        top = QtGui.QFontMetrics(small).height() + 14
        bottom = self.height() - QtGui.QFontMetrics(small).height() - 14
        return self.pill_rect().center().x(), top, max(bottom, top + 1)

    def _y_of(self, i: int) -> float:
        _x, top, bottom = self._track()
        return top if self.n < 2 else top + (bottom - top) * (1 - i / (self.n - 1))   # first slice at the bottom

    def _index_at(self, y: float) -> int:
        _x, top, bottom = self._track()
        if self.n < 2 or bottom <= top:
            return 0
        t = 1 - (y - top) / (bottom - top)
        return max(0, min(self.n - 1, int(round(t * (self.n - 1)))))

    # ------------------------------------------------------------------ painting
    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        pal = theming.current_theme().palette
        fg = QtGui.QColor(pal.title_fg)
        accent = QtGui.QColor(pal.secondary)
        f, small = self._fonts()
        pill = self.pill_rect()
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(0, 0, 0, 150))
        p.drawRoundedRect(QtCore.QRectF(pill), 5, 5)
        # axis name and position
        p.setFont(small)
        p.setPen(QtGui.QColor(fg.red(), fg.green(), fg.blue(), 200))
        p.drawText(QtCore.QRect(pill.left(), 4, pill.width(), QtGui.QFontMetrics(small).height()), QtCore.Qt.AlignmentFlag.AlignCenter, self.axis)
        p.drawText(QtCore.QRect(pill.left(), pill.bottom() - 4 - QtGui.QFontMetrics(small).height(), pill.width(), QtGui.QFontMetrics(small).height()),
                   QtCore.Qt.AlignmentFlag.AlignCenter, f"{self.index + 1}/{self.n}")
        x, top, bottom = self._track()
        # track: the part below the knob in the accent colour, the rest faint
        yk = self._y_of(self.index)
        pen = QtGui.QPen(QtGui.QColor(fg.red(), fg.green(), fg.blue(), 70), 2)
        pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QtCore.QPointF(x, top), QtCore.QPointF(x, bottom))
        pen.setColor(accent)
        p.setPen(pen)
        p.drawLine(QtCore.QPointF(x, yk), QtCore.QPointF(x, bottom))
        # ticks (every slice while they fit, else every k-th)
        step = max(1, int(math.ceil(self.n * 6 / max(1, bottom - top))))
        half = 4 if self.n <= 24 else 3
        for i in range(0, self.n, step):
            y = self._y_of(i)
            col = accent if i <= self.index else QtGui.QColor(fg.red(), fg.green(), fg.blue(), 110)
            if i == self._hover and i != self.index:
                col = QtGui.QColor(fg)
            p.setPen(QtGui.QPen(col, 1.2))
            p.drawLine(QtCore.QPointF(x - half, y), QtCore.QPointF(x + half, y))
        # knob
        p.setPen(QtGui.QPen(fg, 1.5))
        p.setBrush(accent)
        p.drawEllipse(QtCore.QPointF(x, yk), self.KNOB_R, self.KNOB_R)
        # label tag beside the knob (and a fainter one beside a hovered tick)
        p.setFont(f)
        for i, strong in ((self.index, True), (self._hover, False)):
            if i is None or (not strong and i == self.index):
                continue
            self._draw_tag(p, pill.right() + 6, self._y_of(i), self.label(i), fg, strong, f)
        p.end()

    def _draw_tag(self, p: QtGui.QPainter, x: int, y: float, text: str, fg: QtGui.QColor, strong: bool, font: QtGui.QFont) -> None:
        fm = QtGui.QFontMetrics(font)
        w, h = fm.horizontalAdvance(text) + 12, fm.height() + 4
        r = QtCore.QRectF(x, y - h / 2, w, h)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(0, 0, 0, 150 if strong else 90))
        p.drawRoundedRect(r, 4, 4)
        p.setPen(QtGui.QColor(fg.red(), fg.green(), fg.blue(), 255 if strong else 170))
        p.drawText(r, QtCore.Qt.AlignmentFlag.AlignCenter, text)

    # ------------------------------------------------------------------ mouse
    def _inside(self, event) -> bool:
        pos = event.position() if hasattr(event, "position") else QtCore.QPointF(event.pos())
        return self.pill_rect().contains(pos.toPoint())

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self._inside(event):
            self._dragging = True
            self._pick(event)
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        if self._dragging:
            self._pick(event)
            event.accept()
            return
        if self._inside(event):
            pos = event.position() if hasattr(event, "position") else QtCore.QPointF(event.pos())
            hover = self._index_at(pos.y())
            self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            if hover != self._hover:
                self._hover = hover
                self.update()
            event.accept()
        else:
            self.unsetCursor()
            if self._hover is not None:
                self._hover = None
                self.update()
            event.ignore()

    def mouseReleaseEvent(self, event):
        if self._dragging:
            self._dragging = False
            event.accept()
        else:
            event.ignore()

    def leaveEvent(self, event):
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        if not self._inside(event):
            event.ignore()
            return
        d = event.angleDelta().y()
        if d:
            self.slice_requested.emit(max(0, min(self.n - 1, self.index + (1 if d > 0 else -1))))
        event.accept()

    def _pick(self, event) -> None:
        pos = event.position() if hasattr(event, "position") else QtCore.QPointF(event.pos())
        i = self._index_at(pos.y())
        if i != self.index:
            self.slice_requested.emit(i)


class ImageCanvas(QtWidgets.QWidget):
    cursor_moved = QtCore.Signal(int, int)        # pixel under the cursor, (-1, -1) when outside
    view_changed = QtCore.Signal()
    box_changed = QtCore.Signal(object)           # (x0, y0, x1, y1) or None
    aperture_changed = QtCore.Signal(object)      # (xc, yc, r) in image pixels, or None; on release of a fit-mode drag
    contrast_changed = QtCore.Signal(float, float)
    frame_step = QtCore.Signal(int)               # keyboard next/previous frame
    rendered = QtCore.Signal()                    # the image was drawn again (new limits, stretch or colour map)
    slice_step = QtCore.Signal(int)
    clicked = QtCore.Signal(float, float)         # image coords of a left click (no drag)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.view = ViewTransform()
        self.display = DisplaySettings()
        self.mode = "pan"
        self._plane: np.ndarray | None = None
        self._dq: np.ndarray | None = None
        self._lo, self._hi = 0.0, 1.0
        self._cache = render.IndexCache()
        self._qimage: QtGui.QImage | None = None
        self._dq_image: QtGui.QImage | None = None
        self._dirty = True
        self._drag_from: QtCore.QPointF | None = None
        self._drag_button = None
        self._moved = False
        self._press_cb: tuple[float, float] = (1.0, 0.5)
        self._cursor: tuple[int, int] | None = None
        self._box: tuple[int, int, int, int] | None = None
        self._box_anchor: tuple[int, int] | None = None
        self._aperture: tuple[float, float, float] | None = None      # fit mode: circle centre and radius (image pixels)
        self._ap_anchor: tuple[float, float] | None = None
        self.last_radius = 8.0                                        # a plain click in fit mode reuses the last radius
        self.fit_result: dict | None = None
        self.show_crosshair = False
        self.show_star = True
        self.show_regions = True
        self.show_dq = False
        self.dq_layers: list[dqstyle.DQLayer] = dqstyle.default_layers()   # colour/opacity/visibility per flag bit
        self.auto_cmap = "roman2"                 # what display.cmap == "auto" means for the plane shown (set by the pane)
        self.star: tuple[float, float] | None = None                   # the (first) star; stars: every image of it
        self.stars: list[tuple[float, float]] = []
        self.reference: tuple[float, float] | None = None   # Δ reference when not the star
        self.mirror: tuple[int, int] | None = None           # the cursor of another pane, drawn dashed
        self.show_compass_sky = True                         # N/E rose from the WCS, bottom-left
        self.show_compass_det = True                         # detector X/Y rose, bottom-right
        self.sky_axes: dict[str, tuple[float, float]] | None = None   # unit vectors in image pixels (core.compass)
        self.det_axes: dict[str, tuple[float, float]] | None = None
        self.regions: dict[str, tuple[int, int, int, int]] = {}
        self._zoom_key: tuple | None = None       # (zoom, rotation, flips) behind the cached zoom text
        self._rose_hits: list[tuple[QtCore.QRectF, str, str]] = []   # (letter rect, rose "sky"/"det", axis name) from the last paint
        self._over_rose = False
        self.working: dict | None = None                               # IWA/OWA overlay (core.instrument.dark_hole_pixels)
        self.show_working = False
        self._zoom_text = ""
        self.tools = ZoomTools(self)              # zoom readout and − + Fit 1:1, floating in the top-right corner
        self.pill = ReadoutPill(self)             # cursor readout, top-left, while the top panels are folded
        self.slicer = SliceSlider(self)           # a cube's slice axis, a vertical slider on the left edge
        self.view_changed.connect(self._sync_tools)
        self._sync_tools()
        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(240, 200)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)

    # ------------------------------------------------------------------ data
    @property
    def plane(self) -> np.ndarray | None:
        return self._plane

    def set_plane(self, plane: np.ndarray | None, lo: float, hi: float, dq: np.ndarray | None = None,
                  keep_view: bool = False) -> None:
        """Show ``plane`` with display limits (lo, hi). ``keep_view`` leaves zoom/pan alone when the shape matches."""
        same_shape = plane is not None and self._plane is not None and plane.shape == self._plane.shape
        self._plane, self._dq = plane, dq
        self._lo, self._hi = float(lo), float(hi)
        self._dq_image = None
        if plane is not None:
            self.view.set_viewport(self.width(), self.height())
            self.view.set_image(plane.shape, fit=not (keep_view and same_shape))
        self._dirty = True
        if self._box is not None and (plane is None or not same_shape):
            self.set_box(None)
        self.update()
        self.view_changed.emit()

    def set_limits(self, lo: float, hi: float) -> None:
        self._lo, self._hi = float(lo), float(hi)
        self._dirty = True
        self.update()

    def set_display(self, display: DisplaySettings) -> None:
        self.display = display
        self._dirty = True
        self.update()

    def limits(self) -> tuple[float, float]:
        return (self._lo, self._hi)

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in MODES else "pan"
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)

    # ------------------------------------------------------------------ overlays
    def set_box(self, box: tuple[int, int, int, int] | None) -> None:
        self._box = box
        self.box_changed.emit(box)
        self.update()

    def box(self) -> tuple[int, int, int, int] | None:
        return self._box

    def set_aperture(self, ap: tuple[float, float, float] | None, emit: bool = True) -> None:
        """The fit circle (xc, yc, r) or None; ``emit`` announces it (the window then fits inside it)."""
        self._aperture = ap
        if ap is None:
            self.fit_result = None
        if emit:
            self.aperture_changed.emit(ap)
        self.update()

    def aperture(self) -> tuple[float, float, float] | None:
        return self._aperture

    def set_fit(self, result: dict | None) -> None:
        """The Gaussian fitted inside the aperture (drawn as its FWHM ellipse), or None."""
        self.fit_result = result if result and result.get("ok") else None
        self.update()

    def set_working(self, working: dict | None) -> None:
        """The coronagraph's IWA/OWA circles (pixels about the star), or None when the header gives none."""
        self.working = working
        self.update()

    def set_overlays(self, regions=None, show_crosshair=None, show_star=None, show_regions=None, show_dq=None,
                     show_compass_sky=None, show_compass_det=None, show_working=None) -> None:
        if regions is not None:
            self.regions = regions
        if show_working is not None:
            self.show_working = show_working
        if show_compass_sky is not None:
            self.show_compass_sky = show_compass_sky
        if show_compass_det is not None:
            self.show_compass_det = show_compass_det
        if show_crosshair is not None:
            self.show_crosshair = show_crosshair
        if show_star is not None:
            self.show_star = show_star
        if show_regions is not None:
            self.show_regions = show_regions
        if show_dq is not None:
            self.show_dq = show_dq
        self.update()

    def set_compass(self, sky: dict | None, det: dict | None) -> None:
        """The sky (N, E) and detector (X, Y) directions as unit vectors in image pixels; None hides a rose."""
        self.sky_axes, self.det_axes = sky, det
        self.update()

    def set_mirror(self, xy: tuple[int, int] | None) -> None:
        """Draw a dashed crosshair at another pane's cursor (None clears it)."""
        if xy != self.mirror:
            self.mirror = xy
            self.update()

    def adopt_view(self, other) -> None:
        """Take ``other``'s zoom, centre and orientation (a locked pane following); repaints without emitting view_changed."""
        if self._plane is None:
            return
        self.view.adopt(other)
        self.view.set_viewport(self.width(), self.height())
        self._sync_tools()
        self.update()

    def set_dq_layers(self, layers: list[dqstyle.DQLayer]) -> None:
        """Per-bit DQ overlay styling (see :mod:`core.dqstyle`); the overlay image is rebuilt on the next paint."""
        self.dq_layers = list(layers)
        self._dq_image = None
        self.update()

    def dq_plane(self) -> np.ndarray | None:
        return self._dq

    def set_star(self, star) -> None:
        """The star marker: one (x, y), a list of them (both beams of a polarimetry frame), or None."""
        if star is None:
            self.stars = []
        elif isinstance(star, list):
            self.stars = [tuple(s) for s in star]
        else:
            self.stars = [tuple(star)]
        self.star = self.stars[0] if self.stars else None
        self.update()

    def set_reference(self, ref: tuple[float, float] | None) -> None:
        self.reference = ref
        self.update()

    # ------------------------------------------------------------------ rendering
    def lut(self) -> np.ndarray:
        d = self.display
        if d.cmap == "theme":
            theme = theming.current_theme()
            p = theme.palette
            dark = theming.is_dark(p.bg)
            table = st.two_colour_lut(theming._rgb(p.bg), theming._rgb(p.text if dark else p.primary))
            if d.invert:
                table = table[::-1]
        else:
            table = st.lut(self.auto_cmap if d.cmap == st.AUTO_CMAP else d.cmap, d.invert)
        return render.table_with_contrast(table, d.contrast, d.bias)

    def cmap_name(self) -> str:
        """The colour map actually drawn ("auto" resolved)."""
        return self.auto_cmap if self.display.cmap == st.AUTO_CMAP else self.display.cmap

    def _rebuild(self) -> None:
        if self._plane is None:
            self._qimage = None
            self._dirty = False
            return
        idx = self._cache.index(self._plane, self._lo, self._hi, self.display.stretch)
        rgb = self.lut()[idx]
        self._qimage = render.rgb_to_qimage(rgb)
        self._dirty = False
        self.rendered.emit()

    def rendered_image(self) -> QtGui.QImage | None:
        if self._dirty:
            self._rebuild()
        return self._qimage

    def background_color(self) -> QtGui.QColor:
        theme = theming.current_theme()
        p = theme.palette
        return QtGui.QColor(p.bg if theming.is_dark(p.bg) else theming.mix(p.primary, "#000000", 0.75))

    def _overlay_colors(self) -> dict[str, QtGui.QColor]:
        p = theming.current_theme().palette
        return {
            "crosshair": QtGui.QColor(p.secondary), "star": QtGui.QColor(p.action),
            "regions": QtGui.QColor(p.secondary), "box": QtGui.QColor(p.warn), "dq": QtGui.QColor(p.warn),
            "sky": QtGui.QColor(p.ok), "det": QtGui.QColor(p.warn), "fit": QtGui.QColor(p.action),
        }

    def zoom_text(self) -> str:
        """The zoom readout: ``12.2×``, with ``rot 90°`` and ``flip X`` / ``flip Y`` when set (cached per view state)."""
        v = self.view
        key = (v.zoom, v.rotation, v.flip_x, v.flip_y)
        if key != self._zoom_key:
            parts = [zoom_label(v.zoom).replace("x", "×")]
            if v.rotation:
                parts.append(f"rot {v.rotation:g}°")
            if v.flip_x:
                parts.append("flip X")
            if v.flip_y:
                parts.append("flip Y")
            self._zoom_key, self._zoom_text = key, "   ".join(parts)
        return self._zoom_text

    def _sync_tools(self) -> None:
        self.tools.set_text(self.zoom_text())
        self._place_tools()

    def _place_tools(self) -> None:
        self.tools.adjustSize()
        self.tools.move(self.width() - self.tools.width() - 10, 10)
        self.pill.place()
        self.slicer.relayout()

    def set_slices(self, axis: str, labels: list[str], n: int, index: int) -> None:
        """Show (or, for ``n`` < 2, hide) the slice slider."""
        self.slicer.set_axis(axis, labels, n, index)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), self.background_color())
        img = self.rendered_image()
        if img is None or self._plane is None:
            painter.setPen(QtGui.QColor("#9aa6b8"))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "no image\n\nFile > Open, or drop FITS files here")
            painter.end()
            return
        self.view.set_viewport(self.width(), self.height())
        m11, m12, m21, m22, dx, dy = self.view.array_affine()
        xf = QtGui.QTransform(m11, m12, m21, m22, dx, dy)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, self.view.zoom < 1.0)
        painter.setTransform(xf)
        painter.drawImage(0, 0, img)
        if self.show_dq and self._dq is not None and self._dq.shape == self._plane.shape:
            if self._dq_image is None:
                self._dq_image = render.rgba_to_qimage(dqstyle.compose(self._dq, self.dq_layers))
            painter.drawImage(0, 0, self._dq_image)
        painter.resetTransform()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        self._draw_overlays(painter)
        painter.end()

    def _draw_working(self, painter: QtGui.QPainter, w: dict) -> None:
        """IWA and OWA about the star: circles, or the bowtie wedges of the SPC spectroscopy modes; red on the blue
        Band 1 map, blue on the red Band 4 map."""
        v = self.view
        color = WORKING_BLUE if w.get("band") == 4 else WORKING_RED
        pen = self._pen(color, 2.0)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        centres = w.get("centres") or [(w["cx"], w["cy"])]    # a polarimetry frame: both beams
        labels = w.get("beam_labels") or [""] * len(centres)
        for (cx, cy), beam in zip(centres, labels):
            self._draw_working_at(painter, w, cx, cy, beam)

    def _draw_working_at(self, painter: QtGui.QPainter, w: dict, cx: float, cy: float, beam: str = "") -> None:
        v = self.view
        ri, ro = w["iwa"], w["owa"]
        bow = w.get("bowtie")
        if not bow:
            for r in (ri, ro):
                painter.drawPolygon(self._ellipse(cx, cy, r, r, 0.0, n=96))
        else:
            half = math.radians(bow / 2)
            base = math.pi / 2 if w.get("rotated") else 0.0            # wedges about +x/-x, or about +y/-y when rotated
            for side in (0.0, math.pi):
                pts = []
                a0 = base + side
                for i in range(25):                                    # outer arc, then the inner arc back
                    t = a0 - half + 2 * half * i / 24
                    pts.append(QtCore.QPointF(*v.image_to_screen(cx + ro * math.cos(t), cy + ro * math.sin(t))))
                for i in range(25):
                    t = a0 + half - 2 * half * i / 24
                    pts.append(QtCore.QPointF(*v.image_to_screen(cx + ri * math.cos(t), cy + ri * math.sin(t))))
                painter.drawPolygon(QtGui.QPolygonF(pts))
        font = painter.font()
        font.setPixelSize(12)
        font.setBold(True)
        painter.setFont(font)
        for r, name, lod in ((ri, "IWA", w["iwa_lod"]), (ro, "OWA", w["owa_lod"])):
            sx, sy = v.image_to_screen(cx, cy + r)                     # label at the top of each circle (image +y)
            painter.drawText(QtCore.QPointF(sx + 4, sy - 3), f"{name} {lod:g} λ/D")
        if beam:                                                       # the beam's polarization under its OWA
            sx, sy = v.image_to_screen(cx, cy - ro)
            painter.drawText(QtCore.QPointF(sx - painter.fontMetrics().horizontalAdvance(beam) / 2, sy + 14), beam)

    def _ellipse(self, xc: float, yc: float, a: float, b: float, theta: float, n: int = 48) -> QtGui.QPolygonF:
        """An ellipse in image coordinates (semi-axes a along theta, b across) as a screen polygon."""
        ct, st = math.cos(theta), math.sin(theta)
        pts = []
        for i in range(n):
            t = 2 * math.pi * i / n
            u, w = a * math.cos(t), b * math.sin(t)
            pts.append(QtCore.QPointF(*self.view.image_to_screen(xc + u * ct - w * st, yc + u * st + w * ct)))
        return QtGui.QPolygonF(pts)

    def _pen(self, color: QtGui.QColor, width: float = 1.0, style=QtCore.Qt.PenStyle.SolidLine) -> QtGui.QPen:
        pen = QtGui.QPen(color, width, style)
        pen.setCosmetic(True)
        return pen

    def _draw_overlays(self, painter: QtGui.QPainter) -> None:
        colors = self._overlay_colors()
        v = self.view
        if self.show_regions and self.regions:
            painter.setPen(self._pen(colors["regions"], 1.0, QtCore.Qt.PenStyle.DashLine))
            for name, (x0, y0, w, h) in self.regions.items():
                pts = [v.image_to_screen(x, y) for x, y in ((x0 - 0.5, y0 - 0.5), (x0 + w - 0.5, y0 - 0.5), (x0 + w - 0.5, y0 + h - 0.5), (x0 - 0.5, y0 + h - 0.5))]
                poly = QtGui.QPolygonF([QtCore.QPointF(*p) for p in pts])
                painter.drawPolygon(poly)
                if name == "image":
                    sx, sy = v.image_to_screen(x0 - 0.5, y0 + h - 0.5)
                    painter.drawText(QtCore.QPointF(sx + 4, sy - 4), name)
        if self.show_star and self.stars:
            painter.setPen(self._pen(colors["star"], 2.2))
            r = 9
            for star in self.stars:
                sx, sy = v.image_to_screen(*star)
                painter.drawEllipse(QtCore.QPointF(sx, sy), r, r)
                painter.drawLine(QtCore.QPointF(sx - r - 5, sy), QtCore.QPointF(sx - r + 2, sy))
                painter.drawLine(QtCore.QPointF(sx + r - 2, sy), QtCore.QPointF(sx + r + 5, sy))
                painter.drawLine(QtCore.QPointF(sx, sy - r - 5), QtCore.QPointF(sx, sy - r + 2))
                painter.drawLine(QtCore.QPointF(sx, sy + r - 2), QtCore.QPointF(sx, sy + r + 5))
        if self.reference is not None:
            sx, sy = v.image_to_screen(*self.reference)
            painter.setPen(self._pen(colors["crosshair"], 1.5))
            r = 6
            painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(sx, sy - r), QtCore.QPointF(sx + r, sy), QtCore.QPointF(sx, sy + r), QtCore.QPointF(sx - r, sy)]))
            painter.drawLine(QtCore.QPointF(sx - r - 4, sy), QtCore.QPointF(sx + r + 4, sy))
            painter.drawLine(QtCore.QPointF(sx, sy - r - 4), QtCore.QPointF(sx, sy + r + 4))
        if self.show_working and self.working:
            self._draw_working(painter, self.working)
        if self._box is not None:
            x0, y0, x1, y1 = self._box
            pts = [v.image_to_screen(x, y) for x, y in ((x0 - 0.5, y0 - 0.5), (x1 + 0.5, y0 - 0.5), (x1 + 0.5, y1 + 0.5), (x0 - 0.5, y1 + 0.5))]
            painter.setPen(self._pen(colors["box"], 1.5))
            painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(*p) for p in pts]))
        if self._aperture is not None:
            xc, yc, r = self._aperture
            painter.setPen(self._pen(colors["box"], 1.5))
            painter.drawPolygon(self._ellipse(xc, yc, r, r, 0.0))
            sx, sy = v.image_to_screen(xc, yc)
            painter.drawLine(QtCore.QPointF(sx - 3, sy), QtCore.QPointF(sx + 3, sy))
            painter.drawLine(QtCore.QPointF(sx, sy - 3), QtCore.QPointF(sx, sy + 3))
        if self.fit_result is not None:
            f = self.fit_result
            painter.setPen(self._pen(colors["fit"], 1.5))
            painter.drawPolygon(self._ellipse(f["x"], f["y"], f["fwhm_x"] / 2, f["fwhm_y"] / 2, math.radians(f["theta_deg"])))
            sx, sy = v.image_to_screen(f["x"], f["y"])
            painter.drawLine(QtCore.QPointF(sx - 6, sy), QtCore.QPointF(sx + 6, sy))
            painter.drawLine(QtCore.QPointF(sx, sy - 6), QtCore.QPointF(sx, sy + 6))
        self._rose_hits = []
        if self.show_compass_sky and self.sky_axes:
            self._draw_rose(painter, (ROSE_INSET, self.height() - ROSE_INSET), self.sky_axes, colors["sky"], "sky")
        if self.show_compass_det and self.det_axes:
            self._draw_rose(painter, (self.width() - ROSE_INSET, self.height() - ROSE_INSET), self.det_axes, colors["det"], "det")
        if self.show_crosshair and self._cursor is not None:
            sx, sy = v.image_to_screen(*self._cursor)
            painter.setPen(self._pen(colors["crosshair"], 1.0))
            painter.drawLine(QtCore.QPointF(0, sy), QtCore.QPointF(self.width(), sy))
            painter.drawLine(QtCore.QPointF(sx, 0), QtCore.QPointF(sx, self.height()))
        if self.mirror is not None and self._cursor is None:
            sx, sy = v.image_to_screen(*self.mirror)
            painter.setPen(self._pen(colors["crosshair"], 1.0, QtCore.Qt.PenStyle.DashLine))
            painter.drawLine(QtCore.QPointF(0, sy), QtCore.QPointF(self.width(), sy))
            painter.drawLine(QtCore.QPointF(sx, 0), QtCore.QPointF(sx, self.height()))

    def rose_hit(self, pos: QtCore.QPointF) -> tuple[str, str] | None:
        """(rose, axis name) of the compass letter under ``pos``, or None."""
        for rect, rose, name in self._rose_hits:
            if rect.contains(pos):
                return rose, name
        return None

    def axis_up(self, rose: str, name: str) -> bool:
        """Rotate the view so the ``name`` axis of ``rose`` ("sky" N/E or "det" X/Y) points up on screen."""
        axes = self.sky_axes if rose == "sky" else self.det_axes
        if not axes or name not in axes:
            return False
        d = self._screen_direction(*axes[name])
        if d is None:
            return False
        ux, uy = d
        visual = math.degrees(math.atan2(-uy, ux))            # screen y is down: the angle as seen, ccw from +x
        self.view.set_rotation(self.view.rotation + 90.0 - visual)
        self._changed()
        return True

    def _screen_direction(self, dx: float, dy: float) -> tuple[float, float] | None:
        """An image-pixel direction as a unit vector on screen (through the view's rotation and flips)."""
        if self._plane is None:
            return None
        ox, oy = self.star if self.star is not None else ((self._plane.shape[1] - 1) / 2, (self._plane.shape[0] - 1) / 2)
        x0, y0 = self.view.image_to_screen(ox, oy)
        x1, y1 = self.view.image_to_screen(ox + dx, oy + dy)
        n = math.hypot(x1 - x0, y1 - y0)
        return ((x1 - x0) / n, (y1 - y0) / n) if n > 1e-9 else None

    def _draw_rose(self, painter: QtGui.QPainter, origin: tuple[float, float], axes: dict, color: QtGui.QColor, title: str) -> None:
        """A compass rose: two labelled arrows from ``origin`` along ``axes`` (image-pixel unit vectors), on a translucent disc."""
        ox, oy = origin
        painter.save()
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(0, 0, 0, 110))
        painter.drawEllipse(QtCore.QPointF(ox, oy), ROSE_RADIUS, ROSE_RADIUS)
        pen = self._pen(color, 1.6)
        pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(color)
        painter.drawEllipse(QtCore.QPointF(ox, oy), 2.0, 2.0)
        font = painter.font()
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        fm = QtGui.QFontMetricsF(font)
        for i, (name, (dx, dy)) in enumerate(axes.items()):
            d = self._screen_direction(dx, dy)
            if d is None:
                continue
            ux, uy = d
            tx, ty = ox + ux * ROSE_ARROW, oy + uy * ROSE_ARROW
            painter.setPen(pen)
            painter.drawLine(QtCore.QPointF(ox, oy), QtCore.QPointF(tx, ty))
            # arrow head
            hx, hy = -uy, ux
            head = QtGui.QPolygonF([QtCore.QPointF(tx, ty), QtCore.QPointF(tx - ux * 7 + hx * 3.5, ty - uy * 7 + hy * 3.5),
                                    QtCore.QPointF(tx - ux * 7 - hx * 3.5, ty - uy * 7 - hy * 3.5)])
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.drawPolygon(head)
            # the letter just past the tip
            lx, ly = tx + ux * 9, ty + uy * 9
            w, h = fm.horizontalAdvance(name), fm.height()
            painter.setPen(color)
            painter.drawText(QtCore.QRectF(lx - w / 2, ly - h / 2, w, h), QtCore.Qt.AlignmentFlag.AlignCenter, name)
            self._rose_hits.append((QtCore.QRectF(lx - w / 2 - 4, ly - h / 2 - 3, w + 8, h + 6), title, name))   # the letter is a button
        font.setBold(False)
        font.setPixelSize(9)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(color.red(), color.green(), color.blue(), 170))
        painter.drawText(QtCore.QRectF(ox - ROSE_RADIUS, oy + ROSE_RADIUS - 11, 2 * ROSE_RADIUS, 11), QtCore.Qt.AlignmentFlag.AlignCenter, title)
        painter.restore()

    # ------------------------------------------------------------------ view control
    def _changed(self) -> None:
        self.update()
        self.view_changed.emit()

    def zoom_in(self) -> None:
        self.view.zoom_step(+1)
        self._changed()

    def zoom_out(self) -> None:
        self.view.zoom_step(-1)
        self._changed()

    def zoom_to(self, zoom: float) -> None:
        self.view.set_zoom(zoom)
        self._changed()

    def fit(self) -> None:
        self.view.set_viewport(self.width(), self.height())
        self.view.fit()
        self._changed()

    def rotate(self, degrees: int) -> None:
        self.view.rotate(degrees)
        self._changed()

    def set_flip(self, x: bool | None = None, y: bool | None = None) -> None:
        if x is not None:
            self.view.flip_x = x
        if y is not None:
            self.view.flip_y = y
        self._changed()

    def reset_orientation(self) -> None:
        self.view.rotation, self.view.flip_x, self.view.flip_y = 0, False, False
        self._changed()

    def centre_on(self, x: float, y: float) -> None:
        self.view.centre_on(x, y)
        self._changed()

    def pan_by(self, dx: float, dy: float) -> None:
        self.view.pan_screen(dx, dy)
        self._changed()

    # ------------------------------------------------------------------ events
    def resizeEvent(self, event):
        self._place_tools()
        old = event.oldSize()
        self.view.set_viewport(self.width(), self.height())
        if self._plane is not None and (old.width() <= 0 or old.height() <= 0):
            self.view.fit()
        super().resizeEvent(event)
        self.view_changed.emit()

    @staticmethod
    def _pos(event) -> QtCore.QPointF:
        return event.position() if hasattr(event, "position") else QtCore.QPointF(event.pos())

    def wheelEvent(self, event):
        d = event.angleDelta().y()
        if d and self._plane is not None:
            pos = self._pos(event)
            self.view.zoom_at(pos.x(), pos.y(), 1.25 if d > 0 else 1 / 1.25)
            self._changed()
            self._emit_cursor(pos)

    def mousePressEvent(self, event):
        self.setFocus()
        pos = self._pos(event)
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            hit = self.rose_hit(pos)
            if hit is not None:
                self.axis_up(*hit)
                return
        self._drag_from = pos
        self._drag_button = event.button()
        self._moved = False
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            self._press_cb = (self.display.contrast, self.display.bias)
        elif event.button() == QtCore.Qt.MouseButton.LeftButton and self.mode == "box" and self._plane is not None:
            px = self.view.screen_to_pixel(pos.x(), pos.y())
            if px is not None:
                self._box_anchor = px
                self.set_box((px[0], px[1], px[0], px[1]))
        elif event.button() == QtCore.Qt.MouseButton.LeftButton and self.mode == "fit" and self._plane is not None:
            x, y = self.view.screen_to_image(pos.x(), pos.y())
            self._ap_anchor = (x, y)
            self.set_aperture((x, y, 0.0), emit=False)

    def mouseDoubleClickEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self._plane is not None:
            pos = self._pos(event)
            x, y = self.view.screen_to_image(pos.x(), pos.y())
            self.centre_on(x, y)

    def mouseReleaseEvent(self, event):
        pos = self._pos(event)
        if event.button() == QtCore.Qt.MouseButton.LeftButton and not self._moved and self._plane is not None and self.mode == "pan":
            x, y = self.view.screen_to_image(pos.x(), pos.y())
            self.clicked.emit(x, y)
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.mode == "fit" and self._ap_anchor is not None:
            ax, ay = self._ap_anchor
            if self._moved and self._aperture is not None and self._aperture[2] >= 1.0:
                self.last_radius = self._aperture[2]
            self.set_aperture((ax, ay, self.last_radius if not self._moved else max(1.0, self._aperture[2])))
        self._drag_from = None
        self._drag_button = None
        self._box_anchor = None
        self._ap_anchor = None

    def mouseMoveEvent(self, event):
        pos = self._pos(event)
        if self._drag_from is None:
            hit = self.rose_hit(pos)
            over = hit is not None
            if over != self._over_rose:
                self._over_rose = over
                self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor if over else QtCore.Qt.CursorShape.CrossCursor)
                self.setToolTip(f"rotate the view so {'north' if hit[1] == 'N' else 'east' if hit[1] == 'E' else 'detector ' + hit[1]} points up" if over else "")
        if self._drag_from is not None:
            delta = pos - self._drag_from
            if abs(delta.x()) + abs(delta.y()) > 2:
                self._moved = True
            btn = self._drag_button
            if btn == QtCore.Qt.MouseButton.RightButton:
                c0, b0 = self._press_cb
                contrast = max(0.05, min(10.0, c0 * (1.0 + delta.y() / 200.0)))
                bias = max(0.0, min(1.0, b0 + delta.x() / 400.0))
                self.display.contrast, self.display.bias = contrast, bias
                self._dirty = True
                self.update()
                self.contrast_changed.emit(contrast, bias)
                return
            if btn == QtCore.Qt.MouseButton.LeftButton and self.mode == "box" and self._box_anchor is not None:
                x, y = self.view.screen_to_image(pos.x(), pos.y())
                ny, nx = self.view.image_shape
                xi = max(0, min(nx - 1, int(round(x))))
                yi = max(0, min(ny - 1, int(round(y))))
                ax, ay = self._box_anchor
                self.set_box((min(ax, xi), min(ay, yi), max(ax, xi), max(ay, yi)))
                self._emit_cursor(pos)
                return
            if btn == QtCore.Qt.MouseButton.LeftButton and self.mode == "fit" and self._ap_anchor is not None:
                x, y = self.view.screen_to_image(pos.x(), pos.y())
                ax, ay = self._ap_anchor
                self.set_aperture((ax, ay, math.hypot(x - ax, y - ay)), emit=False)
                self._emit_cursor(pos)
                return
            if btn in (QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.MiddleButton) and self._plane is not None:
                self.view.pan_screen(delta.x(), delta.y())
                self._drag_from = pos
                self._changed()
                return
        self._emit_cursor(pos)

    def leaveEvent(self, event):
        self._cursor = None
        self.cursor_moved.emit(-1, -1)
        if self.show_crosshair:
            self.update()
        super().leaveEvent(event)

    def _emit_cursor(self, pos: QtCore.QPointF) -> None:
        if self._plane is None:
            return
        px = self.view.screen_to_pixel(pos.x(), pos.y())
        if px != self._cursor:
            self._cursor = px
            if px is None:
                self.cursor_moved.emit(-1, -1)
            else:
                self.cursor_moved.emit(px[0], px[1])
            if self.show_crosshair:
                self.update()

    def keyPressEvent(self, event):
        k = event.key()
        K = QtCore.Qt.Key
        step = 2 if event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier else 40
        if k in (K.Key_Plus, K.Key_Equal):
            self.zoom_in()
        elif k in (K.Key_Minus, K.Key_Underscore):
            self.zoom_out()
        elif k == K.Key_0:
            self.fit()
        elif k == K.Key_1:
            self.zoom_to(1.0)
        elif k == K.Key_Left:
            self.pan_by(step, 0)
        elif k == K.Key_Right:
            self.pan_by(-step, 0)
        elif k == K.Key_Up:
            self.pan_by(0, step)
        elif k == K.Key_Down:
            self.pan_by(0, -step)
        elif k in (K.Key_PageDown, K.Key_Space, K.Key_N, K.Key_BracketRight):
            self.frame_step.emit(+1)
        elif k in (K.Key_PageUp, K.Key_Backspace, K.Key_P, K.Key_BracketLeft):
            self.frame_step.emit(-1)
        elif k in (K.Key_Period, K.Key_Greater):
            self.slice_step.emit(+1)
        elif k in (K.Key_Comma, K.Key_Less):
            self.slice_step.emit(-1)
        elif k == K.Key_Escape:
            self.set_box(None)
            self.set_aperture(None)
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def cursor_pixel(self) -> tuple[int, int] | None:
        return self._cursor
