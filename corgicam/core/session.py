"""The viewer's document model, Qt-free: a list of frames loaded on demand.

Opening a thousand files must be instant, so a :class:`Frame` reads only its
headers when added (shape, level, filter for the list) and its data the first
time it is shown; a small LRU keeps the last few files in memory. Display
limits are cached per plane and limit mode so flipping through frames costs one
render, not one zscale.
"""
from __future__ import annotations

import os
from collections import OrderedDict
from dataclasses import dataclass, field, replace

import numpy as np
from astropy.io import fits

from . import cgi, fitsio, stats, stretch

FITS_SUFFIXES = (".fits", ".fit", ".fts", ".fits.gz", ".fits.fz", ".fz")


def is_fits_path(path: str) -> bool:
    low = path.lower()
    return any(low.endswith(s) for s in FITS_SUFFIXES)


def expand_paths(paths: list[str], recursive: bool = False) -> list[str]:
    """Files as given, folders replaced by their FITS files (sorted)."""
    out: list[str] = []
    for p in paths:
        if os.path.isdir(p):
            if recursive:
                for root, _dirs, files in os.walk(p):
                    out.extend(os.path.join(root, f) for f in sorted(files) if is_fits_path(f))
            else:
                out.extend(os.path.join(p, f) for f in sorted(os.listdir(p)) if is_fits_path(f) and os.path.isfile(os.path.join(p, f)))
        else:
            out.append(p)
    return out


def distinct_parts(names: list[str]) -> list[str]:
    """The part of each name that tells it from the others: the common start and end cut back to an ``_``, ``-``,
    ``.`` or space boundary (corgidrp names share a long prefix and suffix). Names that are all the same come back
    unchanged; a name left empty keeps its whole self."""
    if len(names) < 2 or len(set(names)) == 1:
        return list(names)
    seps = "_-. "
    pre = os.path.commonprefix(names)
    while pre and pre[-1] not in seps:
        pre = pre[:-1]
    rev = [n[len(pre):][::-1] for n in names]
    suf = os.path.commonprefix(rev)[::-1]
    while suf and suf[0] not in seps:
        suf = suf[1:]
    out = []
    for n in names:
        core = n[len(pre):len(n) - len(suf)] if suf else n[len(pre):]
        out.append(core.strip(seps) or n)
    return out


@dataclass
class DisplaySettings:
    stretch: str = "linear"
    limit_mode: str = "zscale"
    limit_region: str = "image"      # stretch.LIMIT_REGIONS: the whole plane, the pane's box, or inside the IWA/OWA
    user_lo: float | None = None
    user_hi: float | None = None
    cmap: str = "auto"       # "auto": core.cgi.default_cmap(header) per file (Band 1 blue, Band 4 red)
    invert: bool = False
    contrast: float = 1.0
    bias: float = 0.5

    def copy(self) -> "DisplaySettings":
        return replace(self)


