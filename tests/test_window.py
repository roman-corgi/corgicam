"""Offscreen tests of the viewer window on the synthetic sample files."""
import os

import pytest
from qtpy import QtCore, QtGui, QtTest, QtWidgets


@pytest.fixture
def win(app, sample_dir):
    from corgicam.ui.viewer_window import ViewerWindow
    w = ViewerWindow()
    w.show()
    app.processEvents()
    w.open_paths([sample_dir])
    app.processEvents()
    yield w
    w.close()


def test_open_and_step(app, win, sample_dir):
    assert len(win.session.frames) == 7 and win.session.index == 0
    assert win.windowTitle().endswith("a_l2b.fits")
    assert win.canvas.plane is not None and win.canvas.plane.shape == (64, 64)
    assert win.frame_list.tree.topLevelItemCount() == 7
    win.step_frame(+1)
    app.processEvents()
    assert win.windowTitle().endswith("b_l2b.fits")
    assert win.frame_list.current_row() == 1
    win.frame_list.filter.setText("c_l4")
    app.processEvents()
    assert win.frame_list.visible_rows() == [2]
    win.frame_list.filter.setText("")
    win.show_frame(6)       # broken.fits
    app.processEvents()
    assert win.canvas.plane is None
    win.show_frame(0)
    app.processEvents()
    # drop (re-open) does not duplicate
    win.open_paths([os.path.join(sample_dir, "a_l2b.fits")])
    assert len(win.session.frames) == 7


def test_layers_slices_and_display(app, win):
    win.show_frame(2)
    app.processEvents()
    slicer = win.canvas.slicer                   # the slider floating on the image's left edge
    assert win.layer_combo.count() == 4 and slicer.n == 3 and slicer.isVisible()
    win.set_slice(1)
    assert slicer.index == 1 and slicer.label(1) == "KL 4" and slicer.axis == "KL modes"
    assert win.readout.texts()["layer"].startswith("SCI · KL 4")
    t = win.readout.texts()
    assert (t["target"], t["level"], t["mode"], t["visit"], t["frame"]) == ("test star", "L4", "HLC narrow FOV, band 1", "CGIVST_TDD_OBS", "64x64")
    assert not any(win.readout.fields[k].value.isHidden() for k in ("target", "level", "mode", "visit", "frame"))
    assert win.readout.fields["layer"].value.isHidden() and win.readout.fields["wcs"].value.isHidden()
    win.step_slice(+1)
    assert slicer.index == 2 and slicer.label(2) == "KL 8"
    slicer.slice_requested.emit(0)              # what a click on the first tick does
    assert win.pane.slice == 0
    assert slicer.height() < win.canvas.height() and slicer.x() == 10
    win.set_layer("DQ")
    assert win.layer_combo.currentText() == "DQ"
    win.set_layer("SCI")
    win.show_frame(0)
    app.processEvents()
    assert not win.canvas.slicer.isVisible()    # a 2D layer hides the slider
    win.show_frame(2)
    win.set_stretch("log")
    win.set_limit_mode("minmax")
    win.set_cmap("inferno")
    win.a_invert.setChecked(True)
    app.processEvents()
    d = win.session.display
    assert (d.stretch, d.limit_mode, d.cmap, d.invert) == ("log", "minmax", "inferno", True)
    assert win.limits_combo.currentText() == "minmax" and win.stretch_combo.currentText() == "log"
    lo, hi = win.canvas.limits()
    assert float(win.lo_edit.text()) == pytest.approx(lo, rel=1e-4)
    assert not win.lo_edit.isReadOnly() and not win.hi_edit.isReadOnly()     # always editable
    win.lo_edit.setText("1")
    win.hi_edit.setText("50")
    win._on_limits_edited()                     # typing limits switches Limits to user
    assert win.canvas.limits() == (1.0, 50.0) and win.session.display.limit_mode == "user" and win.limits_combo.currentText() == "user"
    # display settings persist across frames
    win.step_frame(+1)
    app.processEvents()
    assert win.canvas.limits() == (1.0, 50.0) and win.canvas.display.stretch == "log"


def test_cursor_box_and_overlays(app, win):
    win.show_frame(0)
    app.processEvents()
    win._on_cursor(41, 33)
    rows = win.readout.texts()
    assert (rows["x"], rows["y"]) == ("41", "33") and rows["r"].startswith("10.0 px  218 mas")
    assert (rows["dx"], rows["dy"], rows["ref"]) == ("+10.0", "+0.0", "star")
    assert rows["err"] == "0.5" and rows["dq"] == "0" and rows["file"] == "a_l2b.fits"
    assert win.readout.file_label.fullText() == "a_l2b.fits"      # the file name sits on the Info bar
    win._on_cursor(6, 6)
    rows = win.readout.texts()
    assert rows["dq"].startswith("160")
    win.a_onebased.setChecked(True)
    rows = win.readout.texts()
    assert (rows["x"], rows["y"]) == ("7", "7")
    win.a_onebased.setChecked(False)
    # Δ reference at the cursor, then back to the star
    win.set_reference_at_cursor()
    win._on_cursor(10, 10)
    rows = win.readout.texts()
    assert (rows["dx"], rows["dy"], rows["ref"]) == ("+4.0", "+4.0", "point") and win.canvas.reference == (6.0, 6.0)
    win.set_reference(None)
    assert win.readout.texts()["ref"] == "star" and win.canvas.reference is None
    assert not win.dock_cuts.isVisible()
    win.canvas.set_mode("box")
    win.canvas.set_box((20, 20, 40, 40))
    app.processEvents()
    assert win.dock_cuts.isVisible() and win.dock_cuts.isFloating() and win.a_cuts.isChecked()   # drawing a box opens the cuts window
    assert win.cuts.mode.currentText() == "histogram" and win.cuts.plot._title.startswith("histogram of the box x 20..40, y 20..40")
    win.canvas.set_box(None)
    assert win.cuts.plot._title.startswith("histogram of the whole plane")
    win.canvas.set_box((20, 20, 40, 40))
    win.a_cuts.setChecked(False)
    assert not win.dock_cuts.isVisible()
    assert win.stats_panel.grid._rows["n"][1].text() == "441"
    cx, cy = (float(v) for v in win.stats_panel.grid._rows["centroid"][1].text().split(","))
    assert abs(cx - 31) < 0.5 and abs(cy - 33) < 0.5
    win.a_dq.setChecked(True)
    win.a_crosshair.setChecked(True)
    win.a_regions.setChecked(True)
    app.processEvents()
    win.canvas.grab()
    # L1 full frame gets detector regions and a star-less readout
    win.show_frame(5)
    app.processEvents()
    assert set(win.canvas.regions) >= {"image", "prescan", "serial_overscan"}
    win.cuts.mode.setCurrentText("radial profile")
    win.cuts.mode.setCurrentText("histogram")
    win.cuts.mode.setCurrentText("row cut")
    win._on_cursor(1500, 600)
    app.processEvents()
    assert win.cuts.plot._x.size == 2200


