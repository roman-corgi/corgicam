"""View geometry: image pixel coordinates <-> screen pixels (Qt-free).

Image coordinates are 0-based pixel centres with x to the right and y up
(numpy ``arr[y, x]``). The screen has y down. A view is a zoom (screen pixels
per image pixel), the image point shown at the viewport centre, a rotation
(any angle; the menu steps by 90 degrees, a compass letter sets north, east or a detector axis up) and optional x/y flips. The affine returned by
:meth:`ViewTransform.affine` is what a QTransform wants; the ``array`` variant
maps array corner coordinates (pixel i spans [i, i+1]) so a rendered image can
be drawn with the same matrix.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

ZOOM_LEVELS = (1 / 32, 1 / 16, 1 / 8, 1 / 4, 1 / 2, 1, 2, 4, 8, 16, 32)
ZOOM_MIN, ZOOM_MAX = 1 / 64, 128.0


@dataclass
class ViewTransform:
    zoom: float = 1.0
    cx: float = 0.0          # image x at the viewport centre
    cy: float = 0.0
    rotation: float = 0.0    # degrees, counter-clockwise on screen (any angle)
    flip_x: bool = False
    flip_y: bool = False
    width: int = 100         # viewport size in screen pixels
    height: int = 100
    image_shape: tuple[int, int] = field(default=(1, 1))   # (ny, nx)

    # ------------------------------------------------------------------ setup
    def set_viewport(self, width: int, height: int) -> None:
        self.width, self.height = max(1, int(width)), max(1, int(height))

    def set_image(self, shape: tuple[int, int], fit: bool = True) -> None:
        self.image_shape = (max(1, int(shape[0])), max(1, int(shape[1])))
        if fit:
            self.fit()

    def centre_on_image(self) -> None:
        ny, nx = self.image_shape
        self.cx, self.cy = (nx - 1) / 2.0, (ny - 1) / 2.0

    def fit(self, margin: float = 0.98) -> None:
        """Zoom so the whole image is visible and centre it."""
        ny, nx = self.image_shape
        w, h = self.rotated_extent(nx, ny)
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, margin * min(self.width / w, self.height / h)))
        self.centre_on_image()

    def rotated_extent(self, nx: float, ny: float) -> tuple[float, float]:
        """Screen-aligned bounding box (w, h) of an nx x ny rectangle under the rotation (in image pixels)."""
        c, s = abs(math.cos(math.radians(self.rotation))), abs(math.sin(math.radians(self.rotation)))
        return (nx * c + ny * s, nx * s + ny * c)

    # ------------------------------------------------------------------ zoom
    def set_zoom(self, zoom: float) -> None:
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, float(zoom)))

    def zoom_step(self, direction: int) -> None:
        """Next DS9 zoom level up (direction > 0) or down."""
        if direction > 0:
            cands = [z for z in ZOOM_LEVELS if z > self.zoom * 1.001]
            self.set_zoom(cands[0] if cands else self.zoom * 2)
        else:
            cands = [z for z in ZOOM_LEVELS if z < self.zoom * 0.999]
            self.set_zoom(cands[-1] if cands else self.zoom / 2)

    def zoom_at(self, sx: float, sy: float, factor: float) -> None:
        """Zoom by ``factor`` keeping the image point under screen (sx, sy) fixed."""
        ix, iy = self.screen_to_image(sx, sy)
        self.set_zoom(self.zoom * factor)
        nx, ny = self.screen_to_image(sx, sy)
        self.cx += ix - nx
        self.cy += iy - ny

    # ------------------------------------------------------------------ pan / orient
    def pan_screen(self, dx: float, dy: float) -> None:
        """Move the view by a screen-space drag of (dx, dy)."""
        ox, oy = self.screen_to_image(self.width / 2, self.height / 2)
        nx, ny = self.screen_to_image(self.width / 2 - dx, self.height / 2 - dy)
        self.cx += nx - ox
        self.cy += ny - oy

    def centre_on(self, x: float, y: float) -> None:
        self.cx, self.cy = float(x), float(y)

    def rotate(self, degrees: float) -> None:
        self.set_rotation(self.rotation + degrees)

    def set_rotation(self, degrees: float) -> None:
        r = float(degrees) % 360.0
        self.rotation = float(round(r)) if abs(r - round(r)) < 1e-6 else r      # 90 stays 90, not 89.99999

    # ------------------------------------------------------------------ mapping
    def _linear(self) -> tuple[float, float, float, float]:
        """The 2x2 part mapping image offsets (dx, dy) to screen offsets."""
        fx = -1.0 if self.flip_x else 1.0
        fy = -1.0 if self.flip_y else 1.0
        th = math.radians(self.rotation)
        c, s = round(math.cos(th), 12), round(math.sin(th), 12)
        # image offset (u, v) -> flipped -> rotated ccw -> screen (y down)
        # u' = c*fx*u - s*fy*v ; v' = s*fx*u + c*fy*v ; sx = z*u' ; sy = -z*v'
        z = self.zoom
        a = z * c * fx
        b = -z * s * fy
        cc = -z * s * fx
        d = -z * c * fy
        return (a, b, cc, d)

    def affine(self) -> tuple[float, float, float, float, float, float]:
        """(m11, m12, m21, m22, dx, dy) with sx = m11*x + m21*y + dx, sy = m12*x + m22*y + dy."""
        a, b, cc, d = self._linear()
        dx = self.width / 2 - (a * self.cx + b * self.cy)
        dy = self.height / 2 - (cc * self.cx + d * self.cy)
        return (a, cc, b, d, dx, dy)

    def array_affine(self) -> tuple[float, float, float, float, float, float]:
        """Like :meth:`affine` for array corner coordinates (pixel i covers [i, i+1])."""
        m11, m12, m21, m22, dx, dy = self.affine()
        # array coordinate = image coordinate + 0.5
        return (m11, m12, m21, m22, dx - 0.5 * (m11 + m21), dy - 0.5 * (m12 + m22))

    def image_to_screen(self, x: float, y: float) -> tuple[float, float]:
        m11, m12, m21, m22, dx, dy = self.affine()
        return (m11 * x + m21 * y + dx, m12 * x + m22 * y + dy)

    def screen_to_image(self, sx: float, sy: float) -> tuple[float, float]:
        m11, m12, m21, m22, dx, dy = self.affine()
        det = m11 * m22 - m21 * m12
        if abs(det) < 1e-12:
            return (self.cx, self.cy)
        u, v = sx - dx, sy - dy
        return ((m22 * u - m21 * v) / det, (-m12 * u + m11 * v) / det)

    def screen_to_pixel(self, sx: float, sy: float) -> tuple[int, int] | None:
        """The integer pixel under a screen point, or None outside the image."""
        x, y = self.screen_to_image(sx, sy)
        xi, yi = int(math.floor(x + 0.5)), int(math.floor(y + 0.5))
        ny, nx = self.image_shape
        if 0 <= xi < nx and 0 <= yi < ny:
            return (xi, yi)
        return None

    def visible_image_rect(self) -> tuple[float, float, float, float]:
        """Image-space bounding box (x0, y0, x1, y1) of the viewport (for a panner)."""
        pts = [self.screen_to_image(sx, sy) for sx, sy in ((0, 0), (self.width, 0), (0, self.height), (self.width, self.height))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def screen_rect_of_image(self) -> tuple[float, float, float, float]:
        """Screen-space bounding box of the whole image."""
        ny, nx = self.image_shape
        pts = [self.image_to_screen(x, y) for x, y in ((-0.5, -0.5), (nx - 0.5, -0.5), (-0.5, ny - 0.5), (nx - 0.5, ny - 0.5))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def adopt(self, other: "ViewTransform") -> None:
        """Take another view's zoom, centre and orientation, keeping this viewport (panes locked together)."""
        self.zoom, self.cx, self.cy = other.zoom, other.cx, other.cy
        self.rotation, self.flip_x, self.flip_y = other.rotation, other.flip_x, other.flip_y

    def copy(self) -> "ViewTransform":
        return ViewTransform(**{k: getattr(self, k) for k in ("zoom", "cx", "cy", "rotation", "flip_x", "flip_y", "width", "height", "image_shape")})


def zoom_label(zoom: float) -> str:
    if zoom >= 1:
        return f"{zoom:g}x" if abs(zoom - round(zoom)) < 1e-6 else f"{zoom:.2f}x"
    inv = 1 / zoom
    return f"1/{inv:g}" if abs(inv - round(inv)) < 1e-6 else f"{zoom:.3f}x"
