"""The L4 throughput terms (KL_THRU, CT_THRU): reading them, and the strip under the image."""
import numpy as np
import pytest

from conftest import _write


def _l4(path, n_modes=3, with_ct=True, klmode0="1"):
    seps = np.array([6.0, 9.0, 12.0, 15.0])
    kl = np.zeros((n_modes + 1, seps.size, 2))
    kl[0] = seps[:, None]
    for i in range(n_modes):
        kl[i + 1, :, 0] = 0.9 - 0.1 * i + 0.01 * np.arange(seps.size)
        kl[i + 1, :, 1] = 2.3 + 0.05 * i
    extra = {"KL_THRU": kl}
    if with_ct:
        extra["CT_THRU"] = np.vstack([seps, np.full(seps.size, 0.05)])
    ext = {"DATALVL": "L4", "KLMODE0": klmode0, "KLMODE1": 4, "KLMODE2": 8, "CFAMNAME": "1F", "FPAMNAME": "HLC12_C2R1",
           "LSAMNAME": "NFOV", "PLTSCALE": 21.8, "STARLOCX": 15.0, "STARLOCY": 15.0}
    return _write(path, np.random.default_rng(0).normal(size=(n_modes, 31, 31)), {"TARGET": "t"}, ext, extra=extra)


def test_describe(tmp_path):
    from corgicam.core import fitsio, throughput
    f = fitsio.load(_l4(tmp_path / "l4.fits"))
    info = throughput.describe(f)
    assert info.kl_modes == ["KL 1", "KL 4", "KL 8"]                 # KLMODE0 written as a string still reads
    assert info.seps.tolist() == [6.0, 9.0, 12.0, 15.0] and info.klip.shape == (3, 4) and info.fwhm[1, 0] == pytest.approx(2.35)
    assert info.ct.tolist() == pytest.approx([0.05] * 4)
    titles = [c.title for c in info.curves]
    assert titles == ["KLIP throughput", "core throughput", "FWHM (px)"]
    klip = info.curves[0]
    assert klip.marker_y == 1.0 and [s.label for s in klip.series] == info.kl_modes
    assert [lab for _x, lab in klip.vlines][:1] == ["IWA"] and "λ/D" in klip.xlabel
    s = info.summary()
    assert "KL modes 1, 4, 8" in s and "core throughput 0.05" in s and "separations 6 to 15 px" in s
    assert throughput.describe(f) is info                             # cached on the file


def test_describe_without_ct_or_kl(tmp_path, sample_dir):
    import os
    from corgicam.core import fitsio, throughput
    info = throughput.describe(fitsio.load(_l4(tmp_path / "noct.fits", with_ct=False, klmode0=1)))
    assert info.ct is None and [c.title for c in info.curves] == ["KLIP throughput", "FWHM (px)"]
    assert throughput.describe(fitsio.load(os.path.join(sample_dir, "a_l2b.fits"))) is None
    bad = _write(tmp_path / "bad.fits", np.zeros((5, 5)), {}, {}, extra={"KL_THRU": np.zeros((4, 4))})
    assert throughput.describe(fitsio.load(bad)) is None              # not (N, n_seps, 2): no strip, no error


def test_card(tmp_path):
    from corgicam.core import fitsio, throughput
    info = throughput.describe(fitsio.load(_l4(tmp_path / "l4.fits")))
    card = info.card
    assert card.title == "KLIP and core throughput" and card.kind == "L4 throughput" and card.datatype == "KL_THRU · CT_THRU"
    assert [b[0] for b in card.big] == ["KL modes", "KLIP throughput", "core throughput"]
    t = card.tables[0]
    assert t.columns == ["r (px)", "r (λ/D)", "KL 1", "KL 4", "KL 8", "CT"] and len(t.cells) == 4
    assert t.cells[0][0] == "6" and t.cells[0][2] == "0.9" and t.cells[0][-1] == "0.05"
    assert card.tables[1].title.startswith("FWHM")
    hl = info.card_for(1)
    assert [c.highlight for c in hl.curves] == [1, None, 1] and all(c.highlight is None for c in card.curves)


def test_throughput_in_the_extension_dropdown(app, tmp_path, sample_dir):
    """An L4 file's drop-down offers Throughput in place of KL_THRU and CT_THRU; picking it shows the card instead of
    the image, the slice keys move the heavier KL mode, stepping files stays on it where there is one."""
    import os
    from corgicam.ui.viewer_window import ViewerWindow
    w = ViewerWindow()
    w.show()
    w.open_paths([_l4(tmp_path / "l4.fits"), _l4(tmp_path / "l4b.fits"), os.path.join(sample_dir, "a_l2b.fits")])
    app.processEvents()
    pane = w.pane
    items = [pane.layer_combo.itemText(i) for i in range(pane.layer_combo.count())]
    assert items[-1] == "Throughput" and "KL_THRU" not in items and "CT_THRU" not in items and items[0] == "SCI"
    assert pane.canvas.isVisible() and not pane.card_view.isVisible()          # the image first
    w.set_slice(1)
    pane.layer_combo.setCurrentText("Throughput")                              # as the user picks it
    app.processEvents()
    assert pane.shows_throughput() and pane.card_view.isVisible() and not pane.canvas.isVisible()
    assert pane.card.title == "KLIP and core throughput" and pane.layer_combo.currentText() == "Throughput"
    assert [c.highlight for c in pane.card.curves] == [1, None, 1] and pane.caption.fullText().endswith("KL 4")
    texts = pane.card_view.texts()
    assert any("KLIP and core throughput" in t for t in texts) and any("L4 throughput" in t for t in texts)
    for plot in pane.card_view.plots:
        plot.grab()
    w.step_slice(+1)
    app.processEvents()
    assert pane.shows_throughput() and [c.highlight for c in pane.card.curves] == [2, None, 2]
    # the next L4 file: still Throughput; a file without: its image
    w.step_frame(+1)
    app.processEvents()
    assert pane.shows_throughput() and pane.frame.name == "l4b.fits"
    w.step_frame(+1)
    app.processEvents()
    assert not pane.shows_throughput() and pane.canvas.isVisible() and pane.canvas.plane is not None
    assert "Throughput" not in [pane.layer_combo.itemText(i) for i in range(pane.layer_combo.count())]
    # back to SCI from the drop-down
    w.show_frame(0)
    w.set_layer("Throughput")
    assert pane.shows_throughput()
    pane.layer_combo.setCurrentText("SCI")
    app.processEvents()
    assert not pane.shows_throughput() and pane.canvas.isVisible() and pane.layer == "SCI"
    w.close()
