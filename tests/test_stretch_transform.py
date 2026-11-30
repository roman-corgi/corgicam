import numpy as np
import pytest

from corgicam.core import stretch as st
from corgicam.core.transform import ViewTransform, zoom_label


def test_limits_modes():
    rng = np.random.default_rng(0)
    a = rng.normal(0, 1, (100, 100))
    a[0, 0] = np.nan
    a[0, 1] = 1e6
    lo, hi = st.limits(a, "minmax")
    assert lo < -3 and hi == 1e6
    lo, hi = st.limits(a, "zscale")
    assert -6 < lo < -1 and 1 < hi < 6
    lo, hi = st.limits(a, "99%")
    assert st.LIMIT_MODES[2:4] == ("99.99%", "99.9%")
    l1, h1 = st.limits(a, "99.9%")
    l2, h2 = st.limits(a, "99.99%")
    assert l2 <= l1 <= lo and hi <= h1 <= h2                      # tighter percentiles cut less
    assert -3.5 < lo < -2 and 2 < hi < 3.5
    assert st.limits(a, "user", (1.0, 2.0)) == (1.0, 2.0)
    assert st.limits(a, "user", (None, 2.0))[1] == 2.0
    with pytest.raises(ValueError):
        st.limits(a, "bogus")
    assert st.limits(np.zeros((3, 3)), "zscale") == (0.0, 1.0)


def test_stretches_and_inverse():
    x = np.linspace(0, 1, 11)
    for kind in st.STRETCHES:
        y = st.stretch(x, kind)
        assert y.min() >= 0 and y.max() <= 1.0 + 1e-9
        assert y[0] <= y[-1]
        if kind != "histeq":
            assert np.allclose(st.inverse_stretch(y, kind), x, atol=1e-9)
    n = st.normalise(np.array([[np.nan, 0.0, 5.0, 10.0, 20.0]]), 0.0, 10.0, "linear")
    assert np.allclose(n, [[0, 0, 0.5, 1, 1]])
    cb = st.contrast_bias(np.array([0.5]), 2.0, 0.5)
    assert cb[0] == 0.5
    assert st.contrast_bias(np.array([0.25]), 2.0, 0.5)[0] == 0.0


def test_roman2_is_default_and_uniform():
    from corgicam.core.session import DisplaySettings
    assert DisplaySettings().cmap == "auto" and st.COLORMAPS[:2] == ("roman2", "roman4")
    t = st.lut("roman2").astype(float) / 255
    # perceptually uniform: OKLab lightness within 4 % of a straight line from black to white (the 8-bit floor near black costs 3 %)
    lin = np.where(t <= 0.04045, t / 12.92, ((t + 0.055) / 1.055) ** 2.4)
    lms = lin @ np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]]).T
    L = np.cbrt(lms) @ np.array([0.2104542553, 0.7936177850, -0.0040720468])
    x = np.linspace(0, 1, 256)
    assert np.abs(L - x).max() < 0.04 and tuple(st.lut("roman2")[0]) == (0, 0, 0) and tuple(st.lut("roman2")[-1]) == (255, 255, 255)
    r, g, b = st.lut("roman2")[77]
    assert r > g and b > r                       # purple shadows: red above green, blue above both


def test_roman4_is_red_with_purple_shadows():
    t = st.lut("roman4").astype(float) / 255
    lin = np.where(t <= 0.04045, t / 12.92, ((t + 0.055) / 1.055) ** 2.4)
    lms = lin @ np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]]).T
    L = np.cbrt(lms) @ np.array([0.2104542553, 0.7936177850, -0.0040720468])
    assert np.abs(L - np.linspace(0, 1, 256)).max() < 0.13 and (np.diff(L) >= -1e-6).all()   # bent to hold the red, but monotonic
    r, g, b = st.lut("roman4")[70]
    assert b > g and r > 40 and b > 40           # purple shadows: blue well above green, red present
    r, g, b = st.lut("roman4")[128]
    assert r > 170 and g < 30 and b < 90         # a deep red core at mid lightness
    r, g, b = st.lut("roman4")[224]
    assert r > 240 and g < 170 and b < 120 and g > b   # still red (vermilion, not pink) at 7/8 of the scale
    assert tuple(st.lut("roman4")[0]) == (0, 0, 0) and tuple(st.lut("roman4")[-1]) == (255, 255, 255)


def test_roman_map_is_monotonic():
    t = st.lut("roman")
    assert tuple(t[0]) == (0, 0, 0) and tuple(t[-1]) == (255, 255, 255)
    assert tuple(t[51]) == (0, 39, 107) and tuple(t[199]) == (112, 203, 255)      # navy at 0.2, light blue at 0.78
    luma = 0.299 * t[:, 0] + 0.587 * t[:, 1] + 0.114 * t[:, 2]
    assert (np.diff(luma) >= 0).all()


def test_luts():
    for name in st.COLORMAPS:
        t = st.lut(name)
        assert t.shape == (256, 3) and t.dtype == np.uint8
    assert (st.lut("grey", invert=True)[0] == 255).all()
    rgb = st.colourise(np.array([[0.0, 1.0]]), st.lut("grey"))
    assert rgb.shape == (1, 2, 3) and rgb[0, 0, 0] == 0 and rgb[0, 1, 0] == 255


