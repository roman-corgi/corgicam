# corgicam — notes for coding agents

A PySide6 FITS viewer for Roman Coronagraph (corgidrp) data: DS9 + gpitv habits, corgidrp file
layout, the same theme engine as `../corgidrp_gui` and `../corgisim_gui` (a copy, on purpose).

## Hard rules
- **Never import corgidrp** (nor modify `../corgidrp`). The viewer reads FITS with astropy only; the
  Roman knowledge it needs (detector areas, DQ bits, CFAM filters, keyword list) is copied into
  `corgicam/core/cgi.py`. After a corgidrp upgrade, compare those tables with
  `corgidrp.detector.detector_areas` and `corgidrp.data.get_flag_to_bit_map()`.
- Python for development and tests: `/opt/anaconda3/envs/corgidrp/bin/python` (PySide6, qtpy,
  astropy, pytest). Qt code imports through `qtpy`. `corgicam/core/` stays Qt-free and unit-tested.
- Speed is a requirement: opening files reads headers only (`core.session.Frame.summarise`), data
  loads on first display, `Session.max_loaded` bounds memory, limits are cached per plane
  (`Frame.limits`), the stretched index plane is cached (`ui.render.IndexCache`) and contrast/bias
  only remap the LUT. Keep per-cursor-move work tiny (no array copies, no re-renders).
- Never call a modal `exec()` from code a test can reach; dialogs use `show()`.
- Ask before committing or pushing.
- Shortcuts: never bind Ctrl+H (Cmd+H on macOS hides the application before Qt sees it); panel toggles use plain
  letters (H header, L files, C crosshair, D DQ, I invert, R reference) like DS9.

