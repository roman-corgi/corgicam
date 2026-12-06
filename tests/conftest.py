import os
import sys
import tempfile

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

CORGIDRP_TEST_DATA = os.path.join(os.path.dirname(ROOT), "corgidrp", "tests", "test_data")


def _write(path, data, pri=None, ext=None, err=None, dq=None, extra=None):
    """A corgidrp-style file: empty primary, image in ext 1, ERR with a leading axis, DQ."""
    from astropy.io import fits
    pri_h = fits.Header(pri or {})
    ext_h = fits.Header(ext or {})
    hdus = [fits.PrimaryHDU(header=pri_h), fits.ImageHDU(data=data, header=ext_h)]
    if err is not None:
        hdus.append(fits.ImageHDU(data=err, name="ERR"))
    if dq is not None:
        hdus.append(fits.ImageHDU(data=dq, name="DQ"))
    for name, arr in (extra or {}).items():
        hdus.append(fits.ImageHDU(data=arr, name=name))
    fits.HDUList(hdus).writeto(path, overwrite=True)
    return str(path)


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory):
    """A folder of small synthetic corgidrp-like files (plus one plain FITS and one broken file)."""
    d = tmp_path_factory.mktemp("fits")
    rng = np.random.default_rng(1)
    yy, xx = np.mgrid[0:64, 0:64]
    star = 100.0 * np.exp(-((xx - 31.0) ** 2 + (yy - 33.0) ** 2) / 8.0)
    img = star + rng.normal(0, 1.0, (64, 64))
    dq = np.zeros((64, 64), dtype=np.uint16)
    dq[5, 5] = 4
    dq[6, 6] = 128 | 32
    ext = {"DATALVL": "L2b", "BUNIT": "photoelectron", "CFAMNAME": "1F", "LSAMNAME": "NFOV", "FPAMNAME": "HLC12_C2R1",
           "DPAMNAME": "IMAGING", "EXPTIME": 10.0, "STARLOCX": 31.0, "STARLOCY": 33.0, "PLTSCALE": 21.8, "EMGAIN_C": 1.0}
    pri = {"TARGET": "test star", "VISTYPE": "CGIVST_TDD_OBS", "ROLL": 12.0}
    ext_h = dict(ext)
    _write(d / "a_l2b.fits", img, pri, ext_h, err=np.ones((1, 64, 64)) * 0.5, dq=dq)
    _write(d / "b_l2b.fits", img * 2, pri, ext_h, err=np.ones((1, 64, 64)), dq=dq)
    cube = np.stack([img, img / 2, img / 4])
    cube_ext = dict(ext, DATALVL="L4", KLMODE0=1, KLMODE1=4, KLMODE2=8, CTYPE3="KLMODES", CRPIX1=32.0, CRPIX2=34.0)
    _write(d / "c_l4.fits", cube, pri, cube_ext, err=np.ones((1, 3, 64, 64)), dq=np.zeros((3, 64, 64), dtype=np.uint16),
           extra={"KL_THRU": np.ones((3, 2, 2))})
    stokes_ext = dict(ext, DATALVL="L4", CTYPE3="STOKES")
    _write(d / "d_stokes.fits", np.stack([img, img * 0.1, img * -0.05]), pri, stokes_ext, err=np.ones((1, 3, 64, 64)))
    from astropy.io import fits
    fits.PrimaryHDU(data=rng.normal(0, 1, (40, 50)).astype(np.float32)).writeto(d / "e_plain.fits", overwrite=True)
    l1 = np.zeros((1200, 2200), dtype=np.uint16) + 3000
    l1[13:1037, 1088:2112] += 500
    _write(d / "f_l1.fits", l1, {"VISTYPE": "CGIVST_TDD_OBS"}, {"DATALVL": "L1", "EXPTIME": 0.6, "CFAMNAME": "1F"})
    (d / "z_broken.fits").write_bytes(b"not a fits file at all")
    (d / "notes.txt").write_text("ignored")
    return str(d)


