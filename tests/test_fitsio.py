import os

import numpy as np
import pytest

from corgicam.core import fitsio


def test_corgidrp_layout(sample_dir):
    f = fitsio.load(os.path.join(sample_dir, "a_l2b.fits"))
    assert [l.name for l in f.layers] == ["SCI", "ERR", "DQ"]
    assert f.sci.data.shape == (64, 64) and f.sci.data.dtype == np.float64
    assert f.err.data.shape == (64, 64), "the leading error-term axis of size 1 is squeezed"
    assert f.dq.data.dtype == np.uint16 and int(f.dq.data[6, 6]) == 160
    assert f.header["TARGET"] == "test star" and f.header["DATALVL"] == "L2b"
    assert [t for t, _h in f.headers()] == ["PRIMARY", "SCI", "ERR", "DQ"]


def test_cubes_and_labels(sample_dir):
    f = fitsio.load(os.path.join(sample_dir, "c_l4.fits"))
    assert f.sci.is_cube and f.sci.n_slices == 3
    assert f.sci.slice_axis == "KL modes" and f.sci.slice_labels == ["KL 1", "KL 4", "KL 8"]
    assert f.err.data.shape == (3, 64, 64) and f.err.slice_labels == f.sci.slice_labels
    assert f.layer("KL_THRU").kind == "other" and f.layer("KL_THRU").data.shape == (3, 2, 2)
    s = fitsio.load(os.path.join(sample_dir, "d_stokes.fits"))
    assert s.sci.slice_axis == "Stokes" and s.sci.slice_labels == ["I", "Q", "U"]
    assert s.sci.plane(2)[31, 31] < 0


def test_polarization_pairs(pol_dir, sample_dir):
    """An L3 pol cube is a pair of beams named by the prism; the pair view shows those and the Stokes planes."""
    f = fitsio.load(os.path.join(pol_dir, "p_pol0_l3.fits"))
    assert f.sci.slice_axis == "polarization" and f.sci.slice_labels == ["0°", "90°"] and f.sci.pair_count == 2
    assert f.err.slice_labels == ["0°", "90°"] and f.dq.pair_count == 2
    g = fitsio.load(os.path.join(pol_dir, "q_pol45_l3.fits"))
    assert g.sci.slice_labels == ["45°", "135°"]
    assert fitsio.load(os.path.join(sample_dir, "d_stokes.fits")).sci.pair_count == 3
    assert fitsio.load(os.path.join(sample_dir, "c_l4.fits")).sci.pair_count == 0, "KL modes are stepped, not paired"
    assert fitsio.load(os.path.join(sample_dir, "a_l2b.fits")).sci.pair_count == 0
    assert fitsio.slice_info({"DPAMNAME": "POL0"}, 3) == ("slice", ["0", "1", "2"]), "only a 2-slice cube is a pair"
    # the beams' sum and difference are 2D layers of their own, with ERR in quadrature and DQ as the union
    assert [l.name for l in f.layers] == ["SCI", "ERR", "DQ", "0°+90°", "0°\u221290°"]
    tot, dif = f.layer("sum"), f.layer("diff")
    assert tot is f.layer("0°+90°") and dif.derived == "diff" and tot.kind == "other" and not tot.is_cube
    a, b = f.sci.data
    assert np.allclose(tot.data[30:36, 30:36], (a + b)[30:36, 30:36]) and np.allclose(dif.data[30:36, 30:36], (a - b)[30:36, 30:36])
    assert np.isnan(tot.data[0, 0]) and np.isnan(dif.data[0, 63]), "NaN where either beam is blank"
    assert np.allclose(tot.companions["err"], np.hypot(f.err.data[0], f.err.data[1])) and tot.companions["dq"].shape == (64, 64)
    assert [t for t, _h in f.headers()] == ["PRIMARY", "SCI", "ERR", "DQ"], "derived layers have no HDU to browse"
    assert g.layer("diff").name == "45°\u2212135°"


def test_plain_and_broken(sample_dir):
    f = fitsio.load(os.path.join(sample_dir, "e_plain.fits"))
    assert f.sci.name == "SCI" and f.sci.hdu_index == 0 and f.sci.data.shape == (40, 50)
    assert f.headers()[0][0] == "PRIMARY" and len(f.headers()) == 1
    with pytest.raises(Exception):
        fitsio.load(os.path.join(sample_dir, "z_broken.fits"))
    files, errors = fitsio.load_many([os.path.join(sample_dir, "e_plain.fits"), os.path.join(sample_dir, "z_broken.fits")])
    assert len(files) == 1 and len(errors) == 1


def test_odd_shapes():
    assert fitsio._as_image(np.array(5.0), "sci").shape == (1, 1)
    assert fitsio._as_image(np.arange(4.0), "sci").shape == (1, 4)
    assert fitsio._as_image(np.zeros((1, 1, 3, 4, 5)), "err").shape == (3, 4, 5)
    assert fitsio._as_image(np.zeros((2, 3, 4, 5)), "sci").shape == (6, 4, 5)
    big = np.zeros((2, 2), dtype=">f8")
    assert fitsio._as_image(big, "sci").dtype.byteorder in ("=", "|")
