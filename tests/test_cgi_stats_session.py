import json
import os

import numpy as np
import pytest
from astropy.io import fits

from corgicam.core import cgi, stats
from corgicam.core.session import DisplaySettings, Session, expand_paths


def test_dqstyle_compose_and_settings():
    from corgicam.core import dqstyle
    dq = np.array([[0, 4], [160, 1 << 12]], dtype=np.uint16)
    layers = dqstyle.default_layers()
    rgba = dqstyle.compose(dq, layers)
    assert rgba.shape == (2, 2, 4) and tuple(rgba[0, 0]) == (0, 0, 0, 0)
    assert tuple(rgba[0, 1]) == (0xff, 0x2d, 0x95, 153)            # bit 2, 60 %
    assert tuple(rgba[1, 0][:3]) == (0x00, 0xe5, 0xff)             # bits 5 and 7: the highest wins
    assert tuple(rgba[1, 1][:3]) == (0xff, 0x00, 0xff)             # bit 12: "other flags"
    assert dqstyle.counts(dq, layers)[2] == 1 and dqstyle.counts(dq, layers)[dqstyle.OTHER_BIT] == 1
    layers[2].shown = False
    layers[7].alpha = 0.5
    layers[7].color = "#123456"
    rgba = dqstyle.compose(dq, layers)
    assert tuple(rgba[0, 1]) == (0, 0, 0, 0) and tuple(rgba[1, 0]) == (0x12, 0x34, 0x56, 128)
    back = dqstyle.from_list(dqstyle.to_list(layers))
    assert [(l.bit, l.color, l.alpha, l.shown) for l in back] == [(l.bit, l.color, l.alpha, l.shown) for l in layers]
    assert len(dqstyle.from_list([{"bit": 99}, {"bit": "x"}, {"bit": 1, "color": "bad", "alpha": 7}])) == len(layers)
    assert dqstyle.from_list([{"bit": 1, "alpha": 7}])[1].alpha == 1.0


def test_dq_names():
    assert cgi.dq_names(0) == []
    assert cgi.dq_names(160) == ["full_well_saturated_pixel", "pixel_affected_by_cosmic_ray"]
    assert cgi.dq_summary(1) == "bad pixel unspecified"


def test_band_and_default_cmap():
    from astropy.io import fits
    h = fits.Header()
    assert cgi.band(h) is None and cgi.default_cmap(h) == "roman2"
    for name, band, cmap in (("1F", 1, "roman2"), ("1A", 1, "roman2"), ("3C", 3, "roman2"), ("4F", 4, "roman4"), ("4b", 4, "roman4")):
        h["CFAMNAME"] = name
        assert cgi.band(h) == band and cgi.default_cmap(h) == cmap


def test_detector_regions_and_frame_kind():
    regs = cgi.detector_regions((1200, 2200))
    assert regs["image"] == (1088, 13, 1024, 1024)
    assert cgi.detector_regions((1024, 1024)) == {}
    h = fits.Header({"DATALVL": "L1"})
    assert cgi.frame_kind((1200, 2200), h).startswith("SCI full frame")
    assert cgi.frame_kind((1024, 1024), h).startswith("EXCAM image area")


def test_star_and_separation():
    h = fits.Header({"STARLOCX": 31.0, "STARLOCY": 33.0, "PLTSCALE": 21.8, "CFAMNAME": "1F"})
    star = cgi.star_location(h, (64, 64))
    assert (star.x, star.y, star.source) == (31.0, 33.0, "STARLOCX/Y")
    sep = cgi.separation(41, 33, star, h)
    assert sep["r_pix"] == 10 and abs(sep["r_mas"] - 218) < 1e-9 and sep["theta_deg"] == 0 and sep["pa_deg"] == 270
    assert 4.3 < sep["r_lod"] < 4.4
    h2 = fits.Header({"DATALVL": "L3", "CRPIX1": 100, "CRPIX2": 100})
    assert cgi.star_location(h2, (200, 200)).source == "CRPIX1/2"
    assert cgi.star_location(fits.Header(), (10, 10)) is None
    assert cgi.platescale_mas(fits.Header()) == (21.8, "default")


