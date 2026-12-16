import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")  # skipped where Qt cannot load

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QMessageBox

from dictation import config, controller as ctl, settings, tray


class FakeController:
    def __init__(self, cfg, on_state, on_notice, on_phrase, on_request, macros=(), on_heard=None):
        self.cfg, self.on_state, self.calls, self.macros = cfg, on_state, [], list(macros)
    def set_macros(self, macros): self.calls.append(("macros", macros)); self.macros = macros
    def start(self): self.calls.append("start")
    def set_enabled(self, value): self.calls.append(("enabled", value))
    def set_mode(self, mode): self.calls.append(("mode", mode)); self.cfg.mode = mode
    def apply_config(self, cfg): self.calls.append(("config", cfg)); self.cfg = cfg
    def correct(self, old, new): self.calls.append(("correct", old, new))
    def resume(self): self.calls.append("resume")
    def quit(self): self.calls.append("quit")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_tray_menu(app, tmp_path):
    path = tmp_path / "config.json"
    cfg = config.load(path)
    t = tray.Tray(cfg, path, None, controller_factory=FakeController)
    assert t.controller.calls == ["start"]
    assert not t.enabled.isEnabled() and "Loading" in t.status.text()

    t.controller.on_state(ctl.READY)  # as if from the dictation thread
    app.processEvents()
    assert t.enabled.isEnabled() and t.enabled.isChecked()
    assert "hold ctrl+shift+space" in t.status.text()

    t.enabled.trigger()  # user unticks "Dictation on"
    assert t.controller.calls[-1] == ("enabled", False)
    t.show_state(ctl.OFF)
    assert not t.enabled.isChecked() and t.tray.toolTip() == "Dictation: Off"

    t.mode_actions["toggle"].trigger()
    assert t.controller.calls[-1] == ("mode", "toggle")
    assert config.load(path).mode == "toggle"  # remembered for next start

    t.exit()
    assert t.controller.calls[-1] == "quit"


def test_icons_differ_by_state(app):
    images = {s: tray.make_icon(s).pixmap(64, 64).toImage() for s in tray.COLORS}
    assert images[ctl.READY] != images[ctl.RECORDING] != images[ctl.OFF]


def test_settings_roundtrip_unchanged(app):
    cfg = config.Config(hotkey="ctrl+win+f9", input_device="USB Mic, MME", model="my-custom-model", beam_size=3)
    dialog = settings.SettingsDialog(cfg, microphones=lambda: ["Headset, MME"])
    assert dialog.new_config() == cfg  # opening and saving changes nothing, incl. hand-set values


def test_settings_edit(app):
    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: ["Headset, MME"])
    dialog.hotkey.setKeySequence(QKeySequence("Ctrl+Alt+D"))
    dialog.mode.setCurrentIndex(dialog.mode.findData("toggle"))
    dialog.punctuation.setCurrentIndex(dialog.punctuation.findData("spoken"))
    dialog.microphone.setCurrentIndex(dialog.microphone.findData("Headset, MME"))
    dialog.beep.setChecked(False)
    dialog._add_command("Open  Bracket", "[")
    dialog.commands.item(0, 1).setText("\\n,")  # user types \n, in the cell
    dialog.model.setCurrentText("small")
    cfg = dialog.new_config()
    assert (cfg.hotkey, cfg.mode, cfg.punctuation, cfg.input_device, cfg.beep, cfg.model) == (
        "ctrl+alt+d", "toggle", "spoken", "Headset, MME", False, "small")
    assert cfg.spoken_commands["open bracket"] == "[" and cfg.spoken_commands["comma"] == "\n,"
    assert cfg.spoken_commands["new line"] == "\n"


def test_settings_rejects_mistakes(app, monkeypatch):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warnings.append(text))
    dialog = settings.SettingsDialog(config.Config(), microphones=list)
    dialog.hotkey.setKeySequence(QKeySequence("Ctrl+Shift+Space"))
    dialog._add_command("comma", ";")
    dialog.accept()
    assert "listed twice" in warnings[-1] and not hasattr(dialog, "saved_config")
    dialog.commands.removeRow(dialog.commands.rowCount() - 1)
    dialog._add_command("half done", "")
    dialog.accept()
    assert "needs both" in warnings[-1]
    dialog.commands.removeRow(dialog.commands.rowCount() - 1)
    dialog.hotkey.clear()
    dialog.accept()
    assert "choose a hotkey" in warnings[-1]


def test_tray_applies_settings(app, tmp_path):
    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController)
    t.open_settings()
    dialog = t.settings_dialog
    dialog.mode.setCurrentIndex(dialog.mode.findData("toggle"))
    dialog.accept()
    app.processEvents()
    assert config.load(path).mode == "toggle" and t.mode_actions["toggle"].isChecked()
    assert t.controller.calls[-1][0] == "config" and t.cfg.mode == "toggle"
    assert t.settings_dialog is None
    t.exit()


