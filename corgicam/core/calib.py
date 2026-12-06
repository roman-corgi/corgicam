"""Calibration products (DATALVL CAL): what each DATATYPE holds and how to show it (Qt-free).

corgidrp writes every calibration product as a FITS file with ``DATATYPE`` in the first extension header, but what the
data array means differs completely between types: a k gain file is a single number, an astrometric calibration a
vector of named slots, a non-linearity table a grid of curves, a trap list a table of rows, a dark an image.
:func:`describe` turns a loaded :class:`~corgicam.core.fitsio.FitsFile` into a :class:`CalCard`: a title, the values
worth reading in large type, facts, an explanation, and any curves, scatter maps or tables that show the data better
than pixels do. ``CalCard.image`` says whether the image canvas still makes sense (darks, flats, bad-pixel maps,
noise maps, PSF cubes): then the card is a banner over the image; otherwise the card replaces the image.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import cgi, stats
from .fitsio import FitsFile, Layer


@dataclass
class Series:
    label: str
    x: np.ndarray
    y: np.ndarray


@dataclass
class Curves:
    """Lines on common axes."""
    title: str
    xlabel: str
    ylabel: str
    series: list[Series]
    log_x: bool = False
    log_y: bool = False
    marker_y: float | None = None          # a horizontal reference (1 for relative gains)
    vlines: list[tuple[float, str]] = field(default_factory=list)   # labelled vertical marks (the IWA and OWA)
    highlight: int | None = None           # a series drawn heavier, the others fainter (the pane's KL mode)


@dataclass
class Scatter:
    """Points at (x, y), optionally coloured by ``c``."""
    title: str
    x: np.ndarray
    y: np.ndarray
    c: np.ndarray | None = None
    clabel: str = ""
    xlabel: str = "x (px)"
    ylabel: str = "y (px)"
    centre: tuple[float, float] | None = None     # a cross drawn at this point (the FPM centre)
    equal: bool = True                            # keep the aspect ratio (pixel maps)


@dataclass
class Vectors:
    """A vector field sampled on a grid: arrows from (x, y) by (dx, dy), in the units of the axes (a distortion map)."""
    title: str
    x: np.ndarray
    y: np.ndarray
    dx: np.ndarray
    dy: np.ndarray
    xlabel: str = "x (px)"
    ylabel: str = "y (px)"
    unit: str = "px"
    extent: tuple[float, float, float, float] | None = None      # x0, x1, y0, y1 of the frame the field covers


@dataclass
class Table:
    """Rows of named columns; ``cells`` holds strings ready to show."""
    title: str
    columns: list[str]
    cells: list[list[str]]
    note: str = ""


@dataclass
class CalCard:
    datatype: str
    title: str
    big: list[tuple[str, str, str]] = field(default_factory=list)       # (label, value, unit) in large type
    facts: list[tuple[str, str, str]] = field(default_factory=list)     # (label, value, tooltip)
    note: str = ""
    curves: list[Curves] = field(default_factory=list)
    scatters: list[Scatter] = field(default_factory=list)
    vectors: list[Vectors] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    image: bool = False                     # the image canvas stays (the card becomes a banner over it)
    kind: str = "calibration product"       # the line under the title: "<kind>  ·  <datatype>"

    def banner(self) -> str:
        """One line for the top of an image pane: the title and the big values."""
        bits = [self.title] + [f"{lab} {val}{(' ' + unit) if unit else ''}" for lab, val, unit in self.big]
        return "  ·  ".join(b for b in bits if b)


# --------------------------------------------------------------------------- helpers
def _get(hdr, key, default=None):
    try:
        v = hdr.get(key, default)
    except Exception:  # noqa: BLE001
        return default
    return default if v is None else v


def _float(v) -> float | None:
    """A header value as a float, or None when it is missing, blank, unparsable or corgidrp's -999 placeholder."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if (not math.isfinite(f) or f == -999) else f


def _num(v, digits: int = 5) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if math.isfinite(f) and f == int(f) and abs(f) < 1e12:
        return str(int(f))
    return stats.fmt(f, digits)


def _pm(value, err, digits: int = 5) -> str:
    """value ± err, with the error shown to its leading digits."""
    s = _num(value, digits)
    try:
        e = float(err)
    except (TypeError, ValueError):
        return s
    if not math.isfinite(e) or e <= 0:
        return s
    return f"{s} ± {stats.fmt(e, 3)}"


def _ext(file: FitsFile, name: str) -> Layer | None:
    """An extra image layer by extension name (case-insensitive)."""
    for lay in file.layers:
        if lay.name.upper() == name.upper():
            return lay
    return None


def _flat(lay: Layer | None) -> np.ndarray | None:
    return None if lay is None else np.asarray(lay.data).ravel()


def _fact(hdr, key, label, tip: str = "", fmt=_num) -> tuple[str, str, str] | None:
    """A facts row from one keyword, or None when it is missing, blank or (for numbers) a -999 placeholder."""
    v = _get(hdr, key)
    if v is None or v == "" or (fmt is _num and _float(v) is None):
        return None
    return (label, fmt(v), f"{key}: {tip}" if tip else key)


