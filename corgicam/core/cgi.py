"""Roman Coronagraph knowledge the viewer needs, without importing corgidrp.

Detector geometry (``corgidrp.detector.detector_areas``), DQ bit names
(``corgidrp.data.get_flag_to_bit_map``), CFAM filter centres (Riggs et al.
2025, Table 5) and the header keywords worth summarising are copied here so the
viewer opens any FITS file in any environment. Check these tables against
corgidrp after an upgrade (``tests/test_cgi_vs_corgidrp.py``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

ARCSEC_PER_RAD = 206264.806
TELESCOPE_DIAM_M = 2.363114
PIXEL_SCALE_MAS = 21.8              # EXCAM, used when PLTSCALE is missing

# detector areas: name -> (rows, cols, r0, c0); from corgidrp.detector.detector_areas
DETECTOR_AREAS: dict[str, dict] = {
    "SCI": {
        "frame": (1200, 2200),
        "image": (1024, 1024, 13, 1088),
        "prescan": (1200, 1088, 0, 0),
        "prescan_reliable": (1200, 200, 0, 800),
        "parallel_overscan": (163, 1056, 1037, 1088),
        "serial_overscan": (1200, 56, 0, 2144),
    },
    "ENG": {
        "frame": (2200, 2200),
        "image": (1024, 1024, 13, 1088),
        "prescan": (2200, 1088, 0, 0),
        "prescan_reliable": (2200, 200, 0, 800),
        "parallel_overscan": (1163, 1056, 1037, 1088),
        "serial_overscan": (2200, 56, 0, 2144),
    },
}

DQ_BITS: dict[int, str] = {
    0: "bad_pixel_unspecified",
    1: "data_replaced_by_filled_value",
    2: "bad_pixel",
    3: "hot_pixel",
    4: "not_used",
    5: "full_well_saturated_pixel",
    6: "non_linear_pixel",
    7: "pixel_affected_by_cosmic_ray",
    8: "too_bright_for_pc",
}

# CFAM filter -> (band, centre nm, FWHM nm)
FILTERS: dict[str, tuple[int, float, float]] = {
    "1F": (1, 575.0, 58.0), "1A": (1, 555.8, 19.2), "1B": (1, 575.0, 19.2), "1C": (1, 594.2, 19.2),
    "2F": (2, 660.0, 112.0), "2A": (2, 615.0, 22.0), "2B": (2, 638.0, 18.0), "2C": (2, 656.3, 6.6),
    "3F": (3, 730.0, 122.0), "3A": (3, 681.0, 24.0), "3B": (3, 704.0, 24.0), "3C": (3, 727.0, 20.0),
    "3D": (3, 754.0, 7.5), "3E": (3, 777.5, 27.0), "3G": (3, 752.0, 25.0),
    "4F": (4, 825.0, 94.0), "4A": (4, 792.0, 28.0), "4B": (4, 825.0, 30.0), "4C": (4, 857.0, 30.0),
}

DATA_LEVELS = ("L1", "L2a", "L2b", "L3", "L4", "TDA", "CAL")

# (keyword, label) pairs shown in the facts panel, in this order
FACT_KEYS: list[tuple[str, str]] = [
    ("DATALVL", "Data level"), ("DATATYPE", "Product"), ("BUNIT", "Units"),
    ("TARGET", "Target"), ("VISTYPE", "Visit type"), ("VISITID", "Visit ID"), ("OBSNAME", "Obs name"),
    ("LSAMNAME", "Mode (LSAM)"), ("CFAMNAME", "Filter (CFAM)"), ("FPAMNAME", "Focal plane mask (FPAM)"),
    ("SPAMNAME", "Pupil mask (SPAM)"), ("FSAMNAME", "Field stop (FSAM)"), ("DPAMNAME", "DPAM"),
    ("EXPTIME", "Exposure (s)"), ("EMGAIN_C", "EM gain"), ("KGAINPAR", "k gain"), ("PHTCNT", "Photon counting"),
    ("ISPC", "PC processed"), ("ROLL", "Roll (deg)"), ("PA_APER", "PA_APER (deg)"),
    ("STARLOCX", "Star x"), ("STARLOCY", "Star y"), ("PLTSCALE", "Plate scale (mas/px)"),
    ("SATSPOTS", "Satellite spots"), ("PSFREF", "PSF reference"), ("IS_BAD", "Flagged bad"),
    ("FTIMEUTC", "Frame time"), ("DRPVERSN", "corgidrp version"), ("DRPCTIME", "Processed"),
    ("FILENAME", "Filename"),
]


@dataclass
class StarInfo:
    x: float
    y: float
    source: str      # which keywords gave it


def dq_names(value: int) -> list[str]:
    """Flag names set in a DQ value."""
    v = int(value)
    names = []
    for bit in range(0, 64):
        if v & (1 << bit):
            names.append(DQ_BITS.get(bit, f"bit{bit}"))
    return names


def dq_summary(value: int) -> str:
    names = dq_names(value)
    return ", ".join(n.replace("_", " ") for n in names) if names else "ok"


def data_level(header) -> str:
    lvl = header.get("DATALVL")
    if lvl:
        return str(lvl).strip()
    return ""


def frame_kind(shape: tuple[int, int], header) -> str:
    """A short description of what the 2D plane is (L1 full frame, EXCAM image area, cutout...)."""
    ny, nx = shape
    lvl = data_level(header)
    for arr, areas in DETECTOR_AREAS.items():
        if (ny, nx) == areas["frame"]:
            return f"{arr} full frame {nx}x{ny}" + (f" ({lvl})" if lvl else "")
    if (ny, nx) == (1024, 1024):
        return "EXCAM image area 1024x1024" + (f" ({lvl})" if lvl else "")
    return f"{nx}x{ny}" + (f" ({lvl})" if lvl else "")


#: polarimetry before the split (L1, L2a, L2b): where corgidrp's split_image_by_polarization_state cuts the two beams
#: out, as the pipeline recipes set it (image_center_x/y in image-area pixels, separation_diameter_arcsec) and with the
#: plate scale and rounding it uses, so the overlay lands where the cutouts will be
POL_SPLIT_CENTRE = (528.0, 504.0)
POL_SEPARATION_ARCSEC = 7.85
POL_SPLIT_PLATESCALE = 0.0218        # arcsec per pixel, as split_image_by_polarization_state assumes
POL_BEAM_ANGLE_DEG = {"POL0": 0.0, "POL45": 45.0}
POL_BEAM_LABELS = {"POL0": ("0°", "90°"), "POL45": ("45°", "135°")}


def pol_beam_centres(header, shape: tuple[int, int], centre: tuple[float, float] = POL_SPLIT_CENTRE,
                     separation_arcsec: float = POL_SEPARATION_ARCSEC) -> list[tuple[float, float, str]] | None:
    """The two beam centres (x, y, label) of a polarimetry frame not yet split (DPAMNAME POL0/POL45 at L1, L2a or L2b),
    in the plane's 0-based pixels, or None. The split centre is in image-area pixels (L2a/L2b's 1024 x 1024); a full
    detector frame (L1, or L2a kept full) is shifted by the image area's corner. Each beam sits half the separation
    from the centre, along the prism's angle: horizontal for POL0, 45° for POL45, the first beam left (and, for POL45,
    up), as corgidrp crops them."""
    prism = str(header.get("DPAMNAME", "")).strip().upper()
    if prism not in POL_BEAM_ANGLE_DEG or data_level(header).upper() not in ("L1", "L2A", "L2B"):
        return None
    ny, nx = shape
    x0 = y0 = 0
    for areas in DETECTOR_AREAS.values():
        if (ny, nx) == areas["frame"]:
            _rows, _cols, y0, x0 = areas["image"]
            break
    else:
        if (ny, nx) != (1024, 1024):
            return None
    a = math.radians(POL_BEAM_ANGLE_DEG[prism])
    dx = int(round(separation_arcsec * math.cos(a) / (2 * POL_SPLIT_PLATESCALE)))
    dy = int(round(separation_arcsec * math.sin(a) / (2 * POL_SPLIT_PLATESCALE)))
    cx, cy = centre[0] + x0, centre[1] + y0
    la, lb = POL_BEAM_LABELS[prism]
    return [(cx - dx, cy + dy, la), (cx + dx, cy - dy, lb)]


def detector_regions(shape: tuple[int, int]) -> dict[str, tuple[int, int, int, int]]:
    """Named (x0, y0, w, h) rectangles for a full detector frame, else empty."""
    ny, nx = shape
    for areas in DETECTOR_AREAS.values():
        if (ny, nx) == areas["frame"]:
            out = {}
            for name, spec in areas.items():
                if name == "frame":
                    continue
                rows, cols, r0, c0 = spec
                out[name] = (c0, r0, cols, rows)
            return out
    return {}


def platescale_mas(header) -> tuple[float, str]:
    """(mas per pixel, source) - PLTSCALE if present, else the EXCAM default."""
    v = header.get("PLTSCALE")
    try:
        if v is not None and float(v) > 0:
            return (float(v), "PLTSCALE")
    except (TypeError, ValueError):
        pass
    return (PIXEL_SCALE_MAS, "default")


def star_location(header, shape: tuple[int, int]) -> StarInfo | None:
    """Where the star is in 0-based pixel coordinates: STARLOCX/Y, else the acquisition position EACQ_COL/ROW
    (0-based image coordinates like STARLOC, which corgidrp's crop keeps in step; -999 means unset), else CRPIX for L3+.

    A polarimetry cutout (L3 and later, DPAMNAME POL0/POL45) without STARLOCX/Y on it gets the cutout's centre: corgidrp's
    split_image_by_polarization_state crops each beam about the split centre (the recipe's image_center_x/y), so the
    star is nominally there; EACQ_COL/ROW only matches it when the split was made about the acquisition position.
    A polarimetry frame not yet split (L1, L2a, L2b) gets its first beam (see :func:`star_locations`).
    """
    beams = pol_beam_centres(header, shape)
    if beams:                               # a polarimetry frame not yet split: the first beam (see star_locations)
        x, y, lab = beams[0]
        return StarInfo(x, y, f"{lab} beam")
    return _single_star(header, shape)


def _single_star(header, shape: tuple[int, int]) -> StarInfo | None:
    star = _star_from_keywords(header)
    if _pol_cutout(header):
        # a polarimetry beam cutout: STARLOCX/Y when a step measured it (find_star) and it lies on the cutout; else the
        # cutout's centre, where split_image_by_polarization_state put the split centre (each beam is cropped about it).
        # EACQ_COL/ROW and CRPIX are not used: the split carries them over as offsets from the split centre, so they
        # are only right when the recipe split about the acquisition position itself (and stale full-frame values
        # point off the cutout altogether, roman-corgi/corgidrp issues 1105 and 1106)
        if star is not None and star.source == "STARLOCX/Y" and 0 <= star.x < shape[1] and 0 <= star.y < shape[0]:
            return star
        return StarInfo(shape[1] // 2, shape[0] // 2, "pol cutout centre")
    return star


def star_locations(header, shape: tuple[int, int]) -> list[StarInfo]:
    """Every image of the star in the plane: the two beams of a polarimetry frame not yet split (L1, L2a, L2b; at
    pol_beam_centres, the split settings, not EACQ_COL/ROW, which point between the beams), else the one star of
    :func:`star_location` (or none)."""
    beams = pol_beam_centres(header, shape)
    if beams:
        return [StarInfo(x, y, f"{lab} beam") for x, y, lab in beams]
    star = _single_star(header, shape)
    return [star] if star is not None else []


def nearest_star(stars: list[StarInfo], x: float, y: float) -> StarInfo | None:
    """The star image closest to (x, y) (the first when there is no position)."""
    if not stars:
        return None
    if x is None or y is None or x < 0 or y < 0:
        return stars[0]
    return min(stars, key=lambda s: (s.x - x) ** 2 + (s.y - y) ** 2)


def _pol_cutout(header) -> bool:
    return str(header.get("DPAMNAME", "")).strip().upper() in ("POL0", "POL45") and data_level(header) in ("L3", "L4", "TDA")


def _star_from_keywords(header) -> StarInfo | None:
    for kx, ky, src in (("STARLOCX", "STARLOCY", "STARLOCX/Y"), ("EACQ_COL", "EACQ_ROW", "EACQ_COL/ROW")):
        x, y = header.get(kx), header.get(ky)
        try:
            if x is not None and y is not None:
                fx, fy = float(x), float(y)
                if math.isfinite(fx) and math.isfinite(fy) and fx != -999.0 and fy != -999.0:
                    return StarInfo(fx, fy, src)
        except (TypeError, ValueError):
            pass
    if data_level(header) in ("L3", "L4", "TDA") and "CRPIX1" in header and "CRPIX2" in header:
        try:
            return StarInfo(float(header["CRPIX1"]) - 1.0, float(header["CRPIX2"]) - 1.0, "CRPIX1/2")
        except (TypeError, ValueError):
            pass
    return None


def filter_info(header) -> tuple[str, float, float] | None:
    """(name, centre nm, FWHM nm) for the CFAM filter in the header."""
    name = str(header.get("CFAMNAME", "")).strip().upper()
    if name in FILTERS:
        _band, c, w = FILTERS[name]
        return (name, c, w)
    return None


def band(header) -> int | None:
    """The coronagraph band (1-4) of the CFAM filter in the header, or None."""
    name = str(header.get("CFAMNAME", "")).strip().upper()
    if name in FILTERS:
        return FILTERS[name][0]
    return None


# default colour map per band: the blue "roman2" for Band 1 (and the spectroscopy bands), the soft red "roman4" for Band 4
BAND_CMAPS: dict[int, str] = {1: "roman2", 2: "roman2", 3: "roman2", 4: "roman4"}


def default_cmap(header) -> str:
    """The colour map the "auto" setting resolves to for this file (Band 4 red, everything else blue)."""
    return BAND_CMAPS.get(band(header), "roman2")


def lambda_over_d_mas(header) -> float | None:
    info = filter_info(header)
    if info is None:
        return None
    return info[1] * 1e-9 / TELESCOPE_DIAM_M * ARCSEC_PER_RAD * 1e3


def separation(x: float, y: float, star: StarInfo | None, header) -> dict[str, float] | None:
    """Offset of (x, y) from the star: pixels, mas, arcsec, angle (ccw from +x) and PA (from +y toward -x), plus lambda/D."""
    if star is None:
        return None
    dx, dy = x - star.x, y - star.y
    r = math.hypot(dx, dy)
    mas, _src = platescale_mas(header)
    out = {
        "dx": dx, "dy": dy, "r_pix": r, "r_mas": r * mas, "r_arcsec": r * mas / 1000.0,
        "theta_deg": math.degrees(math.atan2(dy, dx)) % 360.0,
        "pa_deg": math.degrees(math.atan2(-dx, dy)) % 360.0,
    }
    lod = lambda_over_d_mas(header)
    if lod:
        out["r_lod"] = r * mas / lod
    return out


def facts(header) -> list[tuple[str, str]]:
    """(label, value) pairs for the keywords present in ``header``."""
    rows = []
    for key, label in FACT_KEYS:
        if key in header:
            v = header[key]
            if isinstance(v, float):
                v = f"{v:.6g}"
            rows.append((label, str(v)))
    return rows


def title_line(header, shape: tuple[int, int]) -> str:
    """One line for the window title / info panel: level, mode, filter, target."""
    parts = []
    lvl = data_level(header)
    if lvl:
        parts.append(lvl)
    for k in ("LSAMNAME", "CFAMNAME", "FPAMNAME", "DPAMNAME"):
        v = header.get(k)
        if v not in (None, "", "IMAGING", "OPEN"):
            parts.append(str(v))
    t = header.get("TARGET")
    if t:
        parts.append(str(t))
    return "  ".join(parts) if parts else frame_kind(shape, header)
