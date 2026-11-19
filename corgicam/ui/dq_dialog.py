"""The DQ overlay window: per corgidrp flag bit, whether it is drawn, in which colour and how opaque.

Opened from the Overlay panel's "DQ colours…" button. Non-modal (``show()``), a tool window of the viewer;
``changed`` carries the new layer list (the viewer gives it to the canvas and saves it), ``master`` is the
"show the overlay" checkbox the viewer ties to its D action, and ``set_counts`` fills the pixels column
for the current frame.
"""
from __future__ import annotations

from dataclasses import dataclass

from qtpy import QtCore, QtGui, QtWidgets

from ..core import dqstyle


class Swatch(QtWidgets.QToolButton):
    """A colour button: filled icon plus the hex text; clicking opens a (non-blocking) colour dialog."""

    picked = QtCore.Signal(str)

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self._color = color
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIconSize(QtCore.QSize(28, 14))
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setToolTip("choose the colour")
        self.clicked.connect(self._pick)
        self.set_color(color)

    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        self._color = color.lower()
        pm = QtGui.QPixmap(28, 14)
        pm.fill(QtGui.QColor(self._color))
        self.setIcon(QtGui.QIcon(pm))
        self.setText(self._color)

    def _pick(self) -> None:
        dlg = QtWidgets.QColorDialog(QtGui.QColor(self._color), self)
        dlg.setWindowTitle("DQ overlay colour")
        dlg.setOption(QtWidgets.QColorDialog.ColorDialogOption.DontUseNativeDialog, True)
        dlg.colorSelected.connect(lambda c: self._chosen(c.name()))
        dlg.open()          # never exec(): tests reach this

    def _chosen(self, name: str) -> None:
        self.set_color(name)
        self.picked.emit(self._color)


@dataclass
class _Row:
    layer: dqstyle.DQLayer
    check: QtWidgets.QCheckBox
    swatch: Swatch
    alpha: QtWidgets.QSpinBox
    count: QtWidgets.QLabel


class DQOverlayDialog(QtWidgets.QDialog):
    changed = QtCore.Signal(list)

    def __init__(self, layers: list[dqstyle.DQLayer], parent=None):
        super().__init__(parent)
        self.setWindowTitle("corgicam - DQ overlay")
        self.setWindowFlag(QtCore.Qt.WindowType.Tool, True)
        self.setModal(False)
        self.rows: dict[int, _Row] = {}
        self._block = False
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(8)
        self.master = QtWidgets.QCheckBox("Show the DQ overlay on the image (D)")
        lay.addWidget(self.master)
        hint = QtWidgets.QLabel("Each flag bit paints the pixels that carry it; a pixel with several flags shows its highest bit. "
                                "\"Other flags\" covers bits the corgidrp table does not name.")
        hint.setWordWrap(True)
        hint.setProperty("role", "hint")
        lay.addWidget(hint)
        body = QtWidgets.QFrame()
        body.setProperty("role", "readout")
        self.grid = QtWidgets.QGridLayout(body)
        self.grid.setContentsMargins(8, 6, 8, 6)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(3)
        for col, text in enumerate(("show", "flag", "bit", "colour", "opacity", "pixels")):
            h = QtWidgets.QLabel(text)
            h.setProperty("role", "readout_key")
            self.grid.addWidget(h, 0, col, alignment=QtCore.Qt.AlignmentFlag.AlignLeft if col in (1, 3) else QtCore.Qt.AlignmentFlag.AlignHCenter)
        for lay_ in layers:
            self._add_row(lay_)
        self.grid.setColumnStretch(1, 1)
        lay.addWidget(body)
        buttons = QtWidgets.QHBoxLayout()
        self.defaults_btn = QtWidgets.QPushButton("Defaults")
        self.defaults_btn.setToolTip("the standard colours, 60 % opacity, every flag shown")
        self.defaults_btn.clicked.connect(lambda: self.set_layers(dqstyle.default_layers(), emit=True))
        self.all_btn = QtWidgets.QPushButton("All")
        self.all_btn.clicked.connect(lambda: self._set_all(True))
        self.none_btn = QtWidgets.QPushButton("None")
        self.none_btn.clicked.connect(lambda: self._set_all(False))
        close = QtWidgets.QPushButton("Close")
        close.setProperty("role", "primary")
        close.clicked.connect(self.close)
        for b in (self.defaults_btn, self.all_btn, self.none_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(close)
        lay.addLayout(buttons)

    # ------------------------------------------------------------------ rows
    def _add_row(self, layer: dqstyle.DQLayer) -> None:
        r = self.grid.rowCount()
        check = QtWidgets.QCheckBox()
        check.setChecked(layer.shown)
        name = QtWidgets.QLabel(layer.label)
        name.setProperty("role", "readout_value")
        bit = QtWidgets.QLabel("" if layer.bit < 0 else str(layer.bit))
        bit.setProperty("role", "readout_value")
        bit.setAlignment(QtCore.Qt.AlignmentFlag.AlignHCenter)
        swatch = Swatch(layer.color)
        alpha = QtWidgets.QSpinBox()
        alpha.setRange(0, 100)
        alpha.setSingleStep(10)
        alpha.setSuffix(" %")
        alpha.setValue(int(round(layer.alpha * 100)))
        alpha.setToolTip("opacity of this flag's colour over the image")
        count = QtWidgets.QLabel("")
        count.setProperty("role", "readout_value")
        count.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        count.setMinimumWidth(56)
        for col, w in enumerate((check, name, bit, swatch, alpha, count)):
            self.grid.addWidget(w, r, col, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter if col == 0 else QtCore.Qt.AlignmentFlag())
        row = _Row(dqstyle.DQLayer(**vars(layer)), check, swatch, alpha, count)
        self.rows[layer.bit] = row
        check.toggled.connect(self._emit)
        swatch.picked.connect(self._emit)
        alpha.valueChanged.connect(self._emit)

    def layers(self) -> list[dqstyle.DQLayer]:
        """The layers as the widgets show them (fresh objects)."""
        out = []
        for row in self.rows.values():
            lay = row.layer
            out.append(dqstyle.DQLayer(lay.bit, lay.name, row.swatch.color(), row.alpha.value() / 100.0, row.check.isChecked()))
        return out

    def set_layers(self, layers: list[dqstyle.DQLayer], emit: bool = False) -> None:
        self._block = True
        for lay in layers:
            row = self.rows.get(lay.bit)
            if row is None:
                continue
            row.check.setChecked(lay.shown)
            row.swatch.set_color(lay.color)
            row.alpha.setValue(int(round(lay.alpha * 100)))
        self._block = False
        if emit:
            self._emit()

    def set_color(self, bit: int, color: str) -> None:
        """Programmatic colour change (what the colour dialog does on pick)."""
        self.rows[bit].swatch.set_color(color)
        self._emit()

    def set_counts(self, counts: dict[int, int]) -> None:
        for bit, row in self.rows.items():
            n = counts.get(bit)
            row.count.setText("" if n is None else f"{n:,}")

    def _set_all(self, on: bool) -> None:
        self._block = True
        for row in self.rows.values():
            row.check.setChecked(on)
        self._block = False
        self._emit()

    def _emit(self, *_a) -> None:
        if not self._block:
            self.changed.emit(self.layers())
