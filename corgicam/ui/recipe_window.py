"""The recipe window: the corgidrp recipe(s) recorded in a file's header, as colour-coded JSON.

Opened by the Recipe button (``J``). A tool window of the viewer (non-modal, ``show()``), it does not snap
to the viewer's edges. One tab per recipe when a file carries a chain (RECIPE, RECIPE2, ...), each with a
summary line (name, steps, inputs), the steps as a strip of boxes like corgidrp_gui's status console (click one
to jump to it in the JSON) over a read-only text view whose JSON is coloured by token kind from the
theme palette: keys in the primary colour, strings green, numbers amber, true/false/null in the action
colour, punctuation muted. ``set_file`` swaps the content; the viewer calls it when the current frame changes
while the window is visible, and ``retheme`` recolours after a theme change.
"""
from __future__ import annotations

import html

from qtpy import QtCore, QtGui, QtWidgets

from .. import theming
from ..core import recipes as rc
from .widgets.flow import FlowLayout
from .widgets.themed import step_label

# token kind -> palette field
TOKEN_COLORS = {"key": "primary", "string": "ok", "number": "warn", "bool": "action", "null": "action", "punct": "muted", "ws": "text"}


def json_html(data, theme=None, indent: int = 2) -> str:
    """``data`` pretty-printed as HTML with a <span> per token, coloured from the theme palette."""
    theme = theme or theming.current_theme()
    pal = theme.palette
    colors = {k: getattr(pal, f) for k, f in TOKEN_COLORS.items()}
    parts = []
    for kind, txt in rc.tokens(data, indent):
        esc = html.escape(txt)
        if kind == "ws":
            parts.append(esc)
        elif kind == "key":
            parts.append(f'<span style="color:{colors[kind]}; font-weight:600">{esc}</span>')
        else:
            parts.append(f'<span style="color:{colors[kind]}">{esc}</span>')
    fonts = theming.theme_fonts(theme)
    return (f'<pre style="font-family:\'{fonts["data"]}\'; font-size:{theme.type.size}px; color:{pal.text}; margin:0">'
            + "".join(parts) + "</pre>")


