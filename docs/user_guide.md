# corgicam user guide

## Opening files
`corgicam a.fits b.fits folder/` opens files and every FITS file in a folder (`-r` recurses). In the
app: File > Open files / Open folder (which shows that folder only), Open recent, the buttons in the
Files window, or drop files and folders onto the window. Adding
files only reads headers, so a folder of a thousand frames lists instantly; a file is read when you
show it, and the last dozen stay in memory.

The **Files** window (`L`, the Files button, or View > Panels) lists name, level, mode,
filter, DPAM, exposure and shape. Type in the filter box to narrow the list (next/previous then step
through the visible files only). Delete removes selected files from the list; File > Close all empties
it. The status bar always shows where you are in the list (4/62) and how many files are in memory.

## Layers and cubes
The **Layer** drop-down on each pane's bar switches that pane between the file's image extensions:
SCI, ERR, DQ and any extra image HDU (KL_THRU, CT_THRU, PTC...), so one pane can show ERR while
another shows SCI. For cubes a translucent slider floats on the left edge of the pane's image: the
axis name on top, a tick per slice, a knob at the current slice with its label beside it ("KL 4") and
the position ("2/3") at the bottom. Drag the knob or click a tick to pick a slice, scroll over it to
step; the pane's bar and the readout's Layer row repeat the slice. Short cubes get a short slider,
long ones use the pane's height.
Slices are KL modes (`KLMODEi`), Stokes I/Q/U/V (`CTYPE3 = STOKES`), wavelengths (`CTYPE3 = WAVE`), the
two beams of an L3 polarimetry frame (a 2-slice cube with `DPAMNAME` POL0 or POL45: 0°/90° or 45°/135°) or
plain indices; `.` and `,` step through them. A pol frame also gets two layers computed from its beams, in
the layer drop-down after DQ: their **sum** (`0°+90°`, the total intensity through the prism) and their
**difference** (`0°−90°` or `45°−135°`, the polarized intensity along the prism axis: the raw Q or U before
corgidrp's Mueller-matrix step). They are NaN wherever either beam is blank, carry an ERR added in
quadrature and the union of the beams' DQ flags, and `--layer sum|diff` opens them from the command line. ERR cubes carry the SCI labels; a 2D ERR with several
error terms shows them as "term i".

## Scale and colour
Click the small **display** tab at the centre of the colour bar (or press `S`, or View > Panels > Display
controls) and a panel opens over the image, without moving anything else, with:
**Scale** (stretch): linear, log, sqrt, squared, asinh, sinh, histeq (DS9's definitions).
**Limits**: minmax, zscale, 99.99/99.9/99.5/99/98/95/90 % (symmetric cuts), user. The two boxes beside the
colour bar always show the limits in use; type a value in either and press Enter to set your own
(Limits switches to user). **Region**: which pixels the limit mode looks at: *image* (the whole plane),
*box* (the box drawn with the Box tool on that pane; choosing it with no box arms the Box tool, and the limits
follow the box as you drag it) or *IWA/OWA* (the pixels between the coronagraph's inner and outer working
angles, the same annulus or bowtie the IWA/OWA overlay draws; a file whose header gives none falls back to
the whole image). Typed user limits ignore the region. **Map**: auto (the default: picks the map from the file's band, see
below), roman2 (perceptually uniform, black through purple-tinged Roman navy and Roman light blue
to white), roman4 (its Band 4 partner: purple shadows, crimson mid-tones, a vermilion bright end that only runs to white at the very top; its lightness bends by up to 0.12 to hold the red),
roman (the plain navy-to-light-blue ramp), grey, inferno, viridis, magma, cividis, heat, cool,
rainbow, bb, a, sls, ink (white to navy), coolwarm, theme; **Invert** flips it. With **auto**, Band
1 (1F, 1A, 1B, 1C) and the spectroscopy bands get the blue roman2 and Band 4 (4F, 4A, 4B, 4C) the
red roman4, read from `CFAMNAME`; a file without a filter is blue. The default scale is linear. Right-drag
on the image changes contrast (up/down) and bias (left/right) like DS9; the panel's Reset button
undoes it. There are no Scale or Color menus: the popover is the one place for these.
Scale, limits and colours are shared by all files, so flipping through a sequence compares like
with like.

## Zoom and orientation
Wheel zooms about the cursor; `+`/`-` step through DS9's zoom levels (also the − and + buttons in
the image's top-right corner, beside Fit, 1:1 and the zoom readout);
`0` or Fit fits, `1` or 1:1 is one screen pixel per image pixel; arrows pan; double-click centres on
a point; the **Panner** shows the whole image with the visible area outlined (click or drag it). The
current zoom is written in the top-right corner of the image ("10.8×"), with "rot 90°" and "flip X" /
"flip Y" when the orientation is changed under View > Rotate / Flip; Centre on star jumps to
`STARLOCX/Y`. View > "Keep zoom and pan across files" (on by default) keeps the view when the
next file has the same shape.

## Info
The top row is DS9's, and it folds upward like the bottom sections (click its bar, Ctrl+P, or
View > Panels). A first run starts with it folded, like every other panel, so the window is the image alone; folded, the cursor readout (X, Y, value, ERR, DQ, Δ, r, PA) floats on the image under
the mouse instead. Open, it holds the **Panner** (whole image, visible area outlined; click or drag it), the
**Magnifier** (pixels around the cursor; `C` toggles a crosshair) and **Info**, three blocks of
key/value rows with the file name on its title bar (long names are elided in the middle; the full
path is the tooltip). The first block identifies what is shown: target, data level (with the product
type), mode (the coronagraph mode and band, or the mechanism names; hover for the raw `*NAME` keywords),
visit type (hover for the visit ID) and the frame size with what it is (full frame, image area, cutout).
The layer and its slice are on the pane's bar; the roll is on the compass rose. The second is
the cursor: X, Y (0-based, numpy `arr[y, x]`; the Overlay panel's 1-based toggle switches), the value, ERR and
DQ (value and decoded corgidrp flags) under it. The third measures from the reference point: Δx, Δy
in pixels, r in pixels, mas (from `PLTSCALE`, default 21.8 mas/px) and λ/D (from the CFAM filter),
the position angle, and what the reference is: the star (`STARLOCX/Y`, or `EACQ_COL/ROW` without them), a point set with `R` at the
cursor (Shift+R goes back to the star), or the image centre when there is no star.

## Header window
`H`, the Header button or View > Panels > Header window opens the header browser as a window of its own
next to the viewer. Its drop-down picks the HDU (Primary, SCI, ERR, DQ, ...), the filter box narrows
the rows, Copy puts the header on the clipboard. Drag the window by its title bar to the left or right
edge of the viewer: an outline shows where it will land, and releasing there snaps it in as a side panel; drag it out again (or double-click its title) to
float it. The Files window behaves the same way. Snapping needs room: if the viewer is too narrow to hold
the window beside the image, Qt leaves it floating, so widen the viewer first. The display limits sit left and right of the colour
bar under the image (editable when Limits is "user").

## Recipe window
`J`, the Recipe button or View > Panels > Recipe window opens the corgidrp recipe(s) recorded in the file's
header in a window of its own (it does not snap). corgidrp's walker stores the recipe it ran as JSON in
the `RECIPE` keyword of the image extension, and a chain of recipes as `RECIPE`, `RECIPE2`, ... with
`NRECIPES`; the window shows one tab per recipe (oldest first) with the recipe's name, step and input
counts and its steps as a row of boxes (as in corgidrp_gui's status console; hover one for its keywords,
click it to jump to it in the JSON: the step scrolls to the top of the view with its name selected) over the pretty-printed JSON, coloured by kind: keys in the theme's
primary colour, strings green, numbers amber, true/false/null in the action colour. Copy JSON puts the shown
recipe on the clipboard, Save as… writes it to a .json file (ready to feed back to corgidrp). The window
follows the current frame while it is open; a mock placeholder ("Mock") is shown as text.

## Instrument configuration
The **Instrument configuration** section at the bottom (Ctrl+I, or the Instrument button) draws
the optical train as in corgisim_gui's Setup View - DM1/DM2, SPAM, FPAM, LSAM, FSAM, CFAM, DPAM,
EXCAM - from the `*NAME` mechanism keywords, with the filter and λ/D, the dark hole, the DPAM element,
exposure, gain and photon counting beside it; the strip keeps its full width and the whole row,
facts included, gets a scroll bar under it when the viewer is narrower. A cell shows "?" when the
header lacks that keyword. Hover a cell for the keyword behind it. Target, level, mode, visit and
frame size are in the Info panel at the top.

## Panes: several images side by side
The View menu tiles the image area into up to nine **panes**, each showing a file at a layer and a
slice of its own (DS9's tiled frames). **Add pane** (Ctrl+N) opens another view of the
current file; then pick its extension in the drop-down on the pane's bar, step its slice, or select
another file in the Files window: the
toolbar, readout, panner, colour bar, cuts and header follow the *current* pane, the one with the
accent border (click a pane to make it current; Ctrl+Shift+W or its ✕ removes it). Three shortcuts
set the panes up at once: **Extensions side by side** shows SCI, ERR, DQ and the other image
extensions of the current file; **Cube slices side by side** (Shift+E) shows up to nine slices of
the current cube, from the current slice on; **Files side by side** shows the files selected in the
Files window (its right-click menu has it too; all listed files when none is selected). Tile as a
grid, in a row or in a column.

**Polarization pairs side by side** (Shift+P, View menu; `--pairs` on the command line) keeps the two
beams of an L3 pol frame on screen at once without setting panes up per file: when it is on, showing a
pol file opens a second pane bound to the first, 0° beside 90° (45° beside 135°), a Stokes cube opens a
pane per plane, and a file without a pair goes back to the one pane. Stepping files, switching the
layer (SCI, ERR, DQ) and stepping the slice in the first pane carry the bound panes along (stepping the
slice swaps the beams). A pane switched to the beams' sum or difference keeps that plane while the others
keep their beams, so one pane can show 0°, the other 0°−90°, through a whole sequence; panes you add
yourself are left alone. The accent box that marks the current
pane surrounds the whole pair while one of its panes is current, and the panes lose their slice slider (the
beams are already side by side; `.` and `,` still swap them). The toggle is remembered with the locks.

With several panes each pane has its own colour bar under its image, with that pane's limits and colour map (the bar
at the bottom, with the limit boxes, is the current pane's); View > **Colour bar in each pane** turns them off.

**Lock across panes** (View menu) is DS9's lock: *Pan and zoom* keeps panes of the same image size on
the same view; *Scale and limits* locks every pane to the display limits of the pane that is selected when you
turn it on: the other panes showing the same extension take that pane's stretch and its limit *values* (not just the
limit mode, so two files compare on one scale), whichever pane you select afterwards, and follow it when it shows
another file or slice; ERR or DQ panes beside SCI keep their own. It starts off at every launch and turns itself off
when its pane is closed. *Colour map, invert, contrast and bias* makes the colour controls act on every pane (switch
it off to give a pane its own colour map); *Cube slice* steps
every cube pane together; *File stepping* makes space and backspace step the file in every pane
(compare the same extension across a sequence); *Cursor* draws a dashed crosshair at the cursor pixel
in the other panes. The readout and magnifier always show the pane under the mouse. The locks are
remembered.

## Overlays
Click the **Overlay** tab beside the Display one at the centre of the colour bar (or press `O`; only one of the two
panels is open at a time, so opening one closes the other)
for a panel of toggle buttons: Crosshair, Star, Regions, DQ, Sky N/E, Detector X/Y, Readout (the cursor readout that floats on the image while the top row is folded) and 1-based,
plus buttons for the DQ colours window and the Δ reference. There is no Overlay menu: this panel is the one place for the overlays
(the shortcuts C, D, W, R, O still work without it).

Star marker at `STARLOCX/Y` (else the acquisition position `EACQ_COL/ROW`, else CRPIX for L3+ products; an L3 or later pol beam cutout uses `STARLOCX/Y` when a step such as find_star measured it and it lies on the cutout,
otherwise the cutout's centre, where corgidrp's split step cropped the beam about the split centre, and says "pol cutout
centre"; `EACQ_COL/ROW` and CRPIX are not used there, because the split carries them over as offsets from its centre and
they are only right when the recipe split about the acquisition position itself), detector regions on full 1200x2200 /
2200x2200 frames (image area, prescan, parallel and serial overscan), crosshair (`C`), and the
**DQ overlay** (`D`): every flagged pixel painted in the colour of its flag.

**Compass roses.** Two small roses sit in the bottom corners of each pane. Bottom left, in green,
the **sky** rose: arrows toward north and east, differentiated from the extension's celestial WCS
at the star; it is hidden when there is no WCS (corgidrp's all-zero placeholder CD matrix counts
as none). Bottom right, in amber, the **detector** rose: the detector's own +X and +Y. Up to L2b
those are the image axes; from L3 corgidrp's north-up step has rotated the field and records the
angle only in a HISTORY line ("FoV rotated by … deg counterclockwise"), which corgicam reads, so
the rose shows where the detector axes went. **Working angles** (`W`, the IWA/OWA toggle in the Overlay popover; off by default) draw the coronagraph's inner and
outer working angles about the star: circles for the HLC and SPC wide-FOV masks, the 65° bowtie wedges for the SPC
spectroscopy masks (about the dispersion axis, or across it for the rotated ones), labelled in λ/D. The radii come
from the FPAM mask (IWA and OWA in λ/D), the filter (λ/D in mas) and the plate scale. They are red on the blue
Band 1 map and blue on the red Band 4 map. A polarimetry frame not yet split (`DPAMNAME` POL0 or POL45 at L1, L2a
or L2b) gets a pair of rings on each beam, labelled 0°/90° or 45°/135°, where corgidrp's
`split_image_by_polarization_state` cuts them out with the recipe settings (`image_center_x` 528, `image_center_y`
504 in image-area pixels, `separation_diameter_arcsec` 7.85, at its 0.0218″/px): 180 px either side of the centre
horizontally for POL0, 127 px along both axes for POL45 (on an L1 full frame, shifted by the image area's corner,
1088, 13). Limits from the IWA/OWA region then use both beams' annuli. The star marker sits on each beam too (not at
`EACQ_COL/ROW`, which points between them); the readout's offset and separation, and a Gaussian fit's Δ from the star,
are measured from the nearer beam, the radial profile is taken about the first beam, and View > Centre on star goes to
one beam and, pressed again, to the other. Both roses follow the view's rotation and flips, and their letters are buttons: click N, E, X or Y to rotate
the view so that axis points straight up (any angle, not only multiples of 90°; View > Reset orientation undoes it). The Overlay panel's "DQ
colours…" opens a small window with one row per corgidrp flag bit (bad pixel, replaced value, hot
pixel, saturated, non-linear, cosmic ray, too bright for photon counting, …, plus "other flags" for
bits the table does not name): a checkbox to draw it, its colour (click the swatch), its opacity,
and how many pixels of the current frame carry it. A pixel with several flags shows its highest
bit. The choices are remembered; Defaults restores the standard colours at 60 %.