def _facts(hdr, spec) -> list[tuple[str, str, str]]:
    out = []
    for item in spec:
        f = _fact(hdr, *item)
        if f is not None:
            out.append(f)
    return out


def _plane_stats(plane: np.ndarray) -> tuple[str, str, str]:
    s = stats.region_stats(plane)
    return ("median / std", f"{stats.fmt(s['median'], 4)} / {stats.fmt(s['std'], 4)}",
            f"over the {s['n']} finite pixels; min {stats.fmt(s['min'], 4)}, max {stats.fmt(s['max'], 4)}")


COMMON = (("DRPVERSN", "corgidrp version", "the pipeline version that wrote the file", str),
          ("DRPNFILE", "input frames", "how many frames went into the product"),
          ("FTIMEUTC", "frame time (UTC)", "", str), ("SCTSRT", "start (SC time)", "", str), ("MJDSRT", "MJD start", ""))

DETPARAM_TIPS = {
    "KGAINPAR": ("k gain", "electrons per DN at unity EM gain"),
    "FWC_PP_E": ("full well, image area", "electrons, before the gain register"),
    "FWC_EM_E": ("full well, gain register", "electrons"),
    "ROWREADT": ("row read time", "seconds"),
    "NEMGAIN": ("EM gain stages", "number of multiplication register stages"),
    "TELRSTRT": ("telemetry rows start", "first row used for telemetry (-1: none)"),
    "TELREND": ("telemetry rows end", "last telemetry row (None: to the end)"),
    "CRHITRT": ("cosmic ray hit rate", "hits per m² per second"),
    "PIXAREA": ("pixel area", "m² per pixel"),
    "GAINMAX": ("maximum EM gain", "highest commandable EM gain"),
    "DELCNST": ("exposure calculator tolerance", ""),
    "OVERHEAD": ("frame overhead", "seconds per collected frame"),
    "PCECNTMX": ("PC max electrons", "electrons per pixel per frame allowed for photon counting"),
    "TFACTOR": ("PC threshold factor", "read-noise standard deviations at the photon-counting threshold"),
    "READ_N": ("read noise", "electrons, current best estimate"),
}


# --------------------------------------------------------------------------- distortion
EXCAM_SHAPE = (1024, 1024)


def distortion_field(coeffs: np.ndarray, order: int, shape: tuple[int, int] = EXCAM_SHAPE, n: int = 13):
    """The distortion corgidrp's astrometric calibration describes, sampled on an ``n`` × ``n`` grid over a frame
    of ``shape``: (x, y, dx, dy) with dx, dy the shift (corrected − measured, pixels) at each point.

    Follows corgidrp.astrom.transform_coeff_to_map / l3_to_l4.distortion_correction: the first (order+1)² coefficients
    are the x polynomial, the rest the y polynomial, each reshaped to (order+1, order+1), divided by 500^(i+j) and
    evaluated as a 2D Legendre series on coordinates centred on the frame centre (shape // 2).
    """
    from numpy.polynomial import legendre
    coeffs = np.asarray(coeffs, dtype=float)
    k = (order + 1) ** 2
    if coeffs.size < 2 * k:
        raise ValueError(f"{coeffs.size} coefficients, {2 * k} needed for order {order}")
    total = np.arange(order + 1)[:, None] + np.arange(order + 1)[None, :]
    px = coeffs[:k].reshape(order + 1, order + 1) / 500.0 ** total
    py = coeffs[k:2 * k].reshape(order + 1, order + 1) / 500.0 ** total
    ny, nx = shape
    y0, x0 = ny // 2, nx // 2
    xs = np.linspace(0, nx - 1, n)
    ys = np.linspace(0, ny - 1, n)
    gx, gy = np.meshgrid(xs, ys)
    xo, yo = gx.ravel() - x0, gy.ravel() - y0
    dx = legendre.legval2d(xo, yo, px) - xo
    dy = legendre.legval2d(xo, yo, py) - yo
    return gx.ravel(), gy.ravel(), dx, dy


# --------------------------------------------------------------------------- per type
def _kgain(file: FitsFile, hdr) -> CalCard:
    v, e = _flat(file.sci), _flat(file.err)
    card = CalCard("KGain", "k gain", image=False)
    card.big.append(("k gain", _pm(v[0], e[0] if e is not None and e.size else None), _get(hdr, "BUNIT", "e⁻/DN")))
    rn, rne = _float(_get(hdr, "RN")), _float(_get(hdr, "RN_ERR"))
    if rn is not None:
        card.big.append(("read noise", _pm(rn, rne, 4), "e⁻"))
    card.facts = _facts(hdr, COMMON)
    card.note = ("The k gain converts digital numbers to electrons at unity EM gain, measured from the photon transfer "
                 "curve of a flat-field ramp: the variance of the difference of frame pairs against their mean signal. "
                 "The read noise comes from the same fit.")
    ptc = _ext(file, "PTC")
    if ptc is not None and ptc.data.size:
        a = np.asarray(ptc.data, dtype=float)
        if a.ndim == 2 and a.shape[0] == 2:
            card.curves.append(Curves("photon transfer curve", "mean signal (DN)", "variance (DN²)", [Series("PTC", a[0], a[1])]))
        elif a.ndim == 2 and a.shape[1] == 2:
            card.curves.append(Curves("photon transfer curve", "mean signal (DN)", "variance (DN²)", [Series("PTC", a[:, 0], a[:, 1])]))
    return card


