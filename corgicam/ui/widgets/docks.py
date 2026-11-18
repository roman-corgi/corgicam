"""Dock windows (header browser, file list): a themed title bar and an edge snap of our own.

* :class:`DockTitleBar` - the bar drawn by Qt instead of the platform frame (section label, float
  and close buttons). Presses on the label and the empty bar fall through to the dock widget, which
  runs Qt's own drag.
* :class:`DockSnapper` - watches a floating dock while it is dragged: when the cursor reaches the
  left or right edge band of the main window an outline shows where it will land, and releasing
  there docks it. Qt tries the same through its drop detection, which on macOS does not fire for a
  dragged floating window; this works everywhere and defers to Qt when Qt got there first.
"""
from __future__ import annotations

from qtpy import QtCore, QtWidgets

from .themed import SectionLabel


class DockTitleBar(QtWidgets.QFrame):
    """A themed title bar for a QDockWidget (section label, float and close buttons).

    With a title bar widget of its own the dock never gets the platform's native frame, so dragging
    it by this bar lets Qt dock it when it reaches an edge of the main window (the native macOS
    frame would not); double-clicking the bar floats or docks it, as Qt does by default. Mouse
    presses on the label and the empty bar are left unhandled on purpose: they fall through to the
    dock widget, which runs the drag.
    """

    def __init__(self, dock: QtWidgets.QDockWidget, parent=None):
        super().__init__(parent)
        self._dock = dock
        self.setProperty("role", "dock_title")
        self.setCursor(QtCore.Qt.CursorShape.SizeAllCursor)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 4, 2)
        lay.setSpacing(4)
        self.label = SectionLabel(dock.windowTitle())
        self.label.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.label)
        self.hint = QtWidgets.QLabel("")
        self.hint.setProperty("role", "hint")
        self.hint.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.hint, 1)
        self.float_btn = self._button("⇱", "float this window / snap it back in", lambda: dock.setFloating(not dock.isFloating()))
        self.close_btn = self._button("✕", "close", dock.close)
        lay.addWidget(self.float_btn)
        lay.addWidget(self.close_btn)
        dock.topLevelChanged.connect(self._sync)
        self._sync(dock.isFloating())

    @staticmethod
    def _button(text: str, tip: str, slot) -> QtWidgets.QToolButton:
        b = QtWidgets.QToolButton()
        b.setProperty("role", "collapser")
        b.setAutoRaise(True)
        b.setText(text)
        b.setToolTip(tip)
        b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        b.setFixedSize(20, 18)
        b.clicked.connect(slot)
        return b

    def _sync(self, floating: bool) -> None:
        self.float_btn.setText("⇲" if floating else "⇱")
        self.hint.setText("drag to an edge of the viewer to snap in" if floating else "")


class DockSnapper(QtCore.QObject):
    """Edge snap for one floating dock; install on the dock with the main window it belongs to."""

    BAND = 80           # px from the main window's edge that count as "at the edge"

    def __init__(self, dock: QtWidgets.QDockWidget, main: QtWidgets.QMainWindow):
        super().__init__(dock)
        self.dock = dock
        self.main = main
        self.band = QtWidgets.QRubberBand(QtWidgets.QRubberBand.Shape.Rectangle, main)
        self._dragging = False
        dock.installEventFilter(self)

    def area_at(self, global_pos: QtCore.QPoint):
        """The dock area the cursor is over (left/right edge band of the main window), else None."""
        if not self.dock.isFloating() or not self.main.isVisible():
            return None
        p = self.main.mapFromGlobal(global_pos)
        r = self.main.rect()
        if not r.contains(p):
            return None
        A = QtCore.Qt.DockWidgetArea
        allowed = self.dock.allowedAreas()
        if p.x() <= self.BAND and (allowed & A.LeftDockWidgetArea):
            return A.LeftDockWidgetArea
        if p.x() >= r.width() - self.BAND and (allowed & A.RightDockWidgetArea):
            return A.RightDockWidgetArea
        return None

    def _band_rect(self, area) -> QtCore.QRect:
        c = self.main.centralWidget().geometry() if self.main.centralWidget() else self.main.rect()
        w = max(120, min(self.dock.width(), self.main.width() // 3))
        if area == QtCore.Qt.DockWidgetArea.LeftDockWidgetArea:
            return QtCore.QRect(c.left(), c.top(), w, c.height())
        return QtCore.QRect(c.right() - w, c.top(), w, c.height())

    def _show(self, area) -> None:
        if area is None:
            self.band.hide()
        else:
            self.band.setGeometry(self._band_rect(area))
            self.band.show()
            self.band.raise_()

    def snap(self, area) -> bool:
        """Dock the window into ``area`` now (no-op if Qt already docked it)."""
        self._show(None)
        if not self.dock.isFloating():
            return True
        self.main.addDockWidget(area, self.dock)
        self.dock.setFloating(False)
        self.dock.show()
        self.dock.raise_()
        return not self.dock.isFloating()

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QtCore.QEvent.Type.MouseButtonPress and event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._dragging = self.dock.isFloating()
        elif t == QtCore.QEvent.Type.MouseMove and self._dragging and (event.buttons() & QtCore.Qt.MouseButton.LeftButton):
            self._show(self.area_at(event.globalPosition().toPoint()))
        elif t == QtCore.QEvent.Type.MouseButtonRelease and self._dragging:
            self._dragging = False
            area = self.area_at(event.globalPosition().toPoint())
            self._show(None)
            if area is not None:
                # after Qt's own release handling (synchronous: dock animations are off)
                QtCore.QTimer.singleShot(0, lambda a=area: self.snap(a))
        return False
