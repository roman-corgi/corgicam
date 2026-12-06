"""ViewerWindow: menus, toolbar, the canvas with its readout strip and colour bar, the side panels, wired to a Session.

Layout (DS9's arrangement in the sibling GUIs' style)::

    [Panner] [Magnifier] [ Info: file name on the bar, readout strip ]
    [ pane | pane | … (tiled views, each file · layer · slice)  ]   (zoom readout and buttons float on each image)
    [ lo | colour bar  ▴ display  | hi                             ]   (the display popover opens above the tab, over the image)
    ▸ Instrument configuration       (folded by default)

The header browser, the file list and cuts + statistics are dock windows: they open floating next to the
main window and snap to its left or right edge when dragged there (View > Panels, H / L / T; not Ctrl+H, which
macOS takes to hide the app).
"""
from __future__ import annotations

import json
import os

from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import cgi, dqstyle, gaussfit
from ..core import stretch as st
from ..core.session import Session, distinct_parts
from .base import ThemedWindow
from .canvas import ImageCanvas
from .dq_dialog import DQOverlayDialog
from .recipe_window import RecipeWindow
from .header_view import HeaderPanel
from .instrument_panel import InstrumentPanel
from .pane import PaneGrid, ViewPane
from .panels import ColorBar, CutsPanel, FitPanel, FrameList, Magnifier, Panner, ReadoutStrip, StatsPanel
from .widgets.collapsible import CollapsibleSection
from .widgets.docks import DockSnapper, DockTitleBar
from .widgets.popover import Popover
from .widgets.themed import Panel, SectionLabel, section

