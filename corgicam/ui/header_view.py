"""FITS header browsing: a table per HDU and the side panel that picks one from a drop-down."""
from __future__ import annotations

from qtpy import QtCore, QtGui, QtWidgets


class HeaderTable(QtWidgets.QTableWidget):
    def __init__(self, header, parent=None):
        super().__init__(0, 3, parent)
        self.setHorizontalHeaderLabels(["Keyword", "Value", "Comment"])
        self.verticalHeader().setVisible(False)
        self.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self._cards = []
        for card in header.cards:
            key = card.keyword
            if key in ("COMMENT", "HISTORY"):
                self._cards.append((key, "", str(card.value)))
            else:
                try:
                    val = card.value
                except Exception:  # noqa: BLE001
                    val = card.rawvalue if hasattr(card, "rawvalue") else "?"
                self._cards.append((key, str(val), card.comment or ""))
        self.setRowCount(len(self._cards))
        mono = QtGui.QFont()
        for r, (k, v, c) in enumerate(self._cards):
            for col, text in enumerate((k, v, c)):
                it = QtWidgets.QTableWidgetItem(text)
                it.setFont(mono)
                self.setItem(r, col, it)
        self.resizeColumnsToContents()
        self.horizontalHeader().setStretchLastSection(True)

    def apply_filter(self, text: str) -> None:
        t = text.strip().lower()
        for r, (k, v, c) in enumerate(self._cards):
            self.setRowHidden(r, bool(t) and t not in f"{k} {v} {c}".lower())

    def as_text(self) -> str:
        return "\n".join(f"{k:8s}= {v}" + (f" / {c}" if c else "") for k, v, c in self._cards)


class HeaderPanel(QtWidgets.QWidget):
    """The header panel: a drop-down of the file's HDUs, a filter box, Copy, and the chosen header's table.

    Tables are built on demand (the chosen HDU only) and only while the panel is visible, so
    stepping through files with the panel folded costs nothing.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._file = None
        self._tables: dict[int, HeaderTable] = {}
        self._dirty = False
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(6)
        self.hdu = QtWidgets.QComboBox()
        self.hdu.setToolTip("which header to show")
        self.hdu.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.hdu.currentIndexChanged.connect(self._on_hdu)
        row.addWidget(self.hdu)
        self.filter = QtWidgets.QLineEdit()
        self.filter.setPlaceholderText("filter keywords, values, comments")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._filter)
        row.addWidget(self.filter, 1)
        self.copy_btn = QtWidgets.QPushButton("Copy")
        self.copy_btn.setToolTip("copy this header to the clipboard")
        self.copy_btn.clicked.connect(self._copy)
        row.addWidget(self.copy_btn)
        lay.addLayout(row)
        self.stack = QtWidgets.QStackedWidget()
        self.empty = QtWidgets.QLabel("no file shown")
        self.empty.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.empty.setProperty("role", "hint")
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 1)

    def show_file(self, fitsfile) -> None:
        self._file = fitsfile
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def refresh(self) -> None:
        self._dirty = False
        keep = self.hdu.currentText().split(" (")[0] if self.hdu.count() else "SCI"
        for t in self._tables.values():
            self.stack.removeWidget(t)
            t.deleteLater()
        self._tables = {}
        self.hdu.blockSignals(True)
        self.hdu.clear()
        if self._file is None:
            self.hdu.blockSignals(False)
            self.stack.setCurrentWidget(self.empty)
            return
        names = [name for name, _h in self._file.headers()]
        for name, hdr in self._file.headers():
            self.hdu.addItem(f"{name} ({len(hdr)})")
        idx = names.index(keep) if keep in names else (1 if len(names) > 1 else 0)
        self.hdu.setCurrentIndex(idx)
        self.hdu.blockSignals(False)
        self._on_hdu(idx)

    def table(self, index: int) -> HeaderTable | None:
        if self._file is None or index < 0:
            return None
        if index not in self._tables:
            headers = self._file.headers()
            if index >= len(headers):
                return None
            t = HeaderTable(headers[index][1])
            t.apply_filter(self.filter.text())
            self._tables[index] = t
            self.stack.addWidget(t)
        return self._tables[index]

    def current_table(self) -> HeaderTable | None:
        return self.table(self.hdu.currentIndex())

    def _on_hdu(self, index: int) -> None:
        t = self.table(index)
        self.stack.setCurrentWidget(t if t is not None else self.empty)

    def _filter(self, text: str) -> None:
        for t in self._tables.values():
            t.apply_filter(text)

    def _copy(self) -> None:
        t = self.current_table()
        if t is not None:
            QtWidgets.QApplication.clipboard().setText(t.as_text())
