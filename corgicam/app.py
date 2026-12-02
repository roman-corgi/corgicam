"""Application entry point: ``corgicam [files or folders...]``."""
from __future__ import annotations

import os
import sys

from qtpy import QtGui, QtWidgets

from . import theming


ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")


def app_icon() -> QtGui.QIcon:
    """The CorGI icon in every size (corgicam/icons, built by tools/make_icons.py)."""
    icon = QtGui.QIcon()
    png_dir = os.path.join(ICON_DIR, "png")
    if os.path.isdir(png_dir):
        for name in sorted(os.listdir(png_dir)):
            if name.endswith(".png"):
                icon.addFile(os.path.join(png_dir, name))
    if icon.isNull():
        icon = QtGui.QIcon(os.path.join(ICON_DIR, "corgicam.png"))
    return icon


def make_app(argv: list[str] | None = None, theme: str | None = None, restore: bool = True) -> QtWidgets.QApplication:
    """Create (or reuse) the QApplication and apply a theme (saved theme restored unless ``theme`` is given)."""
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(list(argv if argv is not None else sys.argv))
    app.setApplicationName("corgicam")
    app.setApplicationDisplayName("corgicam")
    app.setOrganizationName(theming.SETTINGS_ORG)
    app.setWindowIcon(app_icon())      # window / taskbar icon (Windows, Linux) and the Dock icon (macOS)
    manager = theming.theme_manager()
    if theme is not None:
        manager.set_theme(theme, persist=False)
    elif restore:
        manager.restore()
    else:
        manager.set_theme(theming.DEFAULT_THEME, persist=False)
    return app


def parse_args(argv: list[str] | None = None):
    import argparse

    from . import __version__
    from .core import stretch
    ap = argparse.ArgumentParser(prog="corgicam", description="A FITS viewer for Roman Coronagraph (corgidrp) data.")
    ap.add_argument("paths", nargs="*", metavar="FITS_OR_FOLDER", help="files to open; a folder opens every FITS file in it")
    ap.add_argument("--version", action="version", version=f"corgicam {__version__}")
    ap.add_argument("--theme", metavar="NAME", help="theme for this session only (roman, console, neon, homepage, midnight, or a .toml path)")
    ap.add_argument("--recursive", "-r", action="store_true", help="walk folders recursively")
    ap.add_argument("--stretch", choices=stretch.STRETCHES, help="initial stretch")
    ap.add_argument("--limits", choices=stretch.LIMIT_MODES[:-1], help="initial display limits")
    ap.add_argument("--region", choices=stretch.LIMIT_REGIONS, help="pixels the limits are computed from (image, box, IWA/OWA)")
    ap.add_argument("--pairs", action="store_true", help="polarization pairs side by side: an L3 pol file's two beams (and a Stokes cube's planes) in panes")
    ap.add_argument("--cmap", choices=[stretch.AUTO_CMAP, *stretch.COLORMAPS, "theme"], help="initial colour map")
    ap.add_argument("--layer", choices=["sci", "err", "dq", "sum", "diff"], help="initial layer (sum / diff: the two beams of a pol file added / subtracted)")
    ap.add_argument("--frame", type=int, default=0, metavar="N", help="start on the N-th file (0-based)")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    app = make_app([], theme=args.theme)
    from .ui.viewer_window import ViewerWindow
    win = ViewerWindow()
    if args.stretch:
        win.session.display.stretch = args.stretch
    if args.limits:
        win.session.display.limit_mode = args.limits
    if args.region:
        win.session.display.limit_region = args.region
    if args.cmap:
        win.session.display.cmap = args.cmap
    win.sync_display_controls()
    if args.pairs:
        win.a_pairs.setChecked(True)
    win.show()
    if args.paths:
        win.open_paths(args.paths, recursive=args.recursive, select=args.frame)
        if args.layer:
            win.set_layer(args.layer)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