def test_facts_and_title():
    h = fits.Header({"DATALVL": "L2b", "CFAMNAME": "1F", "LSAMNAME": "NFOV", "TARGET": "x", "EXPTIME": 1.5})
    labels = [k for k, _v in cgi.facts(h)]
    assert labels[:2] == ["Data level", "Target"] or "Data level" in labels
    assert cgi.title_line(h, (10, 10)) == "L2b  NFOV  1F  x"


def test_stats_and_profiles():
    a = np.zeros((20, 20))
    a[10, 10] = 10.0
    a[0, 0] = np.nan
    s = stats.region_stats(a)
    assert s["n"] == 399 and s["max"] == 10 and s["sum"] == 10
    sub, box = stats.box(a, 25, 25, 5, 5)
    assert box == (5, 5, 19, 19) and sub.shape == (15, 15)
    assert stats.row_cut(a, 10)[10] == 10 and stats.col_cut(a, 10)[10] == 10
    prof = stats.radial_profile(a, 10, 10, rmax=5)
    assert prof["mean"][0] == 10 and prof["n"][0] == 1 and prof["median"][0] == 10 and prof["std"][0] == 0
    assert list(prof["edges"][:3]) == [0, 1, 2]
    # wider annuli: the median and std agree with numpy on the same pixels
    rng = np.random.default_rng(0)
    b = rng.normal(size=(40, 40))
    prof = stats.radial_profile(b, 20, 20, rmax=9, dr=3)
    yy, xx = np.mgrid[0:40, 0:40]
    r = np.hypot(xx - 20, yy - 20)
    for k in range(3):
        sel = (r >= 3 * k) & (r < 3 * (k + 1)) if k < 2 else (r >= 6) & (r <= 9)
        assert abs(np.median(b[sel]) - prof["median"][k]) < 1e-12 and abs(b[sel].std() - prof["std"][k]) < 1e-9
    assert prof["r"][1] == 4.5 and len(prof["r"]) == 3
    assert np.isnan(stats.radial_profile(np.full((5, 5), np.nan), 2, 2)["median"]).all()
    cx, cy = stats.centroid(a, 5, 5, 15, 15)
    assert abs(cx - 10) < 1e-9 and abs(cy - 10) < 1e-9
    assert stats.fmt(1234567.0) == "1.2346e+06" and stats.fmt(0.5) == "0.5" and stats.fmt(3) == "3"


def test_session_lazy_loading(sample_dir):
    paths = expand_paths([sample_dir])
    assert all(p.endswith(".fits") for p in paths) and len(paths) == 7
    s = Session(max_loaded=2)
    added = s.add_paths([sample_dir])
    assert len(added) == 7 and s.index == 0
    assert not any(f.loaded for f in s.frames), "adding reads headers only"
    assert s.frames[0].summary["DATALVL"] == "L2b" and s.frames[0].summary["shape"] == "64x64"
    assert "error" in s.frames[-1].summary
    fr = s.set_index(0)
    assert fr.loaded and s.n_loaded == 1
    s.set_index(1)
    s.set_index(2)
    assert s.n_loaded == 2, "LRU keeps max_loaded files in memory"
    assert not s.frames[0].loaded
    # limits are cached per plane and mode
    lo, hi = s.limits()
    assert s.frames[2].limits(s.display) == (lo, hi)
    s.display.limit_mode = "minmax"
    assert s.limits() != (lo, hi)
    # cube layers and slices
    fr = s.frames[2]
    assert fr.layer.is_cube
    fr.slice = 2
    assert fr.plane_of("err").shape == (64, 64)
    fr.set_layer("ERR")
    assert fr.layer.name == "ERR"
    # broken file
    bad = s.set_index(s.find(os.path.join(sample_dir, "z_broken.fits")))
    assert bad is not None and not bad.loaded and bad.error
    # stepping wraps
    s.set_index(len(s.frames) - 1)
    assert s.step(+1).name == s.frames[0].name
    s.remove(0)
    assert len(s.frames) == 6
    s.clear()
    assert s.index == -1 and s.current() is None
    assert DisplaySettings().copy() == DisplaySettings()


