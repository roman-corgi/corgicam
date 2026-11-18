"""How the DQ overlay is drawn: a colour, an opacity and a visibility for each corgidrp flag bit (Qt-free).

:func:`compose` turns a DQ plane into an RGBA image: each shown layer paints the pixels where its bit
is set, the highest bit painted last, so a pixel carrying several flags shows the colour of its highest
one. A last layer ("other flags") covers bits the corgidrp table does not name.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from . import cgi

# bit -> colour: distinct hues, readable over grey and the Roman map; saturated pixels are white, cosmic rays cyan
DEFAULT_COLORS: dict[int, str] = {
    0: "#ff3b30",   # bad pixel, unspecified: red
    1: "#ff9500",   # replaced by a filled value: orange
    2: "#ff2d95",   # bad pixel: pink
    3: "#ffd60a",   # hot pixel: yellow
    4: "#8e8e93",   # not used: grey
    5: "#ffffff",   # full-well saturated: white
    6: "#bf5af2",   # non-linear: purple
    7: "#00e5ff",   # cosmic ray: cyan
    8: "#30d158",   # too bright for photon counting: green
}
OTHER_BIT = -1          # the catch-all layer for bits not in the corgidrp table
DEFAULT_ALPHA = 0.6


@dataclass
class DQLayer:
    bit: int            # flag bit, or OTHER_BIT
    name: str
    color: str          # "#rrggbb"
    alpha: float = DEFAULT_ALPHA
    shown: bool = True

    @property
    def label(self) -> str:
        return self.name.replace("_", " ")


def default_layers() -> list[DQLayer]:
    layers = [DQLayer(bit, cgi.DQ_BITS[bit], DEFAULT_COLORS.get(bit, "#ffffff")) for bit in sorted(cgi.DQ_BITS)]
    layers.append(DQLayer(OTHER_BIT, "other_flags", "#ff00ff"))
    return layers


def to_list(layers: list[DQLayer]) -> list[dict]:
    """JSON-ready form for settings."""
    return [asdict(lay) for lay in layers]


def from_list(items, fallback: list[DQLayer] | None = None) -> list[DQLayer]:
    """Layers from a saved list; unknown or malformed entries are skipped and the defaults fill the gaps."""
    base = {lay.bit: lay for lay in (fallback or default_layers())}
    for it in items or []:
        try:
            bit = int(it["bit"])
            if bit not in base:
                continue
            lay = base[bit]
            color = str(it.get("color", lay.color))
            if len(color) == 7 and color.startswith("#"):
                int(color[1:], 16)
                lay.color = color.lower()
            lay.alpha = float(min(1.0, max(0.0, float(it.get("alpha", lay.alpha)))))
            lay.shown = bool(it.get("shown", lay.shown))
        except (KeyError, TypeError, ValueError):
            continue
    return [base[k] for k in sorted(base, key=lambda b: (b == OTHER_BIT, b))]


def _rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def masks(dq: np.ndarray, layers: list[DQLayer]) -> dict[int, np.ndarray]:
    """Boolean mask per layer bit (all layers, shown or not)."""
    d = np.asarray(dq).astype(np.int64)      # int64: ``~known`` must not overflow a uint16 plane
    known = 0
    out: dict[int, np.ndarray] = {}
    for lay in layers:
        if lay.bit >= 0:
            out[lay.bit] = (d & (1 << lay.bit)) != 0
            known |= 1 << lay.bit
    if any(lay.bit == OTHER_BIT for lay in layers):
        out[OTHER_BIT] = (d & ~known) != 0
    return out


def counts(dq: np.ndarray, layers: list[DQLayer]) -> dict[int, int]:
    """Flagged pixels per layer."""
    return {bit: int(m.sum()) for bit, m in masks(dq, layers).items()}


def compose(dq: np.ndarray, layers: list[DQLayer]) -> np.ndarray:
    """(ny, nx, 4) uint8 straight RGBA: shown layers painted in bit order, the catch-all first."""
    d = np.asarray(dq)
    out = np.zeros(d.shape + (4,), dtype=np.uint8)
    ms = masks(d, layers)
    order = sorted((lay for lay in layers if lay.shown), key=lambda lay: (lay.bit != OTHER_BIT, lay.bit))
    for lay in order:
        m = ms.get(lay.bit)
        if m is None or not m.any():
            continue
        r, g, b = _rgb(lay.color)
        out[m] = (r, g, b, int(round(255 * lay.alpha)))
    return out