@pytest.fixture(scope="session")
def pol_dir(tmp_path_factory):
    """Two L3 polarimetry frames as corgidrp's split_image_by_polarization_state writes them: a 2-slice cube per
    Wollaston prism (POL0: 0°/90°, POL45: 45°/135°), no CTYPE3, the other beam's half NaN."""
    d = tmp_path_factory.mktemp("pol")
    rng = np.random.default_rng(2)
    yy, xx = np.mgrid[0:64, 0:64]
    star = 100.0 * np.exp(-((xx - 31.0) ** 2 + (yy - 33.0) ** 2) / 8.0)
    pri = {"TARGET": "pol star", "VISTYPE": "CGIVST_TDD_OBS"}
    for name, prism in (("p_pol0_l3.fits", "POL0"), ("q_pol45_l3.fits", "POL45")):
        beams = np.stack([star + rng.normal(0, 1.0, (64, 64)), 0.6 * star + rng.normal(0, 1.0, (64, 64))])
        beams[0, :, 40:] = np.nan
        beams[1, :, :24] = np.nan
        ext = {"DATALVL": "L3", "BUNIT": "photoelectron", "CFAMNAME": "1F", "LSAMNAME": "NFOV", "FPAMNAME": "HLC12_C2R1",
               "DPAMNAME": prism, "EXPTIME": 10.0, "STARLOCX": 31.0, "STARLOCY": 33.0, "PLTSCALE": 21.8, "EMGAIN_C": 1.0}
        _write(d / name, beams, pri, ext, err=np.ones((1, 2, 64, 64)) * 0.5, dq=np.zeros((2, 64, 64), dtype=np.uint16))
    return str(d)


@pytest.fixture(scope="session")
def app():
    from qtpy import QtCore
    QtCore.QSettings.setDefaultFormat(QtCore.QSettings.Format.IniFormat)
    QtCore.QSettings.setPath(QtCore.QSettings.Format.IniFormat, QtCore.QSettings.Scope.UserScope, tempfile.mkdtemp())
    from corgicam.app import make_app
    return make_app([], restore=False)


@pytest.fixture(scope="session", autouse=True)
def _close_qt_windows_at_exit():
    yield
    try:
        from qtpy import QtWidgets
    except ImportError:  # pragma: no cover
        return
    qapp = QtWidgets.QApplication.instance()
    if qapp is None:
        return
    for w in qapp.topLevelWidgets():
        w.close()
        w.deleteLater()
    qapp.processEvents()
    qapp.processEvents()