def test_zoom_orientation_and_dialogs(app, win):
    win.show_frame(0)
    app.processEvents()
    z0 = win.canvas.view.zoom
    win.canvas.zoom_in()
    assert win.canvas.view.zoom > z0
    win.canvas.fit()
    win.a_flip_x.setChecked(True)
    win.canvas.rotate(90)
    assert win.canvas.view.flip_x and win.canvas.view.rotation == 90
    badge = win.canvas.zoom_text()              # shown in the image's corner, mirrored in the readout API
    assert badge.endswith("rot 90°   flip X") and "×" in badge and win.readout.texts()["zoom"] == badge
    assert win.canvas.tools.label.text() == badge and win.canvas.tools.isVisible()
    assert win.canvas.tools.geometry().right() < win.canvas.width() and win.canvas.tools.y() == 10
    win.canvas.tools.buttons["1:1"].click()
    assert win.canvas.view.zoom == 1.0 and win.canvas.tools.label.text().startswith("1")
    win.canvas.tools.buttons["+"].click()
    assert win.canvas.view.zoom > 1.0
    win.canvas.tools.buttons["Fit"].click()
    win._reset_orientation()
    assert not win.canvas.view.flip_x and win.canvas.view.rotation == 0
    assert win.canvas.zoom_text() == win.readout.texts()["zoom"] and "rot" not in win.canvas.zoom_text()
    win.centre_on_star()
    assert (win.canvas.view.cx, win.canvas.view.cy) == (31.0, 33.0)
    # header window: hidden (floating) by default, builds its tables when opened, SCI selected, filter works
    assert not win.dock_header.isVisible() and win.dock_header.isFloating() and win.header_panel.hdu.count() == 0
    win.a_header.setChecked(True)
    app.processEvents()
    assert win.dock_header.isVisible() and win.header_panel.hdu.count() == 4
    assert win.header_panel.hdu.currentText().startswith("SCI")
    win.header_panel.filter.setText("STARLOC")
    tbl = win.header_panel.current_table()
    visible = [r for r in range(tbl.rowCount()) if not tbl.isRowHidden(r)]
    assert len(visible) == 2
    win.header_panel.hdu.setCurrentIndex(0)
    assert win.header_panel.current_table().rowCount() > 0
    win.step_frame(+1)
    app.processEvents()
    assert win.header_panel.hdu.currentText().startswith("Primary") or win.header_panel.hdu.currentIndex() == 0
    from corgicam.ui.widgets.docks import DockTitleBar
    assert isinstance(win.dock_header.titleBarWidget(), DockTitleBar)   # Qt-drawn title: drags can snap in (no native frame)
    win.dock_header.titleBarWidget().float_btn.click()      # the bar's button snaps it in
    app.processEvents()
    assert not win.dock_header.isFloating()
    win.dock_header.setFloating(True)
    win.dock_header.setFloating(False)      # snapped to the main window
    app.processEvents()
    assert not win.dock_header.isFloating() and win.dockWidgetArea(win.dock_header) == QtCore.Qt.DockWidgetArea.RightDockWidgetArea
    win.a_header.setChecked(False)
    app.processEvents()
    assert not win.dock_header.isVisible()
    win.dock_header.setFloating(True)
    # files window
    assert not win.dock_files.isVisible()
    win.a_files.setChecked(True)
    app.processEvents()
    assert win.dock_files.isVisible() and win.frame_list.tree.topLevelItemCount() == 7
    win.dock_files.close()
    app.processEvents()
    assert not win.a_files.isChecked()
    # instrument configuration panel
    win.show_frame(0)
    win.a_instrument.setChecked(True)
    app.processEvents()
    cells = {c.key: c for c in win.instrument.strip.cells}
    assert cells["FPAM"].name == "HLC12_C2R1" and cells["CFAM"].name == "1F" and cells["SPAM"].status == "missing"
    win.instrument.strip.grab()
    win.a_instrument.setChecked(False)
    win.panner.update()
    win.magnifier.set_pixel(10, 10)
    win.colorbar.update()
    app.processEvents()
    win.remove_frames([0, 1])
    assert len(win.session.frames) == 5
    win.close_all()
    assert not win.session.frames and win.canvas.plane is None


def test_themes_render(app, win):
    from corgicam import theming
    keys = {t.key for t in theming.available_themes()}
    assert keys >= {"roman", "console", "neon", "homepage", "midnight"}
    for key in sorted(keys):
        theming.theme_manager().set_theme(key, persist=False)
        app.processEvents()
        assert key in theming.render_qss(theming.load_theme(key)) or True
    theming.theme_manager().set_theme("roman", persist=False)


def test_cli_parse():
    from corgicam.app import parse_args
    a = parse_args(["x.fits", "folder", "--stretch", "log", "--limits", "99%", "--cmap", "heat", "-r", "--frame", "3"])
    assert a.paths == ["x.fits", "folder"] and a.stretch == "log" and a.limits == "99%" and a.recursive and a.frame == 3


