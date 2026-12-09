"""Small pop-up boxes opened by voice: correct the last phrase, add a word."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .settings import _read, _show
from .text import derive_rule, normalize


class _Popup(QDialog):
    def __init__(self, title: str):
        super().__init__()
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(520)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)


class CorrectionDialog(_Popup):
    """Edit the last phrase; optionally remember the change as a rule."""

    def __init__(self, typed: str):
        super().__init__("Correct that")
        body = typed.rstrip(" ")
        self._tail = typed[len(body):]  # the space after the phrase is kept as it was
        self._original = body
        self.edit = QLineEdit(_show(body))
        self.remember = QCheckBox()
        self.remember.hide()
        self.edit.textChanged.connect(self._update_rule)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Fix the text, then press Enter. Esc cancels."))
        layout.addWidget(self.edit)
        layout.addWidget(self.remember)
        layout.addWidget(self.buttons)
        self.edit.selectAll()

    def _update_rule(self) -> None:
        rule = derive_rule(self._original, _read(self.edit.text()))
        self.remember.setVisible(rule is not None)
        if rule:
            self.remember.setText(f"From now on, always write \"{rule[1]}\" when it hears \"{rule[0]}\"")
        else:
            self.remember.setChecked(False)

    def text(self) -> str:
        return _read(self.edit.text()).rstrip(" ") + self._tail

    def rule(self) -> tuple[str, str] | None:
        """(heard, written) if the user ticked the box."""
        if not self.remember.isChecked():
            return None
        return derive_rule(self._original, _read(self.edit.text()))


class AddWordDialog(_Popup):
    """Teach a word: how it is written and, optionally, what it sounds like."""

    def __init__(self):
        super().__init__("Add word")
        self.word = QLineEdit()
        self.word.setPlaceholderText("e.g. Siobhan")
        self.sounds_like = QLineEdit()
        self.sounds_like.setPlaceholderText("optional, e.g. shavon")
        form = QFormLayout()
        form.addRow("Write it as", self.word)
        form.addRow("It sounds like", self.sounds_like)
        note = QLabel(
            "The word is added to the list the speech model listens out for. Fill in "
            "\"It sounds like\" if it is not said the way it is spelled, or keeps coming out wrong."
        )
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(note)
        layout.addLayout(form)
        layout.addWidget(self.buttons)

    def accept(self) -> None:
        if self.word.text().strip():
            super().accept()

    def result_word(self) -> tuple[str, str]:
        """(written form, normalised sounds-like or '')."""
        return self.word.text().strip(), normalize(self.sounds_like.text())


class HeardDialog(QDialog):
    """The last few phrases exactly as the speech model heard them, newest first.

    Useful for seeing why a command, shortcut or macro did not trigger. The
    list lives in memory only and is gone when the app exits.
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("What it heard")
        self.resize(760, 360)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Time", "Heard", "What happened"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        note = QLabel(
            "Newest first; updates as you speak. If a command or macro did not trigger, compare the "
            "\"Heard\" column with its phrase: they must match word for word. You can add what was "
            "actually heard as an alternative, after a |. Nothing here is saved unless you press Save to file."
        )
        note.setWordWrap(True)
        self.status = QLabel("")
        buttons = QHBoxLayout()
        for label, action in (("Copy all", self.copy), ("Save to file…", self.save)):
            button = QPushButton(label)
            button.clicked.connect(action)
            buttons.addWidget(button)
        buttons.addWidget(self.status)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(note)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        self._rows = []

    def as_text(self) -> str:
        """The log as plain text, oldest first, one phrase per block."""
        lines = [f"[{when}] heard: {transcript}\n           did:   {outcome}"
                 for when, transcript, outcome in reversed(self._rows)]
        return "\n".join(lines) + ("\n" if lines else "")

    def copy(self) -> None:
        QApplication.clipboard().setText(self.as_text())
        self.status.setText(f"Copied {len(self._rows)} entries.")

    def save(self, path: str | None = None) -> None:
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Save what it heard", "dictation-heard.txt", "Text files (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.as_text())
        except OSError as exc:
            QMessageBox.warning(self, "What it heard", f"Could not save the file:\n{exc}")
            return
        self.status.setText(f"Saved {len(self._rows)} entries.")

    def fill(self, recent) -> None:
        self._rows = list(recent)
        self.table.setRowCount(0)
        for when, transcript, outcome in recent:
            row = self.table.rowCount()
            self.table.insertRow(row)
            for column, value in enumerate((when, transcript, outcome)):
                self.table.setItem(row, column, QTableWidgetItem(value))