def test_instrument_cells_and_summary():
    from astropy.io import fits
    from corgicam.core import instrument
    h = fits.Header({"SPAMNAME": "OPEN", "FPAMNAME": "HLC12_C2R5", "LSAMNAME": "NFOV", "FSAMNAME": "R1C1", "CFAMNAME": "1F",
                     "DPAMNAME": "POL0", "EXPTIME": 60.0, "EMGAIN_C": 1000.0, "PHTCNT": True, "ROLL": 32.0, "DATALVL": "L2b",
                     "VISTYPE": "CGIVST_TDD_OBS", "TARGET": "HD 1", "SATSPOTS": 1})
    cells = {c.key: c for c in instrument.train_cells(h, (1024, 1024))}
    assert list(instrument.train_cells(h, (1024, 1024))[i].key for i in range(8)) == list(instrument.TRAIN_ORDER)
    assert cells["SPAM"].status == "off" and cells["FPAM"].extra["family"] == "hlc" and "3-9.7" in cells["FPAM"].detail
    assert cells["FSAM"].extra["radius_mas"] == 487 and "λ/D" in cells["FSAM"].detail
    assert cells["CFAM"].extra["filter"][0] == 575.0 and cells["DPAM"].detail == "Wollaston 0/90"
    assert cells["EXCAM"].name == "1024x1024" and "gain 1000" in cells["EXCAM"].detail and "photon counting" in cells["EXCAM"].detail
    assert cells["DM"].detail == "satellite spots on"
    rows = dict(instrument.summary(h, (1024, 1024)))
    assert rows["dark hole"].startswith("3-9.7 λ/D = ") and rows["DPAM"] == "Wollaston 0/90"
    assert rows["exposure"] == "60 s, gain 1000, photon counting"
    assert not {"mode", "roll", "level", "target", "visit", "frame"} & set(rows), "identity rows moved to the info panel, roll to the compass"
    ident = {k: (v, tip) for k, v, tip in instrument.identity(h, (1024, 1024))}
    assert ident["target"][0] == "HD 1" and ident["level"][0] == "L2b" and ident["visit"][0] == "CGIVST_TDD_OBS"
    assert ident["mode"] == ("HLC narrow FOV, band 1", "LSAM NFOV · CFAM 1F · FPAM HLC12_C2R5 · DPAM POL0")
    assert ident["frame"][0] == "EXCAM image area 1024x1024"
    plain = {k: v for k, v, _t in instrument.identity(fits.Header({"LSAMNAME": "NFOV", "CFAMNAME": "1F"}), (40, 50))}
    assert plain == {"target": "", "level": "", "mode": "NFOV  1F", "visit": "", "frame": "50x40"}
    # sparse headers: everything missing, nothing crashes
    cells = instrument.train_cells(fits.Header(), None)
    assert all(c.status == "missing" for c in cells) and instrument.summary(fits.Header()) == []
    nd = instrument.train_cells(fits.Header({"FPAMNAME": "ND225", "FSAMNAME": "R2C2", "SPAMNAME": "SPECROT"}), (50, 60))
    byk = {c.key: c for c in nd}
    assert "OD 2.25" in byk["FPAM"].detail and byk["FSAM"].extra["slit"].rotation_deg == 60 and byk["EXCAM"].name == "60x50"