MAX_RECENT = 12
HELP_TEXT = """<h3>Mouse</h3>
<table>
<tr><td><b>left drag</b></td><td>pan (pan mode) / draw a statistics box (box mode) / draw a circular aperture for a Gaussian fit (fit mode; a click reuses the last radius)</td></tr>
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
<tr><td><b>. / ,</b></td><td>next / previous slice of a cube (or drag the slider on the image's left edge)</td></tr>
<tr><td><b>R</b></td><td>set the Δx, Δy reference at the cursor (the Overlay panel's "Δ from the star" puts it back)</td></tr>
<tr><td><b>C</b> / <b>D</b> / <b>I</b></td><td>crosshair / DQ overlay / invert colours</td></tr>
<tr><td><b>W</b></td><td>working angles: the coronagraph's IWA and OWA about the star</td></tr>
<tr><td><b>S</b> / <b>O</b></td><td>Display controls / Overlay toggles (compass roses, star, regions, DQ…) in panels over the image</td></tr>
<tr><td><b>H</b> / <b>L</b> / <b>T</b></td><td>header / files / cuts window (drag one to an edge of the viewer to snap it in)</td></tr>
<tr><td><b>J</b></td><td>recipe window: the corgidrp recipe(s) recorded in the header, as colour-coded JSON</td></tr>
<tr><td><b>Ctrl+N</b> / <b>Ctrl+Shift+W</b></td><td>add a pane of the same file, then pick its extension in the pane's drop-down (or its slice, or another file) / remove the current pane</td></tr>
<tr><td><b>Shift+E</b></td><td>a cube's slices side by side (View menu: more tilings and the locks)</td></tr>
<tr><td><b>Esc</b></td><td>clear the statistics box and the fit aperture</td></tr>
<tr><td><b>click N, E, X or Y</b></td><td>on a compass rose: rotate the view so that axis points up (Zoom > Reset orientation undoes it)</td></tr>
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
        self._cursor_pane: ViewPane | None = None
        self._readout_pane: ViewPane | None = None
        self._syncing_view = False
        self._pair_group: list[ViewPane] = []        # the panes of the automatic pair view, the current file's beams / Stokes planes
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
        self.grid = PaneGrid()
        self.pane: ViewPane = self._new_pane(first=True)
        self.panner = Panner(self.canvas)
        self.panner.recentre.connect(lambda x, y: self.canvas.centre_on(x, y))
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
        top_body = QtWidgets.QWidget()
        top_body.setLayout(top)
        top.setContentsMargins(0, 0, 0, 0)
        # the whole row folds upward like the bottom sections; folded, the cursor readout floats on the image instead
        self.sec_top = CollapsibleSection("Panner, magnifier and info", top_body, open_=False)   # a first run starts with every panel folded
        self.sec_top.toggled.connect(lambda _on: self._sync_pills())
        outer.addWidget(self.sec_top)

        # --- canvas and the colour bar with its limits
        outer.addWidget(self.grid, 1)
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
        self.frame_list.clear_requested.connect(self.close_all)
        self.frame_list.tile_requested.connect(self.tile_frames)
        self.frame_list.open_in_pane_requested.connect(self.open_in_new_pane)
        self.frame_list.subtract_requested.connect(self.subtract_frame)
        self.dq_dialog: DQOverlayDialog | None = None
        self.recipe_window: RecipeWindow | None = None
        self._pill_pane: ViewPane | None = None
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
        self.stats_section = section("Statistics", self.stats_panel)
        cl.addWidget(self.stats_section)
        self.fit_panel = FitPanel()
        self.fit_section = section("Gaussian fit", self.fit_panel)     # shown instead of Statistics while a fit exists
        self.fit_section.setVisible(False)
        cl.addWidget(self.fit_section)
        self.cuts.setMinimumHeight(220)
        cuts_scroll = QtWidgets.QScrollArea()                # a short window scrolls instead of squeezing the rows
        cuts_scroll.setWidget(cuts_body)
        cuts_scroll.setWidgetResizable(True)
        cuts_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        cuts_scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        cuts_scroll.viewport().setAutoFillBackground(False)
        cuts_body.setAutoFillBackground(False)
        self.dock_cuts = self._dock("Cuts and statistics", cuts_scroll, "dockCuts", QtCore.QSize(480, 640))
        self.cuts.mode.currentTextChanged.connect(lambda _t: self._sync_radial())
        self.dock_cuts.visibilityChanged.connect(lambda _on: self._sync_radial())

        # --- bottom: instrument configuration (folds)
        self.instrument = InstrumentPanel()
        inst_body = Panel(layout="v")
        inst_body.layout().addWidget(self.instrument)
        self.sec_instrument = CollapsibleSection("Instrument configuration", inst_body, open_=False)
        outer.addWidget(self.sec_instrument)

    TOP_W, TOP_H = 196, 150

    # ------------------------------------------------------------------ panes
    @property
    def canvas(self) -> ImageCanvas:
        """The current pane's canvas."""
        return self.pane.canvas

    @property
    def panes(self) -> list[ViewPane]:
        return self.grid.panes

    @property
    def layer_combo(self) -> QtWidgets.QComboBox:
        """The current pane's layer drop-down (each pane has its own, on its bar)."""
        return self.pane.layer_combo

    @property
    def display(self):
        """The current pane's display settings (the controls edit these; locks copy them to the other panes)."""
        return self.pane.display

    def _each_canvas(self, fn) -> None:
        for p in self.panes:
            fn(p.canvas)

    def _new_pane(self, first: bool = False) -> ViewPane:
        pane = ViewPane()
        if first:
            pane.display = self.session.display
        else:
            src = self.pane
            pane.display = src.display.copy()
            c, sc = pane.canvas, src.canvas
            c.set_mode(sc.mode)
            c.set_overlays(show_crosshair=sc.show_crosshair, show_star=sc.show_star, show_regions=sc.show_regions, show_dq=sc.show_dq,
                           show_compass_sky=sc.show_compass_sky, show_compass_det=sc.show_compass_det, show_working=sc.show_working)
            c.set_dq_layers(sc.dq_layers)
            c.set_reference(sc.reference)
        pane.canvas.set_display(pane.display)
        c = pane.canvas
        c.cursor_moved.connect(lambda x, y, p=pane: self._on_cursor(x, y, p))
        c.view_changed.connect(lambda p=pane: self._on_view_changed(p))
        c.box_changed.connect(lambda box, p=pane: self._on_box(box, p))
        c.aperture_changed.connect(lambda ap, p=pane: self._on_aperture(ap, p))
        c.contrast_changed.connect(lambda ct, b, p=pane: self._on_contrast(ct, b, p))
        c.frame_step.connect(lambda d, p=pane: (self.set_current_pane(p), self.step_frame(d)))
        c.slice_step.connect(lambda d, p=pane: (self.set_current_pane(p), self.step_slice(d)))
        c.slicer.slice_requested.connect(lambda i, p=pane: (self.set_current_pane(p), self.set_slice(i)))
        c.clicked.connect(lambda x, y, p=pane: self._on_click(x, y, p))
        pane.activated.connect(self.set_current_pane)
        pane.close_requested.connect(self.remove_pane)
        pane.layer_requested.connect(lambda p, name: (self.set_current_pane(p), self.set_layer(name)))
        self.grid.add(pane)
        return pane

    def set_current_pane(self, pane: ViewPane) -> None:
        if pane is self.pane or pane not in self.panes:
            return
        old, self.pane = self.pane, pane
        self.session.display = pane.display
        if pane.frame in self.session.frames:
            self.session.index = self.session.frames.index(pane.frame)     # stepping and the Files window follow this pane
        self._update_pane_chrome()
        for w in (self.panner, self.magnifier, self.colorbar):
            w.set_canvas(pane.canvas)
        self._sync_current_pane()

    def add_pane(self) -> ViewPane:
        """Another pane showing what the current one shows; change its layer, slice or file afterwards."""
        if len(self.panes) >= PaneGrid.MAX_PANES:
            return self.pane
        src = self.pane
        pane = self._new_pane()
        if src.frame is not None:
            self._show_in_pane(pane, src.frame, src.layer, src.slice, keep_view=False)
        self.set_current_pane(pane)
        self._update_pane_chrome()
        return pane

    def remove_pane(self, pane: ViewPane | None = None) -> None:
        pane = pane or self.pane
        if len(self.panes) <= 1 or pane not in self.panes:
            return
        was_current = pane is self.pane
        self.grid.remove(pane)
        pane.deleteLater()
        if was_current:
            self.pane = None            # type: ignore[assignment]
            self.set_current_pane(self.panes[0])
        self._update_pane_chrome()
        self._update_cuts_panes()

    def set_pane_count(self, n: int) -> None:
        n = max(1, min(n, PaneGrid.MAX_PANES))
        while len(self.panes) > n:
            self.remove_pane(self.panes[-1] if self.panes[-1] is not self.pane else self.panes[-2])
        while len(self.panes) < n:
            self.add_pane()

    # ------------------------------------------------------------------ the automatic pair view
    def _on_pairs(self, on: bool) -> None:
        """Switch the pair view on (the current pane's beams open beside it) or off (its partner panes close)."""
        if on:
            self._sync_pairs(self.pane, "file")
        else:
            for p in self._pair_group:
                if p is not self.pane and p in self.panes:
                    self.remove_pane(p)
            self._pair_group = []
        self._update_pane_chrome()

    def _sync_pairs(self, pane: ViewPane, changed: str = "file") -> None:
        """Keep the pair view in step with ``pane`` after its ``changed`` ("file", "layer" or "slice").

        A file whose image is a pol beam pair or a Stokes cube gets one bound pane per other slice. The panes share
        the file; panes on the cube keep complementary slices and follow a switch between cube layers (SCI, ERR, DQ);
        a pane on a derived plane (the beams' sum or difference) keeps it. A file without pairs closes the bound
        panes. Panes the user opened on their own are left alone: the group only ever holds ``pane`` and the panes
        made here.
        """
        self._pair_group = [p for p in self._pair_group if p in self.panes]
        if not self.a_pairs.isChecked():
            return
        fr = pane.frame
        cube = fr.file.sci if fr is not None and fr.loaded and fr.file is not None else None
        n = cube.pair_count if cube is not None else 0
        if n == 0:
            if pane in self._pair_group:
                for p in self._pair_group:
                    if p is not pane:
                        self.remove_pane(p)
                self._pair_group = []
            return
        if self._pair_group and pane not in self._pair_group:
            return                                   # a pane of the user's own; the group keeps its file
        others = [p for p in self._pair_group if p is not pane]
        while len(others) + 1 > n:
            self.remove_pane(others.pop())
        new: list[ViewPane] = []
        while len(others) + 1 < n and len(self.panes) < PaneGrid.MAX_PANES:
            others.append(self._new_pane())
            new.append(others[-1])
        lay = pane.layer_obj()
        on_beam = lay is not None and lay.pair_count == n            # this pane shows a slice of the cube
        if changed == "layer" and on_beam:                           # back from a derived plane: take a beam nobody shows
            taken = {p.slice for p in others if p.frame is fr and (o := p.layer_obj()) is not None and o.pair_count == n}
            spare = [i for i in range(n) if i not in taken]
            if pane.slice in taken and spare:
                self._show_in_pane(pane, fr, pane.layer, spare[0], keep_view=True)
        free = [i for i in range(n) if not on_beam or i != pane.slice]
        for p in others:
            own = p.layer_obj()
            if own is not None and p.frame is not fr:
                own = fr.layer_named(own.derived or own.name)        # the same layer in the new file (a derived one by role)
            on_cube = own is not None and own.pair_count == n
            layer = (own.derived or own.name) if own is not None else p.layer
            if p in new:
                layer, slice_ = (pane.layer if on_beam else cube.name), free.pop(0)
            elif on_beam and on_cube and changed == "layer":
                layer, slice_ = pane.layer, free.pop(0)              # SCI -> ERR: the beams follow
            elif on_beam and on_cube:
                slice_ = p.slice if p.slice in free else free[0]
                free.remove(slice_)
            else:
                slice_ = p.slice
            if p in new or p.frame is not fr or (layer, slice_) != (p.layer, p.slice):
                self._show_in_pane(p, fr, layer, slice_, keep_view=p not in new)
        self._pair_group = [pane, *others]
        self._update_pane_chrome()

    def _update_pane_chrome(self) -> None:
        """The accent box marks the current pane, or the whole pair group when the current pane is one of its panes."""
        multi = len(self.panes) > 1
        group = [p for p in self._pair_group if p in self.panes]
        boxed = group if len(group) > 1 and self.pane in group else []
        self.grid.set_group(boxed)
        for p in self.panes:
            p.set_current(multi and p is self.pane and not boxed)
            p.set_closable(multi)
            p.canvas.slicer.set_suppressed(len(group) > 1 and p in group)   # the beams are side by side: no slider to swap them
            p.show_colorbar(multi and self.a_pane_colorbars.isChecked())
        self.a_remove_pane.setEnabled(multi)
        self.a_single_pane.setEnabled(multi)

    def tile_extensions(self) -> None:
        """One pane per image extension of the current file (SCI, ERR, DQ, …), same slice for cubes."""
        fr = self.pane.frame
        if fr is None or not fr.loaded:
            return
        layers = fr.file.layers[:PaneGrid.MAX_PANES]
        slice_ = self.pane.slice
        self._pair_group = []                 # an explicit tiling replaces the pair view's panes
        self.set_pane_count(len(layers))
        for p, lay in zip(self.panes, layers):
            self._show_in_pane(p, fr, lay.name, slice_ if lay.is_cube else 0, keep_view=True)
        self.set_current_pane(self.panes[0])
        self._sync_current_pane()
        self._update_pane_chrome()
        self.statusBar().showMessage(f"{len(layers)} extensions of {fr.name} side by side", 4000)

    def tile_slices(self) -> None:
        """One pane per slice of the current cube (up to 9), starting at the current slice."""
        pane = self.pane
        lay = pane.layer_obj()
        if lay is None or not lay.is_cube:
            self.statusBar().showMessage("the current layer is not a cube", 3000)
            return
        n = min(lay.n_slices, PaneGrid.MAX_PANES)
        start = pane.slice if pane.slice + n <= lay.n_slices else max(0, lay.n_slices - n)
        fr = pane.frame
        self._pair_group = []                 # an explicit tiling replaces the pair view's panes
        self.set_pane_count(n)
        for i, p in enumerate(self.panes):
            self._show_in_pane(p, fr, lay.name, start + i, keep_view=True)
        self.set_current_pane(self.panes[0])
        self._sync_current_pane()
        self._update_pane_chrome()
        self.statusBar().showMessage(f"{n} slices of {lay.name} side by side", 4000)

    def tile_frames(self, rows: list[int]) -> None:
        """One pane per file (rows of the list, up to 9), each at the current pane's layer and slice."""
        rows = [r for r in rows if 0 <= r < len(self.session.frames)][:PaneGrid.MAX_PANES]
        if not rows:
            return
        layer, slice_ = self.pane.layer, self.pane.slice
        self._pair_group = []                 # an explicit tiling replaces the pair view's panes
        self.set_pane_count(len(rows))
        for p, r in zip(self.panes, rows):
            fr = self.session.frames[r]
            self.session.touch(fr)
            self._show_in_pane(p, fr, layer, slice_, keep_view=True)
        self.set_current_pane(self.panes[0])
        self.session.index = rows[0]
        self._sync_current_pane()
        self._update_pane_chrome()
        self.statusBar().showMessage(f"{len(rows)} files side by side", 4000)

    def open_in_new_pane(self, row: int) -> None:
        """A new pane (becoming current) showing file ``row`` at the current pane's layer and slice."""
        if not (0 <= row < len(self.session.frames)):
            return
        pane = self.add_pane()
        self.show_frame(row, pane=pane)

    def _refresh_panes(self) -> None:
        """After files left the list: panes that showed them show the current file instead (or nothing)."""
        for p in list(self.panes):
            if p.frame is not None and p.frame not in self.session.frames:
                fr = self.session.current()
                if fr is not None:
                    self.session.touch(fr)
                self._show_in_pane(p, fr, keep_view=True)
        self._sync_current_pane()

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
        self.region_combo = QtWidgets.QComboBox()
        self.region_combo.addItems(st.LIMIT_REGIONS)
        self.region_combo.setToolTip("which pixels the limits are computed from: the whole image, the box drawn with the Box tool,\n"
                                     "or the pixels between the coronagraph's IWA and OWA (the dark hole, from the header)")
        self.region_combo.currentTextChanged.connect(self.set_limit_region)
        self.cmap_combo = QtWidgets.QComboBox()
        self.cmap_combo.addItems([st.AUTO_CMAP, *st.COLORMAPS, "theme"])
        for combo in (self.stretch_combo, self.limits_combo, self.region_combo, self.cmap_combo):
            combo.setMaxVisibleItems(30)             # the whole list at once; the drop-down scrolls only past that
        self.cmap_combo.setToolTip("auto: the blue roman2 for Band 1 files, the soft red roman4 for Band 4")
        self.cmap_combo.currentTextChanged.connect(self.set_cmap)
        self.invert_check = QtWidgets.QCheckBox("Invert")
        self.invert_check.setToolTip("invert the colour map (I)")
        self.reset_cb_btn = QtWidgets.QPushButton("Reset contrast / bias")
        self.reset_cb_btn.setToolTip("undo right-drag contrast and bias changes")
        self.reset_cb_btn.clicked.connect(self._reset_contrast)
        for col, (label, w) in enumerate((("Scale", self.stretch_combo), ("Limits", self.limits_combo), ("Region", self.region_combo),
                                          ("Map", self.cmap_combo))):
            k = QtWidgets.QLabel(label)
            k.setProperty("role", "readout_key")
            grid.addWidget(k, 0, col)
            grid.addWidget(w, 1, col)
        grid.addWidget(self.invert_check, 1, 4)
        grid.addWidget(self.reset_cb_btn, 1, 5)
        self.display_popover = Popover("Display", body, self.colorbar, container, align="left")

    def _build_overlay_popover(self, container: QtWidgets.QWidget) -> None:
        """Toggle buttons for every overlay (crosshair, star, regions, DQ, the two compass roses, 1-based coordinates)
        plus the DQ colours and Δ reference buttons, in a popover beside the Display one."""
        body = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        self.overlay_toggles: dict[str, QtWidgets.QToolButton] = {}
        toggles = (("crosshair", "Crosshair", self.a_crosshair), ("star", "Star", self.a_star), ("regions", "Regions", self.a_regions),
                   ("dq", "DQ", self.a_dq), ("sky", "Sky N/E", self.a_compass_sky), ("det", "Detector X/Y", self.a_compass_det),
                   ("working", "IWA/OWA", self.a_working), ("readout", "Readout", self.a_pill), ("onebased", "1-based", self.a_onebased))
        for col, (key, text, action) in enumerate(toggles):
            b = QtWidgets.QToolButton()
            b.setProperty("role", "overlay_toggle")
            b.setText(text)
            b.setCheckable(True)
            b.setChecked(action.isChecked())
            sc = action.shortcut().toString()
            b.setToolTip(action.text() + (f"  ({sc})" if sc else ""))
            b.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
            b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            b.toggled.connect(action.setChecked)
            action.toggled.connect(b.setChecked)
            grid.addWidget(b, 0, col)
            self.overlay_toggles[key] = b
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        for text, action in (("DQ colours…", self.a_dq_style), ("Δ reference at cursor (R)", self.a_ref_here), ("Δ from the star", self.a_ref_star)):
            b = QtWidgets.QPushButton(text)
            b.setToolTip(action.text())
            b.clicked.connect(action.trigger)
            row.addWidget(b)
        row.addStretch(1)
        grid.addLayout(row, 1, 0, 1, len(toggles))
        self.overlay_popover = Popover("Overlay", body, self.colorbar, container, align="right")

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
        self.a_zoom_in = self._act("Zoom in", lambda: self.canvas.zoom_in(), K.StandardKey.ZoomIn)
        self.a_zoom_out = self._act("Zoom out", lambda: self.canvas.zoom_out(), K.StandardKey.ZoomOut)
        self.a_fit = self._act("Zoom to fit", lambda: self.canvas.fit(), "Ctrl+0")
        self.a_one = self._act("Zoom 1:1", lambda: self.canvas.zoom_to(1.0), "Ctrl+1")
        self.a_rot_cw = self._act("Rotate 90° clockwise", lambda: self.canvas.rotate(-90), "Ctrl+R")
        self.a_rot_ccw = self._act("Rotate 90° counter-clockwise", lambda: self.canvas.rotate(90), "Ctrl+Shift+R")
        self.a_flip_x = self._act("Flip X", lambda on: self.canvas.set_flip(x=on), checkable=True)
        self.a_flip_y = self._act("Flip Y", lambda on: self.canvas.set_flip(y=on), checkable=True)
        self.a_orient_reset = self._act("Reset orientation", self._reset_orientation)
        self.a_centre_star = self._act("Centre on star", self.centre_on_star, "Ctrl+*")
        self.a_crosshair = self._act("Crosshair", lambda on: self._each_canvas(lambda c: c.set_overlays(show_crosshair=on)), "C", checkable=True)
        self.a_star = self._act("Star marker (STARLOCX/Y)", lambda on: self._each_canvas(lambda c: c.set_overlays(show_star=on)), checkable=True, checked=True)
        self.a_regions = self._act("Detector regions (full frames)", lambda on: self._each_canvas(lambda c: c.set_overlays(show_regions=on)), checkable=True, checked=True)
        self.a_dq = self._act("DQ mask overlay", lambda on: self._each_canvas(lambda c: c.set_overlays(show_dq=on)), "D", checkable=True)
        self.a_compass_sky = self._act("Sky compass (N and E from the WCS)", lambda on: self._each_canvas(lambda c: c.set_overlays(show_compass_sky=on)),
                                       checkable=True, checked=True, tip="north and east arrows in the bottom-left corner, when the header has a WCS")
        self.a_compass_det = self._act("Detector compass (detector X and Y)", lambda on: self._each_canvas(lambda c: c.set_overlays(show_compass_det=on)),
                                       checkable=True, checked=True, tip="the detector's own axes in the bottom-right corner (rotated for north-up products)")
        self.a_working = self._act("Working angles (IWA and OWA)", lambda on: self._each_canvas(lambda c: c.set_overlays(show_working=on)), "W",
                                   checkable=True, tip="the coronagraph's inner and outer working angles about the star, from the FPAM mask, "
                                                       "filter and plate scale (red on Band 1, blue on Band 4)")
        self.a_pill = self._act("Cursor readout on the image (when the top row is folded)", lambda _on: self._sync_pills(self._pill_pane),
                                checkable=True, checked=True, tip="the translucent cursor readout in the image's top-left corner while the Info row is folded")
        self.a_dq_style = self._act("DQ overlay colours…", self.show_dq_dialog,
                                    tip="which DQ flags are drawn, in which colour and how opaque")
        self.a_ref_here = self._act("Set Δ reference at cursor", self.set_reference_at_cursor, "R",
                                    tip="Δx, Δy in the readout are measured from this point")
        self.a_ref_star = self._act("Δ reference: star (or image centre)", lambda: self.set_reference(None), "Shift+R")
        self.a_lock = self._act("Keep zoom and pan across files", self._set_lock, checkable=True, checked=True)
        self.a_onebased = self._act("FITS 1-based coordinates", self._set_one_based, checkable=True)
        self.a_mode_pan = self._act("Pan", None, checkable=True, checked=True, tip="left drag pans")
        self.a_mode_box = self._act("Box", None, checkable=True, tip="left drag draws a statistics box")
        self.a_mode_fit = self._act("Fit", None, checkable=True,
                                    tip="left drag draws a circular aperture (a click reuses the last radius); a 2D Gaussian is fitted inside it")
        grp = QtGui.QActionGroup(self)
        grp.setExclusive(True)
        for a in (self.a_mode_pan, self.a_mode_box, self.a_mode_fit):
            grp.addAction(a)
        grp.triggered.connect(self._on_mode)
        self.a_radial = self._act("Radial", self._on_radial, "Shift+T", checkable=True,
                                  tip="radial analysis: the mean and standard deviation in concentric annuli about the star, "
                                      "in the Cuts window (choose the annulus width there); the IWA and OWA are marked")
        # panes and locks (View menu)
        self.a_add_pane = self._act("Add pane", self.add_pane, "Ctrl+N",
                                    tip="another pane of the current file: pick its extension in the pane's drop-down, or its slice, or another file")
        self.a_remove_pane = self._act("Remove pane", lambda: self.remove_pane(), "Ctrl+Shift+W")
        self.a_single_pane = self._act("Single pane", lambda: self.set_pane_count(1))
        self.a_tile_ext = self._act("Extensions side by side", self.tile_extensions,
                                    tip="one pane per image extension of the current file (SCI, ERR, DQ, …)")
        self.a_tile_slices = self._act("Cube slices side by side", self.tile_slices, "Shift+E",
                                       tip="one pane per slice of the current cube, up to 9")
        self.a_tile_files = self._act("Files side by side", lambda: self.tile_frames(self.frame_list.selected_rows() or self.frame_list.visible_rows()),
                                      tip="one pane per file selected in the Files window (all listed files when none is selected), up to 9")
        self.a_pairs = self._act("Polarization pairs side by side", self._on_pairs, "Shift+P", checkable=True, checked=False,
                                 tip="an L3 pol file shows its two beams (0°/90° or 45°/135°) in two panes, a Stokes cube its planes, "
                                     "stepping files keeps them together; other files go back to one pane")
        self.tile_group = QtGui.QActionGroup(self)
        self.tile_group.setExclusive(True)
        for mode, text in (("grid", "Tile as a grid"), ("row", "Tile in a row"), ("column", "Tile in a column")):
            a = QtGui.QAction(text, self)
            a.setCheckable(True)
            a.setChecked(mode == self.grid.mode)
            a.setData(mode)
            self.tile_group.addAction(a)
        self.tile_group.triggered.connect(lambda a: self.grid.set_mode(a.data()))
        self.a_pane_colorbars = self._act("Colour bar in each pane", lambda _on: self._update_pane_chrome(), checkable=True,
                                          checked=True, tip="with several panes, a colour bar under each image with its own limits")
        self.a_lock_view = self._act("Pan and zoom", None, checkable=True, checked=True, tip="panes of the same image size keep the same view")
        self.a_lock_scale = self._act("Scale and limits", self._on_lock_changed, checkable=True, checked=False,
                                      tip="the pane selected when you lock leads: every pane showing the same extension takes its "
                                          "stretch and display limit values (off at every launch)")
        self._scale_leader: ViewPane | None = None          # the pane the scale lock follows
        self.a_lock_color = self._act("Colour map, invert, contrast and bias", self._on_lock_changed, checkable=True, checked=True)
        self.a_lock_slice = self._act("Cube slice", None, checkable=True, checked=False, tip="stepping the slice steps every cube pane")
        self.a_lock_step = self._act("File stepping", None, checkable=True, checked=False, tip="space / backspace step the file in every pane")
        self.a_lock_cursor = self._act("Cursor", None, checkable=True, checked=True, tip="a dashed crosshair marks the cursor pixel in the other panes")
        self.a_lock_cursor.toggled.connect(lambda on: on or self._each_canvas(lambda c: c.set_mirror(None)))
        self.a_invert = self._act("Invert colour map", self._set_invert, "I", checkable=True)
        self.invert_check.toggled.connect(self.a_invert.setChecked)
        self.a_invert.toggled.connect(self.invert_check.setChecked)
        self.a_reset_cb = self._act("Reset contrast and bias", self._reset_contrast)
        self.a_display = self._act("Display controls", self.display_popover.set_open, "S", checkable=True,
                                   tip="scale, limits, colour map and invert, in a panel over the image")
        self.display_popover.toggled.connect(lambda on: (self.a_display.blockSignals(True), self.a_display.setChecked(on), self.a_display.blockSignals(False)))
        self._build_overlay_popover(self.centralWidget())
        self.a_overlay = self._act("Overlay controls", self.overlay_popover.set_open, "O", checkable=True,
                                   tip="toggle buttons for every overlay, in a panel over the image")
        self.overlay_popover.toggled.connect(lambda on: (self.a_overlay.blockSignals(True), self.a_overlay.setChecked(on), self.a_overlay.blockSignals(False)))
        # one panel over the image at a time: opening Display closes Overlay and the other way round
        self.display_popover.toggled.connect(lambda on: on and self.overlay_popover.is_open() and self.overlay_popover.set_open(False))
        self.overlay_popover.toggled.connect(lambda on: on and self.display_popover.is_open() and self.display_popover.set_open(False))
        # panels
        self.a_top = self._act("Panner, magnifier and info row", self.sec_top.set_open, "Ctrl+P", checkable=True, checked=self.sec_top.is_open(),
                               tip="fold the top row away; the cursor readout then floats on the image")
        self.sec_top.toggled.connect(lambda on: (self.a_top.blockSignals(True), self.a_top.setChecked(on), self.a_top.blockSignals(False)))
        self.a_panner = self._act("Panner", self.sec_panner.setVisible, checkable=True, checked=True)
        self.a_magnifier = self._act("Magnifier", self.sec_magnifier.setVisible, checkable=True, checked=True)
        self.a_header = self._act("Header window", lambda on: self._show_dock(self.dock_header, on), "H", checkable=True,
                                  tip="the FITS header browser: a window of its own; drag it to an edge of the viewer to snap it in")
        self.a_recipe = self._act("Recipe window", self.show_recipe_window, "J",
                                 tip="the corgidrp recipe(s) recorded in the file's header, as colour-coded JSON, in a window of its own")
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

    def _radio_menu(self, menu: QtWidgets.QMenu | None, names, current: str, slot) -> QtGui.QActionGroup:
        """An exclusive action group for ``names`` (in ``menu`` when given; the Display popover is the visible control)."""
        grp = QtGui.QActionGroup(self)
        grp.setExclusive(True)
        for n in names:
            a = menu.addAction(n) if menu is not None else QtGui.QAction(n, self)
            a.setCheckable(True)
            a.setData(n)
            a.setChecked(n == current)
            grp.addAction(a)
        grp.triggered.connect(lambda a: slot(a.data()))
        return grp

    def _build_menus(self) -> None:
        """File, Frame, View, Theme, Help. Scale, colour, overlays and panels are driven from the window itself (the
        Display and Overlay popovers, the toolbar buttons, the section bars), so they have no menus of their own; their
        actions stay on the window so the shortcuts keep working, and the panel toggles sit under View > Panels."""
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
        v = self.add_menu("&View")
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_fit, self.a_one):
            v.addAction(a)
        v.addSeparator()
        for a in (self.a_rot_cw, self.a_rot_ccw, self.a_flip_x, self.a_flip_y, self.a_orient_reset, self.a_centre_star, self.a_lock):
            v.addAction(a)
        v.addSeparator()
        for a in (self.a_add_pane, self.a_remove_pane, self.a_single_pane):
            v.addAction(a)
        v.addSeparator()
        for a in (self.a_tile_ext, self.a_tile_slices, self.a_tile_files):
            v.addAction(a)
        v.addSeparator()
        v.addAction(self.a_pairs)
        v.addSeparator()
        for a in self.tile_group.actions():
            v.addAction(a)
        v.addAction(self.a_pane_colorbars)
        lock = v.addMenu("Lock across panes")
        for a in (self.a_lock_view, self.a_lock_scale, self.a_lock_color, self.a_lock_slice, self.a_lock_step, self.a_lock_cursor):
            lock.addAction(a)
        v.addSeparator()
        self.panels_menu = v.addMenu("Panels")
        for a in (self.a_header, self.a_recipe, self.a_files, self.a_cuts):
            self.panels_menu.addAction(a)
        self.panels_menu.addSeparator()
        for a in (self.a_top, self.a_panner, self.a_magnifier, self.a_display, self.a_overlay, self.a_instrument):
            self.panels_menu.addAction(a)
        self.panels_menu.addSeparator()
        self.panels_menu.addAction(self.a_reset_layout)
        # the Display popover's choices as action groups (no menu), so the window can keep them in step
        self.stretch_group = self._radio_menu(None, st.STRETCHES, self.session.display.stretch, self.set_stretch)
        self.limits_group = self._radio_menu(None, st.LIMIT_MODES, self.session.display.limit_mode, self.set_limit_mode)
        self.region_group = self._radio_menu(None, st.LIMIT_REGIONS, self.session.display.limit_region, self.set_limit_region)
        self.cmap_group = self._radio_menu(None, [*st.COLORMAPS, "theme"], self.session.display.cmap, self.set_cmap)
        # actions driven from the popovers and the image: on the window so their shortcuts work without a menu
        self.addActions([self.a_invert, self.a_reset_cb, self.a_crosshair, self.a_star, self.a_regions, self.a_dq, self.a_dq_style,
                         self.a_compass_sky, self.a_compass_det, self.a_working, self.a_pill, self.a_ref_here, self.a_ref_star, self.a_onebased])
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
        # the layer drop-down sits on each pane's bar and a cube's slice slider floats on its image
        tb.addSeparator()
        tb.addAction(self.a_mode_pan)
        tb.addAction(self.a_mode_box)
        tb.addAction(self.a_mode_fit)
        tb.addAction(self.a_radial)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        tb.addAction(twin(self.a_header, "Header"))
        tb.addAction(twin(self.a_recipe, "Recipe"))
        tb.addAction(twin(self.a_files, "Files"))
        tb.addAction(twin(self.a_cuts, "Cuts"))
        tb.addAction(twin(self.a_instrument, "Instrument"))
        self.toolbar = tb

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
                self.restoreState(state)      # dock positions and sizes, floating or snapped in
            for d in (self.dock_header, self.dock_files, self.dock_cuts):
                d.hide()                      # every launch starts with the panels closed, whatever was open last time
            raw = s.value("viewer/dq_layers")
            if raw:
                self._each_canvas(lambda c: c.set_dq_layers(dqstyle.from_list(json.loads(str(raw)))))
            for key, act in (("viewer/panner_shown", self.a_panner), ("viewer/magnifier_shown", self.a_magnifier),
                             ("viewer/compass_sky", self.a_compass_sky), ("viewer/compass_det", self.a_compass_det),
                             ("viewer/star_shown", self.a_star), ("viewer/regions_shown", self.a_regions),
                             ("viewer/pill_shown", self.a_pill), ("viewer/working_shown", self.a_working),
                             ("viewer/pane_colorbars", self.a_pane_colorbars),
                             *self._lock_settings()):
                v = s.value(key)
                if v is not None:
                    act.setChecked(str(v).lower() in ("true", "1"))
            g = s.value("viewer/files_group")
            if g:
                self.frame_list.set_group_by(str(g))
        except Exception:  # noqa: BLE001
            pass

    def _lock_settings(self):
        return (("viewer/lock_view", self.a_lock_view), ("viewer/lock_color", self.a_lock_color),   # the scale lock starts off
                ("viewer/lock_slice", self.a_lock_slice), ("viewer/lock_step", self.a_lock_step), ("viewer/lock_cursor", self.a_lock_cursor),
                ("viewer/pairs", self.a_pairs))

    def closeEvent(self, event):
        s = self._settings()
        s.setValue("viewer/geometry", self.saveGeometry())
        s.setValue("viewer/state", self.saveState())
        for key, act in (("viewer/panner_shown", self.a_panner), ("viewer/magnifier_shown", self.a_magnifier),
                         ("viewer/compass_sky", self.a_compass_sky), ("viewer/compass_det", self.a_compass_det),
                         ("viewer/star_shown", self.a_star), ("viewer/regions_shown", self.a_regions),
                             ("viewer/pill_shown", self.a_pill), ("viewer/working_shown", self.a_working),
                             ("viewer/pane_colorbars", self.a_pane_colorbars),
                             *self._lock_settings()):
            s.setValue(key, act.isChecked())
        s.setValue("viewer/files_group", self.frame_list.group_by())
        for d in (self.dock_header, self.dock_files, self.dock_cuts):
            d.close()
        self._blink.stop()
        super().closeEvent(event)

    def reset_layout(self) -> None:
        """The first-run layout: the image alone, every panel folded or hidden."""
        for a in (self.a_panner, self.a_magnifier):
            a.setChecked(True)
        for a in (self.a_top, self.a_header, self.a_files, self.a_cuts, self.a_instrument, self.a_display, self.a_overlay):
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
            existing = [p for p in paths if os.path.exists(p)]
            self._remember(existing)
            if existing:
                self._set_last_dir(existing[0])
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

    def last_dir(self) -> str:
        """Where the Open dialogs start: the folder last opened or the folder of the last file opened (any way), remembered across runs."""
        d = str(self._settings().value("viewer/last_dir", "") or "")
        if d and os.path.isdir(d):
            return d
        for p in self.recent_files():                      # older settings: fall back to the recent list
            d = p if os.path.isdir(p) else os.path.dirname(p)
            if os.path.isdir(d):
                return d
        return ""

    def _set_last_dir(self, path: str) -> None:
        d = path if os.path.isdir(path) else os.path.dirname(os.path.abspath(path))
        if d and os.path.isdir(d):
            self._settings().setValue("viewer/last_dir", d)

    def open_dialog(self) -> None:
        paths, _f = QtWidgets.QFileDialog.getOpenFileNames(self, "Open FITS files", self.last_dir(), "FITS files (*.fits *.fit *.fts *.fits.gz *.fz);;All files (*)")
        if paths:
            self.open_paths(paths)

    def open_folder_dialog(self) -> None:
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Open a folder of FITS files", self.last_dir())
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
        self._refresh_panes()
        return added

    def remove_frames(self, rows: list[int]) -> None:
        for r in sorted(set(rows), reverse=True):
            self.session.remove(r)
        self.frame_list.set_frames(self.session.frames, self.session.index)
        self.show_frame(self.session.index)
        self._refresh_panes()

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
        panes = self.panes if self.a_lock_step.isChecked() else [self.pane]
        for p in panes:
            if p is self.pane:
                continue
            i = self.session.frames.index(p.frame) if p.frame in self.session.frames else self.session.index
            self.show_frame(self._stepped(i, delta), pane=p)
        self.show_frame(self._stepped(self.session.index, delta))

    def _stepped(self, index: int, delta: int) -> int:
        """The next file: through the Files window's list as shown (filtered, grouped, groups as dragged)."""
        rows = self.frame_list.visible_rows()
        if rows and index in rows:
            return rows[(rows.index(index) + delta) % len(rows)]
        return (index + delta) % len(self.session.frames)

    def _set_blink(self, on: bool) -> None:
        if on and len(self.session.frames) > 1:
            self._blink.start()
        else:
            self._blink.stop()
            self.a_blink.setChecked(False)

    def show_frame(self, index: int, pane: ViewPane | None = None) -> None:
        """Show file ``index`` in ``pane`` (the current pane by default; the current pane's file is the session's)."""
        pane = pane or self.pane
        if index < 0 or not self.session.frames:
            for p in self.panes:
                p.present(None)
            self.session.index = -1
            self._sync_current_pane()
            return
        if pane is self.pane:
            fr = self.session.set_index(index)
        else:
            fr = self.session.frames[max(0, min(index, len(self.session.frames) - 1))]
            self.session.touch(fr)
        self._show_in_pane(pane, fr, keep_view=self.a_lock.isChecked())
        if pane is self.pane:
            self._sync_pairs(pane, "file")
            self._sync_current_pane()

    def _show_in_pane(self, pane: ViewPane, fr, layer: str | None = None, slice_: int | None = None, keep_view: bool = True) -> bool:
        """Put ``fr`` at ``layer``/``slice_`` into ``pane`` and keep the other panes in step with the locks."""
        self._syncing_view = pane is not self.pane      # a pane joining must not drag the others to its fit
        try:
            ok = pane.present(fr, layer, slice_, pane.display, keep_view=keep_view)
        finally:
            self._syncing_view = False
        if not ok:
            if fr is not None:
                self.statusBar().showMessage(f"{fr.name}: {fr.error or 'no image'}", 8000)
            return False
        if pane is not self.pane and self.a_lock_view.isChecked():
            self._follow_view(self.pane, pane)
        if pane is not self.pane:
            self._update_cuts_panes()                        # the radial profiles of every pane
        if pane is self.pane and self._last_cursor[0] >= 0 and self._cursor_pane is pane:
            self._on_cursor(*self._last_cursor, pane)
        return True

    def _sync_current_pane(self) -> None:
        """The toolbar, readout, header, instrument, cuts and statistics follow the current pane."""
        pane = self.pane
        fr, plane = pane.frame, pane.canvas.plane
        self._link_limits()
        for p in self.panes:            # the scale lock's leader may have moved, or the lock ended: each pane's limits again
            lims = p.limits(p.display) if p.canvas.plane is not None else None
            if lims is not None and tuple(p.canvas.limits()) != tuple(lims):
                p.canvas.set_limits(*lims)                    # only a change re-renders
        self.frame_list.set_current(self.session.index)
        self._readout_pane = pane
        if fr is None or plane is None:
            card = pane.card if pane.card_view.isVisibleTo(pane) else None       # a card stands in for the image
            self.readout.show_frame(fr, card.title if card is not None else ("unreadable: " + (fr.error or "")) if fr is not None else "", "")
            self.readout.show_cursor(None, -1, -1, None, None, None, None, None)
            self.header_panel.show_file(None)
            self.instrument.set_header(None, None)
            self.cuts.set_plane(None, None, (0, 1))
            self.stats_panel.show_stats(None, None)
            self.setWindowTitle("corgicam")
            self.colorbar.update()
            self.panner.update()
            return
        lo, hi = pane.limits(pane.display)
        star = pane.star()
        self.readout.show_frame(fr, cgi.title_line(fr.header, plane.shape), pane.layer_text(), plane.shape)
        self.readout.show_zoom(pane.canvas.zoom_text())
        self.header_panel.show_file(fr.file)
        self.instrument.set_header(fr.header, plane.shape)
        self._update_cuts_panes(refresh=False)
        self.cuts.set_plane(plane, star, (lo, hi), pane.canvas.working)
        self.stats_panel.show_stats(plane, pane.canvas.box())
        self._update_dq_counts()
        self._update_recipe_window()
        self._refit()
        self.sync_display_controls()
        self._show_limit_values(lo, hi)
        self.colorbar.update()
        self.panner.update()
        self.setWindowTitle(f"corgicam - {fr.name}")
        self.statusBar().showMessage(f"{fr.name}   {cgi.title_line(fr.header, plane.shape)}   {self.session.index + 1}/{len(self.session.frames)}   {self.session.n_loaded} loaded")

    def set_layer(self, kind_or_name: str) -> None:
        """The current pane's image extension."""
        pane = self.pane
        if pane.frame is None or not pane.frame.loaded:
            return
        self._show_in_pane(pane, pane.frame, kind_or_name, None, keep_view=True)
        self._sync_pairs(pane, "layer")
        self._sync_current_pane()

    def subtract_frame(self, row: int) -> bool:
        """The current pane's image minus file ``row``'s matching plane: a new extension of the current file (listed
        in the pane's extension drop-down), shown in the current pane. A warning, and nothing changes, when the
        images differ in size or there is nothing to subtract."""
        pane = self.pane
        fr = pane.frame
        if not (0 <= row < len(self.session.frames)):
            return False
        other = self.session.frames[row]
        try:
            if fr is None or not fr.loaded or pane.layer_obj() is None:
                raise ValueError("the current pane shows no image to subtract from")
            if not self.session.touch(other):
                raise ValueError(f"{other.name}: {other.error or 'unreadable'}")
            lay = fr.subtract(other, pane.layer_obj().name, pane.slice)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self, "Cannot subtract", str(exc))
            return False
        self.set_layer(lay.name)
        self.statusBar().showMessage(f"{lay.name}: a new extension of {fr.name}", 6000)
        return True

    def set_slice(self, index: int) -> None:
        """The current pane's cube slice (every cube pane when the slice lock is on)."""
        pane = self.pane
        lay = pane.layer_obj()
        if lay is None:
            return
        index = max(0, min(index, lay.n_slices - 1))
        self._show_in_pane(pane, pane.frame, None, index, keep_view=True)
        self._sync_pairs(pane, "slice")
        if self.a_lock_slice.isChecked():
            for p in self.panes:
                other = p.layer_obj()
                if p is not pane and p not in self._pair_group and other is not None and other.is_cube:
                    self._show_in_pane(p, p.frame, None, min(index, other.n_slices - 1), keep_view=True)
        self._sync_current_pane()

    def step_slice(self, delta: int) -> None:
        lay = self.pane.layer_obj()
        if lay is None or not lay.is_cube:
            return
        self.set_slice((self.pane.slice + delta) % lay.n_slices)

    # ------------------------------------------------------------------ display settings
    def sync_display_controls(self) -> None:
        d = self.display
        for combo, value in ((self.stretch_combo, d.stretch), (self.limits_combo, d.limit_mode), (self.region_combo, d.limit_region),
                             (self.cmap_combo, d.cmap)):
            combo.blockSignals(True)
            combo.setCurrentText(value)
            combo.blockSignals(False)
        for grp, value in ((self.stretch_group, d.stretch), (self.limits_group, d.limit_mode), (self.region_group, d.limit_region),
                           (self.cmap_group, d.cmap)):
            for a in grp.actions():
                a.setChecked(a.data() == value)
        for w in (self.a_invert, self.invert_check):
            w.blockSignals(True)
            w.setChecked(d.invert)
            w.blockSignals(False)
        for w, what in ((self.lo_edit, "lower"), (self.hi_edit, "upper")):
            w.setToolTip(f"{what} display limit: type a value and press Enter (Limits switches to user)")

    def _show_limit_values(self, lo: float, hi: float) -> None:
        if not self.lo_edit.hasFocus():
            self.lo_edit.setText(f"{lo:.6g}")
        if not self.hi_edit.hasFocus():
            self.hi_edit.setText(f"{hi:.6g}")

    def _propagate_display(self) -> None:
        """Copy the locked parts of the current pane's display settings to the other panes."""
        src = self.display
        for p in self.panes:
            if p is self.pane:
                continue
            d = p.display
            if self.a_lock_scale.isChecked():
                d.stretch, d.limit_mode, d.user_lo, d.user_hi = src.stretch, src.limit_mode, src.user_lo, src.user_hi
                d.limit_region = src.limit_region
            if self.a_lock_color.isChecked():
                d.cmap, d.invert, d.contrast, d.bias = src.cmap, src.invert, src.contrast, src.bias

    def _on_lock_changed(self, on: bool) -> None:
        if self.sender() is self.a_lock_scale:
            self._scale_leader = self.pane if on else None   # the pane selected now leads until the lock is turned off
            if on and len(self.panes) > 1:
                self.statusBar().showMessage(f"scale and limits locked to {self.pane.title()}", 5000)
            self._apply_display()                            # off: every pane back to its own limits
        elif on:
            self._apply_display()

    def _update_cuts_panes(self, refresh: bool = True) -> None:
        """Hand the Cuts window every pane's image (its radial profile of all panes); DQ panes are left out. A pane's
        colour is its place in the grid."""
        entries, current, shown = [], -1, []
        for i, p in enumerate(self.panes):
            if p.canvas.plane is None or p.frame is None or p.layer_role() == "dq":
                continue
            if p is self.pane:
                current = len(entries)
            shown.append(p)
            entries.append({"plane": p.canvas.plane, "star": p.star(), "colour": i})
        # labels: the pane's number, the part of the file name that differs, the extension when those differ
        names = distinct_parts([p.frame.name for p in shown]) if len({p.frame.name for p in shown}) > 1 else [""] * len(shown)
        layers = [p.layer_text() for p in shown]
        for e, p, name, layer in zip(entries, shown, names, layers):
            bits = [f"{self.panes.index(p) + 1}:", name, layer if len(set(layers)) > 1 or not name else ""]
            e["label"] = " ".join(b for b in bits if b)
        self.cuts.set_panes(entries, current, refresh=refresh)

    def _link_limits(self) -> None:
        """The scale lock: the other panes take the leading pane's display limits (ViewPane.shared_limits). The lock
        turns itself off when its pane is closed."""
        lead = self._scale_leader if self.a_lock_scale.isChecked() else None
        if lead is not None and lead not in self.panes:
            lead = self._scale_leader = None
            self.a_lock_scale.blockSignals(True)
            self.a_lock_scale.setChecked(False)
            self.a_lock_scale.blockSignals(False)
        for p in self.panes:
            p.limits_from = lead if lead is not None and p is not lead else None

    def _apply_display(self) -> None:
        self._link_limits()
        self._propagate_display()
        self.sync_display_controls()
        for p in self.panes:
            if p.canvas.plane is not None:
                lo, hi = p.limits(p.display)
                p.canvas.set_display(p.display)
                p.canvas.set_limits(lo, hi)
        pane = self.pane
        if pane.canvas.plane is None:
            self.colorbar.update()
            return
        lo, hi = pane.limits(pane.display)
        self._show_limit_values(lo, hi)
        self.cuts.set_plane(pane.canvas.plane, pane.star(), (lo, hi), pane.canvas.working)
        if pane.canvas.fit_result is not None:
            self._refit()                                    # the tiles follow the colour map and stretch
        self.colorbar.update()
        self.panner.update()

    def set_stretch(self, name: str) -> None:
        if name in st.STRETCHES and name != self.display.stretch:
            self.display.stretch = name
            self._apply_display()

    def set_limit_mode(self, name: str) -> None:
        if name not in st.LIMIT_MODES:
            return
        d = self.display
        if name == "user" and d.user_lo is None:
            lo, hi = self.pane.limits(d)
            d.user_lo, d.user_hi = lo, hi
        if name != d.limit_mode:
            d.limit_mode = name
            self._apply_display()
        else:
            self.sync_display_controls()

    def set_limit_region(self, name: str) -> None:
        """Limits from the whole image, the pane's box or the IWA/OWA annulus (stretch.LIMIT_REGIONS). Without a box,
        "box" switches to the Box tool so the next drag sets the limits; without working angles in the header, "IWA/OWA"
        falls back to the whole image until a file that has them is shown."""
        if name not in st.LIMIT_REGIONS:
            return
        d = self.display
        if name == "box" and self.canvas.box() is None:
            self.a_mode_box.trigger()
            self.statusBar().showMessage("draw a box: the display limits will come from the pixels inside it", 5000)
        elif name == "IWA/OWA" and not self.canvas.working:
            self.statusBar().showMessage("this file's header gives no IWA/OWA (needs FPAMNAME, CFAMNAME and a plate scale): limits from the whole image", 5000)
        if name != d.limit_region:
            d.limit_region = name
            self._apply_display()
        else:
            self.sync_display_controls()

    def _on_limits_edited(self) -> None:
        """A value typed in a limit box: the limits become user limits (Limits: user), as in DS9."""
        try:
            lo, hi = float(self.lo_edit.text()), float(self.hi_edit.text())
        except ValueError:
            self.statusBar().showMessage("limits must be numbers", 3000)
            return
        if hi <= lo:
            self.statusBar().showMessage("the upper limit must be above the lower one", 3000)
            return
        d = self.display
        if d.limit_mode == "user" and (lo, hi) == (d.user_lo, d.user_hi):
            return
        d.user_lo, d.user_hi, d.limit_mode = lo, hi, "user"
        self._apply_display()

    def set_cmap(self, name: str) -> None:
        if name != self.display.cmap:
            self.display.cmap = name
            self._apply_display()

    def _set_invert(self, on: bool) -> None:
        if on != self.display.invert:
            self.display.invert = on
            self._apply_display()

    def _reset_contrast(self) -> None:
        self.display.contrast, self.display.bias = 1.0, 0.5
        self._apply_display()

    def _on_contrast(self, contrast: float, bias: float, pane: ViewPane | None = None) -> None:
        if pane is not None and pane is not self.pane:
            self.set_current_pane(pane)
        self._propagate_display()
        self._each_canvas(lambda c: c.set_display(c.display))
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
        self._each_canvas(lambda c: c.set_reference(ref))
        self._on_cursor(*self._last_cursor)
        self.statusBar().showMessage(f"Δ reference at ({ref[0]:.1f}, {ref[1]:.1f})" if ref else "Δ reference: star (or image centre)", 3000)

    def set_reference_at_cursor(self) -> None:
        x, y = self._last_cursor
        if x >= 0 and self._cursor_pane is not None and self._cursor_pane.canvas.plane is not None:
            self.set_reference((float(x), float(y)))

    def _reset_orientation(self) -> None:
        for a in (self.a_flip_x, self.a_flip_y):
            a.blockSignals(True)
            a.setChecked(False)
            a.blockSignals(False)
        self.canvas.reset_orientation()

    def centre_on_star(self) -> None:
        """Centre the view on the star; with two beams, on the one farther from the view's centre, so pressing it
        again goes to the other beam."""
        stars = self.pane.stars()
        v = self.canvas.view
        star = max(stars, key=lambda s: (s.x - v.cx) ** 2 + (s.y - v.cy) ** 2) if len(stars) > 1 else (stars[0] if stars else None)
        if star is not None:
            self.canvas.centre_on(star.x, star.y)
        else:
            self.statusBar().showMessage("no STARLOCX/Y in this header", 3000)

    def _follow_view(self, src: ViewPane, dst: ViewPane) -> None:
        if src.canvas.plane is not None and dst.canvas.plane is not None and src.canvas.plane.shape == dst.canvas.plane.shape:
            dst.canvas.adopt_view(src.canvas.view)

    def _on_view_changed(self, pane: ViewPane | None = None) -> None:
        pane = pane or self.pane
        if pane is self.pane:
            self.readout.show_zoom(pane.canvas.zoom_text())     # the canvas draws it in its corner; the field is the API
        if self.a_lock_view.isChecked() and not self._syncing_view:
            self._syncing_view = True
            try:
                for p in self.panes:
                    if p is not pane:
                        self._follow_view(pane, p)
            finally:
                self._syncing_view = False
            if pane is not self.pane:
                self.panner.update()

    def _on_cursor(self, x: int, y: int, pane: ViewPane | None = None) -> None:
        """The readout and magnifier follow the pane under the mouse; cuts follow the current pane."""
        pane = pane or self.pane
        self._last_cursor, self._cursor_pane = (x, y), pane
        if x < 0 and pane is not self.pane:
            pane = self.pane                      # the mouse left a side pane: back to the current one
        fr, plane = pane.frame, pane.canvas.plane
        if fr is None or plane is None:
            return
        if x >= 0 and (y >= plane.shape[0] or x >= plane.shape[1]):
            x, y = -1, -1
        if pane is not self._readout_pane:
            self._readout_pane = pane
            self.readout.show_frame(fr, cgi.title_line(fr.header, plane.shape), pane.layer_text(), plane.shape)
        lay = pane.layer_obj()
        kind = lay.kind if lay is not None else "sci"
        err = pane.plane_of("err") if kind not in ("err", "dq") else None
        dq = pane.plane_of("dq") if kind != "dq" else None
        self.readout.show_cursor(fr, x, y, plane, err, dq, pane.star_near(x, y), fr.header)   # the nearer beam of a pol frame
        self._sync_pills(pane if x >= 0 else None)
        self.magnifier.set_canvas(pane.canvas)
        self.magnifier.set_pixel(x, y)
        if pane is self.pane:
            self.cuts.set_cursor(x, y)
        if self.a_lock_cursor.isChecked():
            for p in self.panes:
                if x < 0:
                    p.canvas.set_mirror(None)
                elif p is not pane:
                    same = p.canvas.plane is not None and p.canvas.plane.shape == plane.shape
                    p.canvas.set_mirror((x, y) if same else None)

    def _sync_pills(self, pane: ViewPane | None = None) -> None:
        """While the top row is folded (and the Readout overlay is on), the cursor readout floats on the hovered pane."""
        self._pill_pane = pane
        text = ""
        if pane is not None and not self.sec_top.is_open() and self.a_pill.isChecked():
            t = self.readout.texts()
            if t["x"]:
                line1 = f"X {t['x']}  Y {t['y']}   {t['value']}"
                if t["err"] and t["err"] != "-":
                    line1 += f"  ± {t['err']}"
                if t["dq"] and t["dq"] != "0":
                    line1 += f"   DQ {t['dq']}"
                line2 = f"Δ {t['dx']}, {t['dy']}   r {t['r']}   PA {t['pa']}" if t["dx"] else ""
                text = line1 + ("\n" + line2 if line2 else "")
        for p in self.panes:
            p.canvas.pill.set_text(text if p is pane else "")

    def _on_click(self, x: float, y: float, pane: ViewPane | None = None) -> None:
        if self.cuts.freeze.isChecked() and (pane is None or pane is self.pane):
            self.cuts.set_cursor(int(round(x)), int(round(y)), force=True)

    def _on_box(self, box, pane: ViewPane | None = None) -> None:
        if (pane or self.pane).display.limit_region == "box" and (pane or self.pane).display.limit_mode != "user":
            self._apply_display()                            # limits follow the box while it is drawn
        if pane is not None and pane is not self.pane:
            return
        self.stats_panel.show_stats(self.canvas.plane, box)
        self.cuts.set_box(box)
        if box is not None and self.canvas.aperture() is not None:
            self.canvas.set_aperture(None)                   # one region at a time: a box replaces the fit circle
        if box is not None and not self.dock_cuts.isVisible():
            self.cuts.mode.setCurrentText("histogram")      # drawing a box opens the window on the box's histogram
            self.a_cuts.setChecked(True)

    def _on_mode(self, action) -> None:
        """Pan, Box or Fit for every canvas; Fit also opens the Cuts window in its Gaussian-fit view (the data cutout
        beside the model), and leaving Fit clears every pane's circle and fit and puts the window back on the cut
        it showed before."""
        mode = {self.a_mode_box: "box", self.a_mode_fit: "fit"}.get(action, "pan")
        self._each_canvas(lambda c: c.set_mode(mode))
        if mode != "fit":
            self._each_canvas(lambda c: c.aperture() is not None and c.set_aperture(None))   # emits: the fit view and block clear
        if mode == "fit":
            if self.cuts.mode.currentText() != "Gaussian fit":
                self._cuts_mode_before = self.cuts.mode.currentText()
                self.cuts.mode.setCurrentText("Gaussian fit")
            if not self.dock_cuts.isVisible():
                self.a_cuts.setChecked(True)
        elif self.cuts.mode.currentText() == "Gaussian fit":
            self.cuts.mode.setCurrentText(getattr(self, "_cuts_mode_before", "row cut"))

    def _on_radial(self, on: bool) -> None:
        """The Radial button: the Cuts window on its radial profile (the annulus mean and std about the star); off puts
        the window back on the cut it showed before. The button follows the window's own mode chooser."""
        if on:
            if self.cuts.mode.currentText() != "radial profile":
                self._cuts_mode_before = self.cuts.mode.currentText()
                self.cuts.mode.setCurrentText("radial profile")
            if not self.dock_cuts.isVisible():
                self.a_cuts.setChecked(True)
        elif self.cuts.mode.currentText() == "radial profile":
            before = getattr(self, "_cuts_mode_before", "row cut")
            self.cuts.mode.setCurrentText(before if before != "radial profile" else "row cut")

    def _sync_radial(self) -> None:
        """Keep the Radial button checked exactly while the Cuts window shows the radial profile."""
        on = self.dock_cuts.isVisible() and self.cuts.mode.currentText() == "radial profile"
        if self.a_radial.isChecked() != on:
            self.a_radial.blockSignals(True)
            self.a_radial.setChecked(on)
            self.a_radial.blockSignals(False)

    def _on_aperture(self, ap, pane: ViewPane | None = None) -> None:
        """Fit mode: a circle was drawn (or cleared) on ``pane``; fit a Gaussian inside it and show the result."""
        if pane is not None and pane is not self.pane:
            return
        if ap is not None and self.canvas.box() is not None:
            self.canvas.set_box(None)                        # ... and a fit circle replaces the box
        self._refit(open_window=ap is not None)

    def _refit(self, open_window: bool = False) -> None:
        """Fit inside the current pane's aperture on its current plane (after a frame, layer or slice change too)."""
        c = self.canvas
        ap, plane = c.aperture(), c.plane
        if ap is None or plane is None:
            c.set_fit(None)
            self.cuts.set_fit(None, None, (0, 0), None, None, "linear")
            self.fit_section.setVisible(False)
            self.stats_section.setVisible(True)
            return
        res = gaussfit.fit_aperture(plane, *ap)
        c.set_fit(res)
        data, mdl, x0, y0 = gaussfit.cutouts(plane, res)
        self.cuts.set_fit(data, mdl, (x0, y0), res, c.lut(), c.display.stretch)
        near = self.pane.star_near(res["x"], res["y"]) if res.get("ok") else self.pane.star()
        self.fit_panel.show_fit(res, near, self.pane.frame.header if self.pane.frame is not None else None)
        self.stats_section.setVisible(False)
        self.fit_section.setVisible(True)
        if open_window and not self.dock_cuts.isVisible():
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
        self._each_canvas(lambda c: c.set_dq_layers(layers))
        self._settings().setValue("viewer/dq_layers", json.dumps(dqstyle.to_list(layers)))

    def _update_dq_counts(self) -> None:
        if self.dq_dialog is not None and self.dq_dialog.isVisible():
            dq = self.canvas.dq_plane()
            self.dq_dialog.set_counts(dqstyle.counts(dq, self.canvas.dq_layers) if dq is not None else {})

    def show_recipe_window(self) -> None:
        """The recipe(s) in the current file's header, in a window of its own (J)."""
        if self.recipe_window is None:
            self.recipe_window = RecipeWindow(self)
        self._update_recipe_window(force=True)
        self.recipe_window.show()
        self.recipe_window.raise_()
        self.recipe_window.activateWindow()

    def _update_recipe_window(self, force: bool = False) -> None:
        """Follow the current frame while the window is visible (cheap: the headers are already in memory)."""
        w = self.recipe_window
        if w is None or not (force or w.isVisible()):
            return
        fr = self.pane.frame
        if fr is None or not fr.loaded:
            w.set_file(fr.path if fr is not None else "", [])
        elif fr.path != w.path:
            w.set_file(fr.path, fr.file.headers())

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
        self._each_canvas(lambda c: c.set_display(c.display))
        for p in self.panes:
            p.set_current(len(self.panes) > 1 and p is self.pane)
        self.colorbar.update()
        self.panner.update()
        self.magnifier.update()
        self.cuts.plot.update()
        self.instrument.strip.update()
        self.display_popover.relayout()
        self.overlay_popover.relayout()
        if self.recipe_window is not None:
            self.recipe_window.retheme(theme)
        self._each_canvas(lambda c: (c.slicer.relayout(), c.slicer.update()))
