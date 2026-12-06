"""core.calib: a card per corgidrp calibration product (Qt-free)."""
import glob
import os

import numpy as np

from corgicam.core import calib, fitsio


def _cards(cal_dir):
    out = {}
    for p in sorted(glob.glob(os.path.join(cal_dir, "*.fits"))):
        f = fitsio.load(p)
        out[calib.datatype(f)] = (f, calib.describe(f))
    return out


def test_every_product_gets_a_card(cal_dir):
    cards = _cards(cal_dir)
    assert set(cards) == set(calib.BUILDERS) | {"MuellerMatrix"}
    for dt, (f, card) in cards.items():
        assert card is not None and card.datatype == dt and card.title and card.note, dt
        assert card.image == (dt in calib.IMAGE_TYPES), dt
        assert any(fact[0] == "level" for fact in card.facts), dt
        assert "could not read" not in card.note, (dt, card.note)
        assert calib.describe(f) is card                       # cached on the file


def test_scalar_and_header_products(cal_dir):
    cards = _cards(cal_dir)
    k = cards["KGain"][1]
    assert k.big[0] == ("k gain", "8.7 ± 0.3", "detected EM electron/DN") and k.big[1] == ("read noise", "130.5 ± 2.5", "e⁻")
    assert k.curves and k.curves[0].title == "photon transfer curve" and k.curves[0].series[0].x.size == 20
    assert k.banner().startswith("k gain  ·  k gain 8.7 ± 0.3 detected EM electron/DN")
    fl = cards["FluxcalFactor"][1]
    assert fl.big[0][1] == "1.2000e-12 ± 3.00e-14" and ("ND filter", "ND225", "FPAMNAME or FSAMNAME") in fl.facts
    assert ("filter", "1F", "CFAMNAME: the colour filter the factor applies to") in fl.facts
    dp = cards["DetectorParams"][1]
    assert dp.tables[0].columns == ["keyword", "parameter", "value", "meaning"]
    rows = {r[0]: r for r in dp.tables[0].cells}
    assert rows["KGAINPAR"][1:3] == ["k gain", "8.7"] and rows["NEMGAIN"][2] == "604" and rows["ROWREADT"][2] == "2.2350e-04"
    assert dp.big[0] == ("k gain", "8.7", "e⁻/DN") and dp.facts[1][0] == "valid from (MJD)"


def test_vectors_matrices_and_tables(cal_dir):
    cards = _cards(cal_dir)
    a = cards["AstrometricCalibration"][1]
    assert a.big[:2] == [("plate scale", "21.8", "mas/px"), ("north angle", "20", "°")] and float(a.big[2][1]) < 3
    assert a.facts[1][0] == "boresight RA, Dec" and a.facts[1][1] == "80.5, -69.5 °"
    assert any(f[1] == "Legendre order 3, 32 coefficients" for f in a.facts)
    assert a.big[2][0] == "max distortion" and a.vectors and a.vectors[0].x.size == 169 and a.vectors[0].extent == (0.0, 1023.0, 0.0, 1023.0)
    assert [t.title[:14] for t in a.tables] == ["x coefficients", "y coefficients"] and len(a.tables[0].cells) == 4 and len(a.tables[0].cells[0]) == 5
    n = cards["NonLinearityCalibration"][1]
    cv = n.curves[0]
    assert [s.label for s in cv.series] == ["EM gain 1", "EM gain 10", "EM gain 100"] and cv.marker_y == 1.0
    assert list(cv.series[0].x) == [1, 1000, 2000, 3000] and cv.series[0].y[0] == 0.90
    assert n.tables[0].columns == ["DN \\ EM gain", "1", "10", "100"] and n.tables[0].cells[2] == ["2000", "0.95", "1", "1.01"]
    fp = cards["FpamFsamCal"][1]
    assert [t.title for t in fp.tables] == ["FPAM → EXCAM (px/µm)", "FSAM → EXCAM (px/µm)"] and fp.tables[1].cells[0] == ["x", "0.8", "0.2"]
    m = cards["MuellerMatrix"][1]
    assert m.tables[0].cells[0] == ["I", "0.98 ± 0.01", "0 ± 0.01", "0 ± 0.01", "0 ± 0.01"] and m.big[0][1] == "0"
    t = cards["TrapCalibration"][1]
    assert t.big[0] == ("traps", "7", "found") and t.tables[0].columns == calib.TRAP_COLS and len(t.tables[0].cells) == 7
    assert t.tables[1].title == "trap densities" and t.scatters[0].c is not None and ("bad fits", "1", "BADFITCT: dipoles whose fit failed") in t.facts
    ct = cards["CoreThroughputMap"][1]
    assert ct.scatters[0].centre == (0.0, 0.0) and ct.curves[0].title == "core throughput against separation"
    assert np.all(np.diff(ct.curves[0].series[0].x) >= 0) and ("FPM centre", "512, 510", "STARLOCX/Y") in ct.facts
    nd = cards["NDFilterSweetSpotDataset"][1]
    assert nd.big[0][0] == "OD" and nd.scatters[0].clabel == "OD" and len(nd.tables[0].cells) == 9
    assert cards["NDSpectroscopy"][1].curves[0].series[1].label == "(501, 510)"
    assert cards["SpectroscopyCentroidPSF"][1].scatters[0].x.size == 5