def test_compass_axes():
    from astropy.io import fits
    from astropy.wcs import WCS
    from corgicam.core import compass
    # a TAN WCS rotated 30° (north toward the upper left), 21.8 mas pixels
    h = fits.Header()
    h["CTYPE1"], h["CTYPE2"] = "RA---TAN", "DEC--TAN"
    h["CRPIX1"], h["CRPIX2"], h["CRVAL1"], h["CRVAL2"] = 33.0, 33.0, 10.0, 20.0
    s = 21.8 / 3.6e6
    th = np.radians(30.0)
    h["CD1_1"], h["CD1_2"], h["CD2_1"], h["CD2_2"] = -s * np.cos(th), s * np.sin(th), s * np.sin(th), s * np.cos(th)
    axes = compass.sky_axes(WCS(h), 32.0, 32.0)
    n, e = axes["N"], axes["E"]
    assert abs(n[0] - np.sin(th)) < 1e-3 and abs(n[1] - np.cos(th)) < 1e-3       # north 30° from +y toward +x
    assert abs(n[0] * e[0] + n[1] * e[1]) < 1e-3                                  # east is perpendicular to north
    assert e[0] < 0                                                               # east points left-ish (RA grows to the left)
    # degenerate corgidrp placeholder (all-zero CD) -> no sky rose
    for k in ("CD1_1", "CD1_2", "CD2_1", "CD2_2"):
        h[k] = 0.0
    assert compass.sky_axes(WCS(h), 32.0, 32.0) is None and compass.sky_axes(None, 0, 0) is None
    # detector axes: identity until corgidrp's northup leaves its HISTORY line
    plain = fits.Header()
    assert compass.detector_axes(plain) == {"X": (1.0, 0.0), "Y": (-0.0, 1.0)}
    plain["HISTORY"] = "FoV rotated by 90.0deg counterclockwise around center (99, 99)"
    assert compass.northup_rotation(plain) == 90.0
    ax = compass.detector_axes(plain)
    assert abs(ax["X"][0]) < 1e-9 and abs(ax["X"][1] - 1) < 1e-9 and abs(ax["Y"][0] + 1) < 1e-9


def test_recipes_and_tokens():
    from corgicam.core import recipes as rc
    r1 = {"name": "l2b_to_polcal", "template": False, "drpconfig": {"track_individual_errors": False},
          "inputs": ["a.fits", "b.fits"], "steps": [{"name": "prescan_biassub", "keywords": {"n": 2, "x": 1.5}}, {"name": "save"}]}
    r2 = {"name": "l1_to_l2a", "inputs": "See RECIPE header value in a.fits", "steps": [], "note": None}
    ext = fits.Header({"RECIPE": json.dumps(r1), "RECIPE2": json.dumps(r2), "NRECIPES": 2})
    found = rc.recipes([("PRIMARY", fits.Header()), ("SCI", ext)])
    assert [r.key for r in found] == ["RECIPE", "RECIPE2"] and all(r.ok for r in found)
    assert found[0].name == "l2b_to_polcal" and found[0].summary() == "l2b_to_polcal · 2 steps · 2 inputs"
    assert found[0].step_names() == ["prescan_biassub", "save"]
    assert found[1].summary() == "l1_to_l2a · 0 steps · inputs: See RECIPE header value in a.fits"
    # a mock placeholder is kept (not JSON), an empty value and a duplicate are skipped
    mock = rc.recipes([("SCI", fits.Header({"RECIPE": "Mock"})), ("PRIMARY", fits.Header({"RECIPE": "Mock", "RECIPE2": ""}))])
    assert len(mock) == 1 and not mock[0].ok and mock[0].error.startswith("not JSON") and mock[0].summary() == "Mock"
    assert rc.recipes([("SCI", fits.Header())]) == []
    toks = rc.tokens(r1)
    assert "".join(t for _, t in toks) == json.dumps(r1, indent=2) == rc.text(r1)
    kinds = {k for k, _ in toks}
    assert kinds == {"punct", "ws", "key", "string", "number", "bool"}
    assert ("number", "1.5") in toks and ("bool", "false") in toks and ("key", '"steps"') in toks
    assert ("null", "null") in rc.tokens(r2) and rc.text({}) == "{}" and rc.text([]) == "[]"


