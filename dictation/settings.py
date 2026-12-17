"""Settings window."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QKeySequenceEdit, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import edition, hotkey
from .audio import list_microphones
from .config import Config

DEFAULT_MIC = "Windows default"
MODELS = ["large-v3-turbo", "large-v3", "distil-large-v3.5", "medium", "small", "base"]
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


SERVER_FIELDS = ("server_url", "server_fingerprint", "server_user", "server_device_id", "server_key_file")


class SignInDialog(QDialog):
    """Signs this device in to the dictation server. On success `result_fields`
    holds the settings that identify the server and this device."""

    def __init__(self, url: str, user: str, key_folder, parent=None, confirm=None):
        import socket

        super().__init__(parent)
        self.setWindowTitle("Sign in to the dictation server")
        self.key_folder, self.result_fields = key_folder, None
        self._confirm = confirm or self._ask
        self.address = QLineEdit(url)
        self.address.setPlaceholderText("for example 192.168.1.50")
        self.user = QLineEdit(user)
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.device_name = QLineEdit(socket.gethostname())
        form = QFormLayout()
        form.addRow("Server address", self.address)
        form.addRow("User name", self.user)
        form.addRow("Password", self.password)
        form.addRow("Name for this device", self.device_name)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Sign in")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self.setMinimumWidth(420)

    def _ask(self, code: str) -> bool:
        answer = QMessageBox.question(
            self, "Check the server",
            f"The server's security code is:\n\n        {code}\n\n"
            "The server shows its code when it starts. Do the two match?\n\n"
            "If they differ, something else is answering at that address: choose No.")
        return answer == QMessageBox.StandardButton.Yes

    def accept(self) -> None:
        import secrets
        from pathlib import Path

        from PySide6.QtWidgets import QApplication

        from . import remote

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            url = remote.normalize_url(self.address.text())
            if not self.user.text().strip() or not self.password.text():
                raise remote.ServerError("Type your user name and password.")
            fingerprint = remote.server_identity(url)
            QApplication.restoreOverrideCursor()
            if fingerprint and not self._confirm(remote.security_code(fingerprint)):
                return  # nothing was sent
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            # A fresh file each time, so cancelling Settings afterwards leaves the old sign-in working.
            key_file = Path(self.key_folder) / f"device-{secrets.token_hex(4)}.key"
            device_id, user = remote.enroll(url, fingerprint, self.user.text().strip(), self.password.text(),
                                            self.device_name.text().strip() or "device", key_file)
        except remote.ServerError as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Sign in", str(exc))
            return
        finally:
            self.password.clear()
        QApplication.restoreOverrideCursor()
        self.result_fields = {"server_url": url, "server_fingerprint": fingerprint, "server_user": user,
                              "server_device_id": device_id, "server_key_file": str(key_file)}
        super().accept()


class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, microphones=list_microphones, parent=None, key_folder=None):
        super().__init__(parent)
        self.cfg = cfg
        self.key_folder = key_folder  # where this device's server key is kept
        self.setWindowTitle("Dictation settings")
        self.setMinimumWidth(620)

        tabs = QTabWidget()
        tabs.addTab(self._general_tab(microphones), "General")
        tabs.addTab(self._commands_tab(), "Spoken punctuation")
        tabs.addTab(self._voice_tab(), "Voice commands")
        tabs.addTab(self._shortcuts_tab(), "Shortcuts")
        tabs.addTab(self._vocabulary_tab(), "Vocabulary")
        # Always built (and kept), so saving works the same in both editions.
        server_tab = self._server_page = self._server_tab()
        if edition.NETWORKED:
            tabs.addTab(server_tab, "Server")
        else:
            self.server_on.setChecked(False)
        tabs.addTab(self._advanced_tab(), "Advanced")
        tabs.addTab(self._troubleshooting_tab(), "Troubleshooting")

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
        self.pause.setToolTip("Continuous and press-once modes: how long you stop speaking before the phrase is typed. "
                              "Shorter is faster but may split sentences.")
        self.punctuation = _combo(
            [("Automatic", "auto"),
             ("Spoken only (say \"comma\", \"full stop\"…)", "spoken"),
             ("Automatic, and spoken words too", "both")], cfg.punctuation
        )
        self.numbers = _combo(
            [("As the speech model writes them", "auto"),
             ("Always as digits (1, 2, 3)", "digits"),
             ("Always as Roman numerals (I, II, III)", "roman")], cfg.numbers
        )
        self.numbers.setToolTip(
            "To type a number as a word, say the literal word first: \"word three\" types \"three\". "
            "The literal word is set on the Spoken punctuation tab.")
        self.microphone = _combo([(DEFAULT_MIC, None)] + [(name, name) for name in microphones()], cfg.input_device)
        self.beep = QCheckBox("Play a tone when listening starts and stops")
        self.beep.setChecked(cfg.beep)
        self.keep_mic_open = QCheckBox("Keep the microphone open while dictation is on")
        self.keep_mic_open.setChecked(cfg.keep_mic_open)
        self.keep_mic_open.setToolTip("Prevents the first word being cut off. Turn off to open the microphone only while you dictate.")

        import sys

        self.start_at_login = QCheckBox("Start Dictation when Windows starts" if sys.platform == "win32"
                                        else "Start Dictation when I log in")
        self.start_at_login.setChecked(cfg.start_at_login)
        self.start_at_login.setToolTip("Also in the tray icon's menu.")
        self.status_window = QCheckBox("Show a small status window on screen while dictating")
        self.status_window.setChecked(cfg.status_window)
        self.status_window.setToolTip("Shows Listening, Transcribing or Asleep. Drag it anywhere; double-click it to hide it. "
                                      "Also in the tray icon's menu.")
        self.short_stop = QCheckBox("End short phrases with a full stop")
        self.short_stop.setChecked(cfg.short_phrase_stop)
        self.short_stop.setToolTip("Untick to type a phrase of four words or fewer without the full stop the speech "
                                   "model adds, e.g. for names and search boxes. Capital letters are kept either way.")
        self.typing_delay_on = QCheckBox("Type more slowly, waiting after each character for")
        self.typing_delay_on.setChecked(cfg.typing_delay_enabled)
        self.typing_delay_on.setToolTip("For programs that lose letters when text arrives at full speed, "
                                        "such as some remote desktops and web forms.")
        self.typing_delay = QSpinBox()
        self.typing_delay.setRange(1, 500)
        self.typing_delay.setSuffix(" ms")
        self.typing_delay.setValue(cfg.typing_delay_ms)
        self.typing_delay.setEnabled(cfg.typing_delay_enabled)
        self.typing_delay_on.toggled.connect(self.typing_delay.setEnabled)
        delay_row = QHBoxLayout()
        delay_row.addWidget(self.typing_delay_on)
        delay_row.addWidget(self.typing_delay)
        delay_row.addStretch()

        page = QWidget()
        form = QFormLayout(page)
        form.addRow("Hotkey", self.hotkey)
        hint = QLabel("Click the box and press the keys. Needs one ordinary key, e.g. Ctrl+Shift+Space or F9.")
        hint.setWordWrap(True)
        form.addRow("", hint)
        form.addRow("Hotkey mode", self.mode)
        form.addRow("Pause that ends a phrase", self.pause)
        form.addRow("Punctuation", self.punctuation)
        form.addRow("Numbers", self.numbers)
        form.addRow("Microphone", self.microphone)
        form.addRow("", self.beep)
        form.addRow("", self.keep_mic_open)
        form.addRow("", self.start_at_login)
        form.addRow("", self.status_window)
        form.addRow("", self.short_stop)
        form.addRow("", delay_row)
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
        self.engine = _combo([
            ("Whisper (best with an NVIDIA card; can be taught words)", "whisper"),
            ("Parakeet, English (fast on any computer)", "parakeet-v2"),
            ("Parakeet, 25 European languages (fast on any computer)", "parakeet-v3")], cfg.engine)
        self.model = _combo([(m, m) for m in MODELS], cfg.model, editable=True)
        self.device = _combo([("NVIDIA GPU", "cuda"), ("CPU (slow)", "cpu")], cfg.device)
        self.compute_type = _combo([(c, c) for c in COMPUTE_TYPES], cfg.compute_type, editable=True)
        self.language = QLineEdit(cfg.language)
        self.language.setPlaceholderText("empty = detect automatically")

        box = QGroupBox("Speech model")
        form = QFormLayout(box)
        form.addRow("Engine", self.engine)
        form.addRow("Whisper model", self.model)
        form.addRow("Run on", self.device)
        form.addRow("Precision", self.compute_type)
        form.addRow("Language code", self.language)
        note = QLabel(
            "Changing the engine, model, device or precision reloads the model, which takes a few seconds. "
            "A new model is downloaded the first time it is used (Whisper's default 1.6 GB, Parakeet 0.6 GB).\n\n"
            "Parakeet is several times quicker than Whisper on a computer without an NVIDIA card, with "
            "similar accuracy. It ignores the Whisper model, precision and language boxes, and it cannot use "
            "the Vocabulary word list; pronunciation rules and corrections still work.\n\n"
            "When a dictation server is in use, these settings only matter for the fallback.")
        note.setWordWrap(True)

        self.detect_button = QPushButton("Detect this computer's hardware")
        self.detect_button.clicked.connect(self._detect_hardware)
        self.use_advice_button = QPushButton("Use the suggested settings")
        self.use_advice_button.clicked.connect(self._use_advice)
        self.use_advice_button.hide()
        self.hardware_report = QLabel()
        self.hardware_report.setWordWrap(True)
        self.hardware_report.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._advice = None
        buttons = QHBoxLayout()
        buttons.addWidget(self.detect_button)
        buttons.addWidget(self.use_advice_button)
        buttons.addStretch()

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(box)
        layout.addLayout(buttons)
        layout.addWidget(self.hardware_report)
        layout.addWidget(note)
        layout.addStretch()
        return page

    def _detect_hardware(self, _checked=False, detect=None) -> None:
        from . import hardware

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            found = (detect or hardware.detect)()
        finally:
            QApplication.restoreOverrideCursor()
        self._advice = hardware.recommend(found, self.language.text())
        chosen = (self.engine.currentData(), self.device.currentData())
        matches = chosen == (self._advice.engine, self._advice.device)
        self.hardware_report.setText(hardware.describe(found, self._advice) + (
            "\n\nThe boxes above already match this." if matches else ""))
        self.use_advice_button.setVisible(not matches)

    def _use_advice(self) -> None:
        advice = self._advice
        self.engine.setCurrentIndex(self.engine.findData(advice.engine))
        self.device.setCurrentIndex(self.device.findData(advice.device))
        self.compute_type.setCurrentText(advice.compute_type)
        self.use_advice_button.hide()
        self.hardware_report.setText(self.hardware_report.text() + "\n\nThe boxes above now show this. Press OK to use it.")

    def _server_tab(self) -> QWidget:
        cfg = self.cfg
        self._server = {name: getattr(cfg, name) for name in SERVER_FIELDS}
        self.server_on = QCheckBox("Send speech to my dictation server instead of using this computer's GPU")
        self.server_on.setChecked(cfg.server_enabled)
        self.server_fallback = QCheckBox("If the server cannot be reached, use this computer's own speech model meanwhile")
        self.server_fallback.setChecked(cfg.server_fallback)
        self.server_fallback.setToolTip(
            "For a computer with its own NVIDIA card. The model loads the first time it is needed "
            "(a few seconds; a 1.6 GB download if it has never been used here). "
            "On a computer without one, choose the Parakeet engine on the Advanced tab first, "
            "or leave this unticked: Whisper would be very slow there.")
        self.server_status = QLabel()
        self.server_status.setWordWrap(True)
        self.sign_in_button = QPushButton("Sign in this device…")
        self.sign_in_button.clicked.connect(self._sign_in)
        self.sign_out_button = QPushButton("Sign out")
        self.sign_out_button.clicked.connect(self._sign_out)
        row = QHBoxLayout()
        row.addWidget(self.sign_in_button)
        row.addWidget(self.sign_out_button)
        row.addStretch()
        note = QLabel(
            "Signing in asks for your server user name and password once. After that this device uses "
            "its own key, and the password is not kept.\n\n"
            "While signed in, your shortcuts, vocabulary, pronunciations, punctuation and voice-command "
            "words are shared with your other devices. The hotkey, microphone and macros stay separate "
            "on each device.")
        note.setWordWrap(True)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.server_on)
        layout.addWidget(self.server_fallback)
        layout.addWidget(self.server_status)
        layout.addLayout(row)
        layout.addSpacing(12)
        layout.addWidget(note)
        layout.addStretch()
        self._show_server()
        return page

    def _show_server(self) -> None:
        s = self._server
        signed_in = bool(s["server_device_id"])
        self.server_status.setText(
            f"Signed in to {s['server_url']} as {s['server_user']}." if signed_in else "This device is not signed in.")
        self.sign_out_button.setEnabled(signed_in)

    def _sign_in(self) -> None:
        from pathlib import Path

        from .config import default_path

        folder = Path(self.key_folder) if self.key_folder else default_path().parent
        dialog = SignInDialog(self._server["server_url"], self._server["server_user"], folder, self)
        if dialog.exec():
            self._server = dialog.result_fields
            self.server_on.setChecked(True)
            self._show_server()

    def _sign_out(self) -> None:
        self._server = dict.fromkeys(SERVER_FIELDS, "")
        self.server_on.setChecked(False)
        self._show_server()

    def _troubleshooting_tab(self) -> QWidget:
        import sys

        cfg = self.cfg
        self.linux_keys = _combo([
            ("Virtual keyboard (US layout)", "uinput"),
            ("GNOME remote-control permission (any layout)", "portal"),
            ("xdotool (X11 sessions only)", "xdotool")], cfg.linux_keys)
        self.linux_text = _combo([
            ("Typing each key", "keys"),
            ("Typing, but pasting unusual characters", "keys+paste"),
            ("Pasting everything", "paste")], cfg.linux_text)
        self.linux_paste_keys = _combo([
            ("Ctrl+V (most programs)", "ctrl+v"),
            ("Ctrl+Shift+V (terminals)", "ctrl+shift+v"),
            ("Shift+Insert (programs and terminals)", "shift+insert")], cfg.linux_paste_keys)
        self.linux_hotkey = _combo([
            ("Keyboard devices (works everywhere)", "devices"),
            ("X11 shortcut (X11 sessions only)", "x11"),
            ("GNOME shortcut permission (recent GNOME)", "portal"),
            ("A command: bind \"dictation --toggle\" to a key yourself", "command")], cfg.linux_hotkey)
        self.linux_windows = _combo([
            ("Automatic (X11 compatibility when the status window is on)", "auto"),
            ("Wayland", "wayland"),
            ("X11 compatibility (status window stays on top)", "x11")], cfg.linux_windows)
        self.linux_windows.setToolTip("Takes effect the next time Dictation starts. On a Wayland desktop only X11 "
                                      "compatibility lets the status window stay on top and where you put it; "
                                      "the app's other windows may look slightly less sharp.")
        self.linux_box = QGroupBox("How Dictation presses keys on Linux")
        form = QFormLayout(self.linux_box)
        form.addRow("Press keys using", self.linux_keys)
        form.addRow("Enter text by", self.linux_text)
        form.addRow("Paste with", self.linux_paste_keys)
        form.addRow("Get the hotkey from", self.linux_hotkey)
        form.addRow("Show Dictation's windows using", self.linux_windows)
        hint = QLabel(
            "If text does not appear or comes out wrong, try another combination, then press "
            "\"Test typing\". Unusual characters are accents, curly quotes and long dashes. "
            "Without pasting they are entered with Ctrl+Shift+U, which some programs do not support.")
        hint.setWordWrap(True)
        form.addRow(hint)
        self.linux_box.setVisible(sys.platform == "linux")

        self.check_button = QPushButton("Check this computer")
        self.check_button.clicked.connect(self._run_checks)
        self.test_typing_button = QPushButton("Test typing in 3 seconds")
        self.test_typing_button.clicked.connect(self._test_typing)
        copy = QPushButton("Copy results")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.check_results.toPlainText()))
        row = QHBoxLayout()
        row.addWidget(self.check_button)
        row.addWidget(self.test_typing_button)
        row.addWidget(copy)
        row.addStretch()
        self.check_results = QPlainTextEdit()
        self.check_results.setReadOnly(True)
        self.check_results.setPlaceholderText(
            "\"Check this computer\" tests the microphone, the speech model or server, and the ways of "
            "typing and reading the hotkey, using the choices above (saved or not).\n\n"
            "\"Test typing\" types a sample sentence into whichever window you click in during the countdown.")

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.linux_box)
        layout.addLayout(row)
        layout.addWidget(self.check_results)
        return page

    def _linux_choices(self) -> dict:
        return {"linux_keys": self.linux_keys.currentData(), "linux_text": self.linux_text.currentData(),
                "linux_paste_keys": self.linux_paste_keys.currentData(), "linux_hotkey": self.linux_hotkey.currentData(),
                "linux_windows": self.linux_windows.currentData()}

    def _run_checks(self) -> None:
        from . import diagnose

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            cfg = replace(self.cfg, server_enabled=self.server_on.isChecked(), **self._server, **self._linux_choices())
            text = diagnose.as_text(diagnose.run(cfg))
        except Exception as exc:  # a check itself broke: still show something useful
            text = f"The checks could not finish: {exc!r}"
        finally:
            QApplication.restoreOverrideCursor()
        self.check_results.setPlainText(text)

    TEST_SENTENCE = "Dictation test: Hello, World! 123 (café, “quotes”, long—dash)\n"

    def _test_typing(self, _checked=False, typer=None, delay_ms: int = 3000) -> None:
        """Type a sample into whatever window has the keyboard after the countdown,
        using the choices on this tab even if they are not saved yet."""
        import sys

        from PySide6.QtCore import QTimer

        def go() -> None:
            self.test_typing_button.setEnabled(True)
            try:
                if typer:
                    typer(self.TEST_SENTENCE)
                elif sys.platform == "linux":
                    from . import linux_input

                    linux_input.configure(replace(self.cfg, **self._linux_choices()))
                    try:
                        linux_input.type_text(self.TEST_SENTENCE)
                    finally:
                        linux_input.configure(self.cfg)  # back to the saved choices until Save is pressed
                else:
                    from .typer import type_text

                    type_text(self.TEST_SENTENCE)
                self.check_results.setPlainText(
                    "Typed the test sentence. It should read:\n\n" + self.TEST_SENTENCE.strip() +
                    "\n\nIf it is missing or different, choose another method above and test again.")
            except Exception as exc:
                self.check_results.setPlainText(f"Typing failed: {exc}")

        self.test_typing_button.setEnabled(False)
        self.check_results.setPlainText("Click in the window to type into… typing in 3 seconds.")
        QTimer.singleShot(delay_ms, go)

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
            numbers=self.numbers.currentData(),
            input_device=self.microphone.currentData(), beep=self.beep.isChecked(),
            keep_mic_open=self.keep_mic_open.isChecked(), spoken_commands=commands,
            pause_seconds=round(self.pause.value(), 1), voice_commands=voice,
            shortcuts=shortcuts, replacements=replacements, vocabulary=vocabulary,
            command_prefix_enabled=self.prefix_on.isChecked(), command_prefix=prefix or self.cfg.command_prefix,
            literal_word_enabled=self.literal_on.isChecked(), literal_word=literal or self.cfg.literal_word,
            engine=self.engine.currentData(), model=value(self.model), device=self.device.currentData(),
            compute_type=value(self.compute_type), language=self.language.text().strip(),
            start_at_login=self.start_at_login.isChecked(), status_window=self.status_window.isChecked(), short_phrase_stop=self.short_stop.isChecked(),
            typing_delay_enabled=self.typing_delay_on.isChecked(), typing_delay_ms=self.typing_delay.value(),
        )
        cfg = replace(cfg, **self._linux_choices())
        if self.server_on.isChecked() and not self._server["server_device_id"]:
            raise ValueError("Sign this device in on the Server tab first, or untick the box there.")
        if self._server["server_device_id"] != self.cfg.server_device_id:
            cfg.settings_version = 0  # a different sign-in: fetch that account's shared settings afresh
        cfg = replace(cfg, server_enabled=self.server_on.isChecked(),
                      server_fallback=self.server_fallback.isChecked(), **self._server)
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
