"""A collapsible section: a bar (arrow + section label + optional tool widgets) that folds its body away.

Used along the bottom of the viewer (cuts and statistics, instrument configuration).
"""
from __future__ import annotations

from qtpy import QtCore, QtWidgets

from .themed import SectionLabel


class _Arrow(QtWidgets.QToolButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("role", "collapser")
        self.setAutoRaise(True)
        self.setCheckable(True)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.setFixedWidth(18)

    def set_open(self, open_: bool) -> None:
        self.setChecked(open_)
        self.setText("▾" if open_ else "▸")


class CollapsibleSection(QtWidgets.QWidget):
    """``bar`` over ``body``; click the bar to fold. ``toggled(bool)`` reports the open state."""

    toggled = QtCore.Signal(bool)

    def __init__(self, title: str, body: QtWidgets.QWidget, parent=None, open_: bool = True):
        super().__init__(parent)
        self._body = body
        self._open = open_
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self.bar = QtWidgets.QFrame()
        self.bar.setProperty("role", "section_bar")
        self.bar.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        bl = QtWidgets.QHBoxLayout(self.bar)
        bl.setContentsMargins(2, 0, 4, 0)
        bl.setSpacing(4)
        self.arrow = _Arrow()
        self.arrow.clicked.connect(lambda: self.set_open(not self._open))
        self.label = SectionLabel(title)
        bl.addWidget(self.arrow)
        bl.addWidget(self.label)
        self.tools = QtWidgets.QHBoxLayout()
        self.tools.setSpacing(6)
        bl.addSpacing(10)
        bl.addLayout(self.tools)
        bl.addStretch(1)
        self.bar.installEventFilter(self)
        lay.addWidget(self.bar)
        lay.addWidget(body, 1)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        self.set_open(open_, emit=False)

    def add_tool(self, widget: QtWidgets.QWidget) -> None:
        """A widget shown on the bar (stays usable when folded)."""
        self.tools.addWidget(widget)

    def eventFilter(self, obj, event):
        if obj is self.bar and event.type() == QtCore.QEvent.Type.MouseButtonPress and event.button() == QtCore.Qt.MouseButton.LeftButton:
            # clicks on tool widgets reach them first; a click on the bar itself folds
            child = self.bar.childAt(event.position().toPoint() if hasattr(event, "position") else event.pos())
            if child is None or child is self.label or child is self.arrow:
                self.set_open(not self._open)
                return True
        return super().eventFilter(obj, event)

    @property
    def body(self) -> QtWidgets.QWidget:
        return self._body

    def is_open(self) -> bool:
        return self._open

    def set_open(self, open_: bool, emit: bool = True) -> None:
        self._open = bool(open_)
        self._body.setVisible(self._open)
        self.arrow.set_open(self._open)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                           QtWidgets.QSizePolicy.Policy.Preferred if self._open else QtWidgets.QSizePolicy.Policy.Fixed)
        self.updateGeometry()
        if emit:
            self.toggled.emit(self._open)

