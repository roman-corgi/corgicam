"""Scaling: display limits, stretches, contrast/bias and colour maps (Qt-free).

The vocabulary follows DS9's Scale and Color menus: a *limit* mode picks
(lo, hi) from the data (min/max, zscale, a percentile cut or user values), a
*stretch* maps [lo, hi] onto [0, 1], and contrast/bias then slide and squeeze
that mapping before the colour map is applied.
"""
from __future__ import annotations

import numpy as np

STRETCHES = ("linear", "log", "sqrt", "squared", "asinh", "sinh", "histeq")
LIMIT_REGIONS = ("image", "box", "IWA/OWA")     # which pixels the limit modes look at (DisplaySettings.limit_region)
LIMIT_MODES = ("minmax", "zscale", "99.99%", "99.9%", "99.5%", "99%", "98%", "95%", "90%", "user")
LOG_EXPONENT = 1000.0


def finite(arr: np.ndarray) -> np.ndarray:
    a = np.asarray(arr, dtype=float).ravel()
    return a[np.isfinite(a)]


def zscale(arr: np.ndarray, contrast: float = 0.25) -> tuple[float, float]:
    """IRAF's zscale through astropy (falls back to min/max on tiny or flat data)."""
    a = finite(arr)
    if a.size < 5:
        return minmax(a)
    try:
        from astropy.visualization import ZScaleInterval
        lo, hi = ZScaleInterval(contrast=contrast).get_limits(a)
        lo, hi = float(lo), float(hi)
    except Exception:  # noqa: BLE001
        return minmax(a)
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        return minmax(a)
    return (lo, hi)


def minmax(arr: np.ndarray) -> tuple[float, float]:
    a = finite(arr)
    if a.size == 0:
        return (0.0, 1.0)
    lo, hi = float(a.min()), float(a.max())
    if hi <= lo:
        hi = lo + (abs(lo) if lo else 1.0)
    return (lo, hi)


def percentile(arr: np.ndarray, pct: float) -> tuple[float, float]:
    """A symmetric percentile cut: 99% keeps the central 99% of the values."""
    a = finite(arr)
    if a.size == 0:
        return (0.0, 1.0)
    tail = (100.0 - pct) / 2.0
    lo, hi = np.percentile(a, [tail, 100.0 - tail])
    lo, hi = float(lo), float(hi)
    if hi <= lo:
        return minmax(a)
    return (lo, hi)


def limits(arr: np.ndarray, mode: str = "zscale", user: tuple[float | None, float | None] = (None, None)) -> tuple[float, float]:
    """(lo, hi) for a limit mode; ``user`` fills in the ``user`` mode (missing ends fall back to min/max)."""
    if mode == "user":
        lo, hi = user
        mn, mx = minmax(arr)
        lo = mn if lo is None else float(lo)
        hi = mx if hi is None else float(hi)
        if hi <= lo:
            hi = lo + (abs(lo) if lo else 1.0)
        return (lo, hi)
    if mode == "minmax":
        return minmax(arr)
    if mode == "zscale":
        return zscale(arr)
    if mode.endswith("%"):
        return percentile(arr, float(mode[:-1]))
    raise ValueError(f"unknown limit mode {mode!r}")


def stretch(x01: np.ndarray, kind: str = "linear", data: np.ndarray | None = None) -> np.ndarray:
    """Map an array already clipped to [0, 1] through a stretch (DS9's definitions)."""
    x = x01
    if kind == "linear":
        return x
    if kind == "log":
        return np.log1p(LOG_EXPONENT * x) / np.log1p(LOG_EXPONENT)
    if kind == "sqrt":
        return np.sqrt(x)
    if kind == "squared":
        return x * x
    if kind == "asinh":
        return np.arcsinh(10.0 * x) / np.arcsinh(10.0)
    if kind == "sinh":
        return np.sinh(3.0 * x) / np.sinh(3.0)
    if kind == "histeq":
        return histeq(x)
    raise ValueError(f"unknown stretch {kind!r}")


