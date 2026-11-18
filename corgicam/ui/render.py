"""numpy planes -> QImage, with the stretched index plane cached.

DS9 applies contrast and bias to the colour map, not to the data, so a
right-drag only rebuilds a 256-entry table and re-indexes the cached uint8
plane: a few milliseconds even for a full 1200x2200 frame.
"""
from __future__ import annotations

import numpy as np
from qtpy import QtGui

from ..core import stretch as st


class IndexCache:
    """The stretched 0..255 index plane for (plane, lo, hi, stretch)."""

    def __init__(self):
        self._key = None
        self._idx: np.ndarray | None = None

    def index(self, plane: np.ndarray, lo: float, hi: float, kind: str) -> np.ndarray:
        key = (id(plane), plane.shape, float(lo), float(hi), kind)
        if key != self._key or self._idx is None:
            y = st.normalise(plane, lo, hi, kind)
            self._idx = (y * 255.0 + 0.5).astype(np.uint8)
            self._key = key
        return self._idx

    def clear(self) -> None:
        self._key, self._idx = None, None


def table_with_contrast(table: np.ndarray, contrast: float, bias: float) -> np.ndarray:
    if contrast == 1.0 and bias == 0.5:
        return table
    i = np.linspace(0.0, 1.0, 256)
    j = np.clip((i - bias) * contrast + 0.5, 0.0, 1.0)
    return table[(j * 255.0 + 0.5).astype(np.int32)]


def rgb_to_qimage(rgb: np.ndarray) -> QtGui.QImage:
    """(ny, nx, 3) uint8 -> QImage owning a copy of the bytes (row 0 = array row 0)."""
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    h, w = rgb.shape[:2]
    img = QtGui.QImage(rgb.data, w, h, 3 * w, QtGui.QImage.Format.Format_RGB888)
    return img.copy()


def mask_to_qimage(mask: np.ndarray, color: tuple[int, int, int], alpha: int = 150) -> QtGui.QImage:
    """A transparent ARGB image coloured where ``mask`` is true (DQ overlays)."""
    h, w = mask.shape
    buf = np.zeros((h, w, 4), dtype=np.uint8)
    m = mask.astype(bool)
    r, g, b = color
    # QImage ARGB32 is BGRA in memory on little-endian machines
    buf[m] = (b * alpha // 255, g * alpha // 255, r * alpha // 255, alpha)
    img = QtGui.QImage(buf.data, w, h, 4 * w, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    return img.copy()


def rgba_to_qimage(rgba: np.ndarray) -> QtGui.QImage:
    """(ny, nx, 4) uint8 straight RGBA -> QImage owning a copy (the per-bit DQ overlay)."""
    rgba = np.ascontiguousarray(rgba, dtype=np.uint8)
    h, w = rgba.shape[:2]
    img = QtGui.QImage(rgba.data, w, h, 4 * w, QtGui.QImage.Format.Format_RGBA8888)
    return img.copy()


def colorbar_image(table: np.ndarray, width: int = 256, height: int = 12) -> QtGui.QImage:
    idx = np.clip((np.linspace(0, 1, width) * 255 + 0.5).astype(np.int32), 0, 255)
    row = table[idx]
    return rgb_to_qimage(np.repeat(row[None, :, :], height, axis=0))
