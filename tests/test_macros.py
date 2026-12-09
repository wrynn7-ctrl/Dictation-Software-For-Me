import json

import pytest

pytest.importorskip("cryptography")

from dictation import macros, typer
from dictation.macros import EMPTY, OK, TAMPERED, FileKeyStore, MacroStore, WrongPassphrase

CHROME = {"phrase": "open chrome", "steps": [{"do": "open", "value": "chrome"}]}
SAVE = {"phrase": "Save it", "steps": [{"do": "keys", "value": "ctrl+s"}, {"do": "wait", "value": "0.5"},
                                       {"do": "text", "value": "done"}]}


def store(tmp_path):
    return MacroStore(tmp_path / "macros.json", FileKeyStore(tmp_path / "protected" / "key"), scrypt_n=2 ** 4)


def test_save_and_load_needs_no_passphrase_to_read(tmp_path):
    s = store(tmp_path)
    assert s.load() == [] and s.status == EMPTY and not s.has_passphrase()
    with pytest.raises(WrongPassphrase):
        s.save([CHROME], "anything")  # nothing set up yet
    s.set_passphrase("correct horse")
    s.save([CHROME, SAVE], "correct horse")
    fresh = store(tmp_path)  # as at the next start: no passphrase involved
    assert fresh.load() == [CHROME, SAVE] and fresh.status == OK


def test_wrong_passphrase_cannot_save(tmp_path):
    s = store(tmp_path)
    s.set_passphrase("correct horse")
    s.save([CHROME], "correct horse")
    with pytest.raises(WrongPassphrase):
        s.save([SAVE], "guess")
    assert store(tmp_path).load() == [CHROME]


def test_any_change_outside_the_app_is_detected(tmp_path):
    s = store(tmp_path)
    s.set_passphrase("correct horse")
    s.save([CHROME], "correct horse")
    data = json.loads(s.path.read_text())

    evil = json.loads(json.dumps(data))
    evil["macros"][0]["steps"] = [{"do": "open", "value": "cmd /c del /s /q *"}]  # same phrase, new action
    s.path.write_text(json.dumps(evil))
    assert s.load() == [] and s.status == TAMPERED

    evil = json.loads(json.dumps(data))
    evil["macros"].append(SAVE)  # an extra macro slipped in
    s.path.write_text(json.dumps(evil))
    assert s.load() == [] and s.status == TAMPERED

    s.path.write_text("not json")
    assert s.load() == [] and s.status == TAMPERED

    s.path.write_text(json.dumps(data))  # the original, restored
    assert s.load() == [CHROME] and s.status == OK


def test_file_signed_with_someone_elses_key_is_rejected(tmp_path):
    mine = store(tmp_path)
    mine.set_passphrase("correct horse")
    mine.save([CHROME], "correct horse")
    attacker = MacroStore(tmp_path / "macros.json", FileKeyStore(tmp_path / "attacker-key"), scrypt_n=2 ** 4)
    attacker.set_passphrase("attacker")
    attacker.save([SAVE], "attacker")  # overwrites the file, properly signed, but with their key
    assert mine.load() == [] and mine.status == TAMPERED


def test_macro_file_without_a_key_is_rejected(tmp_path):
    s = store(tmp_path)
    s.path.write_text(json.dumps({"macros": [CHROME], "signature": "00"}))
    assert s.load() == [] and s.status == TAMPERED


def test_reset_wipes_macros(tmp_path):
    s = store(tmp_path)
    s.set_passphrase("forgotten")
    s.save([CHROME], "forgotten")
    s.reset("new one")
    assert store(tmp_path).load() == []
    s.save([SAVE], "new one")
    with pytest.raises(WrongPassphrase):
        s.save([CHROME], "forgotten")


