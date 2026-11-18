"""ViewerWindow: menus, toolbar, the canvas with its readout strip and colour bar, the side panels, wired to a Session.

Layout (DS9's arrangement in the sibling GUIs' style)::

    [Panner] [Magnifier] [ Info: file name on the bar, readout strip ]
    [ canvas                                 [10.8×  − + Fit 1:1] ]   (zoom readout and buttons float on the image)
    [ lo | colour bar  ▴ display  | hi                             ]   (the display popover opens above the tab, over the image)
    ▸ Instrument configuration       (folded by default)

The header browser, the file list and cuts + statistics are dock windows: they open floating next to the
main window and snap to its left or right edge when dragged there (Panels menu, H / L / T; not Ctrl+H, which
macOS takes to hide the app).
"""
from __future__ import annotations

import json
import os

from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import cgi, dqstyle
from ..core import stretch as st
from ..core.session import Session
from .base import ThemedWindow
from .canvas import ImageCanvas
from .dq_dialog import DQOverlayDialog
from .header_view import HeaderPanel
from .instrument_panel import InstrumentPanel
from .panels import ColorBar, CutsPanel, FrameList, Magnifier, Panner, ReadoutStrip, StatsPanel
from .widgets.collapsible import CollapsibleSection
from .widgets.docks import DockSnapper, DockTitleBar
from .widgets.popover import Popover
from .widgets.themed import Panel, SectionLabel, section

MAX_RECENT = 12
HELP_TEXT = """<h3>Mouse</h3>
<table>
<tr><td><b>left drag</b></td><td>pan (pan mode) / draw a statistics box (box mode)</td></tr>
<tr><td><b>middle drag</b></td><td>pan</td></tr>
<tr><td><b>right drag</b></td><td>contrast (up/down) and bias (left/right), as in DS9</td></tr>
<tr><td><b>wheel</b></td><td>zoom about the cursor</td></tr>
<tr><td><b>double click</b></td><td>centre on the point</td></tr>
<tr><td><b>click (pan mode)</b></td><td>move a frozen cut to the point</td></tr>
<tr><td><b>panner</b></td><td>click or drag to recentre</td></tr>
</table>
<h3>Keys (image has focus)</h3>
<table>
<tr><td><b>+ / -</b></td><td>zoom in / out</td></tr>
<tr><td><b>0</b> / <b>1</b></td><td>fit / 1:1 (the zoom, rotation and flips show in the image's top-right corner)</td></tr>
<tr><td><b>arrows</b></td><td>pan (shift: fine)</td></tr>
<tr><td><b>space, PgDn, ]</b> / <b>backspace, PgUp, [</b></td><td>next / previous file</td></tr>
<tr><td><b>. / ,</b></td><td>next / previous slice of a cube (the toolbar's slice slider shows where you are)</td></tr>
<tr><td><b>R</b></td><td>set the Δx, Δy reference at the cursor (Overlay menu: back to the star)</td></tr>
<tr><td><b>C</b> / <b>D</b> / <b>I</b> / <b>S</b></td><td>crosshair / DQ overlay / invert colours / display controls over the image</td></tr>
<tr><td><b>H</b> / <b>L</b></td><td>header window / files window (drag one to an edge of the viewer to snap it in)</td></tr>
<tr><td><b>Esc</b></td><td>clear the statistics box</td></tr>
<tr><td><b>Delete</b> (file list)</td><td>remove selected files from the list</td></tr>
</table>
<p>Coordinates are 0-based (numpy <code>arr[y, x]</code>, corgidrp's STARLOCX/Y convention); toggle FITS 1-based under Overlay.</p>
"""