def test_settings_voice_commands_and_pause(app, monkeypatch):
    dialog = settings.SettingsDialog(config.Config(), microphones=list)
    dialog.mode.setCurrentIndex(dialog.mode.findData("continuous"))
    dialog.pause.setValue(1.2)
    dialog.voice.item(0, 0).setText("Delete  That")
    cfg = dialog.new_config()
    assert (cfg.mode, cfg.pause_seconds, cfg.voice_commands["scratch"]) == ("continuous", 1.2, "delete that")
    assert cfg.voice_commands["wake"] == "wake up"
    dialog.voice.item(2, 0).setText("")  # sleep without a wake phrase
    with pytest.raises(ValueError, match="wake phrase"):
        dialog.new_config()
    dialog.voice.item(2, 0).setText("delete that")
    with pytest.raises(ValueError, match="same phrase"):
        dialog.new_config()


def test_status_text_for_new_states():
    cfg = config.Config(mode="continuous")
    assert "start listening" in tray.status_text(ctl.READY, cfg)
    assert tray.status_text(ctl.SLEEPING, cfg) == 'Asleep: say "wake up"'


def test_settings_shortcuts_and_vocabulary(app):
    start = config.Config(shortcuts={"location statement": "Client at home.\nPrivate office."},
                          vocabulary=["EMDR"], replacements={"shavon": "Siobhan"})
    dialog = settings.SettingsDialog(start, microphones=list)
    assert dialog.new_config() == start  # shown and read back unchanged, including the line break
    dialog.shortcuts.add("No  Risk", "No SI/HI.")
    dialog.replacements.add("e m d r", "EMDR")
    dialog.vocabulary.setPlainText("EMDR\n Siobhan \n\nEMDR")
    cfg = dialog.new_config()
    assert cfg.shortcuts["no risk"] == "No SI/HI." and cfg.replacements["e m d r"] == "EMDR"
    assert cfg.vocabulary == ["EMDR", "Siobhan"]
    dialog.shortcuts.add("comma", "clash with spoken punctuation")
    with pytest.raises(ValueError, match="both a shortcut"):
        dialog.new_config()


def _wait_for(app, condition):
    import time
    deadline = time.time() + 2
    while not condition():
        assert time.time() < deadline, "timed out"
        app.processEvents()
        time.sleep(0.01)


def test_correct_that_popup(app, tmp_path):
    from dictation import dialogs
    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController)
    t.handle_request("correct", "I saw shavon today. ")
    popup = t.popup
    assert isinstance(popup, dialogs.CorrectionDialog) and popup.edit.text() == "I saw shavon today."
    assert popup.remember.isHidden()
    popup.edit.setText("I saw Siobhan today.")
    assert not popup.remember.isHidden() and '"Siobhan" when it hears "shavon"' in popup.remember.text()
    popup.remember.setChecked(True)
    popup.accept()
    _wait_for(app, lambda: t.controller.calls[-1] == "resume")
    assert ("correct", "I saw shavon today. ", "I saw Siobhan today. ") in t.controller.calls
    assert config.load(path).replacements == {"shavon": "Siobhan"}  # remembered
    assert t.controller.cfg.replacements == {"shavon": "Siobhan"}  # and in use straight away

    t.handle_request("correct", "Leave this. ")  # cancelled: nothing typed, nothing learnt
    before = len(t.controller.calls)
    t.popup.reject()
    assert t.controller.calls[before:] == ["resume"]

    t.handle_request("correct", "there dog. ")  # box not ticked: fixed once, not remembered
    t.popup.edit.setText("their dog.")
    t.popup.accept()
    _wait_for(app, lambda: t.controller.calls[-2:] == [("correct", "there dog. ", "their dog. "), "resume"])
    assert config.load(path).replacements == {"shavon": "Siobhan"}
    t.exit()


def test_add_word_popup(app, tmp_path):
    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController)
    t.handle_request("add_word", "")
    t.popup.accept()  # empty: stays open
    assert t.popup is not None
    t.popup.word.setText(" EMDR ")
    t.popup.sounds_like.setText("E-M-D-R")
    t.popup.accept()
    saved = config.load(path)
    assert saved.vocabulary == ["EMDR"] and saved.replacements == {"e m d r": "EMDR"}
    assert t.controller.calls[-1] == "resume" and t.popup is None
    t.exit()