class Frame:
    """One file in the list; data loads on demand."""

    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        self.name = os.path.basename(path)
        self.file: fitsio.FitsFile | None = None
        self.error: str | None = None
        self.layer_kind = "sci"
        self.slice = 0
        self.summary: dict[str, str] = {}
        self._limits: dict[tuple, tuple[float, float]] = {}
        self._wcs = None
        self._wcs_tried = False
        self.extra_layers: list[fitsio.Layer] = []      # layers made here (differences): they outlive an unload

    # ------------------------------------------------------------ loading
    @property
    def loaded(self) -> bool:
        return self.file is not None

    def summarise(self) -> dict[str, str]:
        """Header-only facts for the list (cheap; never reads the data)."""
        if self.summary:
            return self.summary
        info: dict[str, str] = {}
        try:
            with fits.open(self.path, memmap=True, ignore_missing_simple=True, ignore_missing_end=True) as hdul:
                hdr0 = hdul[0].header
                hdr1 = hdul[1].header if len(hdul) > 1 else fits.Header()
                shape_hdr = hdr0 if hdr0.get("NAXIS", 0) > 0 else hdr1
                naxes = [shape_hdr.get(f"NAXIS{i}") for i in range(1, shape_hdr.get("NAXIS", 0) + 1)]
                if naxes:
                    info["shape"] = "x".join(str(n) for n in naxes)
                for key in ("DATALVL", "DATATYPE", "CFAMNAME", "LSAMNAME", "DPAMNAME", "EXPTIME", "TARGET", "VISTYPE", "VISITID", "SATSPOTS", "FTIMEUTC"):
                    v = hdr1.get(key, hdr0.get(key))
                    if v not in (None, ""):
                        info[key] = str(v)
        except Exception as exc:  # noqa: BLE001
            info["error"] = f"{type(exc).__name__}: {exc}"
        self.summary = info
        return info

    def load(self) -> bool:
        if self.file is not None:
            return True
        try:
            self.file = fitsio.load(self.path)
            self.file.layers.extend(self.extra_layers)
            self.error = None
        except Exception as exc:  # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"
            self.file = None
        return self.file is not None

    def unload(self) -> None:
        self.file = None
        self._limits.clear()
        self._wcs = None
        self._wcs_tried = False

    # ------------------------------------------------------------ access
    @property
    def layer(self) -> fitsio.Layer | None:
        if self.file is None:
            return None
        return self.file.layer(self.layer_kind) or self.file.sci

    def set_layer(self, kind_or_name: str) -> None:
        self.layer_kind = kind_or_name
        lay = self.layer
        if lay is not None:
            self.slice = max(0, min(self.slice, lay.n_slices - 1))

    def plane(self) -> np.ndarray | None:
        return self.plane_at(self.layer_kind, self.slice)

    def plane_of(self, kind: str) -> np.ndarray | None:
        """The matching plane of another layer (ERR or DQ for the current SCI slice)."""
        return self.plane_of_at(kind, self.layer_kind, self.slice)

    # explicit layer/slice forms: a pane keeps its own layer and slice, so two panes can show one file differently
    def layer_named(self, kind_or_name: str | None) -> fitsio.Layer | None:
        if self.file is None:
            return None
        return (self.file.layer(kind_or_name) if kind_or_name else None) or self.file.sci

    def plane_at(self, layer: str | None, slice_: int) -> np.ndarray | None:
        lay = self.layer_named(layer)
        return None if lay is None else lay.plane(slice_)

    def plane_of_at(self, kind: str, layer: str | None, slice_: int) -> np.ndarray | None:
        """The ERR/DQ plane matching ``layer``/``slice_`` (same shape), or None."""
        if self.file is None:
            return None
        other = self.file.layer(kind)
        lay = self.layer_named(layer)
        if lay is not None and kind in lay.companions:      # a derived layer carries its own ERR / DQ
            return lay.companions[kind]
        if other is None or lay is None:
            return None
        p = other.plane(slice_ if other.n_slices > 1 else 0)
        return p if p.shape == lay.plane(slice_).shape else None

    def limits_at(self, layer: str | None, slice_: int, display: DisplaySettings, region: tuple | None = None) -> tuple[float, float]:
        """Display limits of a plane; ``region`` (see ``stats.region_values``) restricts the pixels the mode looks at."""
        lay = self.layer_named(layer)
        if lay is None:
            return (0.0, 1.0)
        if display.limit_mode == "user":
            region = None                                   # typed limits do not depend on the pixels
        key = (lay.name, slice_, display.limit_mode, display.user_lo, display.user_hi, region)
        if key not in self._limits:
            if len(self._limits) > 512:                     # a dragged box makes one entry per step
                self._limits.clear()
            vals = stats.region_values(lay.plane(slice_), region)
            self._limits[key] = stretch.limits(vals, display.limit_mode, (display.user_lo, display.user_hi))
        return self._limits[key]

    @property
    def header(self):
        return self.file.header if self.file is not None else fits.Header()

    def subtract(self, other: "Frame", layer: str | None, slice_: int) -> fitsio.Layer:
        """Add the layer ``layer``/``slice_`` of this file minus the matching plane of ``other`` (both loaded) and
        return it. The other file's plane is its layer of the same name or role (SCI for SCI, the beams' difference
        for the beams' difference; its first image otherwise) at the same slice when it is a cube. The ERR planes add
        in quadrature and the DQ flags are the union, when both files have them at this shape. A second subtraction
        of the same file replaces the first. ValueError when the planes differ in shape, or there is nothing to
        subtract."""
        lay = self.layer_named(layer)
        if lay is None or not other.loaded:
            raise ValueError(f"{self.name if lay is None else other.name}: no image to subtract")
        if lay.kind == "dq":
            raise ValueError("the DQ extension holds bit flags, not values: show an image extension to subtract")
        theirs = other.layer_named(lay.derived or lay.name)
        if theirs is None:
            raise ValueError(f"{other.name}: no image to subtract")
        if theirs.is_cube and slice_ >= theirs.n_slices:
            raise ValueError(f"{other.name} {theirs.name} has {theirs.n_slices} slices; there is no slice {slice_ + 1} to subtract")
        a = lay.plane(slice_)
        b = theirs.plane(slice_ if theirs.is_cube else 0)
        if a.shape != b.shape:
            raise ValueError(f"the images differ in size: {self.name} {lay.name} is {a.shape[1]} x {a.shape[0]} pixels, "
                             f"{other.name} {theirs.name} is {b.shape[1]} x {b.shape[0]}")
        name = f"{lay.name}{f' [{lay.slice_label(slice_)}]' if lay.is_cube else ''} − {other.name}"
        header = lay.header.copy()
        header.add_history(f"corgicam: minus {other.path} ({theirs.name})")
        out = fitsio.Layer(name=name, kind="other", data=np.asarray(a, dtype=float) - np.asarray(b, dtype=float),
                           header=header, hdu_index=-1, derived="subtracted")
        layer_name = theirs.derived or theirs.name
        ea, eb = self.plane_of_at("err", layer, slice_), other.plane_of_at("err", layer_name, slice_)
        if ea is not None and eb is not None and ea.shape == eb.shape == a.shape:
            out.companions["err"] = np.hypot(ea, eb)
        da, db = self.plane_of_at("dq", layer, slice_), other.plane_of_at("dq", layer_name, slice_)
        if da is not None and db is not None and da.shape == db.shape == a.shape:
            out.companions["dq"] = np.asarray(da) | np.asarray(db)
        self.extra_layers = [x for x in self.extra_layers if x.name != name] + [out]
        self.file.layers = [x for x in self.file.layers if x.name != name] + [out]
        self._limits = {k: v for k, v in self._limits.items() if k[0] != name}
        return out

    def limits(self, display: DisplaySettings) -> tuple[float, float]:
        return self.limits_at(self.layer_kind, self.slice, display)

    def wcs(self):
        """An astropy celestial WCS for the current plane, or None."""
        if self._wcs_tried or self.file is None:
            return self._wcs
        self._wcs_tried = True
        hdr = self.file.ext_header
        if "CTYPE1" not in hdr:
            return None
        cd = [hdr.get(k) for k in ("CD1_1", "CD1_2", "CD2_1", "CD2_2")]
        if all(c is not None for c in cd) and not any(cd):
            return None                 # corgidrp's placeholder: an all-zero CD matrix (astropy would silently use the identity)
        try:
            import warnings
            from astropy.wcs import WCS
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                w = WCS(hdr, naxis=2)
            if w.has_celestial:
                self._wcs = w.celestial
        except Exception:  # noqa: BLE001
            self._wcs = None
        return self._wcs

    def label(self) -> str:
        s = self.summary
        bits = [self.name]
        if s.get("DATALVL"):
            bits.append(s["DATALVL"])
        if s.get("DATATYPE") and s["DATATYPE"] != "Image":
            bits.append(s["DATATYPE"])
        if s.get("CFAMNAME"):
            bits.append(s["CFAMNAME"])
        return "  ".join(bits)


