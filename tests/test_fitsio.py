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
