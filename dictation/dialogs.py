"""Small pop-up boxes opened by voice: correct the last phrase, add a word."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout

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
