"""A 2D Gaussian fitted inside a circular aperture (Qt-free).

:func:`aperture` cuts the box around a circle out of the image and sets the corners outside the circle
to NaN; :func:`fit` fits an elliptical Gaussian plus a flat background to the finite pixels with
``scipy.optimize.curve_fit``, starting from the moments; :func:`fit_aperture` does both and reports the
result in image pixel coordinates (0-based, like corgidrp's STARLOCX/Y).
"""
from __future__ import annotations

import math

import numpy as np

from . import stats

FWHM = 2.0 * math.sqrt(2.0 * math.log(2.0))        # sigma -> FWHM


def aperture(arr: np.ndarray, xc: float, yc: float, r: float) -> tuple[np.ndarray, int, int]:
    """The box around the circle (xc, yc, r), with everything outside the circle NaN; returns (sub, x0, y0)."""
    r = max(0.5, float(r))
    sub, (x0, y0, _x1, _y1) = stats.box(arr, xc - r, yc - r, xc + r, yc + r)
    out = np.array(sub, dtype=float)
    out[~stats.circle_mask(out.shape, xc - x0, yc - y0, r)] = np.nan
    return out, x0, y0


def model(xy, amp, x0, y0, sx, sy, theta, bg):
    """Elliptical Gaussian: ``theta`` rotates the x axis counter-clockwise (radians)."""
    x, y = xy
    ct, st = math.cos(theta), math.sin(theta)
    u = (x - x0) * ct + (y - y0) * st
    v = -(x - x0) * st + (y - y0) * ct
    return bg + amp * np.exp(-0.5 * ((u / sx) ** 2 + (v / sy) ** 2))


def moments(sub: np.ndarray) -> tuple[float, float, float, float, float, float]:
    """Starting values from the finite pixels: amp, x0, y0, sx, sy, bg (pixel units of ``sub``)."""
    finite = np.isfinite(sub)
    vals = sub[finite]
    bg = float(np.median(vals))
    amp = float(vals.max() - bg)
    yy, xx = np.nonzero(finite)
    w = np.clip(vals - bg, 0, None)
    if w.sum() <= 0:
        w = np.ones_like(vals)
    x0, y0 = float((w * xx).sum() / w.sum()), float((w * yy).sum() / w.sum())
    sx = math.sqrt(max(0.25, float((w * (xx - x0) ** 2).sum() / w.sum())))
    sy = math.sqrt(max(0.25, float((w * (yy - y0) ** 2).sum() / w.sum())))
    return amp, x0, y0, sx, sy, bg


def fit(sub: np.ndarray, x_off: float = 0.0, y_off: float = 0.0) -> dict:
    """Fit the finite pixels of ``sub``. The result's x, y are offset by (x_off, y_off) (image coordinates).

    Keys: ok, message, n, amp, x, y, sigma_x, sigma_y, fwhm_x, fwhm_y, fwhm (geometric mean), theta_deg
    (ccw from +x, the major axis), bg, peak (amp + bg), flux (model volume above the background),
    rms (residual), plus the 1-sigma errors ``x_err``, ``y_err``, ``fwhm_x_err``, ``fwhm_y_err`` when the covariance is finite.
    """
    sub = np.asarray(sub, dtype=float)
    finite = np.isfinite(sub)
    n = int(finite.sum())
    out = {"ok": False, "message": "", "n": n}
    if n < 7:
        out["message"] = "too few pixels (need at least 7)"
        return out
    yy, xx = np.nonzero(finite)
    z = sub[finite]
    amp, x0, y0, sx, sy, bg = moments(sub)
    if amp <= 0:
        out["message"] = "no peak above the background"
        return out
    try:
        from scipy.optimize import curve_fit
        p0 = [amp, x0, y0, sx, sy, 0.0, bg]
        ny, nx = sub.shape
        lo = [0.0, -1.0, -1.0, 0.2, 0.2, -math.pi, -np.inf]
        hi = [np.inf, nx, ny, 2.0 * max(nx, ny), 2.0 * max(nx, ny), math.pi, np.inf]
        p, cov = curve_fit(model, (xx.astype(float), yy.astype(float)), z, p0=p0, bounds=(lo, hi), maxfev=4000)
    except Exception as e:  # noqa: BLE001 - scipy raises RuntimeError/ValueError on a failed fit
        out["message"] = f"fit failed: {e}"
        return out
    amp, x0, y0, sx, sy, theta, bg = (float(v) for v in p)
    if sx < sy:                                   # report the major axis first, theta along it
        sx, sy, theta = sy, sx, theta + math.pi / 2
    theta = (theta + math.pi / 2) % math.pi - math.pi / 2      # into [-90°, 90°)
    resid = z - model((xx, yy), amp, x0, y0, sx, sy, theta, bg)
    out.update({
        "ok": True, "amp": amp, "x": x0 + x_off, "y": y0 + y_off, "sigma_x": sx, "sigma_y": sy,
        "fwhm_x": FWHM * sx, "fwhm_y": FWHM * sy, "fwhm": FWHM * math.sqrt(sx * sy), "theta_deg": math.degrees(theta),
        "bg": bg, "peak": amp + bg, "flux": 2.0 * math.pi * amp * sx * sy, "rms": float(np.sqrt(np.mean(resid ** 2))),
    })
    try:
        err = np.sqrt(np.diag(cov))
        if np.all(np.isfinite(err)):
            out.update({"x_err": float(err[1]), "y_err": float(err[2]), "fwhm_x_err": FWHM * float(err[3]), "fwhm_y_err": FWHM * float(err[4])})
    except Exception:  # noqa: BLE001
        pass
    return out


def fit_aperture(arr: np.ndarray, xc: float, yc: float, r: float) -> dict:
    """Fit inside the circle (xc, yc, r) of ``arr``; the result is in image coordinates and carries the aperture."""
    sub, x0, y0 = aperture(arr, xc, yc, r)
    res = fit(sub, x0, y0)
    res["aperture"] = (float(xc), float(yc), float(r))
    return res


def cutouts(arr: np.ndarray, res: dict, margin: float = 1.3) -> tuple[np.ndarray, np.ndarray | None, int, int]:
    """``(data, model, x0, y0)``: a square cutout of ``arr`` about the aperture in ``res`` (half-width ``margin`` × r)
    and the fitted Gaussian evaluated on the same pixels (NaN where the data is), or None when the fit failed.
    ``x0, y0`` are the cutout's origin in image coordinates."""
    xc, yc, r = res["aperture"]
    half = max(3, int(math.ceil(r * margin)))
    cx, cy = int(round(xc)), int(round(yc))
    x0, x1 = max(0, cx - half), min(arr.shape[1], cx + half + 1)
    y0, y1 = max(0, cy - half), min(arr.shape[0], cy + half + 1)
    data = np.asarray(arr[y0:y1, x0:x1], dtype=float)
    if not res.get("ok") or data.size == 0:
        return data, None, x0, y0
    yy, xx = np.mgrid[y0:y1, x0:x1]
    mdl = model((xx.astype(float), yy.astype(float)), res["amp"], res["x"], res["y"], res["sigma_x"], res["sigma_y"],
                math.radians(res["theta_deg"]), res["bg"])
    return data, np.where(np.isfinite(data), mdl, np.nan), x0, y0
