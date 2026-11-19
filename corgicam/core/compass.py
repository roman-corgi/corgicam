"""Compass roses (Qt-free): which way is north/east on the sky, and which way the detector's own axes point.

Both are unit vectors in image pixel coordinates (x right, y up in array terms), so the canvas draws them
through its view transform and they follow any rotation or flip of the display.

* :func:`sky_axes` differentiates the celestial WCS at a point: the directions of increasing Dec (north) and
  increasing RA (east). A degenerate WCS (corgidrp's placeholder zeros in the CD matrix) gives None.
* :func:`detector_axes` gives the detector +X/+Y directions. Up to L2b the image *is* the detector frame; from
  L3 corgidrp's ``northup`` step has rotated the field counter-clockwise by the north angle and records only a
  HISTORY line ("FoV rotated by <angle>deg counterclockwise ..."), which is parsed here. ``PA_APER``/``ROLL``
  are not used: they describe the spacecraft, not what was done to the pixels.
"""
from __future__ import annotations

import math
import re

MAX_SCALE_DEG = 0.01        # a "pixel" wider than 36 arcsec is astropy's identity fill-in for an all-zero CD matrix, not a WCS
_ROTATED = re.compile(r"rotated by\s*([-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?)\s*deg\s*counterclockwise", re.IGNORECASE)


def sky_axes(wcs, x: float, y: float, step: float = 1.0) -> dict[str, tuple[float, float]] | None:
    """Unit vectors (dx, dy) in pixels toward north and east at pixel (x, y), or None without a usable WCS."""
    if wcs is None:
        return None
    try:
        ra0, dec0 = (float(v) for v in wcs.wcs_pix2world([[x, y]], 0)[0])
        # the pixel displacement for a small step in Dec and in RA (the latter scaled by cos Dec)
        scale = _pixel_scale_deg(wcs)
        if not scale or not math.isfinite(scale) or scale > MAX_SCALE_DEG:
            return None
        d = step * scale
        north = wcs.wcs_world2pix([[ra0, dec0 + d]], 0)[0]
        east = wcs.wcs_world2pix([[ra0 + d / max(1e-6, math.cos(math.radians(dec0))), dec0]], 0)[0]
    except Exception:  # noqa: BLE001 - astropy raises a zoo of errors on broken headers
        return None
    out = {}
    for name, p in (("N", north), ("E", east)):
        vx, vy = float(p[0]) - x, float(p[1]) - y
        n = math.hypot(vx, vy)
        if not math.isfinite(n) or n < 1e-9:
            return None
        out[name] = (vx / n, vy / n)
    return out


def _pixel_scale_deg(wcs) -> float:
    """Degrees per pixel from the CD/PC matrix (0 for a degenerate one)."""
    try:
        cd = wcs.pixel_scale_matrix
        det = abs(float(cd[0, 0] * cd[1, 1] - cd[0, 1] * cd[1, 0]))
        return math.sqrt(det)
    except Exception:  # noqa: BLE001
        return 0.0


def northup_rotation(header) -> float:
    """Degrees the field was rotated counter-clockwise by corgidrp's ``northup`` (0 when there is no record)."""
    total = 0.0
    try:
        hist = header.get("HISTORY", [])
    except Exception:  # noqa: BLE001
        return 0.0
    for line in (hist if isinstance(hist, (list, tuple)) or hasattr(hist, "__iter__") and not isinstance(hist, str) else [hist]):
        m = _ROTATED.search(str(line))
        if m:
            total += float(m.group(1))
    return total


def detector_axes(header) -> dict[str, tuple[float, float]]:
    """Unit vectors of the detector +X and +Y axes in image pixels (the identity unless the image was north-up rotated)."""
    a = math.radians(northup_rotation(header))
    c, s = math.cos(a), math.sin(a)
    # the array was rotated ccw by a, so the detector axes appear rotated ccw by a
    return {"X": (c, s), "Y": (-s, c)}