def _fluxcal(file: FitsFile, hdr) -> CalCard:
    v, e = _flat(file.sci), _flat(file.err)
    card = CalCard("FluxcalFactor", "flux calibration factor")
    card.big.append(("factor", _pm(v[0], e[0] if e is not None and e.size else None, 5), ""))
    unit = str(_get(hdr, "BUNIT", "")).strip()
    nd = _get(hdr, "FPAMNAME", "") if str(_get(hdr, "FPAMNAME", "")).upper().startswith("ND") else _get(hdr, "FSAMNAME", "")
    card.facts = [("units", unit or "unknown", "BUNIT: per photoelectron per second of the calibrated source"),
                  ("filter", str(_get(hdr, "CFAMNAME", "?")), "CFAMNAME: the colour filter the factor applies to"),
                  ("ND filter", str(nd) if str(nd).upper().startswith("ND") else "none (ND0)", "FPAMNAME or FSAMNAME"),
                  ] + _facts(hdr, COMMON)
    card.note = ("Multiply a count rate in photoelectrons per second by this factor to get a flux density (per Å) or an "
                 "in-band irradiance, in the units above; it was measured on a standard star through this filter.")
    return card


def _detparams(file: FitsFile, hdr) -> CalCard:
    card = CalCard("DetectorParams", "detector parameters")
    rows = []
    for key, (label, tip) in DETPARAM_TIPS.items():
        v = _get(hdr, key, _get(hdr, f"HIERARCH {key}"))
        if v is not None:
            rows.append([key, label, _num(v), tip])
    for k in hdr:
        ks = str(k).replace("HIERARCH ", "")
        if ks not in DETPARAM_TIPS and ks.isupper() and len(ks) > 8 and ks not in ("DATATYPE", "DATALVL", "DRPVERSN", "DRPNFILE", "FTIMEUTC"):
            rows.append([ks, "", _num(_get(hdr, k)), ""])
    card.tables.append(Table("parameters", ["keyword", "parameter", "value", "meaning"], rows,
                             "every value lives in the extension header; the data array is a placeholder"))
    for key in ("KGAINPAR", "READ_N", "FWC_EM_E"):
        v = _get(hdr, key)
        if v is not None:
            card.big.append((DETPARAM_TIPS[key][0], _num(v), {"KGAINPAR": "e⁻/DN", "READ_N": "e⁻", "FWC_EM_E": "e⁻"}[key]))
    mjd = _float(_get(hdr, "MJDSRT"))
    card.facts = ([("valid from (MJD)", _num(mjd), "MJDSRT: the parameters apply from this date")] if mjd is not None else []) + _facts(hdr, COMMON[:1])
    card.note = "EXCAM constants the pipeline reads for exposure, photon-counting and cosmic-ray handling. There is no image."
    return card


