import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")  # skipped where Qt cannot load

from PySide6.QtWidgets import QApplication

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QMessageBox

from dictation import config, controller as ctl, settings, tray


class FakeController:
    def __init__(self, cfg, on_state, on_notice, on_phrase):
        self.cfg, self.on_state, self.calls = cfg, on_state, []
    def start(self): self.calls.append("start")
    def set_enabled(self, value): self.calls.append(("enabled", value))
    def set_mode(self, mode): self.calls.append(("mode", mode)); self.cfg.mode = mode
    def apply_config(self, cfg): self.calls.append(("config", cfg)); self.cfg = cfg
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
    dialog._add_command("Open  Paren", "(")
    dialog.commands.item(0, 1).setText("\\n,")  # user types \n, in the cell
    dialog.model.setCurrentText("small")
    cfg = dialog.new_config()
    assert (cfg.hotkey, cfg.mode, cfg.punctuation, cfg.input_device, cfg.beep, cfg.model) == (
        "ctrl+alt+d", "toggle", "spoken", "Headset, MME", False, "small")
    assert cfg.spoken_commands["open paren"] == "(" and cfg.spoken_commands["comma"] == "\n,"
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