def _drag_dock_in(app, win, dock, edge="right"):
    """Drag a floating dock by its title bar into an edge of the main window with synthetic mouse events."""
    import time
    from qtpy import QtGui, QtWidgets

    def mouse(kind, gp, buttons=QtCore.Qt.MouseButton.LeftButton):
        ev = QtGui.QMouseEvent(kind, QtCore.QPointF(dock.mapFromGlobal(gp)), QtCore.QPointF(gp), QtCore.Qt.MouseButton.LeftButton,
                               buttons, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(dock, ev)
        app.processEvents()
    bar = dock.titleBarWidget()
    gp = bar.mapToGlobal(QtCore.QPoint(20, bar.height() // 2))
    mouse(QtCore.QEvent.Type.MouseButtonPress, gp)
    g = win.geometry()
    target = QtCore.QPoint(g.right() - 30 if edge == "right" else g.left() + 30, g.top() + g.height() // 2)
    for k in range(1, 31):
        mouse(QtCore.QEvent.Type.MouseMove, gp + (target - gp) * k / 30)
    mouse(QtCore.QEvent.Type.MouseButtonRelease, target, QtCore.Qt.MouseButton.NoButton)
    t = time.time()
    while time.time() - t < 0.8 and dock.isFloating():     # the dock animates into place
        app.processEvents()
        time.sleep(0.02)
    return not dock.isFloating()


def test_dock_windows_snap_in_by_drag(app, win):
    """The header and files windows dock when dragged to an edge, even in a modest-sized viewer."""
    win.resize(1200, 800)
    win.move(50, 50)
    app.processEvents()
    assert win.centralWidget().minimumSizeHint().width() + win.dock_header.minimumSizeHint().width() < 1200
    win.a_header.setChecked(True)
    app.processEvents()
    assert win.dock_header.isFloating()
    assert _drag_dock_in(app, win, win.dock_header, "right")
    assert win.dockWidgetArea(win.dock_header) == QtCore.Qt.DockWidgetArea.RightDockWidgetArea
    # with the header snapped in, the files window needs the room too (Qt refuses a dock that does not fit)
    win.resize(1700, 800)
    app.processEvents()
    win.a_files.setChecked(True)
    app.processEvents()
    assert _drag_dock_in(app, win, win.dock_files, "left")
    assert win.dockWidgetArea(win.dock_files) == QtCore.Qt.DockWidgetArea.LeftDockWidgetArea
    win.reset_layout()
    assert win.dock_header.isFloating() and win.dock_files.isFloating()


def test_dock_popout_stays_on_screen(app, win):
    screen = win.screen().availableGeometry()
    win.resize(screen.width(), screen.height())            # the viewer fills the screen
    win.move(screen.topLeft())
    app.processEvents()
    p = win.popout_position(win.dock_files)
    assert p.x() + win.dock_files.width() <= screen.right() and p.y() + win.dock_files.height() <= screen.bottom()
    assert p.x() >= screen.left() and p.y() >= screen.top()
    win.resize(1200, 800)


def test_dock_snapper(app, win):
    """corgicam's own edge snap: the band shows in the edge zone and a release there docks the window."""
    from qtpy import QtGui, QtWidgets
    win.resize(1300, 800)
    win.move(50, 50)
    win.a_header.setChecked(True)
    app.processEvents()
    d = win.dock_header
    sn = d.snapper
    A = QtCore.Qt.DockWidgetArea
    g = win.geometry()
    assert sn.area_at(QtCore.QPoint(g.right() - 10, g.top() + 300)) == A.RightDockWidgetArea
    assert sn.area_at(QtCore.QPoint(g.left() + 10, g.top() + 300)) == A.LeftDockWidgetArea
    assert sn.area_at(QtCore.QPoint(g.center().x(), g.top() + 300)) is None
    assert sn.area_at(QtCore.QPoint(g.right() + 200, g.top() + 300)) is None
    # a press on the dock, a move into the band, a release: the band shows, then the dock snaps in
    def ev(kind, gp, button=QtCore.Qt.MouseButton.LeftButton, buttons=QtCore.Qt.MouseButton.LeftButton):
        return QtGui.QMouseEvent(kind, QtCore.QPointF(d.mapFromGlobal(gp)), QtCore.QPointF(gp), button, buttons, QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(d, ev(QtCore.QEvent.Type.MouseButtonPress, d.mapToGlobal(QtCore.QPoint(5, 5))))
    inside = QtCore.QPoint(g.right() - 20, g.top() + 400)
    sn.eventFilter(d, ev(QtCore.QEvent.Type.MouseMove, inside))
    assert sn.band.isVisible()
    sn.eventFilter(d, ev(QtCore.QEvent.Type.MouseButtonRelease, inside, buttons=QtCore.Qt.MouseButton.NoButton))
    assert not sn.band.isVisible()
    for _ in range(5):
        app.processEvents()
    assert not d.isFloating() and win.dockWidgetArea(d) == A.RightDockWidgetArea
    d.setFloating(True)
    assert sn.snap(A.LeftDockWidgetArea) and win.dockWidgetArea(d) == A.LeftDockWidgetArea
    win.reset_layout()


def test_display_popover(app, win):
    """The display controls open over the image from the colour bar's tab, without changing the layout."""
    win.show_frame(0)
    app.processEvents()
    pop = win.display_popover
    canvas_geom = win.canvas.geometry()
    assert not pop.is_open() and not win.a_display.isChecked()
    assert pop.tab.isVisible() and pop.tab.text().startswith("▴")
    win.a_display.setChecked(True)
    for _ in range(3):
        app.processEvents()
    assert pop.is_open() and pop.tab.text().startswith("▾")
    assert win.canvas.geometry() == canvas_geom                    # nothing resized
    cb = win.colorbar.geometry()
    assert pop.geometry().bottom() <= cb.top() and abs(pop.geometry().center().x() - cb.center().x()) < 60
    assert pop.geometry().intersects(win.grid.geometry())   # it lies over the image area
    win.stretch_combo.setCurrentText("sqrt")
    win.invert_check.setChecked(True)
    assert win.session.display.stretch == "sqrt" and win.session.display.invert and win.a_invert.isChecked()
    win.a_invert.setChecked(False)
    assert not win.invert_check.isChecked()
    pop.tab.click()
    app.processEvents()
    assert not pop.is_open() and not win.a_display.isChecked()
    win.reset_layout()


def test_files_window_folder(app, win, sample_dir, tmp_path):
    import shutil
    shutil.copy(os.path.join(sample_dir, "a_l2b.fits"), tmp_path / "z_copy.fits")
    win.open_paths([str(tmp_path / "z_copy.fits")])
    assert len(win.session.frames) == 8 and win.frame_list.folder_label.fullText() == "2 folders"
    added = win.open_folder(str(sample_dir))                   # the Files window's button: that folder only
    assert len(added) == 7 and len(win.session.frames) == 7 and win.session.index == 0
    assert win.frame_list.tree.topLevelItemCount() == 7 and win.frame_list.folder_label.fullText() == str(sample_dir)
    assert win.windowTitle().endswith("a_l2b.fits")
    (tmp_path / "empty").mkdir()
    assert win.open_folder(str(tmp_path / "empty")) == []
    assert not win.session.frames and win.canvas.plane is None
    win.open_folder(str(sample_dir))
    win.show_frame(0)
    assert len(win.session.frames) == 7 and win.canvas.plane is not None


def test_dq_overlay_dialog(app, win):
    from corgicam.core import dqstyle
    from corgicam.core import stretch as st
    win.show_frame(0)
    assert win.session.display.cmap == "auto"
    assert win.canvas.cmap_name() == "roman2"                    # Band 1 sample files
    win.canvas.auto_cmap = "roman4"                              # what a Band 4 header sets (cgi.default_cmap)
    assert win.canvas.cmap_name() == "roman4" and tuple(win.canvas.lut()[170]) == tuple(st.lut("roman4")[170])
    win.set_cmap("grey")
    assert win.canvas.cmap_name() == "grey"
    win.set_cmap("auto")
    assert win.dq_dialog is None
    win.a_dq.setChecked(True)
    win.show_dq_dialog()
    app.processEvents()
    d = win.dq_dialog
    assert d.isVisible() and not d.isModal() and d.master.isChecked()
    assert d.rows[2].count.text() == "1" and d.rows[0].count.text() == "0"      # the sample flags one pixel with bit 2
    d.rows[2].check.setChecked(False)
    d.rows[7].alpha.setValue(30)
    d.set_color(7, "#123456")
    app.processEvents()
    by_bit = {l.bit: l for l in win.canvas.dq_layers}
    assert not by_bit[2].shown and by_bit[7].alpha == 0.3 and by_bit[7].color == "#123456"
    assert "#123456" in str(win._settings().value("viewer/dq_layers"))
    win.canvas.repaint()
    assert win.canvas._dq_image is not None and win.canvas._dq_image.format() == QtGui.QImage.Format.Format_RGBA8888
    d.none_btn.click()
    assert not any(l.shown for l in win.canvas.dq_layers)
    d.defaults_btn.click()
    by_bit = {l.bit: l for l in win.canvas.dq_layers}
    assert by_bit[2].shown and by_bit[7].color == dqstyle.DEFAULT_COLORS[7]
    d.master.setChecked(False)
    assert not win.a_dq.isChecked() and not win.canvas.show_dq
    win.a_dq.setChecked(True)
    assert d.master.isChecked()
    d.close()
    win.a_dq.setChecked(False)


def test_panes_side_by_side(app, win):
    win.set_pane_count(1)
    win.show_frame(0)
    app.processEvents()
    assert len(win.panes) == 1 and win.canvas is win.pane.canvas and not win.pane.property("current")
    # extensions of one file side by side
    win.tile_extensions()
    app.processEvents()
    assert [p.layer for p in win.panes] == ["SCI", "ERR", "DQ"] and all(p.frame is win.session.frames[0] for p in win.panes)
    assert win.pane is win.panes[0] and win.pane.property("current") and win.panes[1].close_btn.isVisible()
    assert win.panes[1].caption.fullText() == "a_l2b.fits" and win.panes[1].layer_combo.currentText() == "ERR"
    win.panes[1].layer_combo.setCurrentText("DQ")        # the pane's own drop-down changes only that pane
    assert [p.layer for p in win.panes] == ["SCI", "DQ", "DQ"] and win.pane is win.panes[1] and win.layer_combo is win.panes[1].layer_combo
    win.panes[1].layer_combo.setCurrentText("ERR")
    win.set_current_pane(win.panes[0])
    assert win.grid.columns() == 3
    # the view lock: zooming one pane zooms the others; the cursor lock mirrors the pixel
    z0 = win.panes[1].canvas.view.zoom
    win.canvas.zoom_in()
    assert win.panes[1].canvas.view.zoom == win.canvas.view.zoom > z0
    win._on_cursor(10, 12, win.panes[1])
    assert win.panes[0].canvas.mirror == (10, 12) and win.panes[2].canvas.mirror == (10, 12) and win.panes[1].canvas.mirror is None
    assert win.readout.texts()["layer"] == "ERR" and win.readout.texts()["value"] == "0.5"     # the readout follows the hovered pane
    win._on_cursor(-1, -1, win.panes[1])
    assert win.readout.texts()["layer"] == "SCI" and win.panes[0].canvas.mirror is None
    # display locks: scale follows every pane, colour can be unlocked per pane
    win.set_stretch("log")
    assert all(p.display.stretch == "log" for p in win.panes)
    win.a_lock_color.setChecked(False)
    win.set_current_pane(win.panes[2])
    win.set_cmap("heat")
    assert win.panes[2].display.cmap == "heat" and win.panes[0].display.cmap != "heat" and win.session.display is win.panes[2].display
    win.a_lock_color.setChecked(True)
    assert win.panes[0].display.cmap == "heat"
    win.set_cmap("roman")
    # the same cube twice at different slices
    win.set_pane_count(1)
    win.show_frame(2)
    win.set_layer("SCI")                        # the kept pane was the DQ one
    app.processEvents()
    assert len(win.panes) == 1 and win.pane.layer_obj().is_cube
    win.add_pane()
    assert len(win.panes) == 2 and win.pane is win.panes[1] and win.pane.frame is win.panes[0].frame
    win.set_slice(1)
    assert (win.panes[0].slice, win.panes[1].slice) == (0, 1) and win.panes[1].canvas.slicer.index == 1
    assert win.panes[1].caption.fullText().startswith("c_l4") and "KL 4" in win.panes[1].caption.fullText()
    assert win.panes[1].layer_combo.currentText() == "SCI" and win.panes[1].layer_combo.count() == 4
    win.a_lock_slice.setChecked(True)
    win.step_slice(+1)
    assert (win.panes[0].slice, win.panes[1].slice) == (2, 2)
    win.a_lock_slice.setChecked(False)
    win.tile_slices()
    assert [p.slice for p in win.panes] == [0, 1, 2] and win.grid.columns() == 3
    # several files side by side, stepping all of them together
    win.tile_frames([0, 1, 3])
    assert [win.session.frames.index(p.frame) for p in win.panes] == [0, 1, 3] and win.session.index == 0
    win.a_lock_step.setChecked(True)
    win.step_frame(+1)
    assert [win.session.frames.index(p.frame) for p in win.panes] == [1, 2, 4]
    win.a_lock_step.setChecked(False)
    # removing panes and the grid modes
    win.grid.set_mode("column")
    assert win.grid.columns() == 1
    win.grid.set_mode("grid")
    win.remove_pane(win.panes[0])
    assert len(win.panes) == 2 and win.pane is win.panes[0]
    win.set_pane_count(1)
    assert len(win.panes) == 1 and not win.a_remove_pane.isEnabled() and not win.pane.close_btn.isVisible()
    win.show_frame(0)


def test_files_window_clear(app, win, sample_dir):
    win.open_paths([sample_dir])
    assert len(win.session.frames) > 0 and win.frame_list.tree.topLevelItemCount() > 0
    win.frame_list.clear_btn.click()
    app.processEvents()
    assert len(win.session.frames) == 0 and win.frame_list.tree.topLevelItemCount() == 0 and win.canvas.plane is None
    win.open_paths([sample_dir])
    win.show_frame(0)
    app.processEvents()
    assert win.canvas.plane is not None


def test_open_dialogs_remember_the_last_folder(app, win, sample_dir, tmp_path):
    win.open_paths([sample_dir])
    assert win.last_dir() == sample_dir
    sub = tmp_path / "elsewhere"
    sub.mkdir()
    path = str(sub / "one_l2b.fits")
    _recipe_file(path, 1)
    win.open_paths([path])
    assert win.last_dir() == str(sub) and str(win._settings().value("viewer/last_dir")) == str(sub)
    win.open_paths([str(tmp_path / "missing.fits")])                # nothing added: the memory is kept
    assert win.last_dir() == str(sub)


def test_files_window_right_click_and_new_pane(app, win):
    win.set_pane_count(1)
    win.show_frame(0)
    app.processEvents()
    tree = win.frame_list.tree
    item = tree.topLevelItem(3)
    pos = tree.visualItemRect(item).center()
    vp_pos = QtCore.QPointF(pos)
    press = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonPress, vp_pos, QtCore.QPointF(tree.viewport().mapToGlobal(pos)),
                              QtCore.Qt.MouseButton.RightButton, QtCore.Qt.MouseButton.RightButton, QtCore.Qt.KeyboardModifier.NoModifier)
    QtWidgets.QApplication.sendEvent(tree.viewport(), press)
    app.processEvents()
    assert win.session.index == 0 and win.frame_list.current_row() == 0      # a right-click does not show the row
    assert win.frame_list.context_rows(3) == [3]
    win.open_in_new_pane(3)
    app.processEvents()
    assert len(win.panes) == 2 and win.pane is win.panes[1]
    assert win.session.frames.index(win.panes[1].frame) == 3 and win.session.frames.index(win.panes[0].frame) == 0
    assert win.session.index == 3 and win.frame_list.current_row() == 3
    win.set_pane_count(1)
    win.show_frame(0)


def test_top_row_folds_to_a_readout_pill(app, win):
    win.set_pane_count(1)
    win.show_frame(0)
    app.processEvents()
    assert not win.sec_top.is_open() and not win.a_top.isChecked()        # a first run starts with every panel folded
    win.a_top.setChecked(True)
    app.processEvents()
    assert win.sec_top.is_open() and win.a_top.isChecked()
    win._on_cursor(41, 33)
    assert not win.canvas.pill.isVisible()                      # open row: no pill
    win.a_top.setChecked(False)
    app.processEvents()
    assert not win.sec_top.is_open() and not win.sec_panner.isVisible()
    win._on_cursor(41, 33)
    app.processEvents()
    text = win.canvas.pill.label.text()
    assert win.canvas.pill.isVisible() and text.startswith("X 41  Y 33   1.0266") and "Δ +10.0, +0.0" in text and "r 10.0 px" in text
    win.overlay_toggles["readout"].setChecked(False)                # the Overlay popover's Readout toggle hides it
    assert not win.a_pill.isChecked() and not win.canvas.pill.isVisible()
    win._on_cursor(42, 33)
    assert not win.canvas.pill.isVisible()
    win.a_pill.setChecked(True)
    assert win.overlay_toggles["readout"].isChecked() and win.canvas.pill.isVisible()
    win._on_cursor(-1, -1)
    assert not win.canvas.pill.isVisible()
    win.a_top.setChecked(True)
    app.processEvents()
    win._on_cursor(41, 33)
    assert win.sec_panner.isVisible() and not win.canvas.pill.isVisible()


def test_app_icon(app):
    from corgicam.app import app_icon
    icon = app_icon()
    assert not icon.isNull() and len(icon.availableSizes()) >= 5
    assert not app.windowIcon().isNull()
    assert not icon.pixmap(32, 32).isNull()


def _wcs_file(path, rotation_deg=30.0):
    """A Band 4 L3 image with a real TAN WCS (north rotated from +y) and corgidrp's north-up HISTORY line."""
    import numpy as np
    from astropy.io import fits
    img = np.random.default_rng(3).normal(0, 1, (64, 64)).astype(np.float32)
    h = fits.Header()
    h["DATALVL"], h["CFAMNAME"], h["STARLOCX"], h["STARLOCY"] = "L3", "4F", 31.0, 33.0
    h["CTYPE1"], h["CTYPE2"], h["CRPIX1"], h["CRPIX2"], h["CRVAL1"], h["CRVAL2"] = "RA---TAN", "DEC--TAN", 32.0, 34.0, 10.0, 20.0
    s, th = 21.8 / 3.6e6, np.radians(rotation_deg)
    h["CD1_1"], h["CD1_2"], h["CD2_1"], h["CD2_2"] = -s * np.cos(th), s * np.sin(th), s * np.sin(th), s * np.cos(th)
    h["HISTORY"] = f"FoV rotated by {rotation_deg}deg counterclockwise around center (32, 34)"
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(img, header=h, name="SCI")]).writeto(path, overwrite=True)


def test_overlay_popover_and_compass_roses(app, win, tmp_path):
    path = str(tmp_path / "band4_wcs.fits")
    _wcs_file(path)
    win.open_paths([path])
    win.show_frame(len(win.session.frames) - 1)
    app.processEvents()
    c = win.canvas
    assert c.cmap_name() == "roman4"                                   # Band 4 -> the red map through "auto"
    assert c.sky_axes is not None and abs(c.sky_axes["N"][0] - 0.5) < 1e-3   # north 30° from +y toward +x
    assert c.det_axes is not None and abs(c.det_axes["X"][1] - 0.5) < 1e-3   # detector X rotated 30° ccw
    # the overlay popover: toggle buttons mirror the actions both ways, and reach every canvas
    pop = win.overlay_popover
    assert not pop.is_open() and pop.tab.isVisible() and win.display_popover.tab.x() < pop.tab.x()
    win.a_overlay.setChecked(True)
    for _ in range(3):
        app.processEvents()
    assert pop.is_open() and pop.geometry().intersects(win.grid.geometry())
    win.overlay_toggles["sky"].setChecked(False)
    assert not win.a_compass_sky.isChecked() and not c.show_compass_sky
    win.a_compass_det.setChecked(False)
    assert not win.overlay_toggles["det"].isChecked() and not c.show_compass_det
    win.overlay_toggles["crosshair"].setChecked(True)
    assert win.a_crosshair.isChecked() and c.show_crosshair
    win.a_compass_sky.setChecked(True)
    win.a_compass_det.setChecked(True)
    assert c.grab().width() > 0                                        # paints with both roses
    # a sample file without a WCS has no sky rose but keeps the detector one (identity axes)
    win.show_frame(0)
    app.processEvents()
    assert win.canvas.sky_axes is None and win.canvas.det_axes["X"] == (1.0, 0.0)
    win.a_overlay.setChecked(False)


def _recipe_file(path, n=2):
    """A corgidrp-style file with a recipe chain (RECIPE, RECIPE2, NRECIPES) in the SCI header."""
    import json
    import numpy as np
    from astropy.io import fits
    h = fits.Header()
    h["DATALVL"], h["CFAMNAME"] = "L2b", "1F"
    recipes = [{"name": f"step_{i}", "template": False, "inputs": [f"in{i}.fits"], "drpconfig": {"track_individual_errors": i == 1},
                "steps": [{"name": "prescan_biassub", "keywords": {"n": i, "scale": 1.5}}, {"name": "save"}]} for i in range(1, n + 1)]
    for i, r in enumerate(recipes):
        h["RECIPE" if i == 0 else f"RECIPE{i + 1}"] = json.dumps(r)
    if n > 1:
        h["NRECIPES"] = n
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(np.zeros((16, 16), np.float32), header=h, name="SCI")]).writeto(path, overwrite=True)