class RecipeView(QtWidgets.QWidget):
    """One recipe: its summary line, the step list and the JSON text."""

    def __init__(self, recipe: rc.Recipe, parent=None):
        super().__init__(parent)
        self.recipe = recipe
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(6)
        self.summary = QtWidgets.QLabel()
        self.summary.setProperty("role", "readout_value")
        self.summary.setWordWrap(True)
        self.steps_host = QtWidgets.QWidget()
        self.steps = FlowLayout(self.steps_host, 0, 4, 4)
        self.step_labels: list[QtWidgets.QLabel] = []
        self.text = QtWidgets.QTextEdit()
        self.text.setReadOnly(True)
        self.text.setProperty("role", "log")
        self.text.setLineWrapMode(QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        self.text.setMinimumSize(360, 240)
        lay.addWidget(self.summary)
        lay.addWidget(self.steps_host)
        lay.addWidget(self.text, 1)
        self.retheme()

    def retheme(self, theme=None) -> None:
        r = self.recipe
        theme = theme or theming.current_theme()
        self.summary.setText(f"{r.key} ({r.hdu}): {html.escape(r.summary())}")
        self._fill_steps(r.step_names())
        if r.ok:
            self.text.setHtml(json_html(r.data, theme))
        else:
            self.text.setPlainText(f"{r.error}\n\n{r.raw}")

    def _fill_steps(self, names: list[str]) -> None:
        """One box per step (all "done": a recipe in a header has run), in order; click one to jump to it in the JSON."""
        self.steps.clear()
        self.step_labels = []
        steps = self.recipe.data.get("steps") if isinstance(self.recipe.data, dict) else None
        for i, name in enumerate(names):
            lab = step_label(name, "done")
            lab.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            kw = steps[i].get("keywords") if isinstance(steps, list) and isinstance(steps[i], dict) else None
            tip = f"step {i + 1} of {len(names)}: {name}"
            if kw:
                tip += "\n" + "\n".join(f"{k} = {rc.text(v) if isinstance(v, (dict, list)) else v}" for k, v in kw.items())
            lab.setToolTip(tip)
            lab.installEventFilter(self)
            self.steps.addWidget(lab)
            self.step_labels.append(lab)
        self.steps_host.setVisible(bool(names))
        theming.decorate_tree(self.steps_host)

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.Type.MouseButtonPress and obj in self.step_labels:
            self.jump_to_step(self.step_labels.index(obj))
            return True
        return super().eventFilter(obj, event)

    def jump_to_step(self, index: int) -> bool:
        """Select the ``index``-th step's name in the JSON and scroll so the step (its opening brace) sits at the top
        of the view, as far as the document allows (True when found)."""
        names = self.recipe.step_names()
        if not self.recipe.ok or index >= len(names):
            return False
        needle = f'"name": {rc.text(names[index])}'
        nth = sum(1 for n in names[:index] if n == names[index]) + 1      # the same step may run twice
        self.text.moveCursor(QtGui.QTextCursor.MoveOperation.Start)
        found = False
        for _ in range(nth):
            found = self.text.find(needle)
            if not found:
                break
        if found:
            self.text.verticalScrollBar().setValue(int(self.step_top(self.text.textCursor().block())))
            self.text.setFocus()
        return found

    def step_top(self, block: QtGui.QTextBlock) -> float:
        """The document y of the step that ``block`` (its "name" line) belongs to: the line above when that is its brace."""
        prev = block.previous()
        if prev.isValid() and prev.text().strip() == "{":
            block = prev
        return self.text.document().documentLayout().blockBoundingRect(block).top()

    def plain_text(self) -> str:
        return rc.text(self.recipe.data) if self.recipe.ok else self.recipe.raw


class RecipeWindow(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("corgicam - recipe")
        self.setWindowFlag(QtCore.Qt.WindowType.Tool, True)
        self.setModal(False)
        self.path = ""
        self.views: list[RecipeView] = []
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(6)
        self.file_label = QtWidgets.QLabel("")
        self.file_label.setProperty("role", "readout_key")
        self.file_label.setWordWrap(True)
        lay.addWidget(self.file_label)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        lay.addWidget(self.tabs, 1)
        self.empty = QtWidgets.QLabel("This file's header has no RECIPE keyword: corgidrp writes one when its walker processes a file.")
        self.empty.setProperty("role", "hint")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumSize(360, 120)
        lay.addWidget(self.empty, 1)
        buttons = QtWidgets.QHBoxLayout()
        self.copy_btn = QtWidgets.QPushButton("Copy JSON")
        self.copy_btn.setToolTip("put the shown recipe on the clipboard as formatted JSON")
        self.copy_btn.clicked.connect(self.copy_current)
        self.save_btn = QtWidgets.QPushButton("Save as…")
        self.save_btn.setToolTip("write the shown recipe to a .json file")
        self.save_btn.clicked.connect(self.save_current)
        close = QtWidgets.QPushButton("Close")
        close.setProperty("role", "primary")
        close.clicked.connect(self.close)
        buttons.addWidget(self.copy_btn)
        buttons.addWidget(self.save_btn)
        buttons.addStretch(1)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.resize(640, 520)
        self.set_file("", [])

    # ------------------------------------------------------------------ content
    def set_file(self, path: str, headers) -> None:
        """Show the recipes of the file at ``path`` whose (title, header) pairs are ``headers``."""
        self.path = path
        name = path.rsplit("/", 1)[-1] if path else ""
        found = rc.recipes(headers) if headers else []
        self.tabs.clear()
        self.views = []
        for r in found:
            view = RecipeView(r)
            self.views.append(view)
            self.tabs.addTab(view, f"{r.key}  ·  {r.name}" if len(found) > 1 else r.name)
        self.tabs.tabBar().setVisible(len(found) > 1)
        self.tabs.setVisible(bool(found))
        self.empty.setVisible(not found)
        self.copy_btn.setEnabled(bool(found))
        self.save_btn.setEnabled(bool(found))
        if not name:
            self.file_label.setText("no file")
        elif found:
            self.file_label.setText(f"{name}  ·  {len(found)} recipe" + ("s (oldest first)" if len(found) > 1 else ""))
        else:
            self.file_label.setText(name)
        self.setWindowTitle(f"corgicam - recipe · {name}" if name else "corgicam - recipe")

    def current_view(self) -> RecipeView | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, RecipeView) else None

    def retheme(self, theme=None) -> None:
        for v in self.views:
            v.retheme(theme)

    # ------------------------------------------------------------------ actions
    def copy_current(self) -> None:
        v = self.current_view()
        if v is not None:
            QtWidgets.QApplication.clipboard().setText(v.plain_text())

    def save_current(self) -> None:
        v = self.current_view()
        if v is None:
            return
        stem = self.path.rsplit("/", 1)[-1].rsplit(".", 1)[0] if self.path else "recipe"
        suggested = f"{stem}_{v.recipe.key.lower()}.json"
        dlg = QtWidgets.QFileDialog(self, "Save recipe as JSON", suggested, "JSON (*.json)")
        dlg.setAcceptMode(QtWidgets.QFileDialog.AcceptMode.AcceptSave)
        dlg.setDefaultSuffix("json")
        dlg.fileSelected.connect(lambda p, v=v: self.write_to(p, v))
        dlg.open()             # never exec(): tests reach this

    @staticmethod
    def write_to(path: str, view: RecipeView) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(view.plain_text() + "\n")