class ViewerWindow(ThemedWindow):
    def __init__(self, parent=None, session: Session | None = None):
        super().__init__(parent, title="corgicam")
        self.setObjectName("ViewerWindow")
        self.session = session or Session()
        self._last_cursor: tuple[int, int] = (-1, -1)
        self._blink = QtCore.QTimer(self)
        self._blink.setInterval(500)
        self._blink.timeout.connect(lambda: self.step_frame(+1))
        self._build_central()
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self.setAcceptDrops(True)
        # no dock animation: a drop then docks synchronously, which DockSnapper relies on
        self.setDockOptions(self.dockOptions() & ~QtWidgets.QMainWindow.DockOption.AnimatedDocks)
        self.statusBar().showMessage("Open FITS files or folders (File menu, or drop them here)")
        self.resize(1360, 860)
        self._restore_state()
        self.sync_display_controls()

    # ------------------------------------------------------------------ build
    def _build_central(self) -> None:
        theme = theming.current_theme()
        gap = theme.density.gap
        central = QtWidgets.QWidget()
        central.setObjectName("central")
        outer = QtWidgets.QVBoxLayout(central)
        outer.setContentsMargins(gap, gap, gap, gap)
        outer.setSpacing(gap)
        self.setCentralWidget(central)

        # --- top row: panner, magnifier, readout strip (DS9's info panel)
        self.canvas = ImageCanvas()
        self.panner = Panner(self.canvas)
        self.panner.recentre.connect(self.canvas.centre_on)
        self.magnifier = Magnifier(self.canvas)
        self.readout = ReadoutStrip()
        top = QtWidgets.QHBoxLayout()
        top.setSpacing(gap)
        self.sec_panner = section("Panner", self._panel(self.panner))
        self.sec_magnifier = section("Magnifier", self._panel(self.magnifier))
        for w in (self.sec_panner, self.sec_magnifier):
            w.setFixedWidth(self.TOP_W)
            top.addWidget(w)
        rs = self._info_section()
        top.addWidget(rs, 1)
        self.readout.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Expanding)
        for w in (self.sec_panner, self.sec_magnifier, rs):
            w.setFixedHeight(self.TOP_H)
        outer.addLayout(top)

        # --- canvas and the colour bar with its limits
        frame = QtWidgets.QFrame()
        frame.setProperty("role", "canvas_frame")
        fl = QtWidgets.QVBoxLayout(frame)
        fl.setContentsMargins(1, 1, 1, 1)
        fl.addWidget(self.canvas)
        outer.addWidget(frame, 1)
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        self.lo_edit = QtWidgets.QLineEdit()
        self.hi_edit = QtWidgets.QLineEdit()
        for w in (self.lo_edit, self.hi_edit):
            w.setFixedWidth(100)
            w.setProperty("role", "data")
            w.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            w.editingFinished.connect(self._on_limits_edited)
        self.colorbar = ColorBar(self.canvas)
        bar.addWidget(self.lo_edit)
        bar.addWidget(self.colorbar, 1)
        bar.addWidget(self.hi_edit)
        outer.addLayout(bar)
        self._build_display_popover(central)

        # --- dock windows: header browser and file list (floating by default, snap to the edges)
        self.header_panel = HeaderPanel()
        self.dock_header = self._dock("Header", self.header_panel, "dockHeader", QtCore.QSize(560, 640))
        self.frame_list = FrameList()
        self.frame_list.selected.connect(self.show_frame)
        self.frame_list.remove_requested.connect(self.remove_frames)
        self.frame_list.open_folder_requested.connect(self.open_folder_dialog)
        self.frame_list.add_files_requested.connect(self.open_dialog)
        self.dq_dialog: DQOverlayDialog | None = None
        self.dock_files = self._dock("Files", self.frame_list, "dockFiles", QtCore.QSize(460, 520))

        # cuts + statistics: a third dock window, the plot above the statistics (tall, like the header)
        self.cuts = CutsPanel()
        self.stats_panel = StatsPanel()
        cuts_body = QtWidgets.QWidget()
        cl = QtWidgets.QVBoxLayout(cuts_body)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)
        cl.addWidget(self.cuts, 1)
        rule = QtWidgets.QFrame()
        rule.setProperty("role", "readout_rule")
        rule.setFixedHeight(1)
        cl.addWidget(rule)
        cl.addWidget(section("Statistics", self.stats_panel))
        self.cuts.setMinimumHeight(220)
        self.dock_cuts = self._dock("Cuts and statistics", cuts_body, "dockCuts", QtCore.QSize(480, 640))

        # --- bottom: instrument configuration (folds)
        self.instrument = InstrumentPanel()
        inst_body = Panel(layout="v")
        inst_body.layout().addWidget(self.instrument)
        self.sec_instrument = CollapsibleSection("Instrument configuration", inst_body, open_=False)
        outer.addWidget(self.sec_instrument)

        self.canvas.cursor_moved.connect(self._on_cursor)
        self.canvas.view_changed.connect(self._on_view_changed)
        self.canvas.box_changed.connect(self._on_box)
        self.canvas.contrast_changed.connect(self._on_contrast)
        self.canvas.frame_step.connect(self.step_frame)
        self.canvas.slice_step.connect(self.step_slice)
        self.canvas.clicked.connect(self._on_click)

    TOP_W, TOP_H = 196, 150

    def _info_section(self) -> QtWidgets.QWidget:
        """The Info section: its title bar carries the file name (long names get the whole width, elided in the middle)."""
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(10)
        head.addWidget(SectionLabel("Info"))
        head.addWidget(self.readout.file_label, 1)
        lay.addLayout(head)
        lay.addWidget(self.readout, 1)
        return w

    def _build_display_popover(self, container: QtWidgets.QWidget) -> None:
        """Scale, limits, colour map and invert in a popover that opens from the colour bar, over the image."""
        body = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        self.stretch_combo = QtWidgets.QComboBox()
        self.stretch_combo.addItems(st.STRETCHES)
        self.stretch_combo.currentTextChanged.connect(self.set_stretch)
        self.limits_combo = QtWidgets.QComboBox()
        self.limits_combo.addItems(st.LIMIT_MODES)
        self.limits_combo.currentTextChanged.connect(self.set_limit_mode)
        self.cmap_combo = QtWidgets.QComboBox()
        self.cmap_combo.addItems([*st.COLORMAPS, "theme"])
        self.cmap_combo.currentTextChanged.connect(self.set_cmap)
        self.invert_check = QtWidgets.QCheckBox("Invert")
        self.invert_check.setToolTip("invert the colour map (I)")
        self.reset_cb_btn = QtWidgets.QPushButton("Reset contrast / bias")
        self.reset_cb_btn.setToolTip("undo right-drag contrast and bias changes")
        self.reset_cb_btn.clicked.connect(self._reset_contrast)
        for col, (label, w) in enumerate((("Scale", self.stretch_combo), ("Limits", self.limits_combo), ("Map", self.cmap_combo))):
            k = QtWidgets.QLabel(label)
            k.setProperty("role", "readout_key")
            grid.addWidget(k, 0, col)
            grid.addWidget(w, 1, col)
        grid.addWidget(self.invert_check, 1, 3)
        grid.addWidget(self.reset_cb_btn, 1, 4)
        hint = QtWidgets.QLabel("right-drag on the image: contrast (up/down) and bias (left/right)")
        hint.setProperty("role", "hint")
        grid.addWidget(hint, 2, 0, 1, 5)
        self.display_popover = Popover("display", body, self.colorbar, container)

    @staticmethod
    def _panel(widget: QtWidgets.QWidget) -> Panel:
        p = Panel()
        p.layout().addWidget(widget)
        return p

    def _dock(self, title: str, widget: QtWidgets.QWidget, name: str, size: QtCore.QSize) -> QtWidgets.QDockWidget:
        d = QtWidgets.QDockWidget(title, self)
        d.setObjectName(name)
        d.setWidget(self._panel(widget))
        d.setAllowedAreas(QtCore.Qt.DockWidgetArea.LeftDockWidgetArea | QtCore.Qt.DockWidgetArea.RightDockWidgetArea)
        F = QtWidgets.QDockWidget.DockWidgetFeature
        d.setFeatures(F.DockWidgetMovable | F.DockWidgetFloatable | F.DockWidgetClosable)
        d.setTitleBarWidget(DockTitleBar(d))     # Qt-drawn title: no platform frame, Qt runs the drag itself
        self.addDockWidget(QtCore.Qt.DockWidgetArea.RightDockWidgetArea, d)
        d.snapper = DockSnapper(d, self)         # our own edge snap (Qt's drop detection misses on macOS)
        d.setFloating(True)
        d.resize(size)
        d.hide()
        d.topLevelChanged.connect(self._settle_docks)
        d.visibilityChanged.connect(self._settle_docks)
        return d

    def _settle_docks(self, *_a) -> None:
        """Keep a dock that snaps in (or reappears) from overlapping the central widget.

        A floating dock carries the explicit minimum size its own layout set while it was a window (wider: the
        title bar and the panel margins count). Snapped in, the main window places it on the next layout pass
        *before* the dock's layout has recomputed that minimum, so ``setGeometry`` is clamped to the old value;
        the dock then sits over the central widget, and Qt's widget animator believes the move is done, so later
        layout passes do not touch it. Clearing the minimum synchronously (the dock's layout restores the right one
        when it next runs) lets the first pass place it correctly; the deferred relayout is a second net.
        """
        for d in self.findChildren(QtWidgets.QDockWidget):
            if not d.isFloating():
                d.setMinimumSize(0, 0)
        QtCore.QTimer.singleShot(0, self._relayout_docks)

    def _relayout_docks(self) -> None:
        for d in self.findChildren(QtWidgets.QDockWidget):
            if not d.isFloating() and d.layout() is not None:
                d.layout().invalidate()
                d.layout().activate()
        lay = self.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()

    def _show_dock(self, dock: QtWidgets.QDockWidget, on: bool) -> None:
        if on and dock.isFloating() and not dock.isVisible():
            dock.move(self.popout_position(dock))
        dock.setVisible(on)
        if on:
            dock.raise_()

    def popout_position(self, dock: QtWidgets.QDockWidget) -> QtCore.QPoint:
        """Where a dock first appears: to the right of the viewer, pulled back onto the viewer's screen (over it, if the
        viewer fills the screen) so the window is never off-screen."""
        g = self.frameGeometry()
        x, y = g.right() + 8, g.top() + 60
        screen = self.screen() or QtGui.QGuiApplication.primaryScreen()
        if screen is not None:
            a = screen.availableGeometry()
            size = dock.size() if dock.size().isValid() else dock.sizeHint()
            x = max(a.left(), min(x, a.right() - size.width() - 8))
            y = max(a.top(), min(y, a.bottom() - size.height() - 8))
        return QtCore.QPoint(x, y)

    def _act(self, text: str, slot=None, shortcut=None, checkable: bool = False, checked: bool = False, tip: str = "") -> QtGui.QAction:
        a = QtGui.QAction(text, self)
        if shortcut:
            a.setShortcut(shortcut)
        a.setCheckable(checkable)
        a.setChecked(checked)
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        if slot is not None:
            (a.toggled if checkable else a.triggered).connect(slot)
        return a

    def _build_actions(self) -> None:
        K = QtGui.QKeySequence
        self.a_open = self._act("Open files…", self.open_dialog, K.StandardKey.Open)
        self.a_open_folder = self._act("Open folder…", self.open_folder_dialog, "Ctrl+Shift+O")
        self.a_close = self._act("Close file", lambda: self.remove_frames([self.session.index]), "Ctrl+W")
        self.a_close_all = self._act("Close all", self.close_all)
        self.a_export = self._act("Export view as PNG…", self.export_png, "Ctrl+E")
        self.a_quit = self._act("Quit", self.close, K.StandardKey.Quit)
        self.a_next = self._act("Next file", lambda: self.step_frame(+1), "Ctrl+Right")
        self.a_prev = self._act("Previous file", lambda: self.step_frame(-1), "Ctrl+Left")
        self.a_first = self._act("First file", lambda: self.show_frame(0), "Ctrl+Home")
        self.a_last = self._act("Last file", lambda: self.show_frame(len(self.session.frames) - 1), "Ctrl+End")
        self.a_blink = self._act("Blink", self._set_blink, "Ctrl+B", checkable=True)
        self.a_zoom_in = self._act("Zoom in", self.canvas.zoom_in, K.StandardKey.ZoomIn)
        self.a_zoom_out = self._act("Zoom out", self.canvas.zoom_out, K.StandardKey.ZoomOut)
        self.a_fit = self._act("Zoom to fit", self.canvas.fit, "Ctrl+0")
        self.a_one = self._act("Zoom 1:1", lambda: self.canvas.zoom_to(1.0), "Ctrl+1")
        self.a_rot_cw = self._act("Rotate 90° clockwise", lambda: self.canvas.rotate(-90), "Ctrl+R")
        self.a_rot_ccw = self._act("Rotate 90° counter-clockwise", lambda: self.canvas.rotate(90), "Ctrl+Shift+R")
        self.a_flip_x = self._act("Flip X", lambda on: self.canvas.set_flip(x=on), checkable=True)
        self.a_flip_y = self._act("Flip Y", lambda on: self.canvas.set_flip(y=on), checkable=True)
        self.a_orient_reset = self._act("Reset orientation", self._reset_orientation)
        self.a_centre_star = self._act("Centre on star", self.centre_on_star, "Ctrl+*")
        self.a_crosshair = self._act("Crosshair", lambda on: self.canvas.set_overlays(show_crosshair=on), "C", checkable=True)
        self.a_star = self._act("Star marker (STARLOCX/Y)", lambda on: self.canvas.set_overlays(show_star=on), checkable=True, checked=True)
        self.a_regions = self._act("Detector regions (full frames)", lambda on: self.canvas.set_overlays(show_regions=on), checkable=True, checked=True)
        self.a_dq = self._act("DQ mask overlay", lambda on: self.canvas.set_overlays(show_dq=on), "D", checkable=True)
        self.a_dq_style = self._act("DQ overlay colours…", self.show_dq_dialog,
                                    tip="which DQ flags are drawn, in which colour and how opaque")
        self.a_ref_here = self._act("Set Δ reference at cursor", self.set_reference_at_cursor, "R",
                                    tip="Δx, Δy in the readout are measured from this point")
        self.a_ref_star = self._act("Δ reference: star (or image centre)", lambda: self.set_reference(None), "Shift+R")
        self.a_lock = self._act("Keep zoom and pan across files", self._set_lock, checkable=True, checked=True)
        self.a_onebased = self._act("FITS 1-based coordinates", self._set_one_based, checkable=True)
        self.a_mode_pan = self._act("Pan", None, checkable=True, checked=True, tip="left drag pans")
        self.a_mode_box = self._act("Box", None, checkable=True, tip="left drag draws a statistics box")
        grp = QtGui.QActionGroup(self)
        grp.setExclusive(True)
        for a in (self.a_mode_pan, self.a_mode_box):
            grp.addAction(a)
        grp.triggered.connect(lambda a: self.canvas.set_mode("box" if a is self.a_mode_box else "pan"))
        self.a_invert = self._act("Invert colour map", self._set_invert, "I", checkable=True)
        self.invert_check.toggled.connect(self.a_invert.setChecked)
        self.a_invert.toggled.connect(self.invert_check.setChecked)
        self.a_reset_cb = self._act("Reset contrast and bias", self._reset_contrast)
        self.a_display = self._act("Display controls", self.display_popover.set_open, "S", checkable=True,
                                   tip="scale, limits, colour map and invert, in a panel over the image")
        self.display_popover.toggled.connect(lambda on: (self.a_display.blockSignals(True), self.a_display.setChecked(on), self.a_display.blockSignals(False)))
        # panels
        self.a_panner = self._act("Panner", self.sec_panner.setVisible, checkable=True, checked=True)
        self.a_magnifier = self._act("Magnifier", self.sec_magnifier.setVisible, checkable=True, checked=True)
        self.a_header = self._act("Header window", lambda on: self._show_dock(self.dock_header, on), "H", checkable=True,
                                  tip="the FITS header browser: a window of its own; drag it to an edge of the viewer to snap it in")
        self.a_files = self._act("Files window", lambda on: self._show_dock(self.dock_files, on), "L", checkable=True,
                                 tip="the list of opened files: a window of its own; drag it to an edge of the viewer to snap it in")
        self.a_cuts = self._act("Cuts and statistics window", lambda on: self._show_dock(self.dock_cuts, on), "T", checkable=True,
                                tip="row/column cuts, radial profile, histogram and box statistics: a window of its own; drawing a box opens it")
        self.a_instrument = self._act("Instrument configuration", self.sec_instrument.set_open, "Ctrl+I", checkable=True, checked=self.sec_instrument.is_open())
        for sec, act in ((self.sec_instrument, self.a_instrument),):
            sec.toggled.connect(lambda on, a=act: (a.blockSignals(True), a.setChecked(on), a.blockSignals(False)))
        for dock, act in ((self.dock_header, self.a_header), (self.dock_files, self.a_files), (self.dock_cuts, self.a_cuts)):
            dock.visibilityChanged.connect(lambda on, a=act, d=dock: (a.blockSignals(True), a.setChecked(d.isVisible()), a.blockSignals(False)))
        self.a_reset_layout = self._act("Reset layout", self.reset_layout)
        self.a_help_keys = self._act("Mouse and keys…", self.show_help)

    def _radio_menu(self, menu: QtWidgets.QMenu, names, current: str, slot) -> QtGui.QActionGroup:
        grp = QtGui.QActionGroup(self)
        grp.setExclusive(True)
        for n in names:
            a = menu.addAction(n)
            a.setCheckable(True)
            a.setData(n)
            a.setChecked(n == current)
            grp.addAction(a)
        grp.triggered.connect(lambda a: slot(a.data()))
        return grp

    def _build_menus(self) -> None:
        f = self.add_menu("&File")
        for a in (self.a_open, self.a_open_folder):
            f.addAction(a)
        self.recent_menu = f.addMenu("Open recent")
        f.addSeparator()
        for a in (self.a_close, self.a_close_all, self.a_export):
            f.addAction(a)
        f.addSeparator()
        f.addAction(self.a_quit)
        fr = self.add_menu("F&rame")
        for a in (self.a_next, self.a_prev, self.a_first, self.a_last, self.a_blink):
            fr.addAction(a)
        z = self.add_menu("&Zoom")
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_fit, self.a_one):
            z.addAction(a)
        z.addSeparator()
        for a in (self.a_rot_cw, self.a_rot_ccw, self.a_flip_x, self.a_flip_y, self.a_orient_reset, self.a_centre_star):
            z.addAction(a)
        s = self.add_menu("&Scale")
        s.addAction(self.a_display)
        s.addSeparator()
        self.stretch_group = self._radio_menu(s, st.STRETCHES, self.session.display.stretch, self.set_stretch)
        s.addSeparator()
        self.limits_group = self._radio_menu(s, st.LIMIT_MODES, self.session.display.limit_mode, self.set_limit_mode)
        c = self.add_menu("&Color")
        self.cmap_group = self._radio_menu(c, [*st.COLORMAPS, "theme"], self.session.display.cmap, self.set_cmap)
        c.addSeparator()
        c.addAction(self.a_invert)
        c.addAction(self.a_reset_cb)
        o = self.add_menu("&Overlay")
        for a in (self.a_crosshair, self.a_star, self.a_regions, self.a_dq, self.a_dq_style):
            o.addAction(a)
        o.addSeparator()
        for a in (self.a_ref_here, self.a_ref_star):
            o.addAction(a)
        o.addSeparator()
        for a in (self.a_lock, self.a_onebased):
            o.addAction(a)
        p = self.add_menu("&Panels")
        for a in (self.a_header, self.a_files, self.a_cuts):
            p.addAction(a)
        p.addSeparator()
        for a in (self.a_panner, self.a_magnifier, self.a_display, self.a_instrument):
            p.addAction(a)
        p.addSeparator()
        p.addAction(self.a_reset_layout)
        self.add_theme_menu()
        h = self.add_help_menu()
        h.insertAction(h.actions()[0], self.a_help_keys)
        self._rebuild_recent()

    def _build_toolbar(self) -> None:
        tb = QtWidgets.QToolBar("Display")
        tb.setObjectName("toolbarDisplay")
        tb.setMovable(False)
        tb.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(tb)

        def twin(action, text):
            a = QtGui.QAction(text, self)
            a.setToolTip(action.text() + (f"  ({action.shortcut().toString()})" if not action.shortcut().isEmpty() else ""))
            a.setCheckable(action.isCheckable())
            if action.isCheckable():
                a.setChecked(action.isChecked())
                a.toggled.connect(action.setChecked)
                action.toggled.connect(a.setChecked)
            else:
                a.triggered.connect(action.trigger)
            return a
        tb.addAction(twin(self.a_open, "Open"))
        tb.addSeparator()
        # layer group: caption + combo; the slice group (axis name, slider, "KL 4 · 2/3") shows for cubes only
        self.layer_combo = QtWidgets.QComboBox()
        self.layer_combo.setMinimumWidth(96)
        self.layer_combo.setToolTip("image extension to show: SCI, ERR, DQ or an extra image HDU")
        self.layer_combo.currentTextChanged.connect(self._on_layer_combo)
        tb.addWidget(self._tool_group("Layer", self.layer_combo))
        self.slice_axis_label = QtWidgets.QLabel("slice")
        self.slice_axis_label.setProperty("role", "tool_caption")
        self.slice_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.slice_slider.setFixedWidth(120)
        self.slice_slider.setToolTip("slice of the cube (. and , step through it)")
        self.slice_slider.valueChanged.connect(self.set_slice)
        self.slice_label = QtWidgets.QLabel("")
        self.slice_label.setProperty("role", "tool_value")
        self._size_slice_label()
        self.slice_box = QtWidgets.QWidget()
        sb = QtWidgets.QHBoxLayout(self.slice_box)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(6)
        for w in (self.slice_axis_label, self.slice_label, self.slice_box):
            w.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Preferred)   # no stray width
        sb.addWidget(self.slice_axis_label)
        sb.addWidget(self.slice_slider)
        sb.addWidget(self.slice_label)
        self._slice_actions = [tb.addWidget(self.slice_box)]
        tb.addSeparator()
        tb.addAction(self.a_mode_pan)
        tb.addAction(self.a_mode_box)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        tb.addAction(twin(self.a_header, "Header"))
        tb.addAction(twin(self.a_files, "Files"))
        tb.addAction(twin(self.a_cuts, "Cuts"))
        tb.addAction(twin(self.a_instrument, "Instrument"))
        self.toolbar = tb

    def _size_slice_label(self) -> None:
        """A fixed width for the slice readout so the toolbar does not shift as slices change."""
        theme = theming.current_theme()
        f = QtGui.QFont(theming.theme_fonts(theme)["data"])
        f.setPixelSize(theme.type.size)
        self.slice_label.setMinimumWidth(QtGui.QFontMetrics(f).horizontalAdvance("KL 1234 · 12/12") + 8)

    @staticmethod
    def _tool_group(caption: str, widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
        """A muted caption beside a control, for the toolbar."""
        box = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        cap = QtWidgets.QLabel(caption)
        cap.setProperty("role", "tool_caption")
        for w in (cap, box):
            w.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Preferred)
        lay.addWidget(cap)
        lay.addWidget(widget)
        return box

    # ------------------------------------------------------------------ settings
    def _settings(self):
        return theming.theme_manager().settings()

    def _restore_state(self) -> None:
        s = self._settings()
        try:
            geo = s.value("viewer/geometry")
            if geo:
                self.restoreGeometry(geo)
            state = s.value("viewer/state")
            if state:
                self.restoreState(state)      # dock positions, floating or snapped in
            raw = s.value("viewer/dq_layers")
            if raw:
                self.canvas.set_dq_layers(dqstyle.from_list(json.loads(str(raw))))
            for key, act in (("viewer/instrument_open", self.a_instrument),
                             ("viewer/panner_shown", self.a_panner), ("viewer/magnifier_shown", self.a_magnifier),
                             ("viewer/display_open", self.a_display)):
                v = s.value(key)
                if v is not None:
                    act.setChecked(str(v).lower() in ("true", "1"))
        except Exception:  # noqa: BLE001
            pass

    def closeEvent(self, event):
        s = self._settings()
        s.setValue("viewer/geometry", self.saveGeometry())
        s.setValue("viewer/state", self.saveState())
        for key, act in (("viewer/instrument_open", self.a_instrument),
                         ("viewer/panner_shown", self.a_panner), ("viewer/magnifier_shown", self.a_magnifier),
                         ("viewer/display_open", self.a_display)):
            s.setValue(key, act.isChecked())
        for d in (self.dock_header, self.dock_files, self.dock_cuts):
            d.close()
        self._blink.stop()
        super().closeEvent(event)

    def reset_layout(self) -> None:
        for a in (self.a_panner, self.a_magnifier):
            a.setChecked(True)
        for a in (self.a_header, self.a_files, self.a_cuts, self.a_instrument, self.a_display):
            a.setChecked(False)
        for d in (self.dock_header, self.dock_files, self.dock_cuts):
            d.setFloating(True)

    def recent_files(self) -> list[str]:
        v = self._settings().value("viewer/recent", [])
        if isinstance(v, str):
            v = [v]
        return [str(p) for p in (v or [])]

    def _remember(self, paths: list[str]) -> None:
        rec = self.recent_files()
        for p in paths:
            if p in rec:
                rec.remove(p)
            rec.insert(0, p)
        self._settings().setValue("viewer/recent", rec[:MAX_RECENT])
        self._rebuild_recent()

    def _rebuild_recent(self) -> None:
        self.recent_menu.clear()
        rec = self.recent_files()
        for p in rec:
            a = self.recent_menu.addAction(os.path.basename(p) if os.path.isfile(p) else p)
            a.setToolTip(p)
            a.triggered.connect(lambda _=False, path=p: self.open_paths([path]))
        if rec:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction("Clear list").triggered.connect(lambda: (self._settings().setValue("viewer/recent", []), self._rebuild_recent()))
        self.recent_menu.setEnabled(bool(rec))

    # ------------------------------------------------------------------ files
    def open_paths(self, paths: list[str], recursive: bool = False, select: int | None = None) -> list:
        """Add files/folders to the list and show the first new one (or ``select``)."""
        first_new = len(self.session.frames)
        added = self.session.add_paths(paths, recursive=recursive)
        self.frame_list.set_frames(self.session.frames, self.session.index)
        if added:
            self._remember([p for p in paths if os.path.exists(p)])
            idx = first_new if select is None else max(0, min(select, len(self.session.frames) - 1))
            self.show_frame(idx)
        elif self.session.frames and select is not None:
            self.show_frame(select)
        bad = [f for f in added if f.summary.get("error")]
        msg = f"{len(added)} file(s) added, {len(self.session.frames)} in the list"
        if bad:
            msg += f"; {len(bad)} unreadable"
        self.statusBar().showMessage(msg, 5000)
        return added

    def open_dialog(self) -> None:
        start = os.path.dirname(self.recent_files()[0]) if self.recent_files() else ""
        paths, _f = QtWidgets.QFileDialog.getOpenFileNames(self, "Open FITS files", start, "FITS files (*.fits *.fit *.fts *.fits.gz *.fz);;All files (*)")
        if paths:
            self.open_paths(paths)

    def open_folder_dialog(self) -> None:
        start = os.path.dirname(self.recent_files()[0]) if self.recent_files() else ""
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Open a folder of FITS files", start)
        if d:
            self.open_folder(d)

    def open_folder(self, folder: str, recursive: bool = False) -> list:
        """Show one folder: the list becomes its FITS files (``open_paths`` adds instead)."""
        self.session.clear()
        self.frame_list.set_frames([], -1)
        added = self.open_paths([folder], recursive=recursive)
        if not added:
            self.show_frame(-1)
            self.statusBar().showMessage(f"no FITS files in {folder}", 5000)
        return added

    def remove_frames(self, rows: list[int]) -> None:
        for r in sorted(set(rows), reverse=True):
            self.session.remove(r)
        self.frame_list.set_frames(self.session.frames, self.session.index)
        self.show_frame(self.session.index)

    def close_all(self) -> None:
        self.session.clear()
        self.frame_list.set_frames([], -1)
        self.show_frame(-1)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.open_paths(paths)
            event.acceptProposedAction()

    def export_png(self) -> None:
        fr = self.session.current()
        base = os.path.splitext(fr.name)[0] + ".png" if fr else "corgicam.png"
        path, _f = QtWidgets.QFileDialog.getSaveFileName(self, "Export the view", base, "PNG image (*.png)")
        if path:
            self.canvas.grab().save(path)
            self.statusBar().showMessage(f"wrote {path}", 4000)

    # ------------------------------------------------------------------ frames
    def step_frame(self, delta: int) -> None:
        if not self.session.frames:
            return
        rows = self.frame_list.visible_rows()
        if rows and self.session.index in rows and len(rows) < len(self.session.frames):
            i = rows[(rows.index(self.session.index) + delta) % len(rows)]
        else:
            i = (self.session.index + delta) % len(self.session.frames)
        self.show_frame(i)

    def _set_blink(self, on: bool) -> None:
        if on and len(self.session.frames) > 1:
            self._blink.start()
        else:
            self._blink.stop()
            self.a_blink.setChecked(False)

    def show_frame(self, index: int) -> None:
        if index < 0 or not self.session.frames:
            self.canvas.set_plane(None, 0, 1)
            self.readout.show_frame(None, "", "")
            self.readout.show_cursor(None, -1, -1, None, None, None, None, None)
            self.header_panel.show_file(None)
            self.instrument.set_header(None, None)
            self.cuts.set_plane(None, None, (0, 1))
            self.stats_panel.show_stats(None, None)
            self._fill_layer_combo(None)
            self.setWindowTitle("corgicam")
            self.colorbar.update()
            return
        fr = self.session.set_index(index)
        self.frame_list.set_current(self.session.index)
        if fr is None or not fr.loaded:
            self.canvas.set_plane(None, 0, 1)
            self.statusBar().showMessage(f"{fr.name if fr else ''}: {fr.error if fr else 'no frame'}", 8000)
            self.readout.show_frame(fr, "unreadable: " + (fr.error or "") if fr else "", "")
            self.header_panel.show_file(None)
            self.instrument.set_header(None, None)
            self._fill_layer_combo(None)
            return
        self._fill_layer_combo(fr)
        self._show_plane(keep_view=self.a_lock.isChecked())
        self.header_panel.show_file(fr.file)
        self.setWindowTitle(f"corgicam - {fr.name}")
        hdr = fr.header
        self.statusBar().showMessage(f"{fr.name}   {cgi.title_line(hdr, fr.plane().shape)}   {self.session.index + 1}/{len(self.session.frames)}   {self.session.n_loaded} loaded")

    def _fill_layer_combo(self, fr) -> None:
        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        if fr is not None and fr.loaded:
            for lay in fr.file.layers:
                self.layer_combo.addItem(lay.name)
            cur = fr.layer
            if cur is not None:
                self.layer_combo.setCurrentText(cur.name)
        self.layer_combo.blockSignals(False)
        self._sync_slice_controls(fr)

    def _sync_slice_controls(self, fr) -> None:
        lay = fr.layer if (fr is not None and fr.loaded) else None
        cube = lay is not None and lay.is_cube
        for a in self._slice_actions:
            a.setVisible(cube)
        if cube:
            self.slice_slider.blockSignals(True)
            self.slice_slider.setRange(0, lay.n_slices - 1)
            self.slice_slider.setValue(fr.slice)
            self.slice_slider.blockSignals(False)
            self.slice_axis_label.setText(lay.slice_axis or "slice")
            self.slice_label.setText(f"{lay.slice_label(fr.slice)} · {fr.slice + 1}/{lay.n_slices}")
            self.slice_label.setToolTip(f"{lay.slice_axis}: slice {fr.slice + 1} of {lay.n_slices}")

    def _on_layer_combo(self, name: str) -> None:
        if name:
            self.set_layer(name)

    def set_layer(self, kind_or_name: str) -> None:
        fr = self.session.current()
        if fr is None or not fr.loaded:
            return
        fr.set_layer(kind_or_name)
        self.layer_combo.blockSignals(True)
        self.layer_combo.setCurrentText(fr.layer.name)
        self.layer_combo.blockSignals(False)
        self._sync_slice_controls(fr)
        self._show_plane(keep_view=True)

    def set_slice(self, index: int) -> None:
        fr = self.session.current()
        if fr is None or not fr.loaded or fr.layer is None:
            return
        fr.slice = max(0, min(index, fr.layer.n_slices - 1))
        self._sync_slice_controls(fr)
        self._show_plane(keep_view=True)

    def step_slice(self, delta: int) -> None:
        fr = self.session.current()
        if fr is None or not fr.loaded or fr.layer is None or not fr.layer.is_cube:
            return
        self.set_slice((fr.slice + delta) % fr.layer.n_slices)

    def _show_plane(self, keep_view: bool) -> None:
        fr = self.session.current()
        if fr is None or not fr.loaded:
            return
        plane = fr.plane()
        lo, hi = fr.limits(self.session.display)
        dq = fr.plane_of("dq") if fr.layer_kind != "dq" and fr.layer.kind != "dq" else None
        self.canvas.set_display(self.session.display)
        self.canvas.set_plane(plane, lo, hi, dq, keep_view=keep_view)
        star = cgi.star_location(fr.header, plane.shape)
        self.canvas.set_star((star.x, star.y) if star else None)
        self.canvas.set_overlays(regions=cgi.detector_regions(plane.shape))
        lay = fr.layer
        layer_text = lay.name + (f" · {lay.slice_label(fr.slice)}  ({fr.slice + 1}/{lay.n_slices})" if lay.is_cube else "")
        self.readout.show_frame(fr, cgi.title_line(fr.header, plane.shape), layer_text)
        self.instrument.set_header(fr.header, plane.shape)
        self.cuts.set_plane(plane, star, (lo, hi))
        self.stats_panel.show_stats(plane, self.canvas.box())
        self._update_dq_counts()
        self._show_limit_values(lo, hi)
        self.colorbar.update()
        self.panner.update()
        if self._last_cursor[0] >= 0:
            self._on_cursor(*self._last_cursor)

    # ------------------------------------------------------------------ display settings
    def sync_display_controls(self) -> None:
        d = self.session.display
        for combo, value in ((self.stretch_combo, d.stretch), (self.limits_combo, d.limit_mode), (self.cmap_combo, d.cmap)):
            combo.blockSignals(True)
            combo.setCurrentText(value)
            combo.blockSignals(False)
        for grp, value in ((self.stretch_group, d.stretch), (self.limits_group, d.limit_mode), (self.cmap_group, d.cmap)):
            for a in grp.actions():
                a.setChecked(a.data() == value)
        for w in (self.a_invert, self.invert_check):
            w.blockSignals(True)
            w.setChecked(d.invert)
            w.blockSignals(False)
        editable = d.limit_mode == "user"
        for w, what in ((self.lo_edit, "lower"), (self.hi_edit, "upper")):
            w.setReadOnly(not editable)
            w.setToolTip(f"{what} display limit (Limits: user makes it editable)" if not editable else f"{what} display limit: type a value and press Enter")

    def _show_limit_values(self, lo: float, hi: float) -> None:
        if not self.lo_edit.hasFocus():
            self.lo_edit.setText(f"{lo:.6g}")
        if not self.hi_edit.hasFocus():
            self.hi_edit.setText(f"{hi:.6g}")

    def _apply_display(self) -> None:
        fr = self.session.current()
        self.sync_display_controls()
        if fr is None or not fr.loaded:
            self.colorbar.update()
            return
        lo, hi = fr.limits(self.session.display)
        self.canvas.set_display(self.session.display)
        self.canvas.set_limits(lo, hi)
        self._show_limit_values(lo, hi)
        self.cuts.set_plane(fr.plane(), self.session.star(), (lo, hi))
        self.colorbar.update()
        self.panner.update()

    def set_stretch(self, name: str) -> None:
        if name in st.STRETCHES and name != self.session.display.stretch:
            self.session.display.stretch = name
            self._apply_display()

    def set_limit_mode(self, name: str) -> None:
        if name not in st.LIMIT_MODES:
            return
        d = self.session.display
        if name == "user" and d.user_lo is None:
            lo, hi = self.session.limits()
            d.user_lo, d.user_hi = lo, hi
        if name != d.limit_mode:
            d.limit_mode = name
            self._apply_display()
        else:
            self.sync_display_controls()

    def _on_limits_edited(self) -> None:
        try:
            lo, hi = float(self.lo_edit.text()), float(self.hi_edit.text())
        except ValueError:
            return
        if hi <= lo:
            return
        d = self.session.display
        if d.limit_mode == "user" and (lo, hi) == (d.user_lo, d.user_hi):
            return
        self.session.set_user_limits(lo, hi)
        self._apply_display()

    def set_cmap(self, name: str) -> None:
        if name != self.session.display.cmap:
            self.session.display.cmap = name
            self._apply_display()

    def _set_invert(self, on: bool) -> None:
        if on != self.session.display.invert:
            self.session.display.invert = on
            self._apply_display()

    def _reset_contrast(self) -> None:
        self.session.display.contrast, self.session.display.bias = 1.0, 0.5
        self._apply_display()

    def _on_contrast(self, contrast: float, bias: float) -> None:
        self.colorbar.update()
        self.panner.update()
        self.statusBar().showMessage(f"contrast {contrast:.2f}  bias {bias:.2f}", 2000)

    # ------------------------------------------------------------------ view / overlays / panels
    def _set_lock(self, on: bool) -> None:
        self.session.lock_view = on

    def _set_one_based(self, on: bool) -> None:
        self.readout.one_based = on
        self._on_cursor(*self._last_cursor)

    def set_reference(self, ref: tuple[float, float] | None) -> None:
        """Δx, Δy reference: a point, or None for the star (image centre without one)."""
        self.readout.set_reference(ref)
        self.canvas.set_reference(ref)
        self._on_cursor(*self._last_cursor)
        self.statusBar().showMessage(f"Δ reference at ({ref[0]:.1f}, {ref[1]:.1f})" if ref else "Δ reference: star (or image centre)", 3000)

    def set_reference_at_cursor(self) -> None:
        x, y = self._last_cursor
        if x >= 0 and self.canvas.plane is not None:
            self.set_reference((float(x), float(y)))

    def _reset_orientation(self) -> None:
        for a in (self.a_flip_x, self.a_flip_y):
            a.blockSignals(True)
            a.setChecked(False)
            a.blockSignals(False)
        self.canvas.reset_orientation()

    def centre_on_star(self) -> None:
        star = self.session.star()
        if star is not None:
            self.canvas.centre_on(star.x, star.y)
        else:
            self.statusBar().showMessage("no STARLOCX/Y in this header", 3000)

    def _on_view_changed(self) -> None:
        self.readout.show_zoom(self.canvas.zoom_text())     # the canvas draws it in its corner; the field is the API

    def _on_cursor(self, x: int, y: int) -> None:
        self._last_cursor = (x, y)
        fr = self.session.current()
        plane = self.canvas.plane
        if fr is None or plane is None:
            return
        if x >= 0 and (y >= plane.shape[0] or x >= plane.shape[1]):
            x, y = -1, -1
        err = fr.plane_of("err") if fr.layer_kind not in ("err", "dq") else None
        dq = fr.plane_of("dq") if fr.layer_kind != "dq" else None
        self.readout.show_cursor(fr, x, y, plane, err, dq, cgi.star_location(fr.header, plane.shape), fr.header)
        self.magnifier.set_pixel(x, y)
        self.cuts.set_cursor(x, y)

    def _on_click(self, x: float, y: float) -> None:
        if self.cuts.freeze.isChecked():
            self.cuts.set_cursor(int(round(x)), int(round(y)), force=True)

    def _on_box(self, box) -> None:
        self.stats_panel.show_stats(self.canvas.plane, box)
        if box is not None and not self.dock_cuts.isVisible():
            self.a_cuts.setChecked(True)

    # ------------------------------------------------------------------ dialogs
    def show_dq_dialog(self) -> None:
        """Overlay > DQ overlay colours…: per-bit colour, opacity and visibility (non-modal, remembered)."""
        if self.dq_dialog is None:
            self.dq_dialog = DQOverlayDialog(self.canvas.dq_layers, self)
            self.dq_dialog.changed.connect(self._on_dq_layers)
            self.dq_dialog.master.setChecked(self.a_dq.isChecked())
            self.dq_dialog.master.toggled.connect(self.a_dq.setChecked)
            self.a_dq.toggled.connect(self.dq_dialog.master.setChecked)
        self.dq_dialog.show()
        self.dq_dialog.raise_()
        self.dq_dialog.activateWindow()
        self._update_dq_counts()        # counts only while the window is visible

    def _on_dq_layers(self, layers) -> None:
        self.canvas.set_dq_layers(layers)
        self._settings().setValue("viewer/dq_layers", json.dumps(dqstyle.to_list(layers)))

    def _update_dq_counts(self) -> None:
        if self.dq_dialog is not None and self.dq_dialog.isVisible():
            dq = self.canvas.dq_plane()
            self.dq_dialog.set_counts(dqstyle.counts(dq, self.canvas.dq_layers) if dq is not None else {})

    def show_help(self) -> None:
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("corgicam - mouse and keys")
        box.setTextFormat(QtCore.Qt.TextFormat.RichText)
        box.setText(HELP_TEXT)
        box.setModal(False)
        box.show()

    def theme_changed(self, theme) -> None:
        gap = theme.density.gap
        self.centralWidget().layout().setContentsMargins(gap, gap, gap, gap)
        self.centralWidget().layout().setSpacing(gap)
        self.canvas.set_display(self.session.display)
        self.colorbar.update()
        self.panner.update()
        self.magnifier.update()
        self.cuts.plot.update()
        self.instrument.strip.update()
        self.display_popover.relayout()
        self._size_slice_label()