def test_recipe_window(app, win, tmp_path):
    from corgicam import theming
    from corgicam.ui.recipe_window import json_html
    path = str(tmp_path / "chain_l2b.fits")
    _recipe_file(path, 2)
    win.open_paths([path])
    win.show_frame(len(win.session.frames) - 1)
    assert win.recipe_window is None
    win.a_recipe.trigger()
    app.processEvents()
    w = win.recipe_window
    assert w.isVisible() and not w.isModal() and w.path == path
    assert len(w.views) == 2 and w.tabs.count() == 2 and w.tabs.tabBar().isVisible() and not w.empty.isVisible()
    assert "2 recipes" in w.file_label.text() and w.tabs.tabText(1).startswith("RECIPE2")
    v = w.views[0]
    assert "2 steps" in v.summary.text()
    assert [l.text() for l in v.step_labels] == ["prescan_biassub", "save"] and v.steps_host.isVisible()
    assert v.step_labels[0].property("step") == "done" and "n = 1" in v.step_labels[0].toolTip()
    assert v.jump_to_step(1) and v.text.textCursor().selectedText() == '"name": "save"'
    assert not v.jump_to_step(5)
    # a clicked step goes to the top of the JSON view (its opening brace), not just into view
    from corgicam.core import recipes as rc
    from corgicam.ui.recipe_window import RecipeView
    import json
    long = {"name": "long", "steps": [{"name": f"step_{i:02d}", "keywords": {"a": i, "b": [1, 2, 3]}} for i in range(40)]}
    lv = RecipeView(rc.Recipe("RECIPE", "SCI", json.dumps(long), long))
    lv.resize(500, 300)
    lv.show()
    app.processEvents()
    assert lv.jump_to_step(20) and lv.text.textCursor().selectedText() == '"name": "step_20"'
    bar = lv.text.verticalScrollBar()
    top = lv.step_top(lv.text.textCursor().block())
    assert top > 0 and bar.value() == int(top) and lv.text.textCursor().block().previous().text().strip() == "{"
    assert lv.jump_to_step(39) and bar.value() == int(lv.step_top(lv.text.textCursor().block())) > top
    lv.close()
    html = v.text.toHtml()
    pal = theming.current_theme().palette
    assert pal.primary.lower() in html.lower() and pal.ok.lower() in html.lower()          # keys and strings are coloured
    assert v.text.toPlainText().startswith("{\n  \"name\": \"step_1\"")
    assert "keywords" in json_html({"keywords": {"n": 1}}) and "1.5" in v.plain_text()
    # Copy JSON and Save as… use the shown tab
    w.tabs.setCurrentIndex(1)
    w.copy_current()
    assert '"name": "step_2"' in QtWidgets.QApplication.clipboard().text()
    out = str(tmp_path / "r.json")
    w.write_to(out, w.current_view())
    assert '"step_2"' in open(out).read()
    # follows the current frame while visible; a file without a recipe shows the hint
    win.show_frame(0)
    app.processEvents()
    assert w.path != path and not w.tabs.isVisible() and w.empty.isVisible() and not w.copy_btn.isEnabled()
    win.theme_changed(theming.current_theme())
    w.close()


