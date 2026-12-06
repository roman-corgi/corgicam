"""The instrument configuration recorded in a corgidrp header, as the eight cells of the optical train.

Mirrors corgisim_gui's Setup View strip (DM1/DM2, SPAM, FPAM, LSAM, FSAM, CFAM, DPAM, EXCAM, after
Fig. 2 of Riggs et al. 2025), but read back from the ``*NAME`` mechanism keywords corgidrp writes
(``SPAMNAME``, ``FPAMNAME``, ``LSAMNAME``, ``FSAMNAME``, ``CFAMNAME``, ``DPAMNAME``) plus exposure, EM gain,
photon counting, roll and satellite spots. The tables are copied from corgisim_gui's ``core.tables``
(Riggs 2025 Tables 1, 3 and 5); no corgisim or corgidrp import.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field

from . import cgi

# ----------------------------------------------------------------------------- tables
# FPAM position -> (family, coronagraph label, band, rotated, (IWA, OWA) in lambda/D)
FPAM_MASKS: dict[str, tuple[str, str, int, bool, tuple[float, float]]] = {
    "HLC12_C2R5": ("hlc", "HLC narrow FOV", 1, False, (3.0, 9.7)),
    "HLC12_C2R1": ("hlc", "HLC narrow FOV", 1, False, (3.0, 9.7)),
    "HLC34_R7C1": ("hlc", "HLC narrow FOV", 2, False, (3.0, 9.7)),
    "HLC34_R5C1": ("hlc", "HLC narrow FOV", 3, False, (3.0, 9.7)),
    "HLC34_R3C1": ("hlc", "HLC narrow FOV", 4, False, (3.0, 9.7)),
    "SPC12_R2C1": ("spc-wide", "SPC wide FOV", 1, False, (5.9, 20.1)),
    "SPC34_R5C1": ("spc-wide", "SPC wide FOV", 4, False, (5.9, 20.1)),
    "SPC12_R3C2": ("spc-spec", "SPC spectroscopy", 2, False, (3.0, 9.1)),
    "SPC34_R2C2": ("spc-spec", "SPC spectroscopy", 3, False, (3.0, 9.1)),
    "SPC12_R3C1": ("spc-spec", "SPC rotated spectroscopy", 2, True, (3.0, 9.1)),
    "SPC34_R2C3": ("spc-spec", "SPC rotated spectroscopy", 3, True, (3.0, 9.1)),
}

ND_FILTERS = {"ND225": "OD 2.25", "ND475": "OD 4.75"}

# SPAM / LSAM positions
SPAM_LABELS = {"OPEN": "flat mirror", "WFOV": "shaped pupil (wide FOV)", "SPEC": "shaped pupil (spectroscopy)",
               "SPECROT": "shaped pupil (rotated)"}
LSAM_LABELS = {"OPEN": "open", "NFOV": "Lyot stop, narrow FOV", "WFOV": "Lyot stop, wide FOV",
               "SPEC": "Lyot stop, spectroscopy", "SPECROT": "Lyot stop, rotated"}

# circular field stops (Riggs 2025 Table 3), radius in mas
FIELD_STOP_RADIUS_MAS = {
    "R1C1": 974 / 2, "R1C3": 974 / 2, "R6C6": 974 / 2,
    "R3C3": 1118 / 2, "R3C4": 1236 / 2, "R3C5": 1397 / 2,
    "R1C5": 7000 / 2, "R6C1": 3800 / 2,
    "OPEN": 14700 / 2,
}

_UM_TO_MAS = 14700.0 / 7000.0


@dataclass(frozen=True)
class Slit:
    name: str
    label: str
    width_um: float
    height_um: float
    rotation_deg: float = 0.0

    @property
    def width_mas(self) -> float:
        return self.width_um * _UM_TO_MAS

    @property
    def height_mas(self) -> float:
        return self.height_um * _UM_TO_MAS


SLITS: dict[str, Slit] = {s.name: s for s in [
    Slit("R6C5", "major-FWHM vertical slit, band 2", 55.0, 329.7),
    Slit("R3C1", "first-null vertical slit", 115.7, 347.2),
    Slit("R4C3", "minor-FWHM rotated slit, band 2", 27.5, 467.0, 60.0),
    Slit("R1C2", "major-FWHM vertical slit, band 3", 60.8, 364.8),
    Slit("R2C2", "minor-FWHM rotated slit, band 3", 30.4, 516.6, 60.0),
]}

DPAM_LABELS = {
    "IMAGING": "imaging lens", "PUPIL": "pupil imaging lens",
    "POL0": "Wollaston 0/90", "POL45": "Wollaston 45/135",
    "PRISM2": "Amici prism, band 2", "PRISM3": "Amici prism, band 3",
}

ENGINEERING_FILTERS = {n for n, (_b, _c, w) in cgi.FILTERS.items() if not n.endswith("F")}

TRAIN_ORDER = ("DM", "SPAM", "FPAM", "LSAM", "FSAM", "CFAM", "DPAM", "EXCAM")


@dataclass
class TrainCell:
    key: str
    title: str
    name: str
    detail: str
    status: str = "ok"            # ok | off | missing
    tooltip: str = ""
    extra: dict = dc_field(default_factory=dict)


def _get(header, key: str) -> str | None:
    if header is None or key not in header:
        return None
    v = header[key]
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _num(header, key: str) -> float | None:
    if header is None or key not in header:
        return None
    try:
        return float(header[key])
    except (TypeError, ValueError):
        return None


def _flag(header, key: str) -> bool | None:
    v = _get(header, key)
    if v is None:
        return None
    return v.upper() in ("1", "TRUE", "T", "YES")


def coronagraph(header) -> dict | None:
    """Family, label, band, rotated and dark hole of the FPAM mask in ``header`` (None for open/ND/unknown)."""
    fpam = (_get(header, "FPAMNAME") or "").upper()
    if fpam in FPAM_MASKS:
        fam, label, band, rot, hole = FPAM_MASKS[fpam]
        return {"name": fpam, "family": fam, "label": label, "band": band, "rotated": rot, "iwa": hole[0], "owa": hole[1]}
    return None


BOWTIE_DEG = 65.0       # the SPC spectroscopy dark hole: two wedges of this full opening angle, about the dispersion axis


def dark_hole_pixels(header, centre: tuple[float, float] | None = None, shape: tuple[int, int] | None = None) -> dict | None:
    """The coronagraph's working angles as an overlay: IWA and OWA in pixels about ``centre`` (the star), or None.

    Keys: iwa, owa (pixels), iwa_lod, owa_lod, lod_px (one lambda/D in pixels), label, band, bowtie (the full opening
    angle in degrees for the SPC spectroscopy modes, else None), rotated (bowtie about y instead of x), cx, cy.
    Needs the FPAM mask and a filter (for lambda/D) and a plate scale; the EXCAM default fills a missing PLTSCALE.
    With ``shape``, a polarimetry frame not yet split (L1, L2a, L2b) gets ``centres`` and ``beam_labels``: the two beams'
    centres (cgi.pol_beam_centres), each with its own IWA and OWA; ``cx``, ``cy`` are then the first beam's.
    """
    cor = coronagraph(header)
    if cor is None:
        return None
    lod_mas = cgi.lambda_over_d_mas(header)
    if not lod_mas:
        return None
    mas_px, _src = cgi.platescale_mas(header)
    if not mas_px:
        return None
    lod_px = lod_mas / mas_px
    cx, cy = centre if centre is not None else (0.0, 0.0)
    out = {"iwa": cor["iwa"] * lod_px, "owa": cor["owa"] * lod_px, "iwa_lod": cor["iwa"], "owa_lod": cor["owa"],
           "lod_px": lod_px, "label": cor["label"], "band": cor["band"],
           "bowtie": BOWTIE_DEG if cor["family"] == "spc-spec" else None, "rotated": cor["rotated"], "cx": cx, "cy": cy}
    beams = cgi.pol_beam_centres(header, shape) if shape is not None else None
    if beams:
        out["centres"] = [(x, y) for x, y, _lab in beams]
        out["beam_labels"] = [lab for _x, _y, lab in beams]
        out["cx"], out["cy"] = out["centres"][0]
    return out


def train_cells(header, shape: tuple[int, int] | None = None) -> list[TrainCell]:
    """The eight cells for ``header``. Missing keywords give a '?' cell with status ``missing``."""
    cor = coronagraph(header)
    spam = _get(header, "SPAMNAME")
    fpam = _get(header, "FPAMNAME")
    lsam = _get(header, "LSAMNAME")
    fsam = _get(header, "FSAMNAME")
    cfam = _get(header, "CFAMNAME")
    dpam = _get(header, "DPAMNAME")
    flt = cgi.filter_info(header)
    lod = cgi.lambda_over_d_mas(header)
    cells: list[TrainCell] = []

    # DM1 / DM2: corgidrp headers carry no DM solution; show the loop state and satellite spots
    dmz = _get(header, "DMZLOOP")
    spots = _flag(header, "SATSPOTS")
    dm_name = "DMs" if dmz is None else (f"loop {dmz}" if dmz not in ("0", "1") else ("loop closed" if dmz == "1" else "loop open"))
    dm_detail = "satellite spots on" if spots else ("no satellite spots" if spots is False else "")
    cells.append(TrainCell("DM", "DM1 / DM2", dm_name, dm_detail, "ok" if dmz is not None or spots is not None else "missing",
                           "DMZLOOP / SATSPOTS", {"active": True}))

    # SPAM
    if spam is None:
        cells.append(TrainCell("SPAM", "SPAM", "?", "", "missing", "SPAMNAME missing"))
    else:
        cells.append(TrainCell("SPAM", "SPAM", spam, SPAM_LABELS.get(spam.upper(), "shaped pupil" if spam.upper() != "OPEN" else "flat mirror"),
                               "off" if spam.upper() == "OPEN" else "ok", f"SPAMNAME = {spam}"))

    # FPAM
    if fpam is None:
        cells.append(TrainCell("FPAM", "FPAM", "?", "", "missing", "FPAMNAME missing"))
    elif cor is not None:
        cells.append(TrainCell("FPAM", "FPAM", fpam, f"{cor['label']}\n{cor['iwa']:g}-{cor['owa']:g} λ/D", "ok",
                               f"FPAMNAME = {fpam}: {cor['label']}, band {cor['band']}",
                               {"family": cor["family"], "rotated": cor["rotated"]}))
    elif fpam.upper().startswith("ND"):
        cells.append(TrainCell("FPAM", "FPAM", fpam, "neutral density\n" + ND_FILTERS.get(fpam.upper(), ""), "ok",
                               f"FPAMNAME = {fpam}: ND filter in place of the mask", {"family": "", "rotated": False}))
    elif fpam.upper().startswith("OPEN"):
        cells.append(TrainCell("FPAM", "FPAM", fpam, "no mask", "off", f"FPAMNAME = {fpam}", {"family": "", "rotated": False}))
    else:
        cells.append(TrainCell("FPAM", "FPAM", fpam, "focal plane mask", "ok", f"FPAMNAME = {fpam}", {"family": "", "rotated": False}))

    # LSAM
    if lsam is None:
        cells.append(TrainCell("LSAM", "LSAM", "?", "", "missing", "LSAMNAME missing"))
    else:
        cells.append(TrainCell("LSAM", "LSAM", lsam, LSAM_LABELS.get(lsam.upper(), "Lyot stop"),
                               "off" if lsam.upper() == "OPEN" else "ok", f"LSAMNAME = {lsam}"))

    # FSAM
    if fsam is None:
        cells.append(TrainCell("FSAM", "FSAM", "?", "", "missing", "FSAMNAME missing"))
    else:
        slit = SLITS.get(fsam.upper())
        radius = FIELD_STOP_RADIUS_MAS.get(fsam.upper())
        if fsam.upper() == "OPEN":
            detail, status = "open", "off"
        elif slit is not None:
            detail = f"slit {slit.width_mas:.0f}x{slit.height_mas:.0f} mas" + (f"\n{slit.rotation_deg:g}° rotated" if slit.rotation_deg else "")
            status = "ok"
        elif radius:
            detail = f"r = {radius:.0f} mas" + (f"\n{radius / lod:.1f} λ/D" if lod else "")
            status = "ok"
        else:
            detail, status = "field stop", "ok"
        cells.append(TrainCell("FSAM", "FSAM", fsam, detail, status, f"FSAMNAME = {fsam}" + (f": {slit.label}" if slit else ""),
                               {"radius_mas": radius if fsam.upper() != "OPEN" else None, "slit": slit}))

    # CFAM
    if cfam is None:
        cells.append(TrainCell("CFAM", "CFAM", "?", "", "missing", "CFAMNAME missing", {"filter": None}))
    elif flt is not None:
        name, centre, fwhm = flt
        kind = "engineering" if name in ENGINEERING_FILTERS else "full"
        cells.append(TrainCell("CFAM", "CFAM", cfam, f"{centre:g} ± {fwhm / 2:g} nm" + (f"\n{lod:.1f} mas/λ/D" if lod else ""), "ok",
                               f"CFAMNAME = {cfam}: band {cgi.FILTERS[name][0]}, {kind} filter", {"filter": (centre, fwhm, kind)}))
    else:
        cells.append(TrainCell("CFAM", "CFAM", cfam, "filter", "ok", f"CFAMNAME = {cfam}", {"filter": None}))

    # DPAM
    if dpam is None:
        cells.append(TrainCell("DPAM", "DPAM", "?", "", "missing", "DPAMNAME missing"))
    else:
        cells.append(TrainCell("DPAM", "DPAM", dpam, DPAM_LABELS.get(dpam.upper(), ""), "ok", f"DPAMNAME = {dpam}"))

    # EXCAM
    exptime = _num(header, "EXPTIME")
    gain = _num(header, "EMGAIN_C")
    if gain is None:
        gain = _num(header, "EMGAIN_A") or _num(header, "CMDGAIN")
    pc = _flag(header, "PHTCNT") or _flag(header, "ISPC")
    kind = cgi.frame_kind(shape, header) if shape else ""
    name = f"{shape[1]}x{shape[0]}" if shape else "EXCAM"
    parts = []
    if exptime is not None:
        parts.append(f"{exptime:g} s")
    if gain is not None:
        parts.append(f"gain {gain:g}")
    detail = ("  ".join(parts) if parts else kind) + (("\n" + ("photon counting" if pc else kind.split(" (")[0] if kind else "")) if (pc or kind) else "")
    cells.append(TrainCell("EXCAM", "EXCAM", name, detail, "ok" if (exptime is not None or gain is not None) else "missing",
                           "EXPTIME / EMGAIN_C / PHTCNT", {"shape": shape, "regions": cgi.detector_regions(shape) if shape else {}}))
    return cells


def identity(header, shape: tuple[int, int] | None = None) -> list[tuple[str, str, str]]:
    """(label, value, tooltip) for the info panel's first block: target, level, mode, visit, frame.

    Mode is the coronagraph mode and band when the FPAM mask is known, else the mechanism names; the tooltip
    always has the raw ``*NAME`` keywords. Frame is the plane's size and what it is (full frame, image area...).
    """
    rows: list[tuple[str, str, str]] = []
    rows.append(("target", _get(header, "TARGET") or "", "TARGET"))
    lvl = cgi.data_level(header)
    dtype = _get(header, "DATATYPE")
    rows.append(("level", (lvl + (f"  {dtype}" if dtype else "")) if lvl else "", "DATALVL" + ("  DATATYPE" if dtype else "")))
    cor = coronagraph(header)
    names = [f"{k[:4]} {_get(header, k)}" for k in ("LSAMNAME", "CFAMNAME", "FPAMNAME", "DPAMNAME") if _get(header, k)]
    short = [str(_get(header, k)) for k in ("LSAMNAME", "CFAMNAME", "FPAMNAME", "DPAMNAME") if _get(header, k) not in (None, "", "IMAGING", "OPEN")]
    mode = f"{cor['label']}, band {cor['band']}" if cor is not None else "  ".join(short)
    rows.append(("mode", mode, " · ".join(names)))
    vis = _get(header, "VISTYPE") or ""
    extra = [f"{k} {_get(header, k)}" for k in ("VISITID", "OBSNAME") if _get(header, k)]
    rows.append(("visit", vis, "VISTYPE" + ("  ·  " + " · ".join(extra) if extra else "")))
    frame = ""
    if shape:
        frame = cgi.frame_kind(shape, header)
        if lvl and frame.endswith(f" ({lvl})"):
            frame = frame[: -len(f" ({lvl})")]
    rows.append(("frame", frame, "NAXIS1 x NAXIS2 of the shown plane"))
    return rows


def summary(header, shape: tuple[int, int] | None = None) -> list[tuple[str, str]]:
    """(label, value) rows beside the strip: filter, λ/D, dark hole, DPAM, exposure (the identity rows, target,
    level, mode, visit and frame, live in the info panel; see :func:`identity`)."""
    rows: list[tuple[str, str]] = []
    cor = coronagraph(header)
    flt = cgi.filter_info(header)
    lod = cgi.lambda_over_d_mas(header)
    if flt is not None:
        rows.append(("filter", f"{flt[0]}: {flt[1]:g} nm, FWHM {flt[2]:g} nm"))
    if lod:
        mas, _src = cgi.platescale_mas(header)
        rows.append(("λ/D", f"{lod:.2f} mas = {lod / mas:.2f} px"))
    if cor is not None:
        rows.append(("dark hole", f"{cor['iwa']:g}-{cor['owa']:g} λ/D" + (f" = {cor['iwa'] * lod:.0f}-{cor['owa'] * lod:.0f} mas" if lod else "")))
    dpam = _get(header, "DPAMNAME")
    if dpam and dpam.upper() in DPAM_LABELS and dpam.upper() != "IMAGING":
        rows.append(("DPAM", DPAM_LABELS[dpam.upper()]))
    exptime = _num(header, "EXPTIME")
    gain = _num(header, "EMGAIN_C")
    pc = _flag(header, "PHTCNT") or _flag(header, "ISPC")
    det = []
    if exptime is not None:
        det.append(f"{exptime:g} s")
    if gain is not None:
        det.append(f"gain {gain:g}")
    if pc:
        det.append("photon counting")
    if det:
        rows.append(("exposure", ", ".join(det)))
    return rows
