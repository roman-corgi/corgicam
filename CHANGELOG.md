# Changelog

## Unreleased
- Star position for L3+ pol cutouts: without `STARLOCX/Y` on the cutout, the cutout centre (the split centre), no longer
  `EACQ_COL/ROW` or CRPIX even when they fall on the cutout. CAR152's simulated `EACQ` (541.1, 499.5) sits 13 px from the
  recipe's split centre (528, 504), which put the star marker and the IWA/OWA rings 13 px off the beam.
- Polarimetry L1/L2a/L2b frames: the star marker is drawn on both beams instead of at `EACQ_COL/ROW` between them
  (`cgi.star_locations`, `nearest_star`; `star_location` gives the first beam); the readout and the fit's Δ use the
  nearer beam; Centre on star alternates between the beams.
- Polarimetry L1/L2a/L2b frames: the IWA/OWA overlay draws a pair of rings on each beam (labelled 0°/90°, 45°/135°)
  where `split_image_by_polarization_state` crops them with the recipe settings (centre 528, 504; 7.85″;
  `cgi.pol_beam_centres`), shifted onto L1 full frames; the IWA/OWA limit region covers both beams (`"annuli"`).
- L4 throughput: a file with `KL_THRU` (and `CT_THRU`) lists **Throughput** in the pane's extension drop-down in
  place of those two; picking it shows a card instead of the image (`core/throughput.py` builds it: headline values,
  KLIP throughput, core throughput and FWHM against separation, tables of the values). The pane's KL mode is drawn
  heavier and follows the slice keys; stepping files stays on Throughput. `Curves` gained `vlines` and `highlight`,
  `CalCard` a `kind`; a flat curve now sits mid-plot; the readout names a card instead of saying "unreadable".
- Panes: with several panes each has its own colour bar (`ViewPane.colorbar`, repainted on the canvas's new `rendered`
  signal); View > Colour bar in each pane (remembered) turns them off.
- The Display and Overlay panels open one at a time: opening one closes the other.
- Cuts window: with several panes the radial profile plots every pane's (DQ panes left out), in the Okabe-Ito colours
  by pane, labelled "pane number: distinct part of the file name" (`session.distinct_parts`); "all panes" turns it off.
  x/y bound boxes fix the plot's ranges per cut mode (`ProfilePlot.set_bounds`, `CutsPanel.set_bounds`).
- Files window: right-click > **Subtract from the current image** adds the current pane's image minus that file's
  matching plane as a new extension of the current file (`Frame.subtract`; ERR in quadrature, DQ union), kept for the
  session; a warning when the sizes differ.
- Cuts window: the radial profile is computed once per plane, centre and annulus width; display limits and cursor
  moves no longer recompute it. It draws a horizontal line at zero (`ProfilePlot` `hlines`).
- Lock across panes > Scale and limits now shares the limit values, not just the limit mode: the pane selected when the
  lock is turned on leads (`ViewPane.limits_from`, `shared_limits`) and every pane showing the same extension takes its
  limits. The lock starts off at every launch (no longer remembered) and turns off when its pane closes.
- Polarization pairs: an L3 pol frame's two slices are labelled by the prism (`DPAMNAME` POL0: 0°/90°, POL45:
  45°/135°), and **Polarization pairs side by side** (Shift+P, `--pairs`) shows them in two bound panes that step
  files, layers and slices together; Stokes cubes open a pane per plane; other files return to one pane. The
  current-pane box surrounds the whole pair (`PaneGrid.set_group`, a `GroupOutline` over the panes).
- A pol frame gets two derived layers, the beams' sum (`0°+90°`) and difference (`0°−90°`, `45°−135°`: raw Q / U), with
  ERR in quadrature and the union of the DQ flags; `--layer sum|diff`. In the pair view a pane on a derived plane keeps
  it across files while the others keep their beams.
- Combo boxes open Fusion's drop-down list below the box (`combobox-popup: 0`) instead of the overlay popup that
  clipped the pane's layer list behind a scroller strip.
- Star position for L3 pol cutouts: corgidrp's `split_image_by_polarization_state` leaves the full-frame `EACQ_COL/ROW`,
  `CRPIX1/2` and `STARLOCX/Y` in place (roman-corgi/corgidrp issues 1105, 1106), so when they point off a pol cutout the
  star, the IWA/OWA rings, the separation readout and the radial profile use the cutout's centre ("pol cutout centre").
- Thicker star marker and IWA/OWA rings, bolder 12 px ring labels.
- Files window: **Group by** visit ID (`VISITID`), target, level or the `SATSPOTS` flag folds the list under headers (remembered);
  headers drag up and down, and file stepping follows the list as shown (filtered, grouped, as dragged).
