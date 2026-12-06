"""The throughput terms an L4 product carries (Qt-free): KLIP throughput and core throughput against separation.

corgidrp's ``l3_to_l4`` measures how much of an off-axis source survives PSF subtraction and writes it beside the
image (``KL_THRU``), with the coronagraph's core throughput at the same separations (``CT_THRU``):

* ``KL_THRU`` has shape ``(N, n_seps, 2)``. Row 0 holds the separations sampled (EXCAM pixels from the star, written
  twice to fill the last axis); each following row is one KL truncation choice, ``[..., 0]`` the dimensionless KLIP
  throughput and ``[..., 1]`` the FWHM in pixels measured at each separation. Row ``i`` goes with the SCI cube's
  slice ``i - 1``, whose KL mode count is ``KLMODE{i-1}`` in the SCI header.
* ``CT_THRU`` has shape ``(2, n_seps)``: the separations, then the core throughput (0 to 1).

:func:`describe` turns them into a :class:`~corgicam.core.calib.CalCard` (curves, a table of the values, facts), which
the pane shows in place of the image when **Throughput** is picked in its extension drop-down (:data:`LAYER_NAME`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import instrument, stats
from .calib import CalCard, Curves, Series, Table
from .fitsio import FitsFile


#: the entry in a pane's extension drop-down that shows the throughput card (it stands for KL_THRU and CT_THRU)
LAYER_NAME = "Throughput"
#: the extensions the Throughput entry stands for
EXTENSIONS = ("KL_THRU", "CT_THRU")


@dataclass
class Throughput:
    kl_modes: list[str]                      # one label per KL truncation ("KL 4"), in slice order
    seps: np.ndarray                         # KLIP separations (px)
    klip: np.ndarray                         # (n_modes, n_seps) KLIP throughput
    fwhm: np.ndarray                         # (n_modes, n_seps) FWHM (px)
    ct_seps: np.ndarray | None = None        # core throughput separations (px)
    ct: np.ndarray | None = None             # core throughput
    curves: list[Curves] = field(default_factory=list)
    facts: list[tuple[str, str, str]] = field(default_factory=list)   # (label, value, tooltip)
    card: CalCard | None = None

    def card_for(self, highlight: int | None) -> CalCard:
        """The card with the per-mode curves drawing KL mode ``highlight`` heavier (a copy: the file's card is shared)."""
        from dataclasses import replace
        curves = [replace(c, highlight=highlight if len(c.series) == len(self.kl_modes) > 1 else None) for c in self.card.curves]
        return replace(self.card, curves=curves)

    def summary(self) -> str:
        """One line for the strip's header."""
        return "   ·   ".join(f"{lab} {val}" for lab, val, _tip in self.facts)


def _layer_data(file: FitsFile, name: str) -> np.ndarray | None:
    lay = file.layer(name)
    return None if lay is None else np.asarray(lay.data, dtype=float)


def describe(file: FitsFile) -> Throughput | None:
    """The throughput terms of ``file`` (cached on it), or None when it has no usable ``KL_THRU``."""
    cached = file.extras.get("throughput", False)
    if cached is not False:
        return cached
    info = None
    try:
        info = _build(file)
    except Exception:  # noqa: BLE001 - a malformed extension: no strip, the image still shows
        info = None
    file.extras["throughput"] = info
    return info


def _build(file: FitsFile) -> Throughput | None:
    kl = _layer_data(file, "KL_THRU")
    if kl is None or kl.ndim != 3 or kl.shape[0] < 2 or kl.shape[2] < 1 or kl.shape[1] < 1:
        return None
    seps = kl[0, :, 0]
    klip = kl[1:, :, 0]
    fwhm = kl[1:, :, 1] if kl.shape[2] > 1 else np.full_like(klip, np.nan)
    hdr = file.header
    modes = []
    for i in range(klip.shape[0]):
        try:
            n = float(hdr.get(f"KLMODE{i}"))          # corgidrp writes KLMODE0 as a string ('1'), the rest as numbers
            label = f"KL {int(n)}" if n == int(n) else f"KL {n:g}"
        except (TypeError, ValueError):
            label = f"KL #{i + 1}"
        modes.append(label)
    ct_seps = ct = None
    ctd = _layer_data(file, "CT_THRU")
    if ctd is not None and ctd.ndim == 2 and ctd.shape[0] >= 2 and ctd.shape[1] >= 1:
        ct_seps, ct = ctd[0], ctd[1]
    info = Throughput(modes, seps, klip, fwhm, ct_seps, ct)

    # IWA / OWA from the coronagraph in the header, to mark on the curves
    sci = file.sci
    at = None
    if sci is not None:
        ny, nx = sci.shape2d
        at = ((nx - 1) / 2, (ny - 1) / 2)
    work = instrument.dark_hole_pixels(hdr, at)
    vlines = [(work[k], lab) for k, lab in (("iwa", "IWA"), ("owa", "OWA")) if work and work.get(k)]
    xlabel = "separation (px)"
    if work and work.get("lod_px"):
        xlabel += f"   1 λ/D = {work['lod_px']:.2f} px"

    info.curves.append(Curves("KLIP throughput", xlabel, "", [Series(m, seps, klip[i]) for i, m in enumerate(modes)],
                              marker_y=1.0, vlines=vlines))
    if ct is not None:
        info.curves.append(Curves("core throughput", xlabel, "", [Series("CT", ct_seps, ct)], vlines=vlines))
    if np.isfinite(fwhm).any():
        info.curves.append(Curves("FWHM (px)", xlabel, "", [Series(m, seps, fwhm[i]) for i, m in enumerate(modes)], vlines=vlines))

    # the header line
    good = seps[np.isfinite(seps)]
    if good.size:
        rng = f"{stats.fmt(good.min(), 3)} to {stats.fmt(good.max(), 3)} px"
        if work and work.get("lod_px"):
            rng += f" ({good.min() / work['lod_px']:.1f} to {good.max() / work['lod_px']:.1f} λ/D)"
        info.facts.append(("separations", rng, f"{good.size} separations sampled from the star"))
    info.facts.append(("KL modes", ", ".join(m.replace("KL ", "") for m in modes), "KLMODE0, KLMODE1, … in the SCI header"))
    with np.errstate(all="ignore"):
        means = np.nanmean(klip, axis=1)
    if np.isfinite(means).any():
        info.facts.append(("mean KLIP throughput", ", ".join(stats.fmt(m, 3) for m in means), "per KL mode, over the separations"))
    if ct is not None and np.isfinite(ct).any():
        lo, hi = float(np.nanmin(ct)), float(np.nanmax(ct))
        info.facts.append(("core throughput", stats.fmt(lo, 3) if np.isclose(lo, hi) else f"{stats.fmt(lo, 3)} to {stats.fmt(hi, 3)}",
                           "CT_THRU: the coronagraph's core throughput at these separations"))
    info.card = _card(info, work)
    return info


def _card(info: Throughput, work: dict | None) -> CalCard:
    """The page the pane shows for Throughput: headline values, what the terms are, the curves and the numbers."""
    names = [n for n in EXTENSIONS if (n != "CT_THRU" or info.ct is not None)]
    card = CalCard(" · ".join(names), "KLIP and core throughput", kind="L4 throughput")
    card.big = [("KL modes", ", ".join(m.replace("KL ", "") for m in info.kl_modes), "")]
    with np.errstate(all="ignore"):
        means = np.nanmean(info.klip, axis=1)
    if np.isfinite(means).any():
        card.big.append(("KLIP throughput", f"{stats.fmt(np.nanmin(means), 3)} to {stats.fmt(np.nanmax(means), 3)}"
                         if len(means) > 1 else stats.fmt(means[0], 3), "mean per mode"))
    if info.ct is not None and np.isfinite(info.ct).any():
        lo, hi = float(np.nanmin(info.ct)), float(np.nanmax(info.ct))
        card.big.append(("core throughput", stats.fmt(lo, 3) if np.isclose(lo, hi) else f"{stats.fmt(lo, 3)} to {stats.fmt(hi, 3)}", ""))
    card.facts = list(info.facts)
    card.note = ("How much of an off-axis point source survives PSF subtraction (KLIP throughput, one curve per KL mode "
                 "truncation, from fake sources injected at each separation) and passes the coronagraph (core throughput), "
                 "with the FWHM of the recovered source. corgidrp divides by both to calibrate companion flux and contrast. "
                 "The KL mode the pane showed is drawn heavier.")
    card.curves = list(info.curves)
    lod = work.get("lod_px") if work else None
    # the numbers: one row per separation; CT at the KLIP separations (interpolated when it was sampled elsewhere)
    ct_at = None
    if info.ct is not None:
        same = info.ct_seps.shape == info.seps.shape and np.allclose(info.ct_seps, info.seps, equal_nan=True)
        if same:
            ct_at = info.ct
        else:
            ok = np.isfinite(info.ct_seps) & np.isfinite(info.ct)
            if ok.sum() >= 2:
                order = np.argsort(info.ct_seps[ok])
                ct_at = np.interp(info.seps, info.ct_seps[ok][order], info.ct[ok][order], left=np.nan, right=np.nan)
    cols = ["r (px)"] + (["r (λ/D)"] if lod else []) + list(info.kl_modes) + (["CT"] if ct_at is not None else [])
    rows = []
    for j, r in enumerate(info.seps):
        row = [stats.fmt(r, 4)] + ([f"{r / lod:.2f}"] if lod else [])
        row += [stats.fmt(info.klip[i, j], 4) for i in range(len(info.kl_modes))]
        if ct_at is not None:
            row.append(stats.fmt(ct_at[j], 4))
        rows.append(row)
    note = "KL columns: KLIP throughput" + ("; CT interpolated to these separations" if ct_at is not None and ct_at is not info.ct else "")
    card.tables.append(Table("throughput at each separation", cols, rows, note))
    if np.isfinite(info.fwhm).any():
        cols = ["r (px)"] + list(info.kl_modes)
        rows = [[stats.fmt(r, 4)] + [stats.fmt(info.fwhm[i, j], 4) for i in range(len(info.kl_modes))] for j, r in enumerate(info.seps)]
        card.tables.append(Table("FWHM of the recovered source (px)", cols, rows))
    return card