@pytest.fixture(scope="session")
def cal_dir(tmp_path_factory):
    """One small file per corgidrp calibration product, laid out as corgidrp/data.py writes them (DATATYPE in the
    extension header, DATALVL CAL, the extra HDUs each class adds)."""
    from astropy.io import fits
    from astropy.table import Table
    d = tmp_path_factory.mktemp("cal")
    rng = np.random.default_rng(3)
    common = {"DATALVL": "CAL", "DRPVERSN": "3.1", "DRPNFILE": 10, "FTIMEUTC": "2026-01-02T03:04:05"}

    def ext(dtype, **kw):
        h = dict(common)
        h["DATATYPE"] = dtype
        h.update(kw)
        return h

    # scalars
    ptc = np.stack([np.linspace(100, 5000, 20), np.linspace(100, 5000, 20) / 8.7 + 25.0])
    _write(d / "a_krn_cal.fits", np.array([8.7]), {}, ext("KGain", BUNIT="detected EM electron/DN", RN=130.5, RN_ERR=2.5),
           err=np.array([0.3]), extra={"PTC": ptc})
    _write(d / "b_abf_cal.fits", np.array([1.2e-12]), {}, ext("FluxcalFactor", BUNIT="erg/(s * cm^2 * AA)/(photoelectron/s)",
                                                          CFAMNAME="1F", FPAMNAME="ND225"), err=np.array([3e-14]))
    # header-only
    _write(d / "DetectorParams_60000.fits", np.zeros((1, 1)), {}, ext("DetectorParams", KGAINPAR=8.7, FWC_PP_E=90000., FWC_EM_E=100000.,
                                                                       ROWREADT=223.5e-6, NEMGAIN=604, READ_N=165, MJDSRT=60000.5),
           err=np.zeros((1, 1)), dq=np.zeros((1, 1)))
    # vectors and small matrices
    # distortion: corgidrp's no-distortion coefficients (c_x[1,0] = c_y[0,1] = 500) plus small quadratic/cubic terms
    cx, cy = np.zeros((4, 4)), np.zeros((4, 4))
    cx[1, 0] = cy[0, 1] = 500.0
    cx[2, 0], cx[0, 2], cy[2, 0], cy[1, 1], cy[0, 3] = 0.8, -0.3, 0.5, 0.2, -0.4
    astrom = np.concatenate([[80.5, -69.5, 21.8, 20.0, 1e-7, -2e-7], cx.ravel(), cy.ravel(), [3.0]])
    _write(d / "c_ast_cal.fits", astrom, {}, ext("AstrometricCalibration"), err=np.zeros((1, astrom.size)), dq=np.zeros(astrom.size))
    nonlin = np.full((5, 4), np.nan)
    nonlin[0, 1:] = [1, 10, 100]
    nonlin[1:, 0] = [1, 1000, 2000, 3000]
    nonlin[1:, 1:] = [[0.90, 0.95, 0.99], [0.91, 0.96, 0.99], [0.95, 1.0, 1.01], [1.0, 1.001, 1.011]]
    _write(d / "d_nln_cal.fits", nonlin, {}, ext("NonLinearityCalibration"))
    _write(d / "FpamFsamCal_1.fits", np.array([[[0.9, 0.1], [-0.1, 0.9]], [[0.8, 0.2], [-0.2, 0.8]]]), {}, ext("FpamFsamCal"))
    _write(d / "e_mmx_cal.fits", np.eye(4) * 0.98, {}, ext("MuellerMatrix", FPAMNAME="HLC12_C2R1", CFAMNAME="1F"), err=np.full((1, 4, 4), 0.01))
    # tables of rows
    traps = np.column_stack([rng.integers(0, 1024, 7), rng.integers(0, 1024, 7), rng.integers(1, 4, 7), np.arange(7),
                             rng.uniform(1e-5, 1e-3, 7), rng.uniform(0, 10, 7), rng.uniform(0.2, 0.5, 7), rng.uniform(1e-20, 1e-18, 7),
                             rng.uniform(0.8, 1.0, 7), rng.uniform(1e-4, 1e-2, 7)])
    _write(d / "f_tpu_cal.fits", traps, {}, ext("TrapCalibration", BADFITCT=1, PRSBELCT=20), err=np.zeros((1, 7, 10)),
           dq=np.zeros((7, 10)), extra={"TRAP_DENSITIES": np.array([[1e-3, 0.3, 1e-19], [2e-3, 0.4, 2e-19]])})
    ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    rr = np.repeat([6.0, 9.0, 12.0], 8)
    ctm = np.stack([rr * np.cos(ang), rr * np.sin(ang), 0.3 + 0.03 * rr])
    _write(d / "g_ctm_cal.fits", ctm, {}, ext("CoreThroughputMap", DATALVL="L3", STARLOCX=512.0, STARLOCY=510.0))
    psfs = rng.normal(0, 1, (6, 15, 15)) + 50.0
    hd = ext("CoreThroughputCalibration")
    ct_hdus = [fits.PrimaryHDU(), fits.ImageHDU(psfs, header=fits.Header(hd), name="PSFCUBE"), fits.ImageHDU(np.ones((1, 6, 15, 15)), name="ERR"),
               fits.ImageHDU(np.zeros((6, 15, 15), dtype=np.uint16), name="DQ"),
               fits.ImageHDU(np.stack([np.linspace(500, 530, 6), np.linspace(500, 505, 6), np.linspace(0.2, 0.5, 6)]), name="CTEXCAM"),
               fits.ImageHDU(np.array([1000.0, 2000.0]), name="CTFPAM"), fits.ImageHDU(np.array([1500.0, 2500.0]), name="CTFSAM")]
    fits.HDUList(ct_hdus).writeto(d / "h_ctp_cal.fits", overwrite=True)
    nd = np.column_stack([rng.uniform(2.2, 2.3, 9), np.tile([500, 512, 524], 3), np.repeat([500, 512, 524], 3)])
    _write(d / "i_ndf_cal.fits", nd, {}, ext("NDFilterSweetSpotDataset", FPAMNAME="ND225"))
    wl = np.linspace(650, 800, 11)
    nds = np.stack([np.stack([wl, 2.2 + 0.01 * i + 0.0005 * (wl - 700), np.full(11, 500.0 + i), np.full(11, 510.0)], axis=1) for i in range(3)])
    _write(d / "j_nds_cal.fits", nds, {}, ext("NDSpectroscopy"), err=np.zeros((1,) + nds.shape))
    # spectroscopy curves
    _write(d / "k_sfl_cal.fits", np.stack([wl, 1e-12 * (1 + 0.1 * np.sin(wl / 30))]), {},
           ext("SpecFluxCal", BUNIT="erg/(s * cm^2 * AA)/(photoelectron/s/bin)", CFAMNAME="3", FPAMNAME="SPC-SPEC"), err=np.zeros((1, 2, 11)))
    lsf = np.exp(-0.5 * ((wl - 730.0) / 4.0) ** 2)
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(np.stack([wl, lsf]), header=fits.Header(ext("LineSpread")), name="FLUX_PROF"),
                  fits.ImageHDU(np.array([1.0, 730.0, 9.4, 0.02, 0.1, 0.2]), name="GAUSS_PAR")]).writeto(d / "l_lsf_cal.fits", overwrite=True)
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(rng.uniform(0.5, 1.0, (5, 11)), header=fits.Header(ext("SlitTransmission", FSAMNAME="R1C2SLIT"))),
                  fits.ImageHDU(np.linspace(-2, 2, 5), name="XOFF"), fits.ImageHDU(np.zeros(5), name="YOFF")]).writeto(d / "m_slt_cal.fits", overwrite=True)
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(np.column_stack([np.linspace(500, 520, 5), np.linspace(510, 512, 5)]),
                                                   header=fits.Header(ext("SpectroscopyCentroidPSF")), name="CENTROIDS")]).writeto(d / "n_scp_cal.fits", overwrite=True)
    # binary tables
    disp = Table({"clocking_angle": [-1.5], "clocking_angle_uncertainty": [0.02], "pos_vs_wavlen_polycoeff": [[0.0, 2e-3, 1e-6]],
                  "pos_vs_wavlen_cov": [np.eye(3).ravel()], "wavlen_vs_pos_polycoeff": [[730.0, 480.0, -2.0]], "wavlen_vs_pos_cov": [np.eye(3).ravel()]})
    th = fits.BinTableHDU(disp)
    th.header.update(ext("DispersionModel"))
    fits.HDUList([fits.PrimaryHDU(), th]).writeto(d / "o_dpm_cal.fits", overwrite=True)
    off = Table({"3F": [0.0, 0.0], "3A": [0.4, -0.2], "3B": [0.1, 0.3]})
    oh = fits.BinTableHDU(off)
    oh.header.update(ext("SpecFilterOffset"))
    fits.HDUList([fits.PrimaryHDU(), oh]).writeto(d / "SpecFilterOffset_1.fits", overwrite=True)
    # image products
    bpm = np.zeros((64, 64), dtype=np.uint16)
    bpm[10:13, 20] = 4
    bpm[40, 40] = 4 | 1
    _write(d / "p_bpm_cal.fits", bpm, {}, ext("BadPixelMap"), err=np.zeros((1, 64, 64)), dq=np.zeros((64, 64), dtype=np.uint16))
    _write(d / "q_drk_cal.fits", rng.normal(0.5, 0.1, (64, 64)), {}, ext("Dark", BUNIT="detected electron", EXPTIME=10.0, EMGAIN_C=100.0,
                                                                        PC_STAT="analog master dark", NUM_FR=30, IS_SYNTH=0, PCTHRESH=-999),
           err=np.full((1, 64, 64), 0.02), dq=np.zeros((64, 64), dtype=np.uint16))
    _write(d / "r_flt_cal.fits", rng.normal(1.0, 0.01, (64, 64)), {}, ext("FlatField", BUNIT=""), err=np.zeros((1, 64, 64)), dq=np.zeros((64, 64), dtype=np.uint16))
    _write(d / "s_dnm_cal.fits", np.stack([rng.normal(0, 1, (64, 64)), np.full((64, 64), 0.02), np.full((64, 64), 1e-3)]), {},
           ext("DetectorNoiseMaps", BUNIT="detected electron", B_O=100.5, B_O_ERR=0.7, B_O_UNIT="DN", FPN_IMM=0.01, CIC_IMM=0.02, DC_IMM=1e-3),
           err=np.zeros((1, 3, 64, 64)), dq=np.zeros((3, 64, 64), dtype=np.uint16))
    return str(d)