class Session:
    """The frames, the current one, the shared display settings and the load cache."""

    def __init__(self, max_loaded: int = 12):
        self.frames: list[Frame] = []
        self.index: int = -1
        self.display = DisplaySettings()
        self.lock_view = True
        self.max_loaded = max_loaded
        self._lru: OrderedDict[int, None] = OrderedDict()

    # ------------------------------------------------------------ list
    def add_paths(self, paths: list[str], recursive: bool = False, summarise: bool = True) -> list[Frame]:
        known = {f.path for f in self.frames}
        added = []
        for p in expand_paths(paths, recursive):
            ap = os.path.abspath(p)
            if ap in known:
                continue
            fr = Frame(ap)
            if summarise:
                fr.summarise()
            self.frames.append(fr)
            known.add(ap)
            added.append(fr)
        if self.index < 0 and self.frames:
            self.index = 0
        return added

    def remove(self, i: int) -> None:
        if not (0 <= i < len(self.frames)):
            return
        self.frames[i].unload()
        self._lru.pop(id(self.frames[i]), None)
        del self.frames[i]
        if not self.frames:
            self.index = -1
        elif self.index >= len(self.frames):
            self.index = len(self.frames) - 1
        elif i < self.index:
            self.index -= 1

    def clear(self) -> None:
        for f in self.frames:
            f.unload()
        self.frames.clear()
        self._lru.clear()
        self.index = -1

    def find(self, path: str) -> int:
        ap = os.path.abspath(path)
        for i, f in enumerate(self.frames):
            if f.path == ap:
                return i
        return -1

    # ------------------------------------------------------------ current
    def current(self) -> Frame | None:
        if 0 <= self.index < len(self.frames):
            return self.frames[self.index]
        return None

    def set_index(self, i: int) -> Frame | None:
        if not self.frames:
            self.index = -1
            return None
        self.index = max(0, min(i, len(self.frames) - 1))
        fr = self.frames[self.index]
        self._touch(fr)
        fr.load()
        return fr

    def touch(self, fr: Frame) -> bool:
        """Load ``fr`` (keeping it in the LRU) without making it the current frame; True when readable."""
        self._touch(fr)
        return fr.load()

    def step(self, delta: int, wrap: bool = True) -> Frame | None:
        if not self.frames:
            return None
        i = self.index + delta
        if wrap:
            i %= len(self.frames)
        return self.set_index(i)

    def _touch(self, fr: Frame) -> None:
        key = id(fr)
        self._lru.pop(key, None)
        self._lru[key] = None
        while len(self._lru) > self.max_loaded:
            old, _ = self._lru.popitem(last=False)
            for f in self.frames:
                if id(f) == old and f is not fr:
                    f.unload()

    @property
    def n_loaded(self) -> int:
        return sum(1 for f in self.frames if f.loaded)

    # ------------------------------------------------------------ display
    def limits(self) -> tuple[float, float]:
        fr = self.current()
        if fr is None or not fr.loaded:
            return (0.0, 1.0)
        return fr.limits(self.display)

    def set_user_limits(self, lo: float | None, hi: float | None) -> None:
        self.display.user_lo, self.display.user_hi = lo, hi
        self.display.limit_mode = "user"

    def star(self) -> cgi.StarInfo | None:
        fr = self.current()
        if fr is None or not fr.loaded:
            return None
        plane = fr.plane()
        return cgi.star_location(fr.header, plane.shape) if plane is not None else None
