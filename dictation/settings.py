"""Settings window."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QKeySequenceEdit, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import hotkey
from .audio import list_microphones
from .config import Config

DEFAULT_MIC = "Windows default"
MODELS = ["large-v3-turbo", "large-v3", "medium", "small", "base"]
COMPUTE_TYPES = ["float16", "int8_float16", "int8"]
VOICE_ACTIONS = [  # (action, what it does)
    ("scratch", "Delete the last phrase typed"),
    ("sleep", "Stop typing but keep listening (continuous mode)"),
    ("wake", "Start typing again after sleeping"),
    ("stop", "Stop listening and close the microphone (continuous mode)"),
    ("correct", "Open a box to correct the last phrase"),
    ("add_word", "Open a box to teach a new word"),
]


def hotkey_to_qt(combo: str) -> QKeySequence:
    return QKeySequence(combo.lower().replace("win", "meta"))


def hotkey_from_qt(sequence: QKeySequence) -> str:
    text = sequence.toString(QKeySequence.SequenceFormat.PortableText).lower().replace("meta", "win")
    parts = text.split("+") if text else []
    order = ["ctrl", "shift", "alt", "win"]  # modifiers first, in the usual order
    return "+".join(sorted(parts, key=lambda part: order.index(part) if part in order else len(order)))


def _show(typed: str) -> str:
    return typed.replace("\\", "\\\\").replace("\n", "\\n")


def _read(shown: str) -> str:
    out, i = "", 0
    while i < len(shown):
        if shown[i] == "\\" and i + 1 < len(shown) and shown[i + 1] in "n\\":
            out += "\n" if shown[i + 1] == "n" else "\\"
            i += 2
        else:
            out += shown[i]
            i += 1
    return out


def _combo(options: list[tuple[str, object]], current, editable: bool = False) -> QComboBox:
    box = QComboBox()
    box.setEditable(editable)
    for label, value in options:
        box.addItem(label, value)
    index = box.findData(current)
    if index < 0:  # a value set by hand in the file: keep it selectable
        box.addItem(str(current), current)
        index = box.count() - 1
    box.setCurrentIndex(index)
    return box


class PairTable(QWidget):
    """A two-column table of "what is heard" -> "what is typed", with Add and Remove."""

    def __init__(self, name: str, headers: tuple[str, str], note: str, pairs: dict[str, str]):
        super().__init__()
        self.name = name
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(list(headers))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        for heard, typed in pairs.items():
            self.add(heard, typed)

        add = QPushButton("Add")
        add.clicked.connect(lambda: self.add("", "", edit=True))
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self.remove_selected)
        buttons = QHBoxLayout()
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch()

        label = QLabel(note)
        label.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(self.table)
        layout.addLayout(buttons)

    def add(self, heard: str, typed: str, edit: bool = False) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(heard))
        self.table.setItem(row, 1, QTableWidgetItem(_show(typed)))
        if edit:
            self.table.setCurrentCell(row, 0)
            self.table.editItem(self.table.item(row, 0))

    def remove_selected(self) -> None:
        for row in sorted({index.row() for index in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)

    def pairs(self) -> dict[str, str]:
        """The table's contents; raises ValueError with a message for the user."""
        result: dict[str, str] = {}
        for row in range(self.table.rowCount()):
            heard = " ".join(self.table.item(row, 0).text().lower().split())
            typed = _read(self.table.item(row, 1).text())
            if not heard and not typed:
                continue
            if not heard or not typed:
                raise ValueError(f"{self.name} row {row + 1} needs both columns filled in.")
            if heard in result:
                raise ValueError(f"{self.name}: \"{heard}\" is listed twice.")
            result[heard] = typed
        return result


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, microphones=list_microphones, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Dictation settings")
        self.setMinimumWidth(620)

        tabs = QTabWidget()
        tabs.addTab(self._general_tab(microphones), "General")
        tabs.addTab(self._commands_tab(), "Spoken punctuation")
        tabs.addTab(self._voice_tab(), "Voice commands")
        tabs.addTab(self._shortcuts_tab(), "Shortcuts")
        tabs.addTab(self._vocabulary_tab(), "Vocabulary")
        tabs.addTab(self._advanced_tab(), "Advanced")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

    # -- tabs -----------------------------------------------------------------
    def _general_tab(self, microphones) -> QWidget:
        cfg = self.cfg
        self.hotkey = QKeySequenceEdit(hotkey_to_qt(cfg.hotkey))
        self.hotkey.setMaximumSequenceLength(1)
        from .tray import MODE_LABELS

        self.mode = _combo([(label, mode) for mode, label in MODE_LABELS], cfg.mode)
        self.pause = QDoubleSpinBox()
        self.pause.setRange(0.2, 5.0)
        self.pause.setSingleStep(0.1)
        self.pause.setDecimals(1)
        self.pause.setSuffix(" seconds")
        self.pause.setValue(cfg.pause_seconds)
        self.pause.setToolTip("Continuous mode: how long you stop speaking before the phrase is typed. "
                              "Shorter is faster but may split sentences.")
        self.punctuation = _combo(
            [("Automatic", "auto"),
             ("Spoken only (say \"comma\", \"full stop\"…)", "spoken"),
             ("Automatic, and spoken words too", "both")], cfg.punctuation
        )
        self.microphone = _combo([(DEFAULT_MIC, None)] + [(name, name) for name in microphones()], cfg.input_device)
        self.beep = QCheckBox("Play a tone when listening starts and stops")
        self.beep.setChecked(cfg.beep)
        self.keep_mic_open = QCheckBox("Keep the microphone open while dictation is on")
        self.keep_mic_open.setChecked(cfg.keep_mic_open)
        self.keep_mic_open.setToolTip("Prevents the first word being cut off. Turn off to open the microphone only while you dictate.")

        page = QWidget()
        form = QFormLayout(page)
        form.addRow("Hotkey", self.hotkey)
        hint = QLabel("Click the box and press the keys. Needs one ordinary key, e.g. Ctrl+Shift+Space or F9.")
        hint.setWordWrap(True)
        form.addRow("", hint)
        form.addRow("Hotkey mode", self.mode)
        form.addRow("Pause that ends a phrase", self.pause)
        form.addRow("Punctuation", self.punctuation)
        form.addRow("Microphone", self.microphone)
        form.addRow("", self.beep)
        form.addRow("", self.keep_mic_open)
        return page

    def _commands_tab(self) -> QWidget:
        self.spoken = PairTable(
            "Spoken punctuation", ("When I say", "Type this"),
            "Used when punctuation (General tab) is set to Spoken only, or to Automatic and spoken "
            "words too. Double-click a cell to change it. Type \\n for the Enter key. "
            "Use | between different ways of saying it. A symbol whose phrase starts with "
            "\"open\" hugs the next word; one starting with \"close\" hugs the word before.",
            self.cfg.spoken_commands,
        )
        self.commands = self.spoken.table
        self._add_command = self.spoken.add
        self.literal_on = QCheckBox("To type the word itself, say this first:")
        self.literal_on.setChecked(self.cfg.literal_word_enabled)
        self.literal_on.setToolTip("Example: \"word comma\" types the word \"comma\" instead of a , symbol.")
        self.literal_word = QLineEdit(self.cfg.literal_word)
        self.literal_word.setMaximumWidth(160)
        self.literal_on.toggled.connect(self.literal_word.setEnabled)
        self.literal_word.setEnabled(self.cfg.literal_word_enabled)
        row = QHBoxLayout()
        row.addWidget(self.literal_on)
        row.addWidget(self.literal_word)
        row.addStretch()
        self.spoken_off = QLabel(
            "<b>These are not in use right now.</b> Punctuation on the General tab is set to Automatic. "
            "Choose \"Spoken only\" or \"Automatic, and spoken words too\" there to use them."
        )
        self.spoken_off.setWordWrap(True)
        self.spoken_off.setStyleSheet("background:#fff3cd; color:#5c4400; padding:8px; border:1px solid #e0c060;")
        show = lambda: self.spoken_off.setVisible(self.punctuation.currentData() == "auto")  # noqa: E731
        self.punctuation.currentIndexChanged.connect(show)
        show()
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 9)  # the table widget brings its own margins
        layout.addWidget(self.spoken_off)
        layout.addWidget(self.spoken)
        row.setContentsMargins(11, 0, 11, 0)
        layout.addLayout(row)
        return page

    def _shortcuts_tab(self) -> QWidget:
        self.shortcuts = PairTable(
            "Shortcuts", ("When I say", "Type this"),
            "Say the short phrase and the full text is typed in its place, in any mode and "
            "anywhere in a sentence. Choose phrases you would not say otherwise. "
            "Type \\n for the Enter key. Use | between different ways of saying it.",
            self.cfg.shortcuts,
        )
        return self.shortcuts

    def _vocabulary_tab(self) -> QWidget:
        self.vocabulary = QPlainTextEdit("\n".join(self.cfg.vocabulary))
        self.vocabulary.setPlaceholderText("One word or name per line, spelled the way it should be written")
        self.vocabulary.setMaximumHeight(110)
        words_note = QLabel(
            "Words to listen out for: names and jargon the speech model should prefer when it "
            "hears something similar. Keep the list short; a very long list loses its effect."
        )
        words_note.setWordWrap(True)
        self.replacements = PairTable(
            "Pronunciations", ("When it hears", "Write"),
            "Pronunciations and fixes: whenever the left side is heard, the right side is written. "
            "Use this when a word keeps coming out wrong. List everything it gets heard as, "
            "separated by |, e.g. \"liza | lies uh\" → \"Lyza\".",
            self.cfg.replacements,
        )
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(words_note)
        layout.addWidget(self.vocabulary)
        layout.addWidget(self.replacements)
        return page

    def _voice_tab(self) -> QWidget:
        self.voice = QTableWidget(len(VOICE_ACTIONS), 2)
        self.voice.setHorizontalHeaderLabels(["When I say", "Do this"])
        self.voice.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.voice.verticalHeader().hide()
        for row, (action, description) in enumerate(VOICE_ACTIONS):
            self.voice.setItem(row, 0, QTableWidgetItem(self.cfg.voice_commands.get(action, "")))
            label = QTableWidgetItem(description)
            label.setFlags(label.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.voice.setItem(row, 1, label)

        note = QLabel(
            "Say the phrase on its own, with a pause before and after, and it is obeyed "
            "instead of typed. Double-click a phrase to change it; leave it empty to turn that command off. "
            "If a command is often misheard, add what it is heard as after a |, e.g. \"add word | edward\"."
        )
        note.setWordWrap(True)
        self.prefix_on = QCheckBox("Only obey commands that start with:")
        self.prefix_on.setChecked(self.cfg.command_prefix_enabled)
        self.prefix_on.setToolTip(
            "Example: with \"computer\", you say \"computer scratch that\". Plain \"scratch that\" is then "
            "typed as ordinary words. Spoken punctuation and shortcuts are not affected."
        )
        self.prefix = QLineEdit(self.cfg.command_prefix)
        self.prefix.setMaximumWidth(160)
        self.prefix_on.toggled.connect(self.prefix.setEnabled)
        self.prefix.setEnabled(self.cfg.command_prefix_enabled)
        row = QHBoxLayout()
        row.addWidget(self.prefix_on)
        row.addWidget(self.prefix)
        row.addStretch()

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(note)
        layout.addWidget(self.voice)
        layout.addLayout(row)
        return page

    def _advanced_tab(self) -> QWidget:
        cfg = self.cfg
        self.model = _combo([(m, m) for m in MODELS], cfg.model, editable=True)
        self.device = _combo([("NVIDIA GPU", "cuda"), ("CPU (slow)", "cpu")], cfg.device)
        self.compute_type = _combo([(c, c) for c in COMPUTE_TYPES], cfg.compute_type, editable=True)
        self.language = QLineEdit(cfg.language)
        self.language.setPlaceholderText("empty = detect automatically")

        box = QGroupBox("Speech model")
        form = QFormLayout(box)
        form.addRow("Model", self.model)
        form.addRow("Run on", self.device)
        form.addRow("Precision", self.compute_type)
        form.addRow("Language code", self.language)
        note = QLabel("Changing the model, device or precision reloads the model, which takes a few seconds. A new model is downloaded the first time it is used.")
        note.setWordWrap(True)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(box)
        layout.addWidget(note)
        layout.addStretch()
        return page

    # -- result -------------------------------------------------------------------
    def new_config(self) -> Config:
        """Build settings from the window; raises ValueError with a message for the user."""
        combo = hotkey_from_qt(self.hotkey.keySequence())
        if not combo:
            raise ValueError("Please choose a hotkey.")
        try:
            hotkey.parse(combo)
        except ValueError:
            raise ValueError(
                f"\"{combo}\" cannot be used as the hotkey. Use one ordinary key, optionally with "
                "Ctrl, Shift, Alt or Win, for example Ctrl+Shift+Space or F9."
            ) from None

        commands = self.spoken.pairs()
        shortcuts = self.shortcuts.pairs()
        replacements = self.replacements.pairs()
        vocabulary = list(dict.fromkeys(w.strip() for w in self.vocabulary.toPlainText().splitlines() if w.strip()))
        taken = set(commands) & set(shortcuts)
        if taken:
            raise ValueError(f"\"{sorted(taken)[0]}\" is both a shortcut and spoken punctuation.")

        voice = {
            action: " ".join(self.voice.item(row, 0).text().lower().split())
            for row, (action, _) in enumerate(VOICE_ACTIONS)
        }
        from .text import alternatives

        used = [alt for phrase in voice.values() for alt in alternatives(phrase)]
        if len(set(used)) != len(used):
            raise ValueError("Two voice commands use the same phrase.")
        if voice["sleep"] and not voice["wake"]:
            raise ValueError("The sleep command needs a wake phrase too, or there is no way to wake by voice.")

        prefix = " ".join(self.prefix.text().lower().split())
        literal = " ".join(self.literal_word.text().lower().split())
        if self.prefix_on.isChecked() and not prefix:
            raise ValueError("Type the word or phrase that commands must start with, or untick that box.")
        if self.literal_on.isChecked() and not literal:
            raise ValueError("Type the word that makes punctuation words literal, or untick that box.")

        def value(box: QComboBox):
            if box.isEditable() and box.currentText() != box.itemText(box.currentIndex()):
                return box.currentText().strip()
            return box.currentData()

        cfg = replace(
            self.cfg,
            hotkey=combo, mode=self.mode.currentData(), punctuation=self.punctuation.currentData(),
            input_device=self.microphone.currentData(), beep=self.beep.isChecked(),
            keep_mic_open=self.keep_mic_open.isChecked(), spoken_commands=commands,
            pause_seconds=round(self.pause.value(), 1), voice_commands=voice,
            shortcuts=shortcuts, replacements=replacements, vocabulary=vocabulary,
            command_prefix_enabled=self.prefix_on.isChecked(), command_prefix=prefix or self.cfg.command_prefix,
            literal_word_enabled=self.literal_on.isChecked(), literal_word=literal or self.cfg.literal_word,
            model=value(self.model), device=self.device.currentData(),
            compute_type=value(self.compute_type), language=self.language.text().strip(),
        )
        if not cfg.model or not cfg.compute_type:
            raise ValueError("The model and precision cannot be empty.")
        cfg.validate()
        return cfg

    def accept(self) -> None:
        try:
            self.saved_config = self.new_config()
        except ValueError as exc:
            QMessageBox.warning(self, "Dictation settings", str(exc))
            return
        super().accept()
