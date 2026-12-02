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