def _astrom(file: FitsFile, hdr) -> CalCard:
    v = _flat(file.sci)
    e = _flat(file.err)
    card = CalCard("AstrometricCalibration", "astrometric calibration")
    err = (lambda i: e[i] if e is not None and e.size > i else None)
    if v.size >= 4:
        card.big = [("plate scale", _pm(v[2], err(2), 5), "mas/px"), ("north angle", _pm(v[3], err(3), 5), "°")]
        card.facts = [("boresight RA, Dec", f"{_num(v[0], 8)}, {_num(v[1], 8)} °", "data[0:2]: the boresight on the sky, degrees"),
                      ]
        if v.size >= 6:
            card.facts.append(("mean offset RA, Dec", f"{_num(v[4], 6)}, {_num(v[5], 6)} °", "data[4:6]: average offset of the sources from their catalogue positions"))
        if v.size > 6:
            coeffs = v[6:-1]
            order = int(v[-1]) if math.isfinite(v[-1]) else 0
            card.facts.append(("distortion", f"Legendre order {order}, {coeffs.size} coefficients", "data[6:]: distortion polynomial coefficients, the last element is the order"))
            k = (order + 1) ** 2
            if coeffs.size == 2 * k:
                x, y, dx, dy = distortion_field(coeffs, order)
                mag = np.hypot(dx, dy)
                card.big.append(("max distortion", stats.fmt(float(mag.max()), 3), "px"))
                card.facts.append(("distortion rms", f"{stats.fmt(float(np.sqrt(np.mean(mag ** 2))), 3)} px",
                                   f"over a {EXCAM_SHAPE[1]}×{EXCAM_SHAPE[0]} frame; the pipeline shifts each pixel by the opposite of the arrow"))
                card.vectors.append(Vectors("distortion across the EXCAM frame: corrected − measured position, arrows scaled to the longest",
                                            x, y, dx, dy, extent=(0.0, EXCAM_SHAPE[1] - 1.0, 0.0, EXCAM_SHAPE[0] - 1.0)))
                cols = [f"P{j}(y)" for j in range(order + 1)]
                for axis, block in (("x", coeffs[:k]), ("y", coeffs[k:])):
                    m = block.reshape(order + 1, order + 1)
                    card.tables.append(Table(f"{axis} coefficients c[i, j] of Pi(x) Pj(y)", ["Pi(x) \\ Pj(y)"] + cols,
                                             [[f"P{i}(x)"] + [_num(c, 6) for c in m[i]] for i in range(order + 1)],
                                             "as stored: divide by 500^(i+j) for coordinates in pixels from the frame centre"))
            else:
                card.tables.append(Table("distortion coefficients", ["index", "coefficient"], [[str(i), _num(c, 6)] for i, c in enumerate(coeffs)],
                                         f"not the 2 × (order+1)² = {2 * k} values a Legendre fit of order {order} has"))
    card.note = ("The plate scale and the angle of north from the detector's +y axis (counter-clockwise), with the "
                 "boresight and the distortion fit, measured on an astrometric field. The data array is this vector, not an image.")
    return card