def test_spectroscopy_curves_and_binary_tables(cal_dir):
    cards = _cards(cal_dir)
    sf = cards["SpecFluxCal"][1]
    assert sf.curves[0].ylabel.startswith("erg/") and sf.big[0] == ("wavelengths", "11", "650 to 800 nm")
    ls = cards["LineSpread"][1]
    assert ls.big == [("FWHM", "9.4 ± 0.2", "nm"), ("centre", "730 ± 0.1", "nm")] and ls.curves[0].series[0].y.size == 11
    sl = cards["SlitTransmission"][1]
    assert sl.image and sl.big == [("positions", "5", ""), ("wavelengths", "11", "")] and len(sl.curves[0].series) == 5
    f, dm = cards["DispersionModel"]
    assert f.layers == [] and f.sci is None and f.tables[0].nrows == 1 and dm.big == [("clocking angle", "-1.5 ± 0.02", "°")]
    assert dm.tables[0].cells[0] == ["coefficient", "0", "0.002", "1.00000e-06"]
    f, so = cards["SpecFilterOffset"]
    assert so.tables[0].cells == [["3F", "0", "0"], ["3A", "0.4", "-0.2"], ["3B", "0.1", "0.3"]] and so.big == [("filters", "3", "")]


def test_image_products(cal_dir):
    cards = _cards(cal_dir)
    b = cards["BadPixelMap"][1]
    assert b.image and b.big[0] == ("bad pixels", "4", "of 4096 (0.10 %)")
    names = {f[0]: f[1] for f in b.facts}
    assert names["bad_pixel"] == "4" and names["bad_pixel_unspecified"] == "1"
    d = cards["Dark"][1]
    assert d.image and d.big[0] == ("analog dark", "", "stacked from dark frames")
    facts = {f[0]: f[1] for f in d.facts}
    assert facts["exposure"] == "10" and facts["EM gain"] == "100" and facts["frames"] == "30" and "PC threshold" not in facts
    assert "median / std" in facts and d.banner() == "master dark  ·  analog dark  stacked from dark frames"
    fl = cards["FlatField"][1]
    assert fl.big[0][0] == "median" and abs(float(fl.big[0][1]) - 1.0) < 0.01
    nm = cards["DetectorNoiseMaps"][1]
    assert nm.big[0] == ("bias offset", "100.5 ± 0.7", "DN") and [f[0] for f in nm.facts[1:4]] == ["FPN median / std", "CIC median / std", "dark current median / std"]
    assert cards["DetectorNoiseMaps"][0].sci.slice_labels == ["FPN", "CIC", "dark current"]
    ctc = cards["CoreThroughputCalibration"][1]
    assert ctc.image and ctc.big[0] == ("PSF stamps", "6", "") and ctc.scatters[0].x.size == 6 and ctc.facts[1][0] == "FPAM (H, V)"


def test_science_and_unknown_products(sample_dir, tmp_path):
    from astropy.io import fits
    f = fitsio.load(os.path.join(sample_dir, "a_l2b.fits"))
    assert calib.describe(f) is None and not calib.is_calibration(f)
    p = str(tmp_path / "odd_cal.fits")
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(np.arange(6.0).reshape(2, 3), header=fits.Header({"DATATYPE": "NewThing", "DATALVL": "CAL"}))]).writeto(p)
    card = calib.describe(fitsio.load(p))
    assert card.datatype == "NewThing" and not card.image and card.tables[0].cells == [["0", "1", "2"], ["3", "4", "5"]]
    p2 = str(tmp_path / "odd_img_cal.fits")
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(np.zeros((40, 40)), header=fits.Header({"DATATYPE": "NewMap", "DATALVL": "CAL"}))]).writeto(p2)
    assert calib.describe(fitsio.load(p2)).image


def test_distortion_field_follows_corgidrp():
    """corgidrp's zero-distortion coefficients give no shift; a quadratic x term shifts as the Legendre series says."""
    order = 3
    k = (order + 1) ** 2
    zero = np.array([0] * (order + 1) + [500] + [0] * (k - order - 2) + [0, 500] + [0] * (k - 2), dtype=float)
    x, y, dx, dy = calib.distortion_field(zero, order, shape=(1025, 1025), n=5)
    assert x.size == 25 and np.allclose(dx, 0) and np.allclose(dy, 0) and x.min() == 0 and x.max() == 1024
    c = zero.copy()
    c[2 * (order + 1)] = 0.5                  # x polynomial, c[2, 0]: 0.5 * P2(x) / 500²
    x, y, dx, dy = calib.distortion_field(c, order, shape=(1025, 1025), n=5)
    xo = x - 512.0
    assert np.allclose(dx, 0.5 * 0.5 * (3 * xo ** 2 - 1) / 500.0 ** 2, atol=1e-12)      # 0.5 P2(x) / 500²
    assert np.allclose(dy, 0)
    import pytest
    with pytest.raises(ValueError):
        calib.distortion_field(zero[:-1], order)