def test_gaussfit_in_aperture():
    import math
    from corgicam.core import gaussfit as gf
    yy, xx = np.mgrid[:60, :60]
    img = 3.0 + 0.2 * np.random.default_rng(2).normal(size=(60, 60))
    img += gf.model((xx, yy), 25.0, 30.4, 27.6, 2.0, 1.4, math.radians(40), 0.0)
    sub, x0, y0 = gf.aperture(img, 31, 28, 7)
    assert sub.shape == (15, 15) and (x0, y0) == (24, 21) and np.isnan(sub[0, 0]) and np.isfinite(sub[7, 7])   # corners NaN
    res = gf.fit_aperture(img, 31, 28, 7)
    assert res["ok"] and res["aperture"] == (31.0, 28.0, 7.0) and res["n"] == int(np.isfinite(sub).sum())
    assert abs(res["x"] - 30.4) < 0.05 and abs(res["y"] - 27.6) < 0.05 and abs(res["bg"] - 3.0) < 0.1
    assert abs(res["fwhm_x"] - gf.FWHM * 2.0) < 0.15 and abs(res["fwhm_y"] - gf.FWHM * 1.4) < 0.15 and abs(res["theta_deg"] - 40) < 3
    assert abs(res["flux"] - 2 * math.pi * 25 * 2.0 * 1.4) / res["flux"] < 0.05 and res["x_err"] < 0.05
    assert not gf.fit_aperture(np.zeros((20, 20)), 10, 10, 5)["ok"]                  # flat: no peak
    assert "too few" in gf.fit_aperture(img, 0, 0, 1)["message"]                       # a corner clip leaves too few pixels
    # the major axis is reported first whichever way the blob is elongated
    tall = gf.model((xx, yy), 10.0, 30, 30, 1.2, 2.5, 0.0, 1.0)
    r2 = gf.fit_aperture(tall, 30, 30, 8)
    assert r2["ok"] and r2["fwhm_x"] > r2["fwhm_y"] and abs(abs(r2["theta_deg"]) - 90) < 3


def test_dark_hole_pixels():
    from corgicam.core import instrument
    h = fits.Header({"FPAMNAME": "HLC12_C2R1", "CFAMNAME": "1F", "PLTSCALE": 21.8})
    w = instrument.dark_hole_pixels(h, (50.0, 60.0))
    lod_px = cgi.lambda_over_d_mas(h) / 21.8
    assert w["band"] == 1 and w["bowtie"] is None and (w["cx"], w["cy"]) == (50.0, 60.0)
    assert abs(w["iwa"] - 3.0 * lod_px) < 1e-9 and abs(w["owa"] - 9.7 * lod_px) < 1e-9 and abs(w["lod_px"] - lod_px) < 1e-9
    spec = instrument.dark_hole_pixels(fits.Header({"FPAMNAME": "SPC34_R2C3", "CFAMNAME": "3F", "PLTSCALE": 21.8}))
    assert spec["bowtie"] == 65.0 and spec["rotated"] and spec["band"] == 3 and spec["iwa_lod"] == 3.0
    assert instrument.dark_hole_pixels(fits.Header({"FPAMNAME": "OPEN", "CFAMNAME": "1F"})) is None
    assert instrument.dark_hole_pixels(fits.Header({"FPAMNAME": "HLC12_C2R1"})) is None            # no filter: no lambda/D