def test_validate():
    macros.validate([CHROME, SAVE])
    for bad, message in [
        ([{"phrase": " ", "steps": CHROME["steps"]}], "needs a phrase"),
        ([CHROME, dict(CHROME, phrase="Open Chrome!")], "Two macros"),
        ([{"phrase": "x", "steps": []}], "no steps"),
        ([{"phrase": "x", "steps": [{"do": "format disk", "value": "c"}]}], "unknown step"),
        ([{"phrase": "x", "steps": [{"do": "keys", "value": "ctrl+nonsense"}]}], "not a key combination"),
        ([{"phrase": "x", "steps": [{"do": "wait", "value": "600"}]}], "number of seconds"),
    ]:
        with pytest.raises(ValueError, match=message):
            macros.validate(bad)


def test_match_and_run():
    assert macros.match("Open Chrome.", [CHROME, SAVE]) is CHROME
    assert macros.match("please open chrome", [CHROME]) is None
    assert macros.match("open chrome", [CHROME], prefix="computer") is None
    assert macros.match("Computer, save it", [CHROME, SAVE], prefix="computer") is SAVE
    log = []
    macros.run(SAVE["steps"] + CHROME["steps"], type_text=lambda t: log.append(("type", t)),
               press_keys=lambda k: log.append(("keys", k)), opener=lambda v: log.append(("open", v)),
               sleep=lambda s: log.append(("sleep", s)))
    assert log == [("keys", "ctrl+s"), ("sleep", 0.5), ("type", "done"), ("open", "chrome")]
    assert macros.describe(SAVE["steps"]) == "press 'ctrl+s', then wait 0.5s, then type 'done'"


def test_combo_events():
    up = typer.KEYEVENTF_KEYUP
    assert typer.combo_events("ctrl+shift+s") == [
        (0x11, 0, 0), (0x10, 0, 0), (ord("S"), 0, 0), (ord("S"), 0, up), (0x10, 0, up), (0x11, 0, up)]
    ext = typer.KEYEVENTF_EXTENDEDKEY
    assert typer.combo_events("left") == [(0x25, 0, ext), (0x25, 0, ext | up)]


# -- the macro windows ---------------------------------------------------------------
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    widgets = pytest.importorskip("PySide6.QtWidgets")
    return widgets.QApplication.instance() or widgets.QApplication([])


@pytest.fixture
def warnings(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: shown.append(text))
    monkeypatch.setattr(QMessageBox, "question", lambda parent, title, text: QMessageBox.StandardButton.Yes)
    return shown


def test_macro_editor(app, warnings):
    from dictation.macros_ui import MacroEditor
    editor = MacroEditor(SAVE)
    assert editor.macro() == dict(SAVE, phrase="save it")  # shown and read back unchanged
    editor.add_step("text", "line one\nline two")
    assert editor.steps.item(3, 1).text() == "line one\\nline two" and editor.macro()["steps"][3]["value"] == "line one\nline two"
    editor.steps.setCurrentCell(3, 1)
    editor.move(-1)
    assert [s["do"] for s in editor.macro()["steps"]] == ["keys", "wait", "text", "text"]
    assert editor.macro()["steps"][2]["value"] == "line one\nline two"
    editor.steps.item(0, 1).setText("ctrl+nonsense")
    editor.accept()
    assert "not a key combination" in warnings[-1] and not editor.result()


def test_macros_dialog_first_save_sets_passphrase(app, tmp_path, warnings):
    from dictation.macros_ui import MacrosDialog
    s = store(tmp_path)
    asked = []
    dialog = MacrosDialog(s, [], {"scratch that": "a voice command"},
                          ask=lambda parent, new: asked.append(new) or "correct horse")
    dialog.macros.append(CHROME)
    dialog.accept()
    assert asked == [True] and dialog.result() and store(tmp_path).load() == [CHROME]

    dialog = MacrosDialog(s, s.load(), {"scratch that": "a voice command"}, ask=lambda parent, new: "wrong guess")
    dialog.macros.append(dict(SAVE, phrase="save it"))
    dialog.accept()
    assert "not the macro passphrase" in warnings[-1] and not dialog.result()
    assert store(tmp_path).load() == [CHROME]  # nothing changed on disk

    dialog.macros[-1] = dict(SAVE, phrase="scratch that")
    dialog.accept()
    assert "already used by a voice command" in warnings[-1]

    dialog.ask = lambda parent, new: None  # passphrase box cancelled
    dialog.macros[-1] = dict(SAVE, phrase="save it")
    dialog.accept()
    assert not dialog.result()


