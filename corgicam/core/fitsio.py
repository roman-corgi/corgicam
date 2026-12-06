"""FITS loading, corgidrp-aware and Qt-free.

A corgidrp product is a primary HDU with no data, the image in extension 1, an
``ERR`` extension with a leading error-term axis, a ``DQ`` extension of bit
flags and optional extra image extensions (``KL_THRU``, ``CT_THRU``, ``PTC``,
...). Plain FITS files (data in the primary HDU) load as a single SCI layer.
Every image HDU becomes a :class:`Layer`; cubes keep their first axis as the
slice axis with labels worked out from the headers (KL modes, Stokes
parameters, wavelengths).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
from astropy.io import fits

KINDS = ("sci", "err", "dq", "other")
STOKES_LABELS = ("I", "Q", "U", "V")
#: the two beams of an L3 polarimetry cube (corgidrp's split_image_by_polarization_state), by Wollaston prism
POL_PAIR_LABELS = {"POL0": ("0°", "90°"), "POL45": ("45°", "135°")}
#: slice axes whose slices are looked at together (the automatic pair view): the two beams, the Stokes planes
PAIR_AXES = ("polarization", "Stokes")
#: the three planes of corgidrp's DetectorNoiseMaps product
NOISE_MAP_LABELS = ("FPN", "CIC", "dark current")


@dataclass
class Layer:
    """One image extension: a 2D plane or a 3D cube (slices first)."""

    name: str
    kind: str
    data: np.ndarray
    header: fits.Header
    hdu_index: int                          # -1 for a layer computed from others (the pol sum and difference)
    slice_axis: str = ""
    slice_labels: list[str] = field(default_factory=list)
    derived: str = ""                       # "sum" / "diff": a plane computed from the two beams of a pol cube
    companions: dict[str, np.ndarray] = field(default_factory=dict)   # the ERR / DQ planes of a derived layer

    @property
    def is_cube(self) -> bool:
        return self.data.ndim == 3

    @property
    def n_slices(self) -> int:
        return int(self.data.shape[0]) if self.is_cube else 1

    @property
    def shape2d(self) -> tuple[int, int]:
        return (int(self.data.shape[-2]), int(self.data.shape[-1]))

    def plane(self, index: int = 0) -> np.ndarray:
        if self.is_cube:
            return self.data[max(0, min(index, self.n_slices - 1))]
        return self.data

    def slice_label(self, index: int) -> str:
        if 0 <= index < len(self.slice_labels):
            return self.slice_labels[index]
        return str(index)

    @property
    def pair_count(self) -> int:
        """How many slices belong together on screen: 2 for the beams of a polarization cube, up to 4 for a Stokes
        cube, 0 for anything else (KL modes and wavelengths are stepped through, not shown at once)."""
        return self.n_slices if self.is_cube and self.slice_axis in PAIR_AXES and 2 <= self.n_slices <= 4 else 0

    def describe(self) -> str:
        shape = "x".join(str(s) for s in self.data.shape[::-1])
        return f"{self.name} {shape} {self.data.dtype.name}"


@dataclass
class Table:
    """A binary-table HDU (the dispersion model, the filter offsets): its columns by name."""

    name: str
    header: fits.Header
    hdu_index: int
    columns: dict[str, np.ndarray]

    @property
    def nrows(self) -> int:
        return int(max((np.asarray(c).shape[0] for c in self.columns.values()), default=0))


@dataclass
class FitsFile:
    """A loaded file: primary header plus one layer per image HDU and one Table per binary-table HDU (a file may hold
    only tables: corgidrp's DispersionModel and SpecFilterOffset products)."""

    path: str
    pri_header: fits.Header
    layers: list[Layer]
    tables: list[Table] = field(default_factory=list)
    extras: dict = field(default_factory=dict)      # caches other modules hang on the file (the calibration card)

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    def layer(self, kind_or_name: str) -> Layer | None:
        """By kind (sci, err, dq), name (SCI, KL_THRU, 0°+90°, …) or derivation (sum, diff)."""
        for lay in self.layers:
            if lay.kind == kind_or_name or lay.name == kind_or_name or (lay.derived and lay.derived == kind_or_name):
                return lay
        return None

    @property
    def sci(self) -> Layer | None:
        """The first image layer (None for a table-only file)."""
        return self.layer("sci") or (self.layers[0] if self.layers else None)

    @property
    def err(self) -> Layer | None:
        return self.layer("err")

    @property
    def dq(self) -> Layer | None:
        return self.layer("dq")

    @property
    def ext_header(self) -> fits.Header:
        if self.sci is not None:
            return self.sci.header
        return self.tables[0].header if self.tables else fits.Header()

    @property
    def header(self) -> fits.Header:
        """Primary and image-extension keywords merged (the extension wins)."""
        merged = fits.Header()
        for hdr in (self.pri_header, self.ext_header):
            for card in hdr.cards:
                if card.keyword in ("COMMENT", "HISTORY", ""):
                    continue
                try:
                    merged[card.keyword] = (card.value, card.comment)
                except Exception:  # noqa: BLE001 - a malformed card must not sink the file
                    continue
        return merged

    def headers(self) -> list[tuple[str, fits.Header]]:
        """(title, header) pairs for a header viewer: PRIMARY first, then every layer."""
        out = [("PRIMARY", self.pri_header)]
        for lay in self.layers:
            if lay.hdu_index <= 0:          # the primary is listed already; derived layers have no HDU
                continue
            out.append((lay.name, lay.header))
        return out

    def history(self) -> list[str]:
        lines: list[str] = []
        for hdr in (self.pri_header, self.ext_header):
            if "HISTORY" in hdr:
                lines.extend(str(h) for h in hdr["HISTORY"])
        return lines


# ----------------------------------------------------------------------------- loading
def _as_image(arr: np.ndarray, kind: str) -> np.ndarray:
    """Native-endian array with 2 or 3 axes (leading size-1 axes squeezed away)."""
    a = np.asarray(arr)
    if kind == "dq":
        if not np.issubdtype(a.dtype, np.integer):
            a = np.nan_to_num(a).astype(np.int64)
        elif a.dtype.byteorder not in ("=", "|"):
            a = a.astype(a.dtype.newbyteorder("="))
    else:
        a = a.astype(np.float64, copy=False)
    if a.ndim == 0:
        a = a.reshape(1, 1)
    elif a.ndim == 1:
        a = a.reshape(1, -1)
    while a.ndim > 2 and a.shape[0] == 1:
        a = a[0]
    if a.ndim > 3:
        a = a.reshape(-1, a.shape[-2], a.shape[-1])
    return np.ascontiguousarray(a)


def _wavelength_labels(hdr: fits.Header, n: int) -> list[str] | None:
    try:
        crval = float(hdr["CRVAL3"])
        cdelt = float(hdr.get("CDELT3", hdr.get("CD3_3", 0.0)))
        crpix = float(hdr.get("CRPIX3", 1.0))
    except (KeyError, TypeError, ValueError):
        return None
    unit = str(hdr.get("CUNIT3", "")).strip()
    vals = crval + (np.arange(n) + 1 - crpix) * cdelt
    if unit.lower() in ("m", "meter", "metre"):
        vals, unit = vals * 1e9, "nm"
    elif unit.lower() in ("um", "micron", "micrometer"):
        vals, unit = vals * 1e3, "nm"
    return [f"{v:.1f} {unit}".strip() for v in vals]


def slice_info(hdr: fits.Header, n: int, kind: str = "sci") -> tuple[str, list[str]]:
    """What a cube's first axis means and a label per slice."""
    ctype3 = str(hdr.get("CTYPE3", "")).strip().upper()
    kl_keys = [k for k in hdr if k.startswith("KLMODE") and k[6:].isdigit()]
    if ctype3 == "KLMODES" or kl_keys:
        labels = []
        for i in range(n):
            v = hdr.get(f"KLMODE{i}", "")
            labels.append(f"KL {v}" if v not in ("", None) else f"KL slice {i}")
        return ("KL modes", labels)
    if ctype3 == "STOKES":
        return ("Stokes", [STOKES_LABELS[i] if i < 4 else str(i) for i in range(n)])
    if ctype3 in ("WAVE", "AWAV", "WAVELEN", "WAVELENGTH"):
        labels = _wavelength_labels(hdr, n)
        if labels:
            return ("wavelength", labels)
    dpam = str(hdr.get("DPAMNAME", "")).strip().upper()
    if n == 2 and not ctype3 and dpam in POL_PAIR_LABELS:      # an L3 pol frame: nothing names the axis but the prism
        return ("polarization", list(POL_PAIR_LABELS[dpam]))
    if n == 3 and str(hdr.get("DATATYPE", "")).strip() == "DetectorNoiseMaps":
        return ("noise map", list(NOISE_MAP_LABELS))
    if kind == "err":
        return ("error term", [f"term {i}" for i in range(n)])
    return ("slice", [str(i) for i in range(n)])


def load(path: str, memmap: bool = False) -> FitsFile:
    """Load every image HDU of ``path`` into layers."""
    with fits.open(path, memmap=memmap, ignore_missing_simple=True, ignore_missing_end=True) as hdul:
        pri = hdul[0].header.copy()
        image_hdus = []
        tables: list[Table] = []
        for i, hdu in enumerate(hdul):
            if isinstance(hdu, (fits.BinTableHDU, fits.TableHDU)):
                try:
                    cols = {str(c.name): np.array(hdu.data[c.name]) for c in hdu.columns}
                except Exception:  # noqa: BLE001 - unreadable table
                    continue
                tables.append(Table(name=str(hdu.name or f"HDU{i}").strip().upper(), header=hdu.header.copy(), hdu_index=i, columns=cols))
                continue
            if not isinstance(hdu, (fits.PrimaryHDU, fits.ImageHDU, fits.CompImageHDU)):
                continue
            try:
                if hdu.data is None or hdu.data.size == 0:
                    continue
            except Exception:  # noqa: BLE001 - unreadable data section
                continue
            image_hdus.append((i, hdu))
        if not image_hdus and not tables:
            raise ValueError(f"{os.path.basename(path)}: no image data in any HDU")
        if not image_hdus:
            return FitsFile(path=os.path.abspath(path), pri_header=pri, layers=[], tables=tables)
        sci_index = image_hdus[0][0]
        layers: list[Layer] = []
        for i, hdu in image_hdus:
            ext = str(hdu.name or "").strip().upper()
            if i == sci_index:
                kind, name = "sci", ("SCI" if ext in ("", "PRIMARY") else ext)
            elif ext == "ERR":
                kind, name = "err", "ERR"
            elif ext == "DQ":
                kind, name = "dq", "DQ"
            else:
                kind, name = "other", (ext or f"HDU{i}")
            data = _as_image(hdu.data, kind)
            layer = Layer(name=name, kind=kind, data=data, header=hdu.header.copy(), hdu_index=i)
            if layer.is_cube:
                src = hdu.header if ("CTYPE3" in hdu.header or kind == "sci") else hdul[sci_index].header
                layer.slice_axis, layer.slice_labels = slice_info(src, layer.n_slices, kind)
            layers.append(layer)
    sci = layers[0]
    for lay in layers[1:]:
        if lay.kind in ("err", "dq") and lay.is_cube and sci.is_cube and lay.n_slices == sci.n_slices:
            lay.slice_axis, lay.slice_labels = sci.slice_axis, list(sci.slice_labels)
    f = FitsFile(path=os.path.abspath(path), pri_header=pri, layers=layers, tables=tables)
    f.layers.extend(pol_derived_layers(sci, f.err, f.dq))
    return f


def pol_derived_layers(sci: Layer, err: Layer | None = None, dq: Layer | None = None) -> list[Layer]:
    """The sum and difference of the two beams of an L3 polarimetry cube, as 2D layers.

    The sum is the total intensity through the prism; the difference (0° − 90° or 45° − 135°) is the polarized
    intensity along the prism's axis, the raw Q or U before corgidrp's Mueller-matrix step. NaN where either beam
    is NaN (each beam's cutout has the other side of the detector blanked). The ERR plane adds in quadrature and
    the DQ flags are the union of both beams'.
    """
    if sci.slice_axis != "polarization" or sci.n_slices != 2:
        return []
    a, b = sci.data[0], sci.data[1]
    la, lb = sci.slice_labels
    out = []
    for name, data, how in ((f"{la}+{lb}", a + b, "sum"), (f"{la}−{lb}", a - b, "diff")):
        lay = Layer(name=name, kind="other", data=data, header=sci.header.copy(), hdu_index=-1, derived=how)
        if err is not None and err.is_cube and err.n_slices == 2 and err.shape2d == sci.shape2d:
            lay.companions["err"] = np.hypot(err.data[0], err.data[1])
        if dq is not None and dq.is_cube and dq.n_slices == 2 and dq.shape2d == sci.shape2d:
            lay.companions["dq"] = dq.data[0] | dq.data[1]
        out.append(lay)
    return out


def load_many(paths: list[str]) -> tuple[list[FitsFile], list[tuple[str, str]]]:
    """Load several files; returns (files, [(path, error message), ...])."""
    files, errors = [], []
    for p in paths:
        try:
            files.append(load(p))
        except Exception as exc:  # noqa: BLE001
            errors.append((p, f"{type(exc).__name__}: {exc}"))
    return files, errors