def test_star_location_fallbacks():
    assert cgi.star_location(fits.Header({"STARLOCX": 10.0, "STARLOCY": 20.0, "EACQ_COL": 1.0, "EACQ_ROW": 2.0}), (64, 64)).source == "STARLOCX/Y"
    st = cgi.star_location(fits.Header({"EACQ_COL": 31.5, "EACQ_ROW": 33.0}), (64, 64))
    assert (st.x, st.y, st.source) == (31.5, 33.0, "EACQ_COL/ROW")
    assert cgi.star_location(fits.Header({"EACQ_COL": -999.0, "EACQ_ROW": -999.0}), (64, 64)) is None          # unset
    l3 = fits.Header({"DATALVL": "L3", "EACQ_COL": -999.0, "EACQ_ROW": 5.0, "CRPIX1": 33.0, "CRPIX2": 34.0})
    assert cgi.star_location(l3, (64, 64)).source == "CRPIX1/2"
    assert cgi.star_location(fits.Header({"EACQ_COL": "bad", "EACQ_ROW": 5.0}), (64, 64)) is None
    # a pol cutout whose keywords still describe the full frame: the star is nominally at the cutout's centre
    stale = fits.Header({"DATALVL": "L3", "DPAMNAME": "POL0", "EACQ_COL": 340.0, "EACQ_ROW": 512.0, "CRPIX1": 341.0, "CRPIX2": 513.0})
    st = cgi.star_location(stale, (344, 344))
    assert (st.x, st.y, st.source) == (172, 172, "pol cutout centre")
    assert cgi.star_location(fits.Header({"DATALVL": "L3", "DPAMNAME": "POL45", "STARLOCX": 170.5, "STARLOCY": 171.0}), (344, 344)).source == "STARLOCX/Y"
    # EACQ on the cutout but carried over from a split about another centre (CAR152): the cutout centre still wins
    car152 = fits.Header({"DATALVL": "L3", "DPAMNAME": "POL0", "EACQ_COL": 40.072, "EACQ_ROW": 22.473, "CRPIX1": 10.0, "CRPIX2": 34.0})
    assert (lambda s: (s.x, s.y, s.source))(cgi.star_location(car152, (54, 54))) == (27, 27, "pol cutout centre")
    car152["STARLOCX"], car152["STARLOCY"] = 28.74, 25.58             # find_star measured it: trusted
    assert cgi.star_location(car152, (54, 54)).source == "STARLOCX/Y"
    car152["STARLOCX"] = 400.0                                          # off the cutout: the centre again
    assert cgi.star_location(car152, (54, 54)).source == "pol cutout centre"
    stale["DPAMNAME"] = "IMAGING"                                   # not a pol cutout: the keywords are trusted as they are
    assert cgi.star_location(stale, (344, 344)).source == "EACQ_COL/ROW"
    stale["DPAMNAME"], stale["DATALVL"] = "POL0", "L2b"             # before the split: the star is on the two beams,
    st = cgi.star_location(stale, (1024, 1024))                     # not at EACQ_COL/ROW between them
    assert (st.x, st.y, st.source) == (348.0, 504.0, "0° beam")
    both = cgi.star_locations(stale, (1024, 1024))
    assert [(b.x, b.y, b.source) for b in both] == [(348.0, 504.0, "0° beam"), (708.0, 504.0, "90° beam")]
    assert cgi.nearest_star(both, 700, 500).source == "90° beam" and cgi.nearest_star(both, -1, -1).source == "0° beam"
    assert cgi.nearest_star([], 1, 1) is None
    one = fits.Header({"EACQ_COL": 31.5, "EACQ_ROW": 33.0})
    assert [(b.x, b.y) for b in cgi.star_locations(one, (64, 64))] == [(31.5, 33.0)]
    assert cgi.star_locations(fits.Header(), (64, 64)) == []


