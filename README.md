# corgicam

A FITS viewer for Roman Coronagraph data, in the spirit of SAOImage DS9 and GPI's gpitv, built for
the files [corgidrp](https://github.com/roman-corgi/corgidrp) reads and writes. It does not import
corgidrp: any environment with astropy, numpy, PySide6 and qtpy can run it, next to the data.

- **corgidrp-aware files** - the image, `ERR` and `DQ` extensions (and any extra ones, `KL_THRU`,
  `CT_THRU`, ...) are layers of one file; cubes keep their slice axis with labels from the header
  (KL modes, Stokes I/Q/U/V, wavelengths); the ERR term axis is squeezed away.
- **Panes** - up to nine tiled views: Ctrl+N adds a pane of the file (pick its extension in the pane's
  drop-down), a cube's slices side by side (Shift+E), several files (Files window), or the same file
  twice at different slices; DS9-style locks for pan/zoom,
  scale, colour, slice, file stepping and cursor
- **Roman readout** - cursor value with ERR and decoded DQ flags; separation from the star
  (`STARLOCX/Y`) in pixels, mas and λ/D (from `PLTSCALE` and the CFAM filter); detector regions on
  L1 full frames (image area, prescan, overscans); a header summary (level, mode, masks, filter,
  exposure, gain, roll...) and the HISTORY.
- **DS9 habits** - scale menu (linear/log/sqrt/squared/asinh/sinh/histeq; minmax/zscale/percentiles/
  user), colour maps with invert, right-drag contrast/bias, panner, magnifier, colour bar, zoom
  levels, rotate/flip, header window with an HDU drop-down (floats, snaps to the viewer's edge), blink, PNG export; an instrument-configuration strip (the
  optical train as in corgisim_gui's Setup View, read from the header).
- **gpitv habits** - row/column cuts that follow the cursor, radial profile about the star (the Radial
  button: mean, std or median in annuli of a chosen width, with the IWA/OWA marked), histogram,
  box statistics with centroid.
- **Calibration products** - a k gain, flux calibration factor, detector parameters, astrometric
  calibration, non-linearity table, dispersion model… show as a card (the values in large type, an
  explanation, curves, scatter maps and tables) instead of pixels; darks, flats, bad-pixel and noise
  maps keep the image under a one-line banner.
- **Fast with many files** - adding files reads headers only; data loads when a file is shown and a
  small LRU keeps the last dozen in memory; display limits are cached per plane; the stretched plane
  is cached so contrast/bias and colour-map changes re-index instead of recomputing. Flip through a
  folder with space/backspace, filter the list, keep zoom/pan and scale across files.
- **Themes** - the corgidrp_gui / corgisim_gui style systems (Roman, Console, Neon, Homepage '98,
  Midnight), switchable from the Theme menu.
- **Remote** - runs on the machine with the data and displays on your laptop through xpra, exactly
  like corgidrp_gui: see [docs/remote_xpra.md](docs/remote_xpra.md).

![Roman theme](docs/screenshots/roman_viewer.png)

## Install

    git clone git@github.com:roman-corgi/corgicam.git
    conda activate corgidrp            # or any env with astropy, numpy, PySide6, qtpy, jinja2
    pip install -e corgicam
    corgicam data/*.fits               # files and/or folders; -r walks folders
    corgicam --help

Options: `--theme`, `--stretch`, `--limits`, `--region image|box|IWA/OWA`, `--cmap`, `--layer err|dq|sum|diff`, `--frame N`, `--pairs`, `-r`.

## Use

See the [user guide](docs/user_guide.md). Help > Mouse and keys lists the bindings; the short
version: left drag pans, right drag sets contrast/bias, wheel zooms about the cursor, space and
backspace step through the files, `.` and `,` step through a cube, `0` fits, `1` is 1:1, `C` toggles
the crosshair, `D` the DQ overlay (Overlay > DQ overlay colours… styles each flag), `R` sets the Δ reference,
`H` opens the header window, `L` the file list, `T` cuts and statistics.

## Icon

The coronagraph icon (black occulted disc, blue arc, red planet) lives in `corgicam/icons` (`corgicam.png` master, `png/` sizes, `corgicam.ico` for
Windows, `corgicam.icns` for macOS, `corgicam.desktop` for Linux menus); `tools/make_icons.py`
rebuilds them from `original.png`. The running app sets it as its window, taskbar and Dock icon on
every platform. For a Linux menu entry copy `corgicam.desktop` to `~/.local/share/applications/` and
the PNGs to `~/.local/share/icons/hicolor/<size>x<size>/apps/corgicam.png`; for a macOS bundle or a
Windows installer point PyInstaller (or similar) at the `.icns` / `.ico`.

## Tests

    python -m pytest -q          # seconds, offscreen; synthetic corgidrp-like files
    python tools/render_windows.py       # screenshots per theme into docs/screenshots

## Layout

    corgicam/core/      Qt-free: fitsio (layers, cubes), stretch (limits, stretches, LUTs), transform (view
                        geometry), stats (regions, cuts, profiles), cgi (Roman tables), session (frames, LRU)
    corgicam/ui/        canvas, panels (readout strip, panner, magnifier, colour bar, cuts, statistics, file
                        list), header_view, instrument_panel + glyphs, viewer_window, render (numpy -> QImage),
                        base.ThemedWindow, widgets/ (themed, collapsible)
    corgicam/themes/ fonts/ theming.py    the shared theme engine (copied from corgisim_gui)
    tests/ tools/ docs/

## Next

The viewer is the base for corgidrp-specific tools: polarimetry (beam pairs, Stokes/Q-phi, vectors),
spectroscopy (traces, extracted spectra), satellite spots and dark-hole contrast overlays, KL-mode
comparisons, regions in DS9 format, WCS compass. Open an issue or a branch per feature.