- Recipe window: clicking a step scrolls the JSON so that step starts at the top of the view.
- Pair view: the bound panes hide their slice slider (the slices are side by side).
- Fit mode: the Fit button opens the Cuts window in a Gaussian-fit view that shows the data cutout beside the fitted
  model (same grid, colour map, stretch and limits; `gaussfit.cutouts`) instead of a plot; Pan or Box clears the circle
  and the fit overlay and restores the cut.
- Info panel: the first block is now target, level, mode, visit and frame size (`instrument.identity`), legible instead of
  one elided object line; the layer and WCS rows are gone (the pane bar has the layer). The instrument panel keeps the
  optical facts (filter, λ/D, dark hole, DPAM, exposure), drops the roll (the compass has it), and scrolls them with the strip.
- Clicking a pane makes its file the current one for stepping and the Files window.
- Radial analysis: a **Radial** toolbar button (Shift+T) opens the Cuts window on the radial profile, now the mean with a
  ±1σ band, the mean, std or median alone, or the median with the band, in annuli of a chosen width (`stats.radial_profile`
  gained `median` and `edges`); the IWA and OWA are marked and the axis label gives 1 λ/D in pixels. `ProfilePlot` can
  draw a band, extra series and labelled vertical lines.
- Calibration products: `core/calib.py` describes every corgidrp `DATATYPE` as a card (headline values, facts, an
  explanation, curves, scatter maps, tables) and `ui/calib_view.py` draws it; a pane shows the card in place of the
  image for products that are not images (k gain, flux calibration, detector parameters, astrometric calibration,
  non-linearity, FPAM/FSAM and Mueller matrices, traps, core-throughput map, ND sweet spot and spectroscopy, spectral
  flux calibration, line spread, centroids, dispersion model, filter offsets) and a banner over the image for those
  that are (dark, flat, bad-pixel map, noise maps, core-throughput PSF cube, slit transmission). The loader keeps binary
  tables (`FitsFile.tables`) so table-only products open; noise-map slices are labelled FPN / CIC / dark current; the
  Files window shows the `DATATYPE`. The astrometric card draws the distortion as an arrow map (`calib.distortion_field`
  follows corgidrp's `transform_coeff_to_map`; `VectorMap`) with the largest shift in large type.

## 0.1.0 - 2026-11-17
First prototype: corgidrp-aware FITS loading (SCI/ERR/DQ/extra layers, KL/Stokes/wavelength cubes),
DS9-style scaling, colour maps, contrast/bias, zoom/pan/rotate/flip, panner, magnifier, colour bar,
header browser, blink, PNG export; gpitv-style cuts, radial profile, histogram, box statistics;
Roman readout (ERR, DQ flags, separation in mas and λ/D, detector regions, header facts); lazy file
list with LRU cache; five themes; xpra remote recipe; 20 offscreen tests.
- Layout reworked after the first look: DS9's top row (panner, magnifier, readout with x, y, Δx, Δy from the star or a
  point set with `R`, value, ERR, DQ, r, PA, WCS, zoom), display limits beside the colour bar, the header browser and
  the file list as windows of their own that snap to the viewer's edges (HDU drop-down in the header), the
  cuts/statistics section and a corgisim_gui-style instrument configuration strip folding at the bottom; sibling-GUI
  panel styling.
- Scale, limits, colour map and invert live in a popover that opens from a tab at the centre of the colour bar and
  floats over the image (`S`).
- Design pass on the top of the window: the readout is three aligned blocks (identity and sky; cursor x, y, value,
  ERR, DQ; Δx, Δy, r, PA from the reference) with muted right-aligned keys and fixed data columns; the toolbar lost
  the ◀ ▶ and Display buttons and got a captioned Layer group with a slice group (axis, slider, "KL 4 · 2/3") for
  cubes; the zoom, rotation and flips are a badge in the image's top-right corner instead of a toolbar label.
- The readout section is "Info" with the file name on its title bar; the zoom readout and the − + Fit 1:1 buttons
  float in the image's top-right corner (gone from the toolbar); Cuts and statistics is a third dock window (`T`)
  like Header and Files; the Files window got Open folder… (shows that folder only) and Add files… buttons.
- "roman" colour map (black, Roman navy, Roman light blue, white); then "roman2", perceptually uniform (OKLab lightness
  linear, purple-tinged shadows, Roman light blue mid-tones; `tools/make_roman_cmap.py`), became the default.
