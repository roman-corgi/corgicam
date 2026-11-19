"""A popover: a panel that opens above an anchor widget, on top of whatever is there, without taking layout space.

:class:`PopoverTab` is the small handle that sits on the anchor's top edge (centred); clicking it opens
and closes the :class:`Popover`, whose bottom edge rests on the tab. Both are children of a container
widget that holds the anchor, positioned by hand whenever the anchor moves or resizes.
"""
from __future__ import annotations

from qtpy import QtCore, QtWidgets


class PopoverTab(QtWidgets.QToolButton):
    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._text = text
        self.setProperty("role", "popover_tab")
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.toggled.connect(self._sync)
        self._sync(False)

    def _sync(self, open_: bool) -> None:
        self.setText(("▾  " if open_ else "▴  ") + self._text)


class Popover(QtWidgets.QFrame):
    """``body`` in a framed panel floating above ``anchor`` inside ``container``. ``toggled(bool)`` on open/close."""

    toggled = QtCore.Signal(bool)

    def __init__(self, title: str, body: QtWidgets.QWidget, anchor: QtWidgets.QWidget, container: QtWidgets.QWidget,
                 align: str = "centre"):
        super().__init__(container)
        self.setProperty("role", "overlay")
        self.anchor = anchor
        self.container = container
        self.align = align          # where the tab sits on the anchor's top edge: "centre", or "left"/"right" of centre (two popovers)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.addWidget(body)
        self.tab = PopoverTab(title, container)
        self.tab.toggled.connect(self.set_open)
        self.hide()
        anchor.installEventFilter(self)
        container.installEventFilter(self)
        self.relayout()

    def is_open(self) -> bool:
        return self.isVisible()

    def set_open(self, open_: bool) -> None:
        if open_ == self.isVisible():
            self._sync_tab(open_)
            return
        self.setVisible(open_)
        self._sync_tab(open_)
        self.relayout()
        self.toggled.emit(open_)

    def _sync_tab(self, open_: bool) -> None:
        self.tab.blockSignals(True)
        self.tab.setChecked(open_)
        self.tab.blockSignals(False)
        self.tab._sync(open_)

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Type.Move, QtCore.QEvent.Type.Resize, QtCore.QEvent.Type.Show, QtCore.QEvent.Type.LayoutRequest):
            QtCore.QTimer.singleShot(0, self.relayout)
        return False

    def relayout(self) -> None:
        """Put the tab on the anchor's top edge, centred, and the panel above the tab; both on top."""
        if self.anchor.parentWidget() is None:
            return
        a = QtCore.QRect(self.anchor.mapTo(self.container, QtCore.QPoint(0, 0)), self.anchor.size())
        ts = self.tab.sizeHint()
        if self.align == "left":
            tx = a.center().x() - ts.width() - 3
        elif self.align == "right":
            tx = a.center().x() + 3
        else:
            tx = a.center().x() - ts.width() // 2
        ty = a.top() - ts.height()
        self.tab.setGeometry(tx, max(0, ty), ts.width(), ts.height())
        self.tab.raise_()
        if self.isVisible():
            ps = self.sizeHint()
            w = min(ps.width(), self.container.width() - 8)
            px = max(4, min(self.tab.geometry().center().x() - w // 2, self.container.width() - w - 4))
            py = max(0, self.tab.y() - ps.height())
            self.setGeometry(px, py, w, ps.height())
            self.raise_()
            self.tab.raise_()