def test_frame_subtract_errors(tmp_path):
    """Frame.subtract refuses a size mismatch, a DQ plane and a missing slice; otherwise it is a float difference."""
    import numpy as np
    import pytest
    from astropy.io import fits
    from corgicam.core.session import Frame
    fits.PrimaryHDU(data=np.arange(12, dtype=np.uint16).reshape(3, 4)).writeto(tmp_path / "a.fits")
    fits.PrimaryHDU(data=np.full((3, 4), 5, dtype=np.uint16)).writeto(tmp_path / "b.fits")
    fits.PrimaryHDU(data=np.zeros((4, 3))).writeto(tmp_path / "c.fits")
    a, b, c = (Frame(str(tmp_path / f"{n}.fits")) for n in "abc")
    for f in (a, b, c):
        assert f.load()
    lay = a.subtract(b, None, 0)
    assert lay.data.dtype == float and lay.data[0, 0] == -5.0          # no unsigned wrap-around
    assert "HISTORY" in lay.header and lay.name == "SCI − b.fits"
    with pytest.raises(ValueError, match="differ in size"):
        a.subtract(c, None, 0)
    fits.PrimaryHDU(data=np.zeros((2, 3, 4))).writeto(tmp_path / "cube2.fits")
    fits.PrimaryHDU(data=np.zeros((3, 3, 4))).writeto(tmp_path / "cube3.fits")
    cube2, cube3 = Frame(str(tmp_path / "cube2.fits")), Frame(str(tmp_path / "cube3.fits"))
    cube2.load()
    cube3.load()
    with pytest.raises(ValueError, match="no slice 3"):
        cube3.subtract(cube2, None, 2)
    assert cube3.subtract(cube2, None, 1).data.shape == (3, 4)


def test_pol_beam_centres():
    """Polarimetry frames before the split: the beams where split_image_by_polarization_state cuts them (centre
    528, 504 in image-area pixels, 7.85 arcsec apart at 0.0218 arcsec/px), shifted onto a full detector frame."""
    from astropy.io import fits
    from corgicam.core import cgi
    h0 = fits.Header({"DPAMNAME": "POL0", "DATALVL": "L2b"})
    assert cgi.pol_beam_centres(h0, (1024, 1024)) == [(348.0, 504.0, "0°"), (708.0, 504.0, "90°")]
    h45 = fits.Header({"DPAMNAME": "POL45", "DATALVL": "L2a"})
    assert cgi.pol_beam_centres(h45, (1024, 1024)) == [(401.0, 631.0, "45°"), (655.0, 377.0, "135°")]
    l1 = fits.Header({"DPAMNAME": "POL0", "DATALVL": "L1"})
    assert cgi.pol_beam_centres(l1, (1200, 2200)) == [(348.0 + 1088, 504.0 + 13, "0°"), (708.0 + 1088, 504.0 + 13, "90°")]
    assert cgi.pol_beam_centres(fits.Header({"DPAMNAME": "POL0", "DATALVL": "L3"}), (1024, 1024)) is None   # split already
    assert cgi.pol_beam_centres(fits.Header({"DPAMNAME": "IMAGING", "DATALVL": "L2b"}), (1024, 1024)) is None
    assert cgi.pol_beam_centres(h0, (300, 300)) is None                                                    # a cutout


def test_dark_hole_pixels_pol_beams_and_annuli():
    import numpy as np
    from astropy.io import fits
    from corgicam.core import instrument, stats
    h = fits.Header({"DPAMNAME": "POL0", "DATALVL": "L2b", "FPAMNAME": "HLC12_C2R1", "CFAMNAME": "1F", "PLTSCALE": 21.8})
    w = instrument.dark_hole_pixels(h, (512.0, 512.0), (1024, 1024))
    assert w["centres"] == [(348.0, 504.0), (708.0, 504.0)] and w["beam_labels"] == ["0°", "90°"]
    assert (w["cx"], w["cy"]) == (348.0, 504.0)
    assert "centres" not in instrument.dark_hole_pixels(h, (512.0, 512.0))                          # no shape: one centre
    img = np.zeros((1024, 1024))
    img[504, 348 + 15] = 7.0                                                                       # inside beam 1's annulus
    img[504, 708 - 15] = 9.0                                                                       # inside beam 2's
    vals = stats.region_values(img, ("annuli", tuple(w["centres"]), w["iwa"], w["owa"], None, False))
    assert vals.max() == 9.0 and 7.0 in vals and vals.size < img.size