def inverse_stretch(y01: np.ndarray, kind: str = "linear") -> np.ndarray:
    """The data fraction in [0, 1] that maps to display value ``y01`` (histeq has no inverse: identity)."""
    y = np.asarray(y01, dtype=float)
    if kind == "log":
        return np.expm1(y * np.log1p(LOG_EXPONENT)) / LOG_EXPONENT
    if kind == "sqrt":
        return y * y
    if kind == "squared":
        return np.sqrt(y)
    if kind == "asinh":
        return np.sinh(y * np.arcsinh(10.0)) / 10.0
    if kind == "sinh":
        return np.arcsinh(y * np.sinh(3.0)) / 3.0
    return y


def histeq(x01: np.ndarray, bins: int = 1024) -> np.ndarray:
    """Histogram equalisation of a [0, 1] array."""
    flat = x01[np.isfinite(x01)]
    if flat.size == 0:
        return x01
    counts, edges = np.histogram(flat, bins=bins, range=(0.0, 1.0))
    cdf = np.cumsum(counts).astype(float)
    if cdf[-1] <= 0:
        return x01
    cdf /= cdf[-1]
    return np.interp(x01, edges[1:], cdf, left=0.0, right=1.0)


def contrast_bias(y01: np.ndarray, contrast: float = 1.0, bias: float = 0.5) -> np.ndarray:
    """DS9's colour-map contrast/bias: slide the map with ``bias`` and squeeze it with ``contrast``."""
    if contrast == 1.0 and bias == 0.5:
        return y01
    return np.clip((y01 - bias) * contrast + 0.5, 0.0, 1.0)


def normalise(arr: np.ndarray, lo: float, hi: float, kind: str = "linear",
              contrast: float = 1.0, bias: float = 0.5) -> np.ndarray:
    """Data -> [0, 1] display values (NaN and infinities become 0)."""
    a = np.asarray(arr, dtype=float)
    if hi <= lo:
        hi = lo + (abs(lo) if lo else 1.0)
    x = np.clip((a - lo) / (hi - lo), 0.0, 1.0)
    x = np.nan_to_num(x, nan=0.0, posinf=1.0, neginf=0.0)
    y = stretch(x, kind)
    return contrast_bias(y, contrast, bias)


def histogram(arr: np.ndarray, lo: float, hi: float, bins: int = 256) -> tuple[np.ndarray, np.ndarray]:
    a = finite(arr)
    if a.size == 0 or hi <= lo:
        return (np.zeros(bins), np.linspace(0, 1, bins + 1))
    return np.histogram(a, bins=bins, range=(lo, hi))