def test_settings_prefix_and_literal_word(app):
    dialog = settings.SettingsDialog(config.Config(), microphones=list)
    assert not dialog.prefix_on.isChecked() and not dialog.prefix.isEnabled()
    assert dialog.literal_on.isChecked() and dialog.literal_word.text() == "word"
    dialog.prefix_on.setChecked(True)
    dialog.prefix.setText(" Hey  Dragon ")
    dialog.literal_on.setChecked(False)
    cfg = dialog.new_config()
    assert (cfg.command_prefix_enabled, cfg.command_prefix, cfg.literal_word_enabled) == (True, "hey dragon", False)
    assert tray.status_text(ctl.SLEEPING, cfg) == 'Asleep: say "hey dragon wake up"'
    dialog.prefix.setText("")
    with pytest.raises(ValueError, match="commands must start with"):
        dialog.new_config()


def test_what_it_heard_window(app, tmp_path):
    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController)
    t.remember_heard("Edward.", "typed: Edward.")
    t.open_heard()
    t.remember_heard("Add word.", "command: add_word")  # arrives while the window is open
    table = t.heard_dialog.table
    assert table.rowCount() == 2 and table.item(0, 1).text() == "Add word." and table.item(1, 2).text() == "typed: Edward."
    t.heard_dialog.close()
    t.exit()


def test_settings_offers_combined_punctuation(app):
    dialog = settings.SettingsDialog(config.Config(punctuation="both"), microphones=list)
    assert dialog.new_config().punctuation == "both"
    dialog.voice.item(5, 0).setText("add word | edward")
    assert dialog.new_config().voice_commands["add_word"] == "add word | edward"
    dialog.voice.item(0, 0).setText("undo | edward")  # the same alternative on two commands
    with pytest.raises(ValueError, match="same phrase"):
        dialog.new_config()


def test_settings_warns_when_spoken_punctuation_is_unused(app):
    dialog = settings.SettingsDialog(config.Config(), microphones=list)  # punctuation: auto
    assert not dialog.spoken_off.isHidden()
    dialog.punctuation.setCurrentIndex(dialog.punctuation.findData("both"))
    assert dialog.spoken_off.isHidden()


def test_what_it_heard_export(app, tmp_path):
    from dictation.dialogs import HeardDialog
    from PySide6.QtWidgets import QApplication
    dialog = HeardDialog()
    dialog.fill([("10:00:02", "Period.", "typed: Period."), ("10:00:01", "Test, comma.", "typed: Test,")])  # newest first
    expected = ("[10:00:01] heard: Test, comma.\n           did:   typed: Test,\n"
                "[10:00:02] heard: Period.\n           did:   typed: Period.\n")
    assert dialog.as_text() == expected  # oldest first, as it happened
    dialog.copy()
    assert QApplication.clipboard().text() == expected and "Copied 2" in dialog.status.text()
    dialog.save(str(tmp_path / "log.txt"))
    assert (tmp_path / "log.txt").read_text(encoding="utf-8") == expected and "Saved 2" in dialog.status.text()


def test_hardware_button_suggests_and_applies_settings(app):
    from dictation import hardware

    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: [])
    no_card = hardware.Hardware(other_cards=["AMD Radeon RX 7800 XT"], cores=8, processor="Ryzen", memory_gb=32)
    dialog._detect_hardware(detect=lambda: no_card)
    report = dialog.hardware_report.text()
    assert "AMD Radeon RX 7800 XT cannot run Whisper" in report and "Suggested: Parakeet, English on the processor" in report
    assert not dialog.use_advice_button.isHidden()
    dialog.use_advice_button.click()
    cfg = dialog.new_config()
    assert (cfg.engine, cfg.device, cfg.compute_type) == ("parakeet-v2", "cpu", "int8")
    assert dialog.use_advice_button.isHidden() and "Press OK" in dialog.hardware_report.text()

    card = hardware.Hardware(nvidia=[("NVIDIA GeForce RTX 5080", 16303)], gpu_ready=True, cores=16)
    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: [])
    dialog._detect_hardware(detect=lambda: card)
    assert "already match" in dialog.hardware_report.text() and dialog.use_advice_button.isHidden()


def test_status_window_follows_state_and_can_be_toggled(app, tmp_path):
    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController)
    assert t.status_window is None and not t.status_toggle.isChecked()  # off unless asked for

    t.status_toggle.trigger()  # from the tray menu
    window = t.status_window
    assert window is not None and config.load(path).status_window
    assert window.isVisible() and window._text == "Loading…"
    t.show_state(ctl.READY)
    assert not window.isVisible()  # out of the way while nothing is happening
    window.preview(ms=10_000)  # as when it is switched on while idle
    assert window.isVisible() and window._text == "Status window"
    t.show_state(ctl.RECORDING)
    assert window.isVisible() and window._text == "Listening"
    t.show_state(ctl.SLEEPING)
    assert window._text == "Asleep"
    assert window.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus  # never takes the keyboard

    window.moved.emit(40, 50)  # dragged
    assert config.load(path).status_window_pos == [40, 50]

    window.dismissed.emit()  # double-clicked
    assert t.status_window is None and not t.status_toggle.isChecked() and not config.load(path).status_window

    from dataclasses import replace
    t.apply_settings(replace(config.load(path), status_window=True))  # from the settings window
    assert t.status_window is not None and t.status_toggle.isChecked()
    assert t.status_window.isVisible()  # the state at the time (asleep) is shown at once
    t.exit()