## Cuts and statistics
**Cuts and statistics** is a window like the header's (`T`, the Cuts button, View > Panels; drawing
a box opens it on the histogram, which covers the box while there is one): it floats next to the viewer and snaps to its left or right edge. The drop-down
picks row cut and column cut (following the cursor; tick "freeze" and click on the image to place
them), radial profile or histogram within the display limits; "log y" for a log axis.
**Radial profile** (the Radial button in the toolbar, Shift+T, or the drop-down): the azimuthal
statistics in concentric annuli about the star (`STARLOCX/Y`, else the image centre), for
coronagraphic data: *show* picks the mean with its ±1σ band, the mean or the std alone, the median, or
the median with the band, and *annulus width* sets how wide each annulus is in pixels. The IWA and
OWA are marked when the file's coronagraph is known, a grey line marks zero when it is in the plot's range, and the
axis label gives 1 λ/D in pixels. The profile is computed once per image, centre and width, not on every limit change.
With several panes open the plot shows a profile for every pane (each about its own star, DQ panes left out), each
line in its own colour and labelled with the pane's number and the part of its file name that differs; the current
pane's line carries the band and the IWA/OWA marks. Untick *all panes* for the current pane alone.
The **x** and **y** boxes under the cut chooser fix the plot's ranges (Enter applies; leave a box blank for that end to
be automatic, **Auto** clears them all). Each cut keeps its own bounds, so a radial range does not reach the histogram. The
Radial button follows the window: picking another cut, closing the window or choosing Fit unchecks it,
and unchecking it returns the window to the cut it showed before. **Statistics** below the plot: choose the Box tool in the
toolbar and drag a rectangle (Esc clears it) for n, min, max, mean, median, std, sum, MAD and the
intensity centroid; without a box the whole plane is summarised. **Gaussian fit**: choose the Fit tool
(it opens this window in its *Gaussian fit* view) and drag a circle (press at the centre, pull out to the
radius; a plain click reuses the last radius; Esc clears it). An elliptical 2D Gaussian plus a flat background
is fitted to the pixels inside the circle (the corners of the bounding box are left out as NaN) and drawn as
its FWHM ellipse with a cross at the fitted centre. The view shows a cutout of the data beside the fitted
model on the same pixels, both on the pane's colour map and stretch with limits shared from the data, the
aperture and the fitted centre drawn on each (choosing Pan or Box again clears the circle and the fit from
the image and returns the window to the cut it showed before); the Gaussian fit block below lists the centre (0-based, with 1σ errors), Δ from the star
in pixels, mas, λ/D and PA, the FWHM along the major and minor axes and their mean (mas too), the
position angle of the major axis, peak, background, flux (volume above the background) and residual rms.
The Gaussian fit block takes the place of Statistics while a fit exists (Esc brings Statistics back); a box and a
fit circle replace each other. The fit is redone when the frame, layer or slice changes.

