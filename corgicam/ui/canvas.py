"""ImageCanvas: draws one plane through a ViewTransform with DS9-style mouse handling.

Left-drag pans (or, in box mode, drags a statistics box), middle-drag pans,
right-drag sets contrast and bias, the wheel zooms around the cursor and a
double-click centres on the point. Overlays: cursor crosshair, star marker,
detector regions of a full frame, DQ mask, the statistics box.
"""
from __future__ import annotations

import numpy as np
from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import dqstyle
from ..core import stretch as st
from ..core.session import DisplaySettings
from ..core.transform import ViewTransform, zoom_label
from . import render

MODES = ("pan", "box")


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


class ImageCanvas(QtWidgets.QWidget):
    cursor_moved = QtCore.Signal(int, int)        # pixel under the cursor, (-1, -1) when outside
    view_changed = QtCore.Signal()
    box_changed = QtCore.Signal(object)           # (x0, y0, x1, y1) or None
    contrast_changed = QtCore.Signal(float, float)
    frame_step = QtCore.Signal(int)               # keyboard next/previous frame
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
        self.show_crosshair = False
        self.show_star = True
        self.show_regions = True
        self.show_dq = False
        self.dq_layers: list[dqstyle.DQLayer] = dqstyle.default_layers()   # colour/opacity/visibility per flag bit
        self.star: tuple[float, float] | None = None
        self.reference: tuple[float, float] | None = None   # Δ reference when not the star
        self.mirror: tuple[int, int] | None = None           # the cursor of another pane, drawn dashed
        self.regions: dict[str, tuple[int, int, int, int]] = {}
        self._zoom_key: tuple | None = None       # (zoom, rotation, flips) behind the cached zoom text
        self._zoom_text = ""
        self.tools = ZoomTools(self)              # zoom readout and − + Fit 1:1, floating in the top-right corner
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

    def set_overlays(self, regions=None, show_crosshair=None, show_star=None, show_regions=None, show_dq=None) -> None:
        if regions is not None:
            self.regions = regions
        if show_crosshair is not None:
            self.show_crosshair = show_crosshair
        if show_star is not None:
            self.show_star = show_star
        if show_regions is not None:
            self.show_regions = show_regions
        if show_dq is not None:
            self.show_dq = show_dq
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

    def set_star(self, star: tuple[float, float] | None) -> None:
        self.star = star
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
            table = st.lut(d.cmap, d.invert)
        return render.table_with_contrast(table, d.contrast, d.bias)

    def _rebuild(self) -> None:
        if self._plane is None:
            self._qimage = None
            self._dirty = False
            return
        idx = self._cache.index(self._plane, self._lo, self._hi, self.display.stretch)
        rgb = self.lut()[idx]
        self._qimage = render.rgb_to_qimage(rgb)
        self._dirty = False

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
        }

    def zoom_text(self) -> str:
        """The zoom readout: ``12.2×``, with ``rot 90°`` and ``flip X`` / ``flip Y`` when set (cached per view state)."""
        v = self.view
        key = (v.zoom, v.rotation, v.flip_x, v.flip_y)
        if key != self._zoom_key:
            parts = [zoom_label(v.zoom).replace("x", "×")]
            if v.rotation:
                parts.append(f"rot {v.rotation}°")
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
        if self.show_star and self.star is not None:
            sx, sy = v.image_to_screen(*self.star)
            painter.setPen(self._pen(colors["star"], 1.5))
            r = 9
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
        if self._box is not None:
            x0, y0, x1, y1 = self._box
            pts = [v.image_to_screen(x, y) for x, y in ((x0 - 0.5, y0 - 0.5), (x1 + 0.5, y0 - 0.5), (x1 + 0.5, y1 + 0.5), (x0 - 0.5, y1 + 0.5))]
            painter.setPen(self._pen(colors["box"], 1.5))
            painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(*p) for p in pts]))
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
        self._drag_from = None
        self._drag_button = None
        self._box_anchor = None

    def mouseMoveEvent(self, event):
        pos = self._pos(event)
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
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def cursor_pixel(self) -> tuple[int, int] | None:
        return self._cursor
