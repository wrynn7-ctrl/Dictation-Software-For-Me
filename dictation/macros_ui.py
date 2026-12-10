"""Windows for viewing and editing voice macros. Saving needs the macro passphrase."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from . import macros as macros_mod
from .macros import STEP_KINDS, TAMPERED, MacroStore, WrongPassphrase
from .settings import _read, _show
from .text import alternatives

TITLE = "Dictation macros"


class PassphraseDialog(QDialog):
    """Ask for the macro passphrase; with new=True, choose one (typed twice)."""

    def __init__(self, new: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.new = new
        self.first = QLineEdit()
        self.first.setEchoMode(QLineEdit.EchoMode.Password)
        self.second = QLineEdit()
        self.second.setEchoMode(QLineEdit.EchoMode.Password)
        form = QFormLayout()
        if new:
            note = QLabel(
                "Choose a passphrase for macros. You will be asked for it only when you add, change "
                "or remove a macro, never to dictate or to run one.\n\n"
                "Windows will then ask for administrator approval once, so the key that checks your "
                "macros is stored where it cannot be changed silently.\n\n"
                "If you forget the passphrase, the only way forward is a reset that deletes all macros."
            )
            form.addRow("New passphrase", self.first)
            form.addRow("Type it again", self.second)
        else:
            note = QLabel("Enter the macro passphrase to save these changes.")
            form.addRow("Passphrase", self.first)
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(note)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self.setMinimumWidth(420)

    def accept(self) -> None:
        if self.new and len(self.first.text()) < 8:
            QMessageBox.warning(self, TITLE, "Please use at least 8 characters.")
        elif self.new and self.first.text() != self.second.text():
            QMessageBox.warning(self, TITLE, "The two passphrases do not match.")
        elif self.first.text():
            super().accept()


def ask_passphrase(parent, new: bool) -> str | None:
    dialog = PassphraseDialog(new, parent)
    return dialog.first.text() if dialog.exec() else None


class MacroEditor(QDialog):
    """One macro: the phrase and its steps, in order."""

    def __init__(self, macro: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit macro" if macro else "New macro")
        self.setMinimumSize(560, 360)
        self.phrase = QLineEdit(macro["phrase"] if macro else "")
        self.phrase.setPlaceholderText("e.g. open chrome   (use | between different ways of saying it)")
        self.steps = QTableWidget(0, 2)
        self.steps.setHorizontalHeaderLabels(["Do this", "With"])
        self.steps.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.steps.setColumnWidth(0, 250)
        self.steps.verticalHeader().hide()
        for step in (macro["steps"] if macro else []):
            self.add_step(step["do"], step["value"])

        row = QHBoxLayout()
        for label, action in (("Add step", lambda: self.add_step("text", "", edit=True)),
                              ("Remove step", self.remove_step),
                              ("Move up", lambda: self.move(-1)), ("Move down", lambda: self.move(1))):
            button = QPushButton(label)
            button.clicked.connect(action)
            row.addWidget(button)
        row.addStretch()
        self.test_button = QPushButton("Test in 3 seconds")
        self.test_button.setToolTip("Runs these steps after 3 seconds, so you have time to click into the window they should act on.")
        self.test_button.clicked.connect(self.test)
        row.addWidget(self.test_button)
        hint = QLabel(
            "Steps run from top to bottom. Keys are written like ctrl+s, alt+f4, enter or win+r. "
            "Open takes a program, file, folder or web address. In text, \\n is the Enter key."
        )
        hint.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form = QFormLayout()
        form.addRow("When I say", self.phrase)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.steps)
        layout.addLayout(row)
        layout.addWidget(hint)
        layout.addWidget(buttons)

    def add_step(self, kind: str, value: str, edit: bool = False, at: int | None = None) -> None:
        row = self.steps.rowCount() if at is None else at
        self.steps.insertRow(row)
        box = QComboBox()
        for key, label in STEP_KINDS.items():
            box.addItem(label, key)
        box.setCurrentIndex(box.findData(kind))
        self.steps.setCellWidget(row, 0, box)
        self.steps.setItem(row, 1, QTableWidgetItem(_show(value) if kind == "text" else value))
        if edit:
            self.steps.setCurrentCell(row, 1)

    def _step(self, row: int) -> dict:
        kind = self.steps.cellWidget(row, 0).currentData()
        value = self.steps.item(row, 1).text()
        return {"do": kind, "value": _read(value) if kind == "text" else value.strip()}

    def remove_step(self) -> None:
        if self.steps.currentRow() >= 0:
            self.steps.removeRow(self.steps.currentRow())

    def move(self, offset: int) -> None:
        row, target = self.steps.currentRow(), self.steps.currentRow() + offset
        if row < 0 or not 0 <= target < self.steps.rowCount():
            return
        step = self._step(row)
        self.steps.removeRow(row)
        self.add_step(step["do"], step["value"], at=target)
        self.steps.setCurrentCell(target, 1)

    def test(self, runner=None, delay_ms: int = 3000) -> None:
        """Try the steps without saving, to separate 'not heard' from 'does not work'."""
        from PySide6.QtCore import QTimer

        macro = self.macro()
        try:
            macros_mod.validate([dict(macro, phrase=macro["phrase"] or "test")])
        except ValueError as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return

        def go():
            self.test_button.setEnabled(True)
            try:
                if runner:
                    runner(macro["steps"])
                else:
                    from .typer import press_keys, type_text

                    macros_mod.run(macro["steps"], type_text=type_text, press_keys=press_keys)
            except Exception as exc:
                QMessageBox.warning(self, TITLE, f"The macro stopped with a problem:\n{exc}")

        self.test_button.setEnabled(False)
        QTimer.singleShot(delay_ms, go)

    def macro(self) -> dict:
        return {"phrase": " | ".join(alternatives(self.phrase.text())),
                "steps": [self._step(row) for row in range(self.steps.rowCount())]}

    def accept(self) -> None:
        try:
            macros_mod.validate([self.macro()])
        except ValueError as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return
        super().accept()


class CatalogDialog(QDialog):
    """Macros kept on the dictation server, to copy onto this device."""

    def __init__(self, items: list[dict], client, parent=None):
        super().__init__(parent)
        self.items, self.client, self.imported = list(items), client, []
        self.setWindowTitle("Server macro catalog")
        self.setMinimumSize(640, 320)
        note = QLabel(
            "Importing copies a macro into this device's list. Read what it does first: it only takes "
            "effect once you press Save in the macros window and give your passphrase.")
        note.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["When I say", "What happens", "Shared from"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 180)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        row = QHBoxLayout()
        for label, action in (("Import to this device", self.import_selected), ("Delete from server", self.delete_selected)):
            button = QPushButton(label)
            button.clicked.connect(action)
            row.addWidget(button)
        row.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(note)
        layout.addWidget(self.table)
        layout.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        self.table.setRowCount(0)
        for item in self.items:
            row = self.table.rowCount()
            self.table.insertRow(row)
            try:
                what = macros_mod.describe(item["steps"])
            except Exception:
                what = "(not a usable macro)"
            for column, text in enumerate((str(item.get("phrase", "")), what, str(item.get("from_device", "")))):
                self.table.setItem(row, column, QTableWidgetItem(text))

    def import_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        macro = {"phrase": self.items[row].get("phrase"), "steps": self.items[row].get("steps")}
        try:
            macros_mod.validate([macro])  # the server's copy is not trusted until it passes the same checks
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            QMessageBox.warning(self, TITLE, f"This macro cannot be imported: {exc}")
            return
        self.imported = [m for m in self.imported if m["phrase"] != macro["phrase"]] + [macro]
        self.table.item(row, 2).setText("imported")

    def delete_selected(self) -> None:
        from .remote import ServerError

        row = self.table.currentRow()
        if row < 0:
            return
        try:
            self.client.delete_macro(self.items[row]["id"])
        except ServerError as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return
        del self.items[row]
        self.refresh()


class MacrosDialog(QDialog):
    """The list of macros. Nothing is changed on disk until Save and the passphrase."""

    def __init__(self, store: MacroStore, macros: list[dict], reserved: dict[str, str] | None = None,
                 ask=ask_passphrase, parent=None, client_factory=None):
        super().__init__(parent)
        self.store, self.ask = store, ask
        self.client_factory = client_factory  # connects to the dictation server; None when not in use
        self.macros = [dict(m) for m in macros]
        self.reserved = reserved or {}  # phrase -> what already uses it
        self.setWindowTitle(TITLE)
        self.setMinimumSize(640, 380)

        self.warning = QLabel(
            "<b>The macro file was changed outside this app, so all macros are switched off.</b><br>"
            "If you did not do this, someone or something else altered it. To use macros again, "
            "press Reset, which deletes the changed file and starts with an empty list."
        )
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("background:#fff3cd; color:#5c4400; padding:8px; border:1px solid #e0c060;")
        self.warning.setVisible(store.status == TAMPERED)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["When I say", "What happens"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 200)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(lambda: self.edit())

        row = QHBoxLayout()
        for label, action in (("Add…", self.add), ("Edit…", self.edit), ("Remove", self.remove)):
            button = QPushButton(label)
            button.clicked.connect(action)
            row.addWidget(button)
        if client_factory:
            for label, action in (("Share to server", self.share), ("Server catalog…", self.open_catalog)):
                button = QPushButton(label)
                button.clicked.connect(action)
                row.addWidget(button)
        row.addStretch()
        reset = QPushButton("Reset / forgot passphrase…")
        reset.clicked.connect(self.reset)
        row.addWidget(reset)

        note = QLabel("Say a macro's phrase on its own, with a pause before and after, and its steps are carried out.")
        note.setWordWrap(True)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.warning)
        layout.addWidget(note)
        layout.addWidget(self.table)
        layout.addLayout(row)
        layout.addWidget(buttons)
        self.refresh()

    def refresh(self) -> None:
        self.table.setRowCount(0)
        for macro in self.macros:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(macro["phrase"]))
            self.table.setItem(row, 1, QTableWidgetItem(macros_mod.describe(macro["steps"])))

    def _edit(self, macro: dict | None) -> dict | None:
        editor = MacroEditor(macro, self)
        return editor.macro() if editor.exec() else None

    def add(self) -> None:
        macro = self._edit(None)
        if macro:
            self.macros.append(macro)
            self.refresh()

    def edit(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            macro = self._edit(self.macros[row])
            if macro:
                self.macros[row] = macro
                self.refresh()

    def remove(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            del self.macros[row]
            self.refresh()

    # -- the catalog on the dictation server ------------------------------------------
    def share(self) -> None:
        """Copy the selected macro to the server's catalog, for importing on other devices."""
        from .remote import ServerError

        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, TITLE, "Select a macro to share first.")
            return
        macro = self.macros[row]
        try:
            macros_mod.validate([macro])
            self.client_factory().share_macro(macro["phrase"], macro["steps"])
        except (ValueError, ServerError) as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return
        QMessageBox.information(self, TITLE, f"\"{macro['phrase']}\" is now in the server catalog.")

    def open_catalog(self) -> None:
        from .remote import ServerError

        try:
            client = self.client_factory()
            items = client.catalog()
        except ServerError as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return
        dialog = CatalogDialog(items, client, self)
        dialog.exec()
        for macro in dialog.imported:
            self.macros = [m for m in self.macros if m["phrase"] != macro["phrase"]] + [macro]
        self.refresh()

    def reset(self) -> None:
        answer = QMessageBox.question(
            self, TITLE, "Reset deletes ALL macros and lets you choose a new passphrase. Continue?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        passphrase = self.ask(self, True)
        if not passphrase:
            return
        try:
            self.store.reset(passphrase)
        except PermissionError as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return
        self.macros = []
        self.warning.hide()
        self.refresh()
        super().accept()  # the (now empty) list is what is in use

    def accept(self) -> None:
        try:
            if self.store.status == TAMPERED:
                raise ValueError("The macro file was changed outside this app. Use Reset before saving new macros.")
            macros_mod.validate(self.macros)
            for macro in self.macros:
                for alt in alternatives(macro["phrase"]):
                    if alt in self.reserved:
                        raise ValueError(f"\"{alt}\" is already used by {self.reserved[alt]}.")
            if not self.store.has_passphrase():
                passphrase = self.ask(self, True)
                if not passphrase:
                    return
                self.store.set_passphrase(passphrase)
            else:
                passphrase = self.ask(self, False)
                if not passphrase:
                    return
            self.store.save(self.macros, passphrase)
        except (ValueError, WrongPassphrase, PermissionError) as exc:
            QMessageBox.warning(self, TITLE, str(exc))
            return
        super().accept()
