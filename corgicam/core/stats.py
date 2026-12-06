"""Statistics, cuts and profiles on arrays (Qt-free)."""
from __future__ import annotations

import math

import numpy as np


def region_stats(arr: np.ndarray) -> dict[str, float]:
    """n, min, max, mean, median, std, sum, mad of the finite values of ``arr``."""
    a = np.asarray(arr, dtype=float).ravel()
    a = a[np.isfinite(a)]
    if a.size == 0:
        return {"n": 0, "min": math.nan, "max": math.nan, "mean": math.nan, "median": math.nan,
                "std": math.nan, "sum": math.nan, "mad": math.nan}
    med = float(np.median(a))
    return {
        "n": int(a.size), "min": float(a.min()), "max": float(a.max()), "mean": float(a.mean()),
        "median": med, "std": float(a.std()), "sum": float(a.sum()),
        "mad": float(np.median(np.abs(a - med))),
    }


def box(arr: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Sub-array for an image-space box (any corner order, clipped); returns it with (x0, y0, x1, y1) inclusive."""
    ny, nx = arr.shape[-2:]
    xa, xb = sorted((int(round(x0)), int(round(x1))))
    ya, yb = sorted((int(round(y0)), int(round(y1))))
    xa, xb = max(0, xa), min(nx - 1, xb)
    ya, yb = max(0, ya), min(ny - 1, yb)
    if xb < xa or yb < ya:
        return (np.zeros((0, 0)), (xa, ya, xb, yb))
    return (arr[..., ya:yb + 1, xa:xb + 1], (xa, ya, xb, yb))


def circle_mask(shape: tuple[int, int], xc: float, yc: float, r: float) -> np.ndarray:
    ny, nx = shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    return (xx - xc) ** 2 + (yy - yc) ** 2 <= r * r


def annulus_mask(shape: tuple[int, int], xc: float, yc: float, r_in: float, r_out: float,
                 bowtie: float | None = None, rotated: bool = False) -> np.ndarray:
    """Pixels with r_in <= r <= r_out about (xc, yc); with ``bowtie`` (a full opening angle in degrees) only the two
    wedges about the x axis, or about the y axis when ``rotated`` (the SPC spectroscopy dark holes)."""
    ny, nx = shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    dx, dy = xx - xc, yy - yc
    r2 = dx * dx + dy * dy
    m = (r2 >= r_in * r_in) & (r2 <= r_out * r_out)
    if bowtie:
        ang = np.arctan2(dy, dx) - (np.pi / 2 if rotated else 0.0)
        off = np.abs((ang + np.pi / 2) % np.pi - np.pi / 2)          # angle from the axis, either way, in [0, pi/2]
        m &= off <= np.radians(bowtie / 2)
    return m


def region_values(arr: np.ndarray, region: tuple | None) -> np.ndarray:
    """The pixels of ``arr`` inside ``region``, for display limits: ``None`` (the whole plane), ``("box", x0, y0, x1, y1)``
    or ``("annulus", xc, yc, r_in, r_out, bowtie, rotated)``, or ``("annuli", ((xc, yc), ...), r_in, r_out, bowtie,
    rotated)`` for the same annulus about several centres (the two beams of a polarimetry frame). A region that holds
    no finite pixel gives the whole plane."""
    if region is None:
        return arr
    kind = region[0]
    if kind == "box":
        sub, _ = box(arr, *region[1:5])
    elif kind == "annulus":
        sub = arr[annulus_mask(arr.shape[-2:], *region[1:7])]
    elif kind == "annuli":
        m = np.zeros(arr.shape[-2:], dtype=bool)
        for xc, yc in region[1]:
            m |= annulus_mask(arr.shape[-2:], xc, yc, *region[2:6])
        sub = arr[m]
    else:
        raise ValueError(f"unknown region {kind!r}")
    if sub.size == 0 or not np.isfinite(sub).any():
        return arr
    return sub


def row_cut(arr: np.ndarray, y: int) -> np.ndarray:
    y = max(0, min(arr.shape[0] - 1, int(y)))
    return np.asarray(arr[y, :], dtype=float)


def col_cut(arr: np.ndarray, x: int) -> np.ndarray:
    x = max(0, min(arr.shape[1] - 1, int(x)))
    return np.asarray(arr[:, x], dtype=float)


def radial_profile(arr: np.ndarray, xc: float, yc: float, rmax: float | None = None, dr: float = 1.0) -> dict[str, np.ndarray]:
    """Azimuthal statistics in concentric annuli of width ``dr`` pixels about (xc, yc), out to ``rmax``.

    Keys: ``r`` (the annulus mid-radius), ``mean``, ``std`` (population, within the annulus), ``median``, ``n`` (finite
    pixels in the annulus) and ``edges`` (the annulus boundaries, ``nbins + 1`` of them). Empty annuli give NaN.
    """
    a = np.asarray(arr, dtype=float)
    ny, nx = a.shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    r = np.hypot(xx - xc, yy - yc)
    if rmax is None:
        rmax = float(r.max())
    dr = max(float(dr), 1e-6)
    good = np.isfinite(a) & (r <= rmax)
    nbins = max(1, int(math.ceil(rmax / dr)))
    idx = np.minimum((r[good] / dr).astype(int), nbins - 1)
    vals = a[good]
    n = np.bincount(idx, minlength=nbins).astype(float)
    s = np.bincount(idx, weights=vals, minlength=nbins)
    s2 = np.bincount(idx, weights=vals * vals, minlength=nbins)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s / n
        var = s2 / n - mean * mean
    std = np.sqrt(np.clip(var, 0, None))
    std[n == 0] = np.nan
    # median per annulus: sort by (annulus, value), then pick the middle of each run
    median = np.full(nbins, np.nan)
    if vals.size:
        order = np.lexsort((vals, idx))
        sv, si = vals[order], idx[order]
        starts = np.searchsorted(si, np.arange(nbins), side="left")
        ends = np.searchsorted(si, np.arange(nbins), side="right")
        for b in np.nonzero(ends > starts)[0]:
            run = sv[starts[b]:ends[b]]
            m = run.size // 2
            median[b] = run[m] if run.size % 2 else 0.5 * (run[m - 1] + run[m])
    radii = (np.arange(nbins) + 0.5) * dr
    return {"r": radii, "mean": mean, "std": std, "median": median, "n": n, "edges": np.arange(nbins + 1) * dr}


def centroid(arr: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> tuple[float, float] | None:
    """Intensity-weighted centroid in a box (background = box median)."""
    sub, (xa, ya, xb, yb) = box(arr, x0, y0, x1, y1)
    if sub.size == 0:
        return None
    s = np.nan_to_num(np.asarray(sub, dtype=float))
    s = s - np.median(s)
    s[s < 0] = 0
    tot = s.sum()
    if tot <= 0:
        return None
    yy, xx = np.mgrid[ya:yb + 1, xa:xb + 1]
    return (float((s * xx).sum() / tot), float((s * yy).sum() / tot))


def fmt(v: float, digits: int = 5) -> str:
    """Compact number formatting for readouts."""
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "nan" if v is None or math.isnan(v) else ("inf" if v > 0 else "-inf")
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    av = abs(v)
    if av == 0:
        return "0"
    if av >= 1e6 or av < 1e-3:
        return f"{v:.{digits - 1}e}"
    return f"{v:.{digits}g}"