def test_transform_round_trip():
    t = ViewTransform()
    t.set_viewport(800, 600)
    t.set_image((1200, 2200))
    assert t.cx == 1099.5 and t.cy == 599.5
    assert t.image_to_screen(t.cx, t.cy) == (400.0, 300.0)
    for rot in (0, 90, 180, 270):
        for fx in (False, True):
            for fy in (False, True):
                t.set_rotation(rot)
                t.flip_x, t.flip_y = fx, fy
                sx, sy = t.image_to_screen(123.0, 45.0)
                x, y = t.screen_to_image(sx, sy)
                assert abs(x - 123) < 1e-9 and abs(y - 45) < 1e-9
    t.set_rotation(0)
    t.flip_x = t.flip_y = False
    # y up: a larger y is higher on screen (smaller sy)
    assert t.image_to_screen(0, 10)[1] < t.image_to_screen(0, 0)[1]
    # zoom around a point keeps that point fixed
    ix, iy = t.screen_to_image(100, 100)
    t.zoom_at(100, 100, 3.0)
    jx, jy = t.screen_to_image(100, 100)
    assert abs(ix - jx) < 1e-9 and abs(iy - jy) < 1e-9
    t.pan_screen(50, 0)
    assert abs(t.screen_to_image(150, 100)[0] - jx) < 1e-9
    assert t.screen_to_pixel(-10000, 0) is None
    t.fit()
    x0, y0, x1, y1 = t.visible_image_rect()
    assert x0 <= 0 and y0 <= 0 and x1 >= 2199 and y1 >= 1199
    t.zoom_step(+1)
    assert t.zoom == 0.5
    t.zoom_step(-1)
    assert t.zoom == 0.25
    assert zoom_label(2.0) == "2x" and zoom_label(0.25) == "1/4"


def test_transform_any_angle():
    from corgicam.core.transform import ViewTransform
    t = ViewTransform(width=400, height=300)
    t.set_image((100, 200))
    t.set_rotation(30)
    assert t.rotation == 30.0
    w, h = t.rotated_extent(200, 100)
    assert abs(w - (200 * np.cos(np.radians(30)) + 100 * np.sin(np.radians(30)))) < 1e-9 and h > 100
    t.fit()
    x0, y0 = t.screen_rect_of_image()[:2]
    assert x0 >= -1 and y0 >= -1                                   # the rotated image fits the viewport
    for x, y in ((0, 0), (37.2, 81.9), (199, 99)):
        sx, sy = t.image_to_screen(x, y)
        bx, by = t.screen_to_image(sx, sy)
        assert abs(bx - x) < 1e-9 and abs(by - y) < 1e-9
    t.rotate(90)
    assert t.rotation == 120.0
    t.set_rotation(-30)
    assert t.rotation == 330.0
    t.rotate(0.1 - 330)
    assert abs(t.rotation - 0.1) < 1e-9


def test_limit_regions():
    from corgicam.core import stats, stretch
    from corgicam.core.session import DisplaySettings, Frame
    import tempfile, os
    from astropy.io import fits
    yy, xx = np.mgrid[:60, :80]
    r = np.hypot(xx - 40, yy - 30)
    img = (r * 10).astype(float)                                   # value = 10 r: limits reveal which pixels were used
    img[5, 5] = -1000.0                                            # an outlier far from everything
    m = stats.annulus_mask(img.shape, 40, 30, 3, 9)
    assert m.sum() > 0 and np.all((r[m] >= 3) & (r[m] <= 9)) and not m[30, 40]
    mb = stats.annulus_mask(img.shape, 40, 30, 3, 9, bowtie=65.0)
    assert mb.sum() < m.sum() and mb[30, 47] and not mb[37, 40]    # wedges about x: (47, 30) is in, (40, 37) is out
    mr = stats.annulus_mask(img.shape, 40, 30, 3, 9, bowtie=65.0, rotated=True)
    assert mr[37, 40] and not mr[30, 47]
    assert stats.region_values(img, None) is img
    sub = stats.region_values(img, ("box", 38, 28, 42, 32))
    assert sub.shape == (5, 5) and sub.max() == pytest.approx(10 * np.hypot(2, 2))
    assert stats.region_values(img, ("box", 500, 500, 600, 600)) is img          # nothing inside: the whole plane
    vals = stats.region_values(img, ("annulus", 40, 30, 3, 9, None, False))
    assert vals.ndim == 1 and vals.min() >= 30 and vals.max() <= 90
    assert stretch.limits(vals, "minmax") == (pytest.approx(vals.min()), pytest.approx(vals.max()))
    with pytest.raises(ValueError):
        stats.region_values(img, ("blob",))
    d = tempfile.mkdtemp()
    path = os.path.join(d, "r.fits")
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(img.astype(np.float32), name="SCI")]).writeto(path)
    fr = Frame(path)
    fr.load()
    disp = DisplaySettings(limit_mode="minmax")
    lo, hi = fr.limits_at(None, 0, disp)
    assert lo == -1000.0
    lo_b, hi_b = fr.limits_at(None, 0, disp, ("box", 38, 28, 42, 32))
    assert lo_b == 0.0 and hi_b == pytest.approx(10 * np.hypot(2, 2))
    lo_a, hi_a = fr.limits_at(None, 0, disp, ("annulus", 40, 30, 3, 9, None, False))
    assert 29 < lo_a < 31 and 89 < hi_a < 91
    assert fr.limits_at(None, 0, disp, ("box", 38, 28, 42, 32)) == (lo_b, hi_b)                 # cached per region
    user = DisplaySettings(limit_mode="user", user_lo=1.0, user_hi=2.0)
    assert fr.limits_at(None, 0, user, ("box", 38, 28, 42, 32)) == (1.0, 2.0)                   # typed limits ignore the region