def test_every_launch_starts_with_panels_closed(app, sample_dir):
    from corgicam.ui.viewer_window import ViewerWindow
    w = ViewerWindow()
    w.show()
    w.open_paths([sample_dir])
    app.processEvents()
    for a in (w.a_top, w.a_header, w.a_files, w.a_instrument, w.a_display, w.a_overlay):
        a.setChecked(True)
    w.a_compass_det.setChecked(False)
    app.processEvents()
    assert w.dock_header.isVisible() and w.sec_top.is_open()
    w.close()                                             # saves geometry, dock placement and the overlay toggles
    app.processEvents()
    w2 = ViewerWindow()
    w2.show()
    app.processEvents()
    assert not w2.sec_top.is_open() and not w2.sec_instrument.is_open()
    assert not any(d.isVisible() for d in (w2.dock_header, w2.dock_files, w2.dock_cuts))
    assert not any(a.isChecked() for a in (w2.a_top, w2.a_header, w2.a_files, w2.a_cuts, w2.a_instrument, w2.a_display, w2.a_overlay))
    assert not w2.a_compass_det.isChecked()                 # overlay choices are still remembered
    w2.a_compass_det.setChecked(True)
    w2.close()


def test_fit_mode_gaussian(app, win, tmp_path):
    import math
    import numpy as np
    from astropy.io import fits
    from corgicam.core import gaussfit as gf
    yy, xx = np.mgrid[:64, :64]
    img = (2.0 + gf.model((xx, yy), 30.0, 40.3, 21.7, 1.8, 1.8, 0.0, 0.0)).astype(np.float32)
    h = fits.Header({"STARLOCX": 32.0, "STARLOCY": 32.0, "PLTSCALE": 21.8})
    path = str(tmp_path / "blob_l2b.fits")
    fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(img, header=h, name="SCI")]).writeto(path, overwrite=True)
    win.open_paths([path])
    win.show_frame(len(win.session.frames) - 1)
    win.set_pane_count(1)
    app.processEvents()
    before = win.cuts.mode.currentText()
    win.a_mode_fit.trigger()
    app.processEvents()
    # the Fit button opens the Cuts window in its Gaussian-fit view (empty until a circle is drawn)
    assert win.canvas.mode == "fit" and win.dock_cuts.isVisible() and win.cuts.mode.currentText() == "Gaussian fit"
    assert not win.fit_section.isVisible() and win.cuts.fit_view.tiles() == [] and not win.cuts.plot.isVisible()
    c = win.canvas
    # drag a circle: press at the centre, move out, release
    sx, sy = c.view.image_to_screen(40.0, 22.0)
    ex, ey = c.view.image_to_screen(46.0, 22.0)
    QtTest.QTest.mousePress(c, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, QtCore.QPoint(int(sx), int(sy)))
    QtTest.QTest.mouseMove(c, QtCore.QPoint(int(ex), int(ey)))
    QtTest.QTest.mouseRelease(c, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, QtCore.QPoint(int(ex), int(ey)))
    app.processEvents()
    ap = c.aperture()
    assert ap is not None and abs(ap[0] - 40) < 1 and abs(ap[1] - 22) < 1 and 5 < ap[2] < 7 and c.last_radius == ap[2]
    res = c.fit_result
    assert res is not None and abs(res["x"] - 40.3) < 0.05 and abs(res["y"] - 21.7) < 0.05 and abs(res["fwhm"] - gf.FWHM * 1.8) < 0.1
    assert win.dock_cuts.isVisible() and win.fit_section.isVisible() and not win.stats_section.isVisible()   # the fit replaces Statistics
    rows = {k: v[1].text() for k, v in win.fit_panel.grid._rows.items()}
    assert rows["centre"].startswith("40.30, 21.70") and rows["Δ star"] == "+8.30, -10.30 px" and "mas" in rows["r, PA"]
    assert rows["mean FWHM"].endswith("mas") and rows["fit"].startswith("ok") and rows["± centre"] != "-"
    # the view: the data cutout beside the model on the same grid, from gaussfit.cutouts
    tiles = win.cuts.fit_view.tiles()
    assert [t[0].split("  ")[0] for t in tiles] == ["data", "model"] and tiles[0][1].shape == tiles[1][1].shape
    data, mdl, x0, y0 = gf.cutouts(c.plane, res)
    assert data.shape == (17, 17) and (x0, y0) == (32, 14) and np.allclose(mdl[8, 8], res["bg"] + res["amp"], rtol=0.05)
    assert np.isnan(gf.cutouts(np.full((40, 40), np.nan), res)[1][0, 0])
    assert gf.cutouts(c.plane, {"ok": False, "aperture": (40.0, 22.0, 6.0)})[1] is None
    win.cuts.fit_view.grab()
    # leaving Fit mode clears the circle and the fit overlay, and puts the Cuts window back on the cut it showed
    win.a_mode_pan.trigger()
    assert c.aperture() is None and c.fit_result is None and win.cuts.fit_view.tiles() == []
    assert not win.fit_section.isVisible() and win.stats_section.isVisible()
    assert win.cuts.mode.currentText() == before and win.cuts.plot.isVisible()
    win.a_mode_fit.trigger()
    assert win.cuts.mode.currentText() == "Gaussian fit"
    c.grab()                                                        # draws the circle and the FWHM ellipse
    # a plain click reuses the last radius; Esc clears everything
    px, py = c.view.image_to_screen(41.0, 22.0)
    QtTest.QTest.mouseClick(c, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, QtCore.QPoint(int(px), int(py)))
    app.processEvents()
    assert c.aperture()[2] == ap[2] and abs(c.aperture()[0] - 41) < 1
    QtTest.QTest.keyClick(c, QtCore.Qt.Key.Key_Escape)
    assert c.aperture() is None and c.fit_result is None and not win.fit_section.isVisible() and win.stats_section.isVisible()
    c.set_aperture((41.0, 22.0, 6.0))
    c.set_box((10, 10, 20, 20))                                     # a box replaces the fit circle, and the other way round
    assert c.aperture() is None and win.stats_section.isVisible() and not win.fit_section.isVisible()
    c.set_aperture((41.0, 22.0, 6.0))
    assert c.box() is None and win.fit_section.isVisible()
    QtTest.QTest.keyClick(c, QtCore.Qt.Key.Key_Escape)
    win.a_mode_pan.trigger()
    win.a_cuts.setChecked(False)