def test_new_general_settings(app):
    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: [])
    assert not dialog.status_window.isChecked() and dialog.short_stop.isChecked()
    assert not dialog.typing_delay_on.isChecked() and not dialog.typing_delay.isEnabled()
    assert dialog.typing_delay.value() == 10
    dialog.status_window.setChecked(True)
    dialog.short_stop.setChecked(False)
    dialog.typing_delay_on.setChecked(True)
    assert dialog.typing_delay.isEnabled()
    dialog.typing_delay.setValue(25)
    dialog.mode.setCurrentIndex(dialog.mode.findData("pause"))
    cfg = dialog.new_config()
    assert (cfg.status_window, cfg.short_phrase_stop, cfg.typing_delay_enabled, cfg.typing_delay_ms, cfg.mode) == (
        True, False, True, 25, "pause")


def test_status_window_on_wayland_asks_for_a_restart(app, tmp_path, monkeypatch):
    from dataclasses import replace

    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController)
    notices = []
    monkeypatch.setattr(t, "show_notice", notices.append)
    t.set_status_window(True)
    assert notices == []  # not Wayland here: it simply works
    t.set_status_window(False)

    monkeypatch.setattr(tray.QApplication, "platformName", staticmethod(lambda: "wayland"))
    t.set_status_window(True)
    assert len(notices) == 1 and "start Dictation again" in notices[0]
    t.apply_settings(replace(t.cfg, linux_windows="wayland"))
    assert len(notices) == 2 and "Troubleshooting" in notices[1]
    t.apply_settings(replace(t.cfg, beep=False))  # an unrelated change does not nag again
    assert len(notices) == 2
    t.exit()

    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: [])
    dialog.linux_windows.setCurrentIndex(dialog.linux_windows.findData("x11"))
    assert dialog.new_config().linux_windows == "x11"


def test_notices_use_the_apps_own_popup(app, tmp_path):
    from dictation.status_window import NoticeWindow

    path = tmp_path / "config.json"
    t = tray.Tray(config.load(path), path, None, controller_factory=FakeController)
    assert t.notice_window is None
    t.notice.emit("The dictation server cannot be reached.")  # as the dictation thread reports it
    app.processEvents()
    window = t.notice_window
    assert window.isVisible() and "cannot be reached" in window._body.text()
    assert window.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus  # never takes the keyboard
    for n in range(4):
        t.show_notice(f"message {n}")
    assert window.messages == ["message 1", "message 2", "message 3"]  # the latest few, not an endless pile
    window.mousePressEvent(None)  # clicked
    assert not window.isVisible() and window.messages == []
    t.show_notice("again")
    assert window.isVisible() and window._body.text() == "again"
    assert NoticeWindow.seconds_for("short") == 8 and NoticeWindow.seconds_for("x" * 1000) == 30
    t.exit()


def test_start_at_login_is_on_by_default_and_can_be_switched_off(app, tmp_path, monkeypatch):
    from dataclasses import replace

    calls = []
    monkeypatch.setattr(tray.startup, "set_enabled", calls.append)
    path = tmp_path / "config.json"
    cfg = config.load(path)
    assert cfg.start_at_login  # on unless switched off
    t = tray.Tray(cfg, path, None, controller_factory=FakeController)
    assert t.autostart.isChecked() and calls == []  # building the menu changes nothing on the computer
    t.apply_autostart(cfg.start_at_login)  # what the app does when it starts
    assert calls == [True]

    t.autostart.trigger()  # unticked in the tray menu
    assert calls == [True, False] and not config.load(path).start_at_login

    t.apply_settings(replace(t.cfg, start_at_login=True))  # ticked again in the settings window
    assert calls == [True, False, True] and t.autostart.isChecked()
    t.apply_settings(replace(t.cfg, beep=False))  # an unrelated change leaves it alone
    assert len(calls) == 3

    dialog = settings.SettingsDialog(t.cfg, microphones=lambda: [])
    assert dialog.start_at_login.isChecked()
    dialog.start_at_login.setChecked(False)
    assert not dialog.new_config().start_at_login

    def refuse(enabled):
        raise OSError("registry locked")
    notices = []
    monkeypatch.setattr(tray.startup, "set_enabled", refuse)
    monkeypatch.setattr(t, "show_notice", notices.append)
    t.apply_autostart(True)
    assert "registry locked" in notices[0]
    t.exit()