## Layout
    corgicam/core/fitsio.py     load(path) -> FitsFile(layers: Layer[name, kind sci|err|dq|other, data 2D/3D, slice labels]); Layer.pair_count (2 beams of an L3 pol cube by DPAMNAME, Stokes planes) drives ViewerWindow._sync_pairs, the automatic pair view (a_pairs, Shift+P, --pairs); pol_derived_layers adds the beams' sum/diff as 2D layers (Layer.derived "sum"/"diff", hdu_index -1, companions err/dq) resolved by FitsFile.layer("sum"), carried over files by role
    corgicam/core/stretch.py    limits(arr, mode), normalise(arr, lo, hi, stretch, contrast, bias), lut(name), inverse_stretch
    corgicam/core/transform.py  ViewTransform: zoom/centre/rotation/flips; image<->screen; affine for QTransform
    corgicam/core/stats.py      region_stats, box, annulus_mask, region_values (limits from a box or the IWA/OWA annulus), row/col cuts, radial_profile, centroid, fmt
    corgicam/core/cgi.py        DETECTOR_AREAS, DQ_BITS, FILTERS, facts(), star_location(), separation(), frame_kind()
    corgicam/core/session.py    Frame (lazy file), Session (list, index, DisplaySettings, LRU)
    corgicam/ui/canvas.py       ImageCanvas: paint through the transform, mouse/keys, overlays, box mode
    corgicam/core/instrument.py train_cells(header, shape) -> the eight optical-train cells; summary(header, shape); tables from corgisim_gui
    corgicam/core/dqstyle.py    DQLayer (bit, colour, alpha, shown) per corgidrp flag; compose(dq, layers) -> RGBA; to_list/from_list for settings
    corgicam/core/recipes.py    recipes(headers) -> Recipe(key, hdu, raw, data) from RECIPE/RECIPE<n>; tokens(obj) -> (kind, text) JSON tokens
    corgicam/core/gaussfit.py   aperture(arr, xc, yc, r) -> box with NaN corners; fit(sub) / fit_aperture(arr, xc, yc, r) -> 2D Gaussian + bg (scipy)
    corgicam/core/compass.py    sky_axes(wcs, x, y) -> N/E unit vectors in image pixels; detector_axes(header) (corgidrp northup HISTORY line)
    corgicam/core/calib.py      describe(FitsFile) -> CalCard | None for corgidrp calibration products (DATATYPE -> BUILDERS): big values, facts, note,
                                Curves / Scatter / Table; CalCard.image = keep the canvas and show a banner (IMAGE_TYPES). Cached in FitsFile.extras.
                                fitsio keeps BinTable HDUs as FitsFile.tables (a table-only file has layers == [] and sci None)
    corgicam/ui/calib_view.py   CalibrationView (QScrollArea page for a CalCard), CurvesPlot, ScatterMap; ViewPane.banner / card_view, ViewPane._show_card
    corgicam/ui/panels.py       CutsPanel radial mode: width (annulus px) + radial_show, CutsPanel.radial = last stats.radial_profile dict,
                                set_plane(..., working) marks IWA/OWA; ViewerWindow.a_radial (Radial button, not a mouse mode) <-> _sync_radial
    corgicam/ui/panels.py       ReadoutStrip (DS9 info strip above the image; first block = core.instrument.identity rows target/level/mode/visit/frame, object/layer/wcs fields kept hidden for texts()), Panner, Magnifier, ColorBar, CutsPanel/ProfilePlot, StatsPanel, FrameList (Group by visit/target/level: header items with no UserRole row, FrameList.row_of; _items stays the flat per-row list)
    corgicam/ui/header_view.py  HeaderTable, HeaderPanel (HDU drop-down, filter, copy; tables built lazily)
    corgicam/ui/recipe_window.py RecipeWindow: non-modal tool window, a tab per recipe, JSON coloured per token kind from the palette, steps as `step_label` boxes (J)
    corgicam/ui/dq_dialog.py    DQOverlayDialog: non-modal per-bit show/colour/opacity rows (Overlay > DQ overlay colours…)
    corgicam/ui/pane.py         ViewPane (bar with caption, layer drop-down and ✕, over an ImageCanvas; frame/layer/slice/display of its own) and PaneGrid (set_group: a GroupOutline over several panes, the current box of the pair view)
    corgicam/ui/instrument_panel.py  OpticalTrainStrip + InstrumentPanel (corgisim_gui's Setup View strip, from the header); ui/glyphs.py paints the elements
    corgicam/ui/widgets/flow.py  FlowLayout (copied from corgidrp_gui): the recipe window's step boxes wrap onto rows
    corgicam/ui/widgets/collapsible.py  CollapsibleSection (bottom sections that fold to their bar)
    corgicam/ui/widgets/popover.py  Popover + PopoverTab: a panel floating over the image above an anchor (the display controls)
    corgicam/ui/widgets/docks.py  DockTitleBar (Qt-drawn dock title) and DockSnapper (our own edge snap: Qt's drop
                                  detection does not fire for a dragged floating dock on macOS; dock animations are off)
    corgicam/ui/viewer_window.py  ViewerWindow: DS9 top row (panner, magnifier, Info with the file name on its bar), canvas, colour
                                  bar, folding instrument section; Header, Files and Cuts are QDockWidgets that float by default and
                                  snap to the edges (H / L / T); app.py: CLI
    tools/render_windows.py     screenshots per theme; tests/conftest.py builds synthetic corgidrp-like files

## Conventions
- Pixel coordinates are 0-based (numpy `arr[y, x]`, corgidrp's STARLOCX/Y, else EACQ_COL/ROW in the same frame); the readout strip can show
  FITS 1-based. Δx, Δy are from the star (STARLOCX/Y), or from a point set with `R` (`ViewerWindow.set_reference`). Image y points up on screen (ViewTransform flips it).
- Themes: widget properties `role="section|panel|primary|readout|readout_key|readout_value|readout_block|readout_rule|tool_caption|tool_value|log|data|hint"`,
  `QLabel[chip=...]`; the QSS template got `QSlider`, readout, toolbar caption, `section_bar`, `collapser`, `canvas_frame`,
  `canvas_tools` and `readout_file` rules at its end.
- The top row is `ViewerWindow.sec_top` (a CollapsibleSection, folded on every launch like every panel: `_restore_state` restores geometry, dock placement and toggles but never what was open; `reset_layout` is that layout); folded, `ImageCanvas.pill` (ReadoutPill, same roles as the
  zoom tools) shows the cursor readout on the hovered pane (`_sync_pills`; off with `a_pill`, the Overlay popover's Readout toggle).
- The zoom (with rotation and flips) and the − + Fit 1:1 buttons are `ImageCanvas.tools` (`ZoomTools`, roles `canvas_tools`,
  `canvas_tool_text`, `canvas_tool`), a translucent pill in the canvas's top-right corner; not in the toolbar.
- Colour maps live in `core/stretch._ANCHORS`; "roman2" (blue) and "roman4" (red) are first, designed in OKLab (purple shadows;
  roman2 lightness-linear, roman4's lightness bent by up to 0.12 so the bright end stays red) by `tools/make_roman_cmap.py [roman2|roman4]`, stored as 65 anchors; "roman" is the plain RGB ramp.
  The default `DisplaySettings.cmap` is `stretch.AUTO_CMAP` ("auto"): `ViewPane.present` sets `ImageCanvas.auto_cmap` from
  `cgi.default_cmap(header)` (Band 4 -> roman4, else roman2) and `ImageCanvas.lut()`/`cmap_name()` resolve it.
- A cube's slice control is `ImageCanvas.slicer` (`SliceSlider`, hand-painted, left edge), fed by `ViewPane.present`
  through `set_slices`; its `slice_requested` is wired per pane in `_new_pane`. There is no toolbar slice group.
- Compass roses are drawn by `ImageCanvas._draw_rose` from `sky_axes`/`det_axes` (unit vectors in image pixels from
  `core/compass.py`, set by `ViewPane.present` with the layer's header); colours sky = ok, detector = warn. The letters are hit targets (`_rose_hits`, filled while painting): `ImageCanvas.axis_up`
  rotates the view so that axis points up; `ViewTransform.rotation` is a float in degrees (any angle).
- The Display and Overlay popovers share the colour bar as anchor (`Popover(align="left"/"right")`); the Overlay one holds
  `overlay_toggles` (QToolButtons, role `overlay_toggle`) two-way bound to the overlay actions.
- Panes: `ViewerWindow.pane` is the current pane, `win.canvas` is a property for its canvas, `win.display` its
  DisplaySettings (`session.display` is kept pointing at it); other panes get copies, and `_propagate_display` applies
  the locked fields. A pane's layer and slice live on the pane (`Frame.plane_at/plane_of_at/limits_at`), never on
  the Frame, so one file can be shown twice. Per-pane canvas signals are connected in `_new_pane` with the pane bound.
- The DQ overlay is per bit (`core/dqstyle.compose` -> `render.rgba_to_qimage`, cached in `ImageCanvas._dq_image`); the layer list
  is saved as JSON under `viewer/dq_layers`.
- Tool windows (DQ colours, Recipe) are created on first use, kept on the ViewerWindow (`dq_dialog`, `recipe_window`) and
  refreshed from `show_frame` only while visible; the Recipe window recolours in `theme_changed` (its colours are inline HTML).
- The instrument strip sits in a `QScrollArea` (`InstrumentPanel.scroll`) at its full width: a narrow window scrolls it sideways.
- Menus are File, Frame, View (zoom, orientation, panes, locks, a Panels submenu), Theme, Help. Scale/colour/overlay actions are
  not in any menu: `_build_menus` adds them to the window with `addActions` so their shortcuts work; the Display popover's
  radio groups (`stretch_group` etc.) are built with `_radio_menu(None, ...)`.
- Display limits can come from a region (`DisplaySettings.limit_region` in `stretch.LIMIT_REGIONS`: image, box, IWA/OWA):
  `ViewPane.limit_region` turns the pane's box or `canvas.working` into a `stats.region_values` spec, `Frame.limits_at`
  caches per region (the cache is cleared past 512 entries since a dragged box makes one per step), `present` computes the
  working angles before the limits, and `_on_box` re-applies the display while a box is dragged. User limits ignore the region.
- Panels that are folded must stay cheap: `HeaderPanel` and `InstrumentPanel` store the file and refresh on `showEvent`.
- Overlay colours come from the theme palette: star = action, crosshair/regions = secondary, box/DQ/aperture = warn, fit ellipse = action.
- The IWA/OWA overlay is `ImageCanvas.working` (from `instrument.dark_hole_pixels(header, star)`, set in `ViewPane.present`),
  drawn by `_draw_working` in fixed red/blue by band (`WORKING_RED`/`WORKING_BLUE`), toggled by `a_working` (W).
- Canvas modes are pan, box and fit (`MODES`); fit mode drags a circle (`ImageCanvas.set_aperture`, `aperture_changed` on release),
  `ViewerWindow._refit` fits on the current plane and fills `FitPanel` (`fit_section` of the Cuts window, shown instead of `stats_section` while a fit exists; a box and a circle clear each other).