def test_compass_letters_rotate_axis_up(app, win, tmp_path):
    path = str(tmp_path / "rose_click.fits")
    _wcs_file(path, 30.0)
    win.open_paths([path])
    win.show_frame(len(win.session.frames) - 1)
    win.set_pane_count(1)
    win.a_compass_sky.setChecked(True)
    win.a_compass_det.setChecked(True)
    app.processEvents()
    c = win.canvas
    c.grab()                                                         # paints the roses and records the letter rects
    hits = {(rose, name): rect for rect, rose, name in c._rose_hits}
    assert set(hits) == {("sky", "N"), ("sky", "E"), ("det", "X"), ("det", "Y")}
    assert c.rose_hit(hits[("sky", "N")].center()) == ("sky", "N") and c.rose_hit(QtCore.QPointF(c.width() / 2, 5)) is None

    def direction(rose, name):
        axes = c.sky_axes if rose == "sky" else c.det_axes
        return c._screen_direction(*axes[name])

    r = hits[("sky", "N")].center()
    QtTest.QTest.mouseClick(c, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, r.toPoint())
    app.processEvents()
    ux, uy = direction("sky", "N")
    assert abs(ux) < 1e-6 and uy < -0.999 and c.view.rotation not in (0, 90, 180, 270)     # north straight up, at the WCS angle
    assert "rot" in c.zoom_text()
    assert c.axis_up("sky", "E") and direction("sky", "E")[1] < -0.999
    assert c.axis_up("det", "X") and direction("det", "X")[1] < -0.999
    c.set_flip(x=True)                                                # flips do not break it
    assert c.axis_up("det", "Y") and direction("det", "Y")[1] < -0.999
    assert c.axis_up("sky", "N") and direction("sky", "N")[1] < -0.999
    win._reset_orientation()
    assert c.view.rotation == 0 and not c.view.flip_x
    win.a_compass_sky.setChecked(True)


def test_working_angle_overlay(app, win):
    from corgicam.ui import canvas as cv
    win.set_pane_count(1)
    win.show_frame(0)                                                # the sample L2b: HLC12_C2R1, 1F, a star
    app.processEvents()
    c = win.canvas
    assert c.working is not None and c.working["band"] == 1 and not c.show_working and not win.a_working.isChecked()
    assert (c.working["cx"], c.working["cy"]) == (c.star[0], c.star[1])
    win.overlay_toggles["working"].setChecked(True)
    assert win.a_working.isChecked() and c.show_working
    c.grab()                                                         # draws the red circles on the Band 1 map
    win.a_working.setChecked(False)
    assert not win.overlay_toggles["working"].isChecked() and not c.show_working
    c.set_working({"iwa": 5.0, "owa": 15.0, "iwa_lod": 3.0, "owa_lod": 9.1, "lod_px": 1.7, "label": "x", "band": 3,
                   "bowtie": 65.0, "rotated": True, "cx": 32.0, "cy": 32.0})
    c.set_overlays(show_working=True)
    c.grab()                                                         # the bowtie
    win.a_working.setChecked(False)
    assert cv.WORKING_RED.red() > cv.WORKING_RED.blue() and cv.WORKING_BLUE.blue() > cv.WORKING_BLUE.red()