# ----------------------------------------------------------------------------- colour maps
_ANCHORS: dict[str, list[tuple[float, tuple[int, int, int]]]] = {
    # the default: designed in OKLab by tools/make_roman_cmap.py: lightness exactly linear from black to white,
    # shadows 32° on the red side of the Roman navy (purple), the Roman light blue (#70cbff) by the mid-tones
    "roman2": [
        (0.0000, (0, 0, 0)),
        (0.0157, (0, 0, 0)),
        (0.0314, (0, 0, 1)),
        (0.0471, (0, 0, 2)),
        (0.0627, (1, 0, 6)),
        (0.0784, (2, 0, 11)),
        (0.0941, (4, 0, 18)),
        (0.1098, (6, 0, 24)),
        (0.1255, (9, 0, 31)),
        (0.1412, (13, 0, 38)),
        (0.1569, (16, 0, 45)),
        (0.1725, (20, 0, 53)),
        (0.1882, (24, 0, 60)),
        (0.2039, (28, 0, 68)),
        (0.2196, (32, 0, 76)),
        (0.2353, (36, 0, 85)),
        (0.2510, (41, 0, 93)),
        (0.2667, (45, 1, 100)),
        (0.2824, (49, 1, 109)),
        (0.2980, (54, 1, 118)),
        (0.3137, (56, 6, 125)),
        (0.3294, (59, 17, 130)),
        (0.3451, (61, 25, 135)),
        (0.3608, (63, 32, 140)),
        (0.3765, (65, 39, 146)),
        (0.3922, (67, 45, 151)),
        (0.4078, (69, 51, 156)),
        (0.4235, (71, 57, 161)),
        (0.4392, (73, 63, 166)),
        (0.4549, (75, 69, 170)),
        (0.4706, (77, 74, 175)),
        (0.4863, (79, 80, 180)),
        (0.5020, (81, 86, 185)),
        (0.5176, (83, 91, 190)),
        (0.5333, (85, 97, 195)),
        (0.5490, (87, 103, 199)),
        (0.5647, (85, 109, 205)),
        (0.5804, (82, 116, 209)),
        (0.5961, (79, 123, 214)),
        (0.6118, (76, 130, 218)),
        (0.6275, (72, 137, 222)),
        (0.6431, (68, 144, 226)),
        (0.6588, (64, 151, 229)),
        (0.6745, (60, 157, 232)),
        (0.6902, (56, 164, 235)),
        (0.7059, (52, 171, 238)),
        (0.7216, (51, 177, 240)),
        (0.7373, (69, 182, 241)),
        (0.7529, (85, 187, 242)),
        (0.7686, (98, 191, 243)),
        (0.7843, (111, 196, 244)),
        (0.8000, (123, 200, 245)),
        (0.8157, (134, 205, 246)),
        (0.8314, (145, 209, 247)),
        (0.8471, (156, 213, 248)),
        (0.8627, (167, 218, 249)),
        (0.8784, (177, 222, 250)),
        (0.8941, (187, 226, 251)),
        (0.9098, (198, 231, 252)),
        (0.9255, (208, 235, 252)),
        (0.9412, (218, 239, 253)),
        (0.9569, (228, 243, 254)),
        (0.9725, (238, 248, 254)),
        (0.9882, (248, 252, 255)),
        (1.0000, (255, 255, 255)),
    ],
    # black -> Roman navy (#00276b) -> Roman light blue (#70cbff) -> white, anchors placed so lightness climbs
    # about evenly (L* 0, 18, 78, 100); interpolated in RGB, so not uniform
    "roman4": [
        (0.0000, (0, 0, 0)),
        (0.0157, (0, 0, 0)),
        (0.0314, (0, 0, 0)),
        (0.0471, (1, 0, 2)),
        (0.0627, (3, 0, 3)),
        (0.0784, (5, 0, 6)),
        (0.0941, (8, 0, 9)),
        (0.1098, (13, 0, 14)),
        (0.1255, (17, 0, 19)),
        (0.1412, (22, 0, 24)),
        (0.1569, (27, 0, 29)),
        (0.1725, (32, 0, 34)),
        (0.1882, (37, 0, 40)),
        (0.2039, (43, 0, 45)),
        (0.2196, (48, 0, 51)),
        (0.2353, (54, 0, 57)),
        (0.2510, (59, 0, 63)),
        (0.2667, (65, 1, 67)),
        (0.2824, (73, 1, 69)),
        (0.2980, (81, 1, 71)),
        (0.3137, (88, 0, 72)),
        (0.3294, (96, 0, 73)),
        (0.3451, (104, 1, 73)),
        (0.3608, (112, 1, 73)),
        (0.3765, (120, 1, 72)),
        (0.3922, (129, 0, 71)),
        (0.4078, (137, 0, 69)),
        (0.4235, (145, 1, 67)),
        (0.4392, (153, 2, 64)),
        (0.4549, (162, 3, 60)),
        (0.4706, (170, 2, 55)),
        (0.4863, (177, 3, 51)),
        (0.5020, (182, 1, 50)),
        (0.5176, (187, 4, 50)),
        (0.5333, (192, 3, 48)),
        (0.5490, (197, 1, 47)),
        (0.5647, (201, 4, 46)),
        (0.5804, (206, 3, 44)),
        (0.5961, (211, 1, 42)),
        (0.6118, (216, 5, 41)),
        (0.6275, (221, 4, 38)),
        (0.6431, (226, 2, 34)),
        (0.6588, (231, 1, 30)),
        (0.6745, (235, 6, 27)),
        (0.6902, (241, 5, 20)),
        (0.7059, (246, 4, 10)),
        (0.7216, (250, 13, 1)),
        (0.7373, (254, 36, 4)),
        (0.7529, (254, 56, 20)),
        (0.7686, (254, 72, 34)),
        (0.7843, (255, 85, 43)),
        (0.8000, (255, 97, 54)),
        (0.8157, (255, 107, 63)),
        (0.8314, (255, 116, 72)),
        (0.8471, (255, 126, 81)),
        (0.8627, (255, 134, 90)),
        (0.8784, (254, 143, 99)),
        (0.8941, (255, 150, 107)),
        (0.9098, (255, 164, 124)),
        (0.9255, (254, 181, 148)),
        (0.9412, (254, 197, 170)),
        (0.9569, (254, 213, 192)),
        (0.9725, (255, 228, 213)),
        (0.9882, (254, 244, 238)),
        (1.0000, (255, 255, 255)),
    ],
    "roman": [(0.0, (0, 0, 0)), (0.2, (0, 39, 107)), (0.78, (112, 203, 255)), (1.0, (255, 255, 255))],
    "grey": [(0.0, (0, 0, 0)), (1.0, (255, 255, 255))],
    "inferno": [(0.0, (0, 0, 4)), (0.2, (60, 15, 110)), (0.4, (150, 40, 100)), (0.6, (225, 100, 40)),
                (0.8, (250, 180, 30)), (1.0, (252, 255, 164))],
    "viridis": [(0.0, (68, 1, 84)), (0.25, (59, 82, 139)), (0.5, (33, 145, 140)), (0.75, (94, 201, 98)),
                (1.0, (253, 231, 37))],
    "magma": [(0.0, (0, 0, 4)), (0.25, (80, 18, 123)), (0.5, (182, 54, 121)), (0.75, (251, 136, 97)),
              (1.0, (252, 253, 191))],
    "cividis": [(0.0, (0, 32, 77)), (0.5, (124, 124, 120)), (1.0, (255, 234, 70))],
    "heat": [(0.0, (0, 0, 0)), (0.34, (255, 0, 0)), (0.67, (255, 255, 0)), (1.0, (255, 255, 255))],
    "cool": [(0.0, (0, 0, 0)), (0.34, (0, 0, 255)), (0.67, (0, 255, 255)), (1.0, (255, 255, 255))],
    "rainbow": [(0.0, (0, 0, 255)), (0.25, (0, 255, 255)), (0.5, (0, 255, 0)), (0.75, (255, 255, 0)),
                (1.0, (255, 0, 0))],
    "bb": [(0.0, (0, 0, 0)), (0.25, (255, 0, 0)), (0.5, (255, 255, 0)), (0.75, (255, 255, 255)),
           (1.0, (255, 255, 255))],
    "a": [(0.0, (0, 0, 0)), (0.25, (0, 0, 255)), (0.5, (0, 255, 0)), (0.75, (255, 255, 0)), (1.0, (255, 0, 0))],
    "sls": [(0.0, (0, 0, 0)), (0.1, (128, 0, 160)), (0.3, (0, 0, 255)), (0.5, (0, 255, 0)), (0.7, (255, 255, 0)),
            (0.9, (255, 0, 0)), (1.0, (255, 255, 255))],
    "ink": [(0.0, (255, 255, 255)), (0.55, (112, 203, 255)), (1.0, (0, 39, 107))],
    "coolwarm": [(0.0, (59, 76, 192)), (0.5, (221, 221, 221)), (1.0, (180, 4, 38))],
}
COLORMAPS = tuple(_ANCHORS)
AUTO_CMAP = "auto"          # "pick from the band": roman2 for Band 1 data, roman4 for Band 4 (core.cgi.default_cmap)