## Calibration products
corgidrp's calibration files (`DATALVL` CAL, a `DATATYPE` in the extension header) are often not
images: a k gain is one number, an astrometric calibration a vector of named slots, a non-linearity
table a grid of curves, a dispersion model a one-row table. When such a file is shown, the pane
replaces the image with a **card**: the product's name, its headline values in large type (the k gain
and read noise, the flux calibration factor, the plate scale and north angle, the bias offset…), a
short explanation of what the product is and how the pipeline uses it, a facts list (from the
header, with the keyword in the tooltip) and whatever shows the data best: curves (non-linearity
per EM gain, the photon transfer curve, a spectral flux calibration, a line-spread profile, ND
transmission against wavelength), scatter maps (core throughput or ND optical density across the
detector, trap positions, centroids; the Roman colour map with a colour bar) and tables (detector
parameters with their meaning, trap lists, distortion coefficients, Mueller and FPAM/FSAM matrices,
filter offsets). Products that are images (master darks, flats, bad-pixel maps, the three detector
noise maps, core-throughput PSF cubes, slit transmission maps) keep the image and show a one-line
**banner** above it (the kind of dark, the number of bad pixels and their flags, the bias offset; the
full explanation is its tooltip); the noise-map slices are labelled FPN, CIC and dark current. Files
that hold only a binary table (the dispersion model, the spectroscopy filter offsets) open as cards
too. A calibration type the viewer has no recipe for shows the image when the array looks like one,
otherwise the array as a table. The Files window shows the `DATATYPE` beside CAL.

