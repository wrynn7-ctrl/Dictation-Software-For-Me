import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")  # skipped where Qt cannot load

from PySide6.QtWidgets import QApplication

from dictation import config, controller as ctl, tray


class FakeController:
    def __init__(self, cfg, on_state, on_notice, on_phrase):
        self.cfg, self.on_state, self.calls = cfg, on_state, []
    def start(self): self.calls.append("start")
    def set_enabled(self, value): self.calls.append(("enabled", value))
    def set_mode(self, mode): self.calls.append(("mode", mode)); self.cfg.mode = mode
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