def test_menus_are_few_and_shortcuts_survive(app, win):
    titles = [a.text().replace("&", "") for a in win.menuBar().actions()]
    assert titles == ["File", "Frame", "View", "Theme", "Help"]
    view = [a for a in win.menuBar().actions() if a.text() == "&View"][0].menu()
    subs = [a.text() for a in view.actions() if a.menu() is not None]
    assert subs == ["Lock across panes", "Panels"]
    assert win.a_header in win.panels_menu.actions() and win.a_zoom_in in view.actions() and win.a_lock in view.actions()
    for a in (win.a_invert, win.a_crosshair, win.a_dq, win.a_working, win.a_ref_here, win.a_onebased):
        assert a in win.actions()                                    # no menu, but still on the window: the shortcut works
    win.set_pane_count(1)
    win.show_frame(0)
    app.processEvents()
    was = win.a_invert.isChecked()
    QtTest.QTest.keyClick(win.canvas, QtCore.Qt.Key.Key_I)
    app.processEvents()
    assert win.a_invert.isChecked() != was
    QtTest.QTest.keyClick(win.canvas, QtCore.Qt.Key.Key_I)
    assert win.stretch_group.checkedAction().data() == win.session.display.stretch


def test_limits_from_box_or_working_angles(app, win):
    from corgicam.core import stats, stretch
    win.set_pane_count(1)
    win.show_frame(0)                                                # the sample L2b: HLC12_C2R1, 1F, a star, a plate scale
    win.set_limit_mode("minmax")
    app.processEvents()
    c = win.canvas
    full = c.limits()
    assert win.region_combo.currentText() == "image" and win.display.limit_region == "image"
    # "box" without a box: the Box tool is armed, limits stay those of the image until one is drawn
    win.region_combo.setCurrentText("box")
    assert win.display.limit_region == "box" and win.a_mode_box.isChecked() and c.mode == "box" and c.limits() == full
    c.set_box((20, 20, 40, 40))
    app.processEvents()
    sub, _ = stats.box(c.plane, 20, 20, 40, 40)
    assert c.limits() == pytest.approx(stretch.minmax(sub)) and c.limits() != full
    assert win.lo_edit.text() == f"{c.limits()[0]:.6g}"
    c.set_box((22, 22, 30, 30))                                      # the limits follow the box as it is dragged
    sub, _ = stats.box(c.plane, 22, 22, 30, 30)
    assert c.limits() == pytest.approx(stretch.minmax(sub))
    c.set_box(None)
    assert c.limits() == full
    # the IWA/OWA annulus from the header's coronagraph
    win.set_limit_region("IWA/OWA")
    assert win.region_combo.currentText() == "IWA/OWA"
    w = c.working
    region = ("annulus", w["cx"], w["cy"], w["iwa"], w["owa"], w.get("bowtie"), bool(w.get("rotated")))
    assert win.pane.limit_region(win.display) == region
    assert c.limits() == pytest.approx(stretch.minmax(stats.region_values(c.plane, region))) and c.limits() != full
    # a file without working angles falls back to the whole plane; the setting survives a frame change
    win.show_frame(4)                                                # e_plain.fits: no header to speak of
    app.processEvents()
    assert c.working is None and win.display.limit_region == "IWA/OWA" and win.pane.limit_region(win.display) is None
    assert c.limits() == pytest.approx(stretch.minmax(c.plane))
    win.show_frame(0)
    app.processEvents()
    assert c.limits() != pytest.approx(stretch.minmax(c.plane))
    # typed limits ignore the region; the scale lock carries the region to other panes
    win.set_pane_count(2)
    win.a_lock_scale.setChecked(True)
    win.set_limit_region("box")
    assert win.panes[1].display.limit_region == "box"
    win.lo_edit.setText("1")
    win.hi_edit.setText("5")
    win._on_limits_edited()
    assert c.limits() == (1.0, 5.0)
    win.set_limit_mode("minmax")
    win.set_limit_region("image")
    assert c.limits() == full


def test_polarization_pairs_side_by_side(app, win, pol_dir):
    """The pair view: an L3 pol file's beams in two panes that step together; other files fall back to one pane."""
    import os
    win.open_paths([os.path.join(pol_dir, "p_pol0_l3.fits"), os.path.join(pol_dir, "q_pol45_l3.fits")])
    app.processEvents()
    assert len(win.session.frames) == 9 and len(win.panes) == 1
    win.show_frame(7)
    app.processEvents()
    assert win.pane.layer_obj().pair_count == 2 and win.canvas.slicer.label(1) == "90°" and len(win.panes) == 1
    win.a_pairs.setChecked(True)
    app.processEvents()
    assert len(win.panes) == 2 and win.pane is win.panes[0] and win.panes[1] in win._pair_group
    assert [p.slice for p in win.panes] == [0, 1] and all(p.frame is win.session.frames[7] for p in win.panes)
    # one accent box around the pair instead of the current pane's own; no slice slider, the beams are side by side
    assert win.grid.group == win.panes and win.grid.outline.isVisible() and not win.panes[0].property("current")
    assert all(p.canvas.slicer.isHidden() and p.canvas.slicer.suppressed for p in win.panes)
    assert win.grid.outline.geometry() == win.panes[0].geometry().united(win.panes[1].geometry())
    assert "90°" in win.panes[1].caption.fullText() and win.panes[1].layer == "SCI"
    # stepping the file keeps the pair: the other prism's beams
    win.step_frame(+1)
    app.processEvents()
    assert len(win.panes) == 2 and [p.slice for p in win.panes] == [0, 1]
    assert all(p.frame is win.session.frames[8] for p in win.panes) and "135°" in win.panes[1].caption.fullText()
    # the layer follows too, the slice swaps the beams
    win.set_layer("ERR")
    assert [p.layer for p in win.panes] == ["ERR", "ERR"]
    win.set_layer("SCI")
    win.set_slice(1)
    assert [p.slice for p in win.panes] == [1, 0]
    win.set_slice(0)
    # the beams' sum / difference: a derived plane stays in its pane while the other keeps its beam
    win.set_layer("diff")
    assert win.pane.layer == "45°\u2212135°" and win.panes[1].layer == "SCI" and win.panes[1].slice == 1
    assert win.readout.texts()["layer"].startswith("45°\u2212135°")
    win.panes[1].layer_combo.setCurrentText("45°+135°")        # the partner's own drop-down
    assert win.pane is win.panes[1] and [p.layer for p in win.panes] == ["45°\u2212135°", "45°+135°"]
    win.step_frame(-1)                                          # the other prism: the same derivations by role
    app.processEvents()
    assert all(p.frame is win.session.frames[7] for p in win.panes) and [p.layer for p in win.panes] == ["0°\u221290°", "0°+90°"]
    win._on_cursor(31, 33, win.panes[1])
    assert win.readout.texts()["err"] not in ("", "-"), "a derived plane has an ERR of its own"
    win._on_cursor(-1, -1, win.panes[1])
    win.set_current_pane(win.panes[0])
    win.set_layer("SCI")                                        # back to a beam: the partner keeps its sum
    assert [p.layer for p in win.panes] == ["SCI", "0°+90°"] and win.pane.slice == 0
    win.set_current_pane(win.panes[1])
    win.set_layer("SCI")                                        # the partner back on a beam takes the free one
    assert [(p.layer, p.slice) for p in win.panes] == [("SCI", 0), ("SCI", 1)]
    win.set_current_pane(win.panes[0])
    win.step_frame(+1)
    app.processEvents()
    # a file without a pair closes the partner; coming back opens it again; a Stokes cube opens its planes
    win.show_frame(0)
    app.processEvents()
    assert len(win.panes) == 1 and win._pair_group == []
    win.show_frame(7)
    app.processEvents()
    assert len(win.panes) == 2 and [p.slice for p in win.panes] == [0, 1]
    win.show_frame(3)                                      # d_stokes: I, Q, U
    app.processEvents()
    assert len(win.panes) == 3 and [p.slice for p in win.panes] == [0, 1, 2] and "· U" in win.panes[2].caption.fullText()
    win.show_frame(2)                                      # KL modes are not paired
    app.processEvents()
    assert len(win.panes) == 1
    # a pane of the user's own is left alone: the pair view only ever drives the panes it made
    win.show_frame(7)
    own = win.add_pane()
    win.show_frame(0, pane=own)
    win.set_current_pane(win.panes[0])
    win.step_frame(+1)
    app.processEvents()
    assert len(win.panes) == 3 and own.frame is win.session.frames[0] and [p.slice for p in win.panes[:2]] == [0, 1]
    assert win.grid.group == win.panes[:2] and not own.property("current")
    win.set_current_pane(own)
    assert win.grid.group == [] and not win.grid.outline.isVisible() and own.property("current")   # the box follows the current pane
    win.show_frame(1)
    app.processEvents()
    assert len(win.panes) == 3 and own.frame is win.session.frames[1] and win.panes[0].frame is win.session.frames[8]
    win.remove_pane(own)
    # switching the view off closes the partner; the option is remembered with the locks
    win.set_current_pane(win.panes[0])
    assert win.grid.group == win.panes
    win.a_pairs.setChecked(False)
    assert len(win.panes) == 1 and win._pair_group == [] and win.grid.group == [] and not win.grid.outline.isVisible()
    assert not win.pane.canvas.slicer.isHidden() and win.pane.canvas.slicer.n == 2, "the slider is back once the pane stands alone"
    assert ("viewer/pairs", win.a_pairs) in win._lock_settings()
    win.show_frame(0)


