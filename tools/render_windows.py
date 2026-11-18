"""Offscreen screenshots of the viewer per theme (docs/screenshots). Usage: python tools/render_windows.py [theme ...]"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from qtpy import QtCore  # noqa: E402

QtCore.QSettings.setDefaultFormat(QtCore.QSettings.Format.IniFormat)
QtCore.QSettings.setPath(QtCore.QSettings.Format.IniFormat, QtCore.QSettings.Scope.UserScope, tempfile.mkdtemp())
from corgicam import theming  # noqa: E402
from corgicam.app import make_app  # noqa: E402
from corgicam.ui.viewer_window import ViewerWindow  # noqa: E402

app = make_app([], restore=False)
out = os.path.join(ROOT, "docs", "screenshots")
os.makedirs(out, exist_ok=True)
themes = [a for a in sys.argv[1:] if not a.startswith("--")] or ["roman", "console", "neon", "homepage", "midnight"]
files = [a[7:] for a in sys.argv[1:] if a.startswith("--file=")]
if not files:
    # the synthetic sample set from the tests, plus corgidrp's sample L1 frame if the checkout is next door
    import conftest  # noqa: E402
    d = tempfile.mkdtemp()

    class _F:
        def mktemp(self, _n):
            import pathlib
            return pathlib.Path(d)
    sample = conftest.sample_dir.__wrapped__(_F())
    files = [sample]
    l1 = os.path.join(conftest.CORGIDRP_TEST_DATA, "example_L1_input.fits")
    if os.path.exists(l1):
        files.append(l1)

for key in themes:
    theming.theme_manager().set_theme(key, persist=False)
    w = ViewerWindow()
    w.resize(1500, 1100)
    w.show()
    app.processEvents()
    w.open_paths(files)
    w.show_frame(0)
    w.set_stretch("asinh")
    w.set_limit_mode("99.5%")
    w.set_cmap("inferno" if key != "homepage" else "grey")
    w.canvas.set_mode("box")
    w.canvas.set_box((20, 20, 44, 44))
    w._on_cursor(41, 33)
    w.a_cuts.setChecked(True)
    app.processEvents()                 # let the window show (a dock snapped in before its show event is laid out stale)
    w.addDockWidget(QtCore.Qt.DockWidgetArea.LeftDockWidgetArea, w.dock_cuts)
    w.dock_cuts.setFloating(False)
    w.a_display.setChecked(True)
    w.sec_instrument.set_open(True)
    app.processEvents()
    w.dock_header.setFloating(False)
    w.a_header.setChecked(True)
    app.processEvents()
    app.processEvents()                 # the deferred dock relayout (ViewerWindow._settle_docks)
    w.cuts.mode.setCurrentText("row cut")
    app.processEvents()
    app.processEvents()
    w.grab().save(os.path.join(out, f"{key}_viewer.png"))
    print("wrote", f"{key}_viewer.png")
    if key == "roman":
        for a in (w.a_cuts, w.a_header, w.a_display):
            a.setChecked(False)
        w.sec_instrument.set_open(False)
        w.canvas.set_box(None)
        w.tile_extensions()
        app.processEvents()
        w._on_cursor(41, 33, w.panes[1])
        app.processEvents()
        w.grab().save(os.path.join(out, "roman_panes.png"))
        print("wrote roman_panes.png")
    w.close()