- Panes (View menu): up to nine tiled views, each with its own file, layer and slice; Add pane (Ctrl+N, then pick the
  extension on the pane's bar), Extensions side by side, Cube slices side by side (Shift+E), Files side by side (Files window); locks across panes for pan/zoom, scale and
  limits, colour, cube slice, file stepping and cursor (per-pane display settings when a lock is off); the readout and
  magnifier follow the pane under the mouse, everything else the current pane (`ui/pane.py`).
- The top row (panner, magnifier, Info) folds upward (Ctrl+P); folded, the cursor readout floats as a translucent
  pill in the image's top-left corner.
- A cube's slices are a translucent vertical slider on the left edge of the pane's image (axis name, a tick per slice,
  a knob with the slice label, the position); the toolbar's slice group is gone.
- Colour map "auto" (the new default) picks the map from the file's band: the blue "roman2" for Band 1 and the
  spectroscopy bands, the new red "roman4" (purple shadows, crimson mid-tones, vermilion bright end; OKLab, lightness bent by up to 0.12 to hold the red)
  for Band 4.
- Compass roses in the bottom corners of each pane: north/east from the WCS (green, left) and the detector's X/Y
  (amber, right; rotated for north-up L3+ products using corgidrp's HISTORY line), following rotation and flips;
  `core/compass.py`.
- A **Recipe** window (`J`, Recipe button, Panels menu): the corgidrp recipe(s) in the header (`RECIPE`, `RECIPE2`...,
  `NRECIPES`) as colour-coded JSON, one tab per recipe with name and inputs and the steps as corgidrp_gui-style boxes (click one to jump to it); Copy JSON and Save as…;
  `core/recipes.py`, `ui/recipe_window.py`.
- Every launch opens with every panel folded or hidden (the top row included); the window size, dock placement, overlay
  choices and locks are still remembered. Panels > Reset layout gives that layout.
- The menu bar is File, Frame, View, Theme and Help: the Zoom items and the panel toggles moved under View, and the Scale,
  Color, Overlay and Panels menus are gone (the Display and Overlay popovers, the toolbar and the section bars drive those;
  every shortcut still works).
- The star position falls back to the acquisition keywords `EACQ_COL/ROW` when `STARLOCX/Y` are absent (-999 = unset).
- An IWA/OWA overlay (`W`, Overlay popover): the coronagraph's working angles about the star as circles, or bowtie wedges
  for the SPC spectroscopy masks; red on Band 1, blue on Band 4; `core/instrument.dark_hole_pixels`.
- Limits gained 99.99 % and 99.9 %.
- The Open folder… and Add files… dialogs start in the last folder opened (or the last file's folder), remembered between runs.
- The compass letters N, E, X and Y are buttons: a click rotates the view so that axis points up; the view's rotation can
  now be any angle (the Zoom menu still steps by 90°) and both roses draw their arrows the same length.
- A Clear button in the Files window empties the list (File > Close all).
- A **Fit** tool beside Pan and Box: drag a circular aperture (a click reuses the last radius), an elliptical 2D Gaussian
  plus background is fitted inside it (`core/gaussfit.py`, scipy curve_fit; the box corners outside the circle are NaN)
  and drawn as its FWHM ellipse; a Gaussian fit block in the Cuts window gives centre ± error, Δ from the star, FWHM,
  PA, peak, background, flux and residual, shown instead of Statistics while the fit exists; Esc clears it.
- Drawing a box opens the Cuts window on the histogram, which now covers the box while there is one.
- The Overlay popover's Readout toggle turns the floating cursor readout (folded top row) off and on.
- The instrument strip keeps its cells at full size and scrolls sideways when the viewer is too narrow.
- Display popover: a **Region** choice for the limits: the whole image, the pane's box (limits follow the box as it is
  dragged) or the IWA/OWA annulus/bowtie from the header (`DisplaySettings.limit_region`, `stats.region_values`;
  `--region` on the command line).
- An **Overlay** popover (`O`) beside the Display one: toggle buttons for crosshair, star, regions, DQ, the two
  compass roses and 1-based coordinates, plus the DQ colours and Δ reference buttons.
- The Layer drop-down moved from the toolbar to each pane's bar: every pane picks its own extension.
- Files window: a right-click no longer shows the row; its menu has Show in the current pane, Open in a new pane,
  Show side by side and Remove.
- DQ overlay per flag bit: Overlay > "DQ overlay colours…" chooses, for each corgidrp flag, whether it is drawn, its
  colour and its opacity, with pixel counts for the current frame; remembered between runs (`core/dqstyle.py`).