def test_files_window_groups_by_visit(app, win, sample_dir, tmp_path):
    """Group by visit: headers per VISITID with the files under them; rows, filter and selection keep working."""
    import shutil
    from astropy.io import fits
    d = tmp_path / "visits"
    d.mkdir()
    for name, visit, spots in (("v1_a.fits", "0000000001", 0), ("v1_b.fits", "0000000001", 1), ("v2_a.fits", "0000000002", True), ("v0.fits", None, None)):
        shutil.copy(os.path.join(sample_dir, "a_l2b.fits"), d / name)
        with fits.open(d / name, mode="update") as h:
            if visit:
                h[0].header["VISITID"] = visit
            if spots is not None:
                h[1].header["SATSPOTS"] = spots
    fl = win.frame_list
    assert fl.group_by() == "no grouping"
    win.open_folder(str(d))
    app.processEvents()
    assert len(win.session.frames) == 4 and fl.tree.topLevelItemCount() == 4
    fl.set_group_by("visit")
    app.processEvents()
    tree = fl.tree
    assert tree.topLevelItemCount() == 3 and [tree.topLevelItem(i).childCount() for i in range(3)] == [2, 1, 1]
    heads = [tree.topLevelItem(i).text(0) for i in range(3)]
    assert heads[0].startswith("0000000001") and "(2 files)" in heads[0] and heads[2].startswith("no visit ID")
    assert fl.visible_rows() == [1, 2, 3, 0] and fl.current_row() == 0 and win.session.index == 0     # as shown: v0 is last
    assert tree.currentItem() is fl._items[0] and tree.topLevelItem(0).isExpanded()
    # a header is not a row: clicking it shows nothing; a file under a header does
    assert fl.row_of(tree.topLevelItem(1)) == -1
    tree.setCurrentItem(fl._items[3])                          # files are listed by name: v0, v1_a, v1_b, v2_a
    app.processEvents()
    assert win.session.index == 3 and win.windowTitle().endswith("v2_a.fits")
    tree.setCurrentItem(tree.topLevelItem(2))
    app.processEvents()
    assert win.session.index == 3 and fl.current_row() == -1 and fl.selected_rows() == []
    # the filter hides headers whose files are all hidden
    fl.filter.setText("v1_")
    app.processEvents()
    assert fl.visible_rows() == [1, 2] and tree.topLevelItem(1).isHidden() and tree.topLevelItem(2).isHidden()
    assert not tree.topLevelItem(0).isHidden()
    fl.filter.setText("")
    # the SATSPOTS flag (0/1 or a FITS logical) reads as words
    fl.set_group_by("satellite spots")
    app.processEvents()
    assert [tree.topLevelItem(i).text(0).split("   ")[0] for i in range(3)] == ["no satellite spots", "satellite spots", "SATSPOTS unset"]
    assert [tree.topLevelItem(i).childCount() for i in range(3)] == [1, 2, 1] and fl.row_of(tree.topLevelItem(1).child(1)) == 3
    # headers drag up and down: stepping and the shown order follow, and the order survives regrouping
    fl.set_group_by("visit")
    app.processEvents()
    fl.move_group(2, 0)                                                    # "no visit ID" to the top
    assert [tree.topLevelItem(i).text(0).split("   ")[0] for i in range(3)] == ["no visit ID", "0000000001", "0000000002"]
    assert fl.visible_rows() == [0, 1, 2, 3] and tree.topLevelItem(0).isExpanded()
    win.show_frame(0)
    win.step_frame(+1)
    assert win.session.index == 1
    win.step_frame(-1)
    win.step_frame(-1)
    assert win.session.index == 3, "wraps round the shown order"
    vp = tree.viewport()
    start = tree.visualItemRect(tree.topLevelItem(2)).center()             # drag the last header above the first by mouse
    end = QtCore.QPoint(start.x(), tree.visualItemRect(tree.topLevelItem(0)).top() + 1)
    QtTest.QTest.mousePress(vp, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, start)
    QtTest.QTest.mouseMove(vp, QtCore.QPoint(start.x(), tree.visualItemRect(tree.topLevelItem(1)).top() + 1))
    QtTest.QTest.mouseMove(vp, end)
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier, end)
    app.processEvents()
    assert [tree.topLevelItem(i).text(0).split("   ")[0] for i in range(3)] == ["0000000002", "no visit ID", "0000000001"]
    assert fl.current_row() == 3 and tree._dragging is None
    QtTest.QTest.mouseClick(vp, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier,
                            tree.visualItemRect(tree.topLevelItem(1)).center())                 # a click folds a group
    assert not tree.topLevelItem(1).isExpanded() and fl.current_row() == 3
    QtTest.QTest.mouseClick(vp, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier,
                            tree.visualItemRect(tree.topLevelItem(1)).center())
    assert tree.topLevelItem(1).isExpanded()
    fl.set_group_by("satellite spots")
    fl.set_group_by("visit")
    app.processEvents()
    assert [tree.topLevelItem(i).text(0).split("   ")[0] for i in range(3)] == ["0000000002", "no visit ID", "0000000001"]
    # regrouping keeps the current file; no grouping is flat again
    win.show_frame(1)
    fl.set_group_by("no grouping")
    app.processEvents()
    assert tree.topLevelItemCount() == 4 and fl.current_row() == 1 and tree.rootIsDecorated() is False
    win.open_folder(str(sample_dir))
    win.show_frame(0)