## L4 throughput
An L4 file that carries corgidrp's throughput terms (`KL_THRU`, and `CT_THRU` when present) lists **Throughput** in
the pane's extension drop-down, after SCI, ERR and DQ (it replaces the raw KL_THRU and CT_THRU entries, which are not
images). Picking it shows a card in place of the image, like a calibration product's: the KL modes, the KLIP and core
throughput in large type, what the terms are, three plots against separation (**KLIP throughput** per KL mode with
a dotted line at 1, **core throughput**, and the **FWHM** of the recovered source per KL mode; IWA and OWA marked
when the coronagraph is known), then the numbers in tables: separation in pixels and λ/D, KLIP throughput per KL
mode and the core throughput, and the FWHM per mode. The KL mode the pane was on (its cube slice) is drawn heavier;
the slice keys still move it, and the caption names it. Stepping to another L4 file stays on Throughput; a file
without one shows its image. Pick SCI to go back to the image. Modes with identical throughput draw on top of each other.

## Sequences
Space / backspace (also PgDn / PgUp, `]` / `[`, Ctrl+Right / Ctrl+Left) step through the files; Frame >
Blink (Ctrl+B) cycles automatically every half second. File > Export view as PNG saves what the canvas
shows.

## Panels and themes
View > Panels toggles the Header, Recipe, Files and Cuts windows, the Panner and Magnifier, the
display popover and the instrument strip. Every launch starts clean, with all of them closed; the window's
size, where the windows go (floating or snapped in), the overlay choices and the locks are remembered
(View > Panels > Reset layout closes everything again and floats the windows). The
**Files** window lists the opened files with their level, mode, filter, DPAM, exposure and shape:
**Open folder…** replaces the list with that folder's FITS files (the folder is shown beside the
button), **Add files…** adds to it (both dialogs start in the folder you last opened, or the folder of the last file, remembered
between runs), **Clear** empties it (the same as File > Close all), the filter box narrows it, Delete removes rows. **Group by**
(beside the filter) folds the files under headers by visit ID (`VISITID`), target, data level or the satellite-spot
flag (`SATSPOTS`: "satellite spots" / "no satellite spots"), files without the keyword last under their own header; the headers are not rows (clicking one shows nothing) and a header hides
with its files when the filter leaves none. Drag a header up or down to reorder the groups: space and backspace
step through the files in the order shown, and **Files side by side** with nothing selected tiles them in that
order too. The grouping is remembered between runs, the dragged order for the session. A click shows
the file in the current pane; a right-click leaves the shown file alone and offers "Show in the
current pane", "Open in a new pane", "Subtract from the current image", "Show side by side" (the selection, or that
row) and "Remove". Theme menu switches the style; user themes go in `~/.corgicam/themes/*.toml`.

**Subtract from the current image** takes the current pane's image (its extension and slice) minus the clicked file's
matching plane: its extension of the same name (SCI for SCI), at the same slice when it is a cube. The difference
becomes a new extension of the current file, named like `SCI − b_l2b.fits`, and the pane shows it; pick it again from
the pane's extension drop-down. ERR adds in quadrature and the DQ flags are the union when both files have them.
Subtracting the same file again replaces the extension; it lasts until corgicam closes and is not written to disk.
Images of different sizes are refused with a warning, as are the DQ extension and a slice the other cube does not have.

## Remote
Run corgicam on the machine with the data and see it on your laptop: [remote_xpra.md](remote_xpra.md).