def lut(name: str, invert: bool = False) -> np.ndarray:
    """A (256, 3) uint8 colour table."""
    anchors = _ANCHORS.get(name, _ANCHORS["grey"])
    xs = np.array([a[0] for a in anchors])
    cols = np.array([a[1] for a in anchors], dtype=float)
    t = np.linspace(0, 1, 256)
    out = np.stack([np.interp(t, xs, cols[:, i]) for i in range(3)], axis=1)
    if invert:
        out = out[::-1]
    return np.clip(out, 0, 255).astype(np.uint8)


def two_colour_lut(c0: tuple[float, float, float], c1: tuple[float, float, float]) -> np.ndarray:
    """A (256, 3) table blending two 0..1 RGB colours (used for the "theme" map)."""
    a = np.array(c0, dtype=float) * 255
    b = np.array(c1, dtype=float) * 255
    t = np.linspace(0, 1, 256)[:, None]
    return np.clip(a * (1 - t) + b * t, 0, 255).astype(np.uint8)


def colourise(y01: np.ndarray, table: np.ndarray) -> np.ndarray:
    """[0, 1] values -> (ny, nx, 3) uint8 RGB."""
    idx = np.clip((np.asarray(y01) * 255.0 + 0.5).astype(np.int32), 0, 255)
    return np.ascontiguousarray(table[idx], dtype=np.uint8)