def test_macros_dialog_tampered_file_needs_reset(app, tmp_path, warnings):
    from dictation.macros_ui import MacrosDialog
    s = store(tmp_path)
    s.set_passphrase("correct horse")
    s.save([CHROME], "correct horse")
    s.path.write_text(s.path.read_text().replace("chrome", "format"))
    assert s.load() == []
    dialog = MacrosDialog(s, [], ask=lambda parent, new: "brand new passphrase")
    assert not dialog.warning.isHidden()
    dialog.macros.append(SAVE)
    dialog.accept()
    assert "Use Reset" in warnings[-1] and not dialog.result()
    dialog.reset()
    assert dialog.result() and dialog.macros == [] and s.load() == [] and s.status == EMPTY
    s.save([CHROME], "brand new passphrase")  # the new passphrase now works


def test_tray_loads_and_updates_macros(app, tmp_path):
    from test_tray import FakeController
    from dictation import config, tray
    s = store(tmp_path)
    s.set_passphrase("correct horse")
    s.save([CHROME], "correct horse")
    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController, macro_store=store(tmp_path))
    assert t.controller.macros == [CHROME]
    t.open_macros()
    t.macros_dialog.ask = lambda parent, new: "correct horse"
    t.macros_dialog.macros.append(dict(SAVE, phrase="save it"))
    t.macros_dialog.accept()
    app.processEvents()
    assert t.controller.calls[-1][0] == "macros" and len(t.controller.macros) == 2 and t.macros_dialog is None
    t.exit()

    s.path.write_text(s.path.read_text().replace("chrome", "format"))
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController, macro_store=store(tmp_path))
    assert t.controller.macros == [] and t.macro_store.status == TAMPERED  # refuses to run a changed file
    t.exit()


def test_macro_alternatives_and_target_splitting(tmp_path):
    both = {"phrase": "open chrome | open crow", "steps": CHROME["steps"]}
    assert macros.match("Open crow.", [both]) is both and macros.match("open chrome", [both]) is both
    with pytest.raises(ValueError, match="Two macros"):
        macros.validate([both, {"phrase": "open crow", "steps": CHROME["steps"]}])
    assert macros.split_target("chrome") == ("chrome", "")
    assert macros.split_target("chrome https://mail.google.com") == ("chrome", "https://mail.google.com")
    assert macros.split_target('"C:\\Program Files\\App\\app.exe" --flag one') == ("C:\\Program Files\\App\\app.exe", "--flag one")
    assert macros.split_target("https://mail.google.com") == ("https://mail.google.com", "")
    spaced = tmp_path / "my file.txt"
    spaced.touch()
    assert macros.split_target(str(spaced)) == (str(spaced), "")  # an existing path is never split


def test_macro_editor_alternatives_and_test_button(app, warnings):
    from dictation.macros_ui import MacroEditor, MacrosDialog
    import time
    editor = MacroEditor(CHROME)
    editor.phrase.setText("Open Chrome |  open crow ")
    assert editor.macro()["phrase"] == "open chrome | open crow"
    ran = []
    editor.test(runner=ran.append, delay_ms=10)
    assert not editor.test_button.isEnabled()
    deadline = time.time() + 2
    while not ran and time.time() < deadline:
        app.processEvents()
    assert ran == [CHROME["steps"]] and editor.test_button.isEnabled()
    editor.test(runner=lambda steps: (_ for _ in ()).throw(OSError("no such program")), delay_ms=10)
    deadline = time.time() + 2
    while not warnings and time.time() < deadline:
        app.processEvents()
    assert "no such program" in warnings[-1]


def test_macro_alternative_cannot_clash_with_a_command(app, tmp_path, warnings):
    from dictation.macros_ui import MacrosDialog
    dialog = MacrosDialog(store(tmp_path), [], {"scratch that": "a voice command"}, ask=lambda parent, new: "x" * 8)
    dialog.macros.append({"phrase": "undo | scratch that", "steps": CHROME["steps"]})
    dialog.accept()
    assert "already used by a voice command" in warnings[-1]