def _nonlin(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("NonLinearityCalibration", "non-linearity correction")
    if a.ndim == 2 and a.shape[0] >= 2 and a.shape[1] >= 2:
        gains, counts, rel = a[0, 1:], a[1:, 0], a[1:, 1:]
        series = [Series(f"EM gain {_num(g)}", counts, rel[:, j]) for j, g in enumerate(gains)]
        card.curves.append(Curves("relative gain against signal, one curve per EM gain", "signal (DN)", "relative gain",
                                  series, marker_y=1.0))
        card.facts = [("EM gains", f"{gains.size}: {_num(gains.min())} to {_num(gains.max())}", "the first row of the table"),
                      ("signal range", f"{_num(counts.min())} to {_num(counts.max())} DN", "the first column of the table"),
                      ("relative gain range", f"{stats.fmt(np.nanmin(rel), 4)} to {stats.fmt(np.nanmax(rel), 4)}", "the curves straddle 1")]
        cols = ["DN \\ EM gain"] + [_num(g) for g in gains]
        rows = [[_num(c)] + [stats.fmt(x, 4) for x in rel[i]] for i, c in enumerate(counts)]
        card.tables.append(Table("the table", cols, rows, "rows: signal in DN; columns: EM gain; cells: relative gain"))
    card.note = ("The detector's response is not quite linear: each curve is the relative gain (measured over expected) as a "
                 "function of signal for one EM gain. The pipeline divides raw frames by the interpolated value.")
    return card


def _bpm(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data)
    card = CalCard("BadPixelMap", "bad pixel map", image=True)
    flagged = a != 0
    n, tot = int(flagged.sum()), int(a.size)
    card.big.append(("bad pixels", f"{n}", f"of {tot} ({100.0 * n / max(tot, 1):.2f} %)"))
    if np.issubdtype(a.dtype, np.integer) or np.all(np.mod(a[np.isfinite(a)], 1) == 0):
        vals = a[flagged].astype(np.int64)
        bits = {}
        for bit in range(0, 32):
            c = int(((vals >> bit) & 1).sum())
            if c:
                bits[cgi.DQ_BITS.get(bit, f"bit {bit}")] = c
        for name, c in sorted(bits.items(), key=lambda kv: -kv[1]):
            card.facts.append((name, f"{c}", "pixels carrying this DQ flag"))
    card.note = "Non-zero pixels are bad; the value is the DQ flag combination the pipeline will set on every frame it corrects."
    return card


def _dark(file: FitsFile, hdr) -> CalCard:
    card = CalCard("Dark", "master dark", image=True)
    pc = str(_get(hdr, "PC_STAT", "")).lower()
    kind = "photon-counted" if "photon" in pc else ("analog" if pc else "")
    synth = _get(hdr, "IS_SYNTH")
    how = "synthesised from the noise maps" if str(synth) in ("1", "True") else ("stacked from dark frames" if str(synth) in ("0", "False") else "")
    card.facts = _facts(hdr, (("EXPTIME", "exposure", "seconds"), ("EMGAIN_C", "EM gain", "commanded EM gain"),
                              ("NUM_FR", "frames", "frames combined"), ("PCTHRESH", "PC threshold", "electrons; -999 when not photon counted")))
    plane = file.sci.plane(0)
    card.facts.append(_plane_stats(plane))
    if file.err is not None:
        for key, label in (("KGAINPAR", "k gain used"), ("RN", "read noise used")):
            f = _fact(file.err.header, key, label)
            if f:
                card.facts.append(f)
    card.facts += _facts(hdr, COMMON)
    card.big = [(f"{kind} dark".strip(), "", how)]
    card.note = (f"Bias, dark current, clock-induced charge and fixed-pattern noise for this exposure time and EM gain, in "
                 f"{_get(hdr, 'BUNIT', 'detected electrons')}; subtracted from every science frame taken the same way.")
    return card


def _flatfield(file: FitsFile, hdr) -> CalCard:
    card = CalCard("FlatField", "flat field", image=True)
    plane = file.sci.plane(0)
    s = stats.region_stats(plane)
    card.big = [("median", stats.fmt(s["median"], 4), ""), ("std", stats.fmt(s["std"], 3), "")]
    card.facts = [("range", f"{stats.fmt(s['min'], 4)} to {stats.fmt(s['max'], 4)}", f"{s['n']} finite pixels")] + _facts(hdr, COMMON)
    card.note = "Dimensionless pixel-to-pixel response, normalised about 1; science frames are divided by it."
    return card


def _noisemaps(file: FitsFile, hdr) -> CalCard:
    card = CalCard("DetectorNoiseMaps", "detector noise maps", image=True)
    bo, boe = _float(_get(hdr, "B_O")), _float(_get(hdr, "B_O_ERR"))
    if bo is not None:
        card.big.append(("bias offset", _pm(bo, boe, 5), str(_get(hdr, "B_O_UNIT", "DN"))))
    names = ("FPN", "CIC", "dark current")
    for i, name in enumerate(names):
        if file.sci.n_slices > i:
            lab, val, tip = _plane_stats(file.sci.plane(i))
            card.facts.append((f"{name} {lab}", val, tip))
    for key, label, tip in (("FPN_IMM", "FPN, image-area mean", "mean of the fixed-pattern-noise map over the image area"),
                            ("CIC_IMM", "CIC, image-area mean", "mean clock-induced charge, electrons per pixel per frame"),
                            ("DC_IMM", "dark current, image-area mean", "mean dark current, electrons per pixel per second")):
        v = _float(_get(hdr, key))
        if v is not None:
            card.facts.append((label, _num(v, 4), f"{key}: {tip}"))
    card.facts += _facts(hdr, COMMON)
    card.note = ("Three maps in one cube: fixed-pattern noise (slice 0), clock-induced charge per frame (1) and dark current "
                 "per second (2), in detected electrons; a synthetic dark for any exposure time and EM gain is built from them.")
    return card


def _fpamfsam(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("FpamFsamCal", "FPAM / FSAM to EXCAM transforms")
    if a.shape == (2, 2, 2):
        for i, name in enumerate(("FPAM", "FSAM")):
            m = a[i]
            card.tables.append(Table(f"{name} → EXCAM (px/µm)", ["", "H", "V"],
                                     [["x", _num(m[0, 0], 6), _num(m[0, 1], 6)], ["y", _num(m[1, 0], 6), _num(m[1, 1], 6)]]))
    card.note = ("Each 2×2 matrix maps a mask-stage displacement (H, V in µm) to the shift of its image on EXCAM (x, y in "
                 "pixels). The pipeline uses them to place the focal-plane and field-stop masks on the detector.")
    return card


def _mueller(file: FitsFile, hdr, dtype: str) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    e = file.err.plane(0) if file.err is not None else None
    card = CalCard(dtype, "Mueller matrix" + (" (ND filter)" if dtype.startswith("ND") else ""))
    if a.shape == (4, 4):
        cells = [[["I", "Q", "U", "V"][i]] + [(_pm(a[i, j], e[i, j], 5) if e is not None and e.shape == (4, 4) else _num(a[i, j], 5)) for j in range(4)] for i in range(4)]
        card.tables.append(Table("M", ["", "I", "Q", "U", "V"], cells))
        card.big = [("diattenuation", stats.fmt(float(np.hypot(a[0, 1], a[0, 2]) / a[0, 0]) if a[0, 0] else math.nan, 4), "")]
    card.facts = [("FPAM", str(_get(hdr, "FPAMNAME", "?")), "FPAMNAME: ND225/ND475 make it the ND filter's matrix"),
                  ("filter", str(_get(hdr, "CFAMNAME", "?")), "CFAMNAME")] + _facts(hdr, COMMON)
    card.note = "The instrument's polarimetric response: Stokes out = M · Stokes in, measured with the polarizer calibration."
    return card


TRAP_COLS = ["row", "col", "sub-electrode", "trap index", "capture τ", "max dipole", "energy level", "hole cross-section", "fit R²", "release τ"]


def _traps(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("TrapCalibration", "charge traps (trap pumping)")
    n = a.shape[0] if a.ndim == 2 else 0
    card.big.append(("traps", f"{n}", "found"))
    if a.ndim == 2:
        cols = TRAP_COLS[:a.shape[1]] + [f"col {i}" for i in range(len(TRAP_COLS), a.shape[1])]
        card.tables.append(Table("traps", cols, [[_num(x, 5) for x in row] for row in a]))
        if a.shape[1] >= 2:
            card.scatters.append(Scatter("trap positions on the detector", a[:, 1], a[:, 0],
                                         a[:, 4] if a.shape[1] > 4 else None, "capture τ"))
    dens = _ext(file, "TRAP_DENSITIES")
    if dens is not None and np.asarray(dens.data).ndim == 2:
        d = np.asarray(dens.data, dtype=float)
        card.tables.append(Table("trap densities", ["density", "E", "cross-section"][:d.shape[1]], [[_num(x, 5) for x in row] for row in d]))
    card.facts = _facts(hdr, (("BADFITCT", "bad fits", "dipoles whose fit failed"), ("PRSBELCT", "pre-selected", ""),
                              ("UNFITDAT", "unfitted", ""), ("UNTEMPFD", "no temperature fit", ""),
                              ("TWOORLES", "two or fewer points", ""), ("NONCONTC", "non-contiguous", ""))) + _facts(hdr, COMMON)
    card.note = "One row per trap: its position, which electrode phase, and the fitted capture and release time constants."
    return card


def _ctmap(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("CoreThroughputMap", "core throughput map")
    if a.ndim == 2 and a.shape[0] == 3:
        x, y, ct = a
        r = np.hypot(x, y)
        order = np.argsort(r)
        card.big = [("samples", f"{ct.size}", ""), ("CT range", f"{stats.fmt(np.nanmin(ct), 3)} to {stats.fmt(np.nanmax(ct), 3)}", "")]
        card.scatters.append(Scatter("core throughput about the FPM centre", x, y, ct, "CT", "x − FPM centre (px)", "y − FPM centre (px)", centre=(0.0, 0.0)))
        card.curves.append(Curves("core throughput against separation", "separation (px)", "CT", [Series("CT", r[order], ct[order])]))
    sx, sy = _get(hdr, "STARLOCX"), _get(hdr, "STARLOCY")
    if sx is not None:
        card.facts.append(("FPM centre", f"{_num(sx, 6)}, {_num(sy, 6)}", "STARLOCX/Y"))
    card.facts += _facts(hdr, COMMON)
    card.note = "Fraction of a point source's light that lands in its core, sampled across the dark hole (x, y relative to the mask centre)."
    return card


def _ctcal(file: FitsFile, hdr) -> CalCard:
    card = CalCard("CoreThroughputCalibration", "core throughput calibration", image=True)
    n = file.sci.n_slices
    card.big = [("PSF stamps", f"{n}", "")]
    ex = _ext(file, "CTEXCAM")
    if ex is not None and np.asarray(ex.data).ndim == 2 and np.asarray(ex.data).shape[0] == 3:
        x, y, ct = np.asarray(ex.data, dtype=float)
        card.big.append(("CT range", f"{stats.fmt(np.nanmin(ct), 3)} to {stats.fmt(np.nanmax(ct), 3)}", ""))
        card.scatters.append(Scatter("core throughput at each PSF position (EXCAM px)", x, y, ct, "CT"))
    for name, label in (("CTFPAM", "FPAM (H, V)"), ("CTFSAM", "FSAM (H, V)")):
        lay = _ext(file, name)
        if lay is not None:
            v = _flat(lay)
            card.facts.append((label, ", ".join(_num(t, 6) for t in v[:2]) + " µm", f"{name}: the mask-stage position during the sweep"))
    card.facts += _facts(hdr, COMMON)
    card.note = "The off-axis PSF measured at many positions (the cube's slices) with the core throughput at each."
    return card


def _ndsweet(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("NDFilterSweetSpotDataset", "ND filter sweet spot")
    if a.ndim == 2 and a.shape[1] == 3:
        od, x, y = a.T
        card.big = [("OD", f"{stats.fmt(np.nanmean(od), 4)}", f"mean of {od.size} samples"),
                    ("spread", f"{stats.fmt(np.nanmax(od) - np.nanmin(od), 3)}", "max − min")]
        card.scatters.append(Scatter("optical density across the sweet spot (EXCAM px)", x, y, od, "OD"))
        card.tables.append(Table("samples", ["OD", "x", "y"], [[_num(v, 5) for v in row] for row in a]))
    card.facts = [("ND filter", str(_get(hdr, "FPAMNAME", _get(hdr, "FSAMNAME", "?"))), "FPAMNAME / FSAMNAME")] + _facts(hdr, COMMON)
    card.note = "The ND filter's optical density measured at several detector positions; the pipeline interpolates it at a star's position."
    return card


def _ndspec(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("NDSpectroscopy", "ND filter spectral transmission")
    if a.ndim == 3 and a.shape[2] == 4:
        series = [Series(f"({_num(a[i, 0, 2], 4)}, {_num(a[i, 0, 3], 4)})", a[i, :, 0], a[i, :, 1]) for i in range(a.shape[0])]
        card.curves.append(Curves("optical density against wavelength, one curve per position", "wavelength", "OD", series))
        card.big = [("positions", f"{a.shape[0]}", ""), ("wavelengths", f"{a.shape[1]}", "")]
    card.note = "The ND filter's optical density as a function of wavelength at each measured position (x, y in the legend)."
    return card


def _specflux(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("SpecFluxCal", "spectroscopic flux calibration")
    if a.ndim == 2 and a.shape[0] == 2:
        card.curves.append(Curves("calibration factor against wavelength", "wavelength (nm)", str(_get(hdr, "BUNIT", "factor")), [Series("factor", a[0], a[1])]))
        card.big = [("wavelengths", f"{a.shape[1]}", f"{_num(a[0].min())} to {_num(a[0].max())} nm")]
    card.facts = [("filter", str(_get(hdr, "CFAMNAME", "?")), "CFAMNAME"), ("FPAM", str(_get(hdr, "FPAMNAME", "?")), "FPAMNAME")] + _facts(hdr, COMMON)
    card.note = "Per-wavelength conversion from photoelectrons per second per bin to flux density, from a standard star's spectrum."
    return card


def _linespread(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("LineSpread", "line spread function")
    gp = _ext(file, "GAUSS_PAR")
    if gp is not None:
        g = _flat(gp)
        if g.size >= 6:
            card.big = [("FWHM", _pm(g[2], g[5], 4), "nm"), ("centre", _pm(g[1], g[4], 5), "nm")]
            card.facts.append(("amplitude", _pm(g[0], g[3], 4), "GAUSS_PAR[0] ± [3]"))
    if a.ndim == 2 and a.shape[0] == 2:
        card.curves.append(Curves("normalised flux against wavelength", "wavelength (nm)", "flux", [Series("profile", a[0], a[1])]))
    card.facts += _facts(hdr, COMMON)
    card.note = "The spectrograph's response to a monochromatic line, with the Gaussian fitted to it."
    return card


def _slit(file: FitsFile, hdr) -> CalCard:
    card = CalCard("SlitTransmission", "slit transmission", image=True)
    a = np.asarray(file.sci.data, dtype=float)
    xo, yo = _flat(_ext(file, "XOFF")), _flat(_ext(file, "YOFF"))
    card.big = [("positions", f"{a.shape[0] if a.ndim == 2 else 0}", ""), ("wavelengths", f"{a.shape[1] if a.ndim == 2 else 0}", "")]
    card.facts = [("slit", str(_get(hdr, "FSAMNAME", "?")), "FSAMNAME")]
    if xo is not None and yo is not None:
        card.facts.append(("offsets x, y", f"{_num(xo.min(), 4)}..{_num(xo.max(), 4)}, {_num(yo.min(), 4)}..{_num(yo.max(), 4)} px", "XOFF / YOFF: the source offset from the slit centre per row"))
    if a.ndim == 2 and a.shape[0] <= 12:
        series = [Series(f"row {i}" + (f" ({_num(xo[i], 3)}, {_num(yo[i], 3)})" if xo is not None and i < xo.size else ""), np.arange(a.shape[1]), a[i]) for i in range(a.shape[0])]
        card.curves.append(Curves("transmission against wavelength bin, one curve per offset", "wavelength bin", "transmission", series))
    card.note = "Transmission through the slit against wavelength (columns) for each source offset (rows); shown as an image, with the rows as curves."
    return card


def _centroids(file: FitsFile, hdr) -> CalCard:
    a = np.asarray(file.sci.data, dtype=float)
    card = CalCard("SpectroscopyCentroidPSF", "PSF centroids (spectroscopy)")
    if a.ndim == 2 and a.shape[1] == 2:
        card.big = [("centroids", f"{a.shape[0]}", "")]
        card.scatters.append(Scatter("fitted centroids (EXCAM px)", a[:, 0], a[:, 1]))
        card.tables.append(Table("centroids", ["x", "y"], [[_num(v, 5) for v in row] for row in a]))
    card.facts = _facts(hdr, COMMON)
    card.note = "Fitted PSF centroids of the dispersed source, used to build the dispersion model."
    return card


def _dispersion(file: FitsFile, hdr) -> CalCard:
    card = CalCard("DispersionModel", "dispersion model")
    tab = file.tables[0] if file.tables else None
    if tab is not None:
        cols = tab.columns
        ca, cae = cols.get("clocking_angle"), cols.get("clocking_angle_uncertainty")
        if ca is not None:
            card.big = [("clocking angle", _pm(np.ravel(ca)[0], np.ravel(cae)[0] if cae is not None else None, 5), "°")]
        for name, label in (("pos_vs_wavlen_polycoeff", "position vs wavelength (mm per nmⁿ)"), ("wavlen_vs_pos_polycoeff", "wavelength vs position (nm per mmⁿ)")):
            c = cols.get(name)
            if c is not None:
                c = np.ravel(np.asarray(c, dtype=float))
                card.tables.append(Table(label, ["power"] + [str(i) for i in range(c.size)], [["coefficient"] + [_num(v, 6) for v in c]]))
    card.note = ("The dispersion axis angle (counter-clockwise from +x) and the polynomials between wavelength and displacement "
                 "along it, relative to the band's reference wavelength. The file holds a one-row table, not an image.")
    return card


def _filteroffset(file: FitsFile, hdr) -> CalCard:
    card = CalCard("SpecFilterOffset", "spectroscopy filter offsets")
    tab = file.tables[0] if file.tables else None
    if tab is not None:
        rows = []
        for name, col in tab.columns.items():
            v = np.ravel(np.asarray(col, dtype=float))
            rows.append([name] + [_num(x, 5) for x in v[:2]])
        card.tables.append(Table("offsets per filter", ["filter", "x (px)", "y (px)"], rows))
        card.big = [("filters", f"{len(rows)}", "")]
    card.note = "The shift of a source's image on EXCAM when the colour filter changes, per filter, in pixels."
    return card


def _generic(file: FitsFile, hdr, dtype: str) -> CalCard:
    """A calibration type the viewer has no recipe for: the image if it looks like one, the array as a table otherwise."""
    lay = file.sci
    if lay is None:
        card = CalCard(dtype, dtype)
        for t in file.tables:
            card.tables.append(Table(t.name, list(t.columns), [[_num(np.ravel(col)[i], 5) if i < np.ravel(col).size else "" for col in t.columns.values()] for i in range(t.nrows)]))
        return card
    a = np.asarray(lay.data)
    if a.ndim == 2 and min(a.shape) > 16 or a.ndim == 3:
        return CalCard(dtype, dtype, image=True, facts=_facts(hdr, COMMON), note="a calibration image the viewer has no special layout for")
    card = CalCard(dtype, dtype, facts=_facts(hdr, COMMON), note="the whole data array, as the viewer has no special layout for this product")
    if a.ndim == 2:
        card.tables.append(Table("data", [str(j) for j in range(a.shape[1])], [[_num(v, 5) for v in row] for row in a]))
    return card


BUILDERS = {
    "KGain": _kgain, "FluxcalFactor": _fluxcal, "DetectorParams": _detparams, "AstrometricCalibration": _astrom,
    "NonLinearityCalibration": _nonlin, "BadPixelMap": _bpm, "Dark": _dark, "FlatField": _flatfield, "DetectorNoiseMaps": _noisemaps,
    "FpamFsamCal": _fpamfsam, "TrapCalibration": _traps, "CoreThroughputMap": _ctmap, "CoreThroughputCalibration": _ctcal,
    "NDFilterSweetSpotDataset": _ndsweet, "NDSpectroscopy": _ndspec, "SpecFluxCal": _specflux, "LineSpread": _linespread,
    "SlitTransmission": _slit, "SpectroscopyCentroidPSF": _centroids, "DispersionModel": _dispersion, "SpecFilterOffset": _filteroffset,
}
#: image-like calibration products (the card is a banner over the image)
IMAGE_TYPES = frozenset(k for k, fn in BUILDERS.items() if k in ("BadPixelMap", "Dark", "FlatField", "DetectorNoiseMaps", "CoreThroughputCalibration", "SlitTransmission"))



def datatype(file: FitsFile) -> str:
    """The DATATYPE of a loaded file ('' for none / Image)."""
    hdr = file.header
    dt = str(_get(hdr, "DATATYPE", "")).strip()
    if dt == "Image":
        return ""
    if dt.startswith("Mueller") or dt.startswith("NDMueller"):
        return dt
    return dt


def is_calibration(file: FitsFile) -> bool:
    dt = datatype(file)
    return bool(dt) or str(_get(file.header, "DATALVL", "")).strip().upper() == "CAL"


def describe(file: FitsFile) -> CalCard | None:
    """The card for a calibration product, cached on the file; None for science data."""
    cached = file.extras.get("calcard", False)
    if cached is not False:
        return cached
    card = None
    if is_calibration(file):
        hdr = file.header
        dt = datatype(file) or "calibration"
        try:
            if dt in ("MuellerMatrix", "NDMuellerMatrix"):
                card = _mueller(file, hdr, dt)
            elif dt in BUILDERS:
                card = BUILDERS[dt](file, hdr)
            else:
                card = _generic(file, hdr, dt)
        except Exception as exc:  # noqa: BLE001 - a malformed product still gets a card
            card = _generic(file, hdr, dt)
            card.note = f"{card.note}  (could not read it as a {dt}: {type(exc).__name__}: {exc})"
        lvl = str(_get(hdr, "DATALVL", "")).strip()
        if lvl and not any(f[0] == "level" for f in card.facts):
            card.facts.insert(0, ("level", f"{lvl}  {dt}", "DATALVL  DATATYPE"))
    file.extras["calcard"] = card
    return card
