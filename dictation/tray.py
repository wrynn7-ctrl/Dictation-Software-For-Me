"""System tray icon and menu."""
from __future__ import annotations

import os
import sys
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import config as config_mod
from . import controller as ctl
from . import desktop
from . import edition
from . import startup
from . import winfocus
from .config import Config

COLORS = {
    ctl.LOADING: "#d98a00", ctl.TRANSCRIBING: "#d98a00",
    ctl.READY: "#2e9e4f", ctl.RECORDING: "#d92b2b",
    ctl.SLEEPING: "#3b6fd4",
    ctl.OFF: "#7a7a7a", ctl.ERROR: "#7a7a7a",
}


MODE_LABELS = [
    ("hold", "Hold to talk"),
    ("toggle", "Press to start, press again to type"),
    ("continuous", "Continuous: types at every pause"),
    ("pause", "Press once: types at your first pause, then stops"),
]


def make_icon(state: str, size: int = 64) -> QIcon:
    """A microphone on a coloured disc; the colour shows the state."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 64, size / 64)  # drawn on a 64-unit grid
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(COLORS[state]))
    p.drawEllipse(2, 2, 60, 60)
    white = QColor("white")
    p.setBrush(white)
    p.drawRoundedRect(QRectF(25, 12, 14, 26), 7, 7)  # microphone body
    pen = QPen(white, 4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(18, 16, 28, 28), 180 * 16, 180 * 16)  # cradle
    p.drawLine(32, 44, 32, 51)  # stand
    p.drawLine(24, 52, 40, 52)
    if state in (ctl.OFF, ctl.ERROR):
        p.setPen(QPen(white, 5))
        p.drawLine(14, 50, 50, 14)  # struck through
    p.end()
    return QIcon(pix)


def status_text(state: str, cfg: Config) -> str:
    ready = {
        "hold": f"On: hold {cfg.hotkey} to dictate",
        "toggle": f"On: press {cfg.hotkey} to dictate",
        "continuous": f"On: press {cfg.hotkey} to start listening",
        "pause": f"On: press {cfg.hotkey}, speak, then pause",
    }[cfg.mode]
    from .text import alternatives

    wake = (alternatives(cfg.voice_commands.get("wake", "")) or ["wake up"])[0]
    if cfg.command_prefix_enabled:
        wake = f"{cfg.command_prefix} {wake}"
    return {
        ctl.LOADING: "Loading speech model…",
        ctl.READY: ready,
        ctl.SLEEPING: f"Asleep: say \"{wake}\"",
        ctl.RECORDING: "Listening…",
        ctl.TRANSCRIBING: "Transcribing…",
        ctl.OFF: "Off",
        ctl.ERROR: "Not working (see log)",
    }[state]


class Tray(QObject):
    state_changed = Signal(str)  # emitted from the dictation thread
    notice = Signal(str)
    request = Signal(str, str)  # a voice command that needs a pop-up box
    heard = Signal(str, str)  # (what the model heard, what was done with it)
    pulled = Signal(int, object)  # the server's shared settings, newer than ours
    pushed = Signal(int)  # our shared settings are now on the server, at this version

    def __init__(self, cfg: Config, config_path: Path, log_path: Path | None, controller_factory=ctl.Controller,
                 macro_store=None):
        super().__init__()
        self.cfg, self.config_path, self.log_path = cfg, config_path, log_path
        self.settings_dialog = None
        self.macros_dialog = None
        if macro_store is None:
            from .macros import MacroStore

            macro_store = MacroStore(config_path.with_name("macros.json"))
        self.macro_store = macro_store
        self.macros = macro_store.load()  # [] if the file fails its signature check
        self.icons = {state: make_icon(state) for state in COLORS}
        self.tray = QSystemTrayIcon(self.icons[ctl.LOADING])
        self.menu = QMenu()

        self.status = self.menu.addAction("")
        self.status.setEnabled(False)
        self.menu.addSeparator()

        self.enabled = self.menu.addAction("Dictation on")
        self.enabled.setCheckable(True)
        self.enabled.triggered.connect(lambda checked: self.controller.set_enabled(checked))

        mode_menu = self.menu.addMenu("Hotkey mode")
        group = QActionGroup(mode_menu)
        self.mode_actions = {}
        for mode, label in MODE_LABELS:
            action = mode_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(cfg.mode == mode)
            action.triggered.connect(lambda checked, m=mode: self.set_mode(m))
            group.addAction(action)
            self.mode_actions[mode] = action

        self.status_toggle = self.menu.addAction("Show status window")
        self.status_toggle.setCheckable(True)
        self.status_toggle.setChecked(cfg.status_window)
        self.status_toggle.triggered.connect(self.set_status_window)
        self.status_window = None
        self._state = ctl.LOADING
        self.notice_window = None

        if sys.platform in ("win32", "linux"):
            self.autostart = self.menu.addAction("Start with Windows" if sys.platform == "win32" else "Start at login")
            self.autostart.setCheckable(True)
            self.autostart.setChecked(cfg.start_at_login)
            self.autostart.triggered.connect(self.set_autostart)

        self.menu.addSeparator()
        self.menu.addAction("Settings…").triggered.connect(self.open_settings)
        self.menu.addAction("Macros…").triggered.connect(self.open_macros)
        self.menu.addAction("What it heard…").triggered.connect(self.open_heard)
        self.menu.addAction("Open settings file").triggered.connect(lambda: desktop.open_path(self.config_path))
        if log_path:
            self.menu.addAction("Open log").triggered.connect(lambda: desktop.open_path(self.log_path))
        self.menu.addSeparator()
        self.menu.addAction("Exit").triggered.connect(self.exit)

        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.on_activated)
        self.state_changed.connect(self.show_state)
        self.notice.connect(self.show_notice)
        self.request.connect(self.handle_request)
        self.heard.connect(self.remember_heard)
        self.pulled.connect(self._use_server_settings)
        self.pushed.connect(self._remember_version)
        self.recent = deque(maxlen=50)  # kept in memory only, never written to disk
        self.heard_dialog = None
        self.popup = None

        self.controller = controller_factory(
            cfg, on_state=self.state_changed.emit, on_notice=self.notice.emit,
            on_request=self.request.emit, macros=self.macros, on_heard=self.heard.emit,
            on_phrase=lambda text, audio_s, took_s: print(f"{audio_s:.1f}s audio transcribed in {took_s:.2f}s"),
        )
        self._use_status_window(cfg)
        self.show_state(ctl.LOADING)
        self.tray.show()
        self.controller.start()
        self.sync(self.cfg)
        if self.macro_store.status == "tampered":
            QTimer.singleShot(1500, lambda: self.show_notice(
                "The macro file was changed outside this app, so macros are switched off. "
                "Open Macros… from this icon's menu for details."))

    # -- the optional on-screen status window ----------------------------------------
    def _use_status_window(self, cfg: Config) -> None:
        """Create, move or remove the status window to match the settings."""
        self.status_toggle.setChecked(cfg.status_window)
        if not cfg.status_window:
            if self.status_window is not None:
                self.status_window.close()
                self.status_window.deleteLater()
                self.status_window = None
            return
        if self.status_window is None:
            from .status_window import StatusWindow

            self.status_window = StatusWindow(COLORS, cfg.status_window_pos)
            self.status_window.moved.connect(self._status_window_moved)
            self.status_window.dismissed.connect(lambda: self.set_status_window(False))
        self.status_window.show_state(self._state)

    def _save_fields(self, **fields) -> None:
        """Change a few settings in the file without disturbing anything else in it."""
        for name, value in fields.items():
            setattr(self.cfg, name, value)
        try:
            saved = config_mod.load(self.config_path)  # keep any hand edits to the file
        except ValueError:
            return
        for name, value in fields.items():
            setattr(saved, name, value)
        config_mod.save(saved, self.config_path)

    # -- starting when the computer does ---------------------------------------------
    def apply_autostart(self, enabled: bool) -> None:
        """Make the system's start-at-login entry match the setting. When on it is rewritten
        each time, so it always points at the copy of the app that is in use."""
        try:
            startup.set_enabled(enabled)
        except OSError as exc:
            self.show_notice(f"Could not change whether Dictation starts with the computer: {exc}")
        if hasattr(self, "autostart"):
            self.autostart.setChecked(enabled)

    def set_autostart(self, enabled: bool) -> None:
        self._save_fields(start_at_login=bool(enabled))
        self.apply_autostart(bool(enabled))

    def set_status_window(self, shown: bool) -> None:
        self._save_fields(status_window=bool(shown))
        self._use_status_window(self.cfg)
        if self.status_window is not None:
            self.status_window.preview()  # otherwise nothing shows until the next dictation
        self._warn_if_wayland(self.cfg)

    def _warn_if_wayland(self, cfg: Config) -> None:
        """On Wayland the status window only behaves once the app has restarted in X11 compatibility mode."""
        if cfg.status_window and QApplication.platformName().startswith("wayland"):
            if cfg.linux_windows == "wayland":
                self.show_notice("On this desktop the status window cannot stay on top or keep its place. "
                                 "Settings > Troubleshooting > \"Show Dictation's windows using\" can fix that.")
            else:
                self.show_notice("Exit and start Dictation again so the status window can stay on top "
                                 "and keep its place.")

    def _status_window_moved(self, x: int, y: int) -> None:
        self._save_fields(status_window_pos=[x, y])

    def show_state(self, state: str) -> None:
        self._state = state
        if self.status_window is not None:
            self.status_window.show_state(state)
        text = status_text(state, self.cfg)
        self.tray.setIcon(self.icons[state])
        self.tray.setToolTip(f"Dictation: {text}")
        self.status.setText(text)
        self.enabled.setChecked(state in (ctl.READY, ctl.RECORDING, ctl.TRANSCRIBING, ctl.SLEEPING))
        self.enabled.setEnabled(state != ctl.LOADING)

    def show_notice(self, message: str) -> None:
        print(message)
        if self.notice_window is None:
            from .status_window import NoticeWindow

            self.notice_window = NoticeWindow()
        self.notice_window.show_message(message)  # the app's own pop-up: Windows cannot hide it
        if sys.platform != "win32":  # elsewhere the desktop's own notification is shown as well
            self.tray.showMessage("Dictation", message, QSystemTrayIcon.MessageIcon.Warning)

    def set_mode(self, mode: str) -> None:
        self.controller.set_mode(mode)  # updates cfg.mode on the dictation thread
        saved = config_mod.load(self.config_path)  # keep any hand edits to the file
        saved.mode = mode
        config_mod.save(saved, self.config_path)

    def open_settings(self) -> None:
        from .settings import SettingsDialog

        if self.settings_dialog is not None:  # already open: bring it forward
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()
            return
        try:
            current = config_mod.load(self.config_path)  # picks up any hand edits
        except ValueError as exc:
            self.show_notice(f"The settings file has a mistake and was not loaded: {exc}")
            current = self.cfg
        dialog = self.settings_dialog = SettingsDialog(current, key_folder=self.config_path.parent)
        dialog.setWindowIcon(self.icons[ctl.READY])
        dialog.accepted.connect(lambda: self.apply_settings(dialog.saved_config))
        dialog.finished.connect(self._settings_closed)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _settings_closed(self) -> None:
        self.settings_dialog.deleteLater()
        self.settings_dialog = None

    def apply_settings(self, cfg: Config) -> None:
        old = self.cfg
        config_mod.save(cfg, self.config_path)
        self.cfg = cfg
        self.mode_actions[cfg.mode].setChecked(True)
        self._use_status_window(cfg)
        if cfg.start_at_login != old.start_at_login:
            self.apply_autostart(cfg.start_at_login)
        if cfg.status_window and (not old.status_window or cfg.linux_windows != old.linux_windows):
            self._warn_if_wayland(cfg)
        self.controller.apply_config(cfg)
        if cfg.server_enabled and edition.NETWORKED:
            from . import remote

            if (cfg.server_device_id, cfg.server_enabled) != (old.server_device_id, old.server_enabled):
                self.sync(cfg)  # just signed in or switched on: see what the server has first
            elif remote.synced(cfg) != remote.synced(old):
                self.sync(cfg, push=True)

    # -- shared settings on the dictation server ---------------------------------------
    def _in_background(self, work) -> None:
        import threading

        threading.Thread(target=work, daemon=True).start()

    def sync(self, cfg: Config, push: bool = False) -> None:
        """Fetch the shared settings if the server's are newer; send ours if asked
        or if the server has none yet. Runs off the main thread; failures are logged."""
        if not (cfg.server_enabled and edition.NETWORKED):
            return
        from . import remote

        def work() -> None:
            try:
                client = remote.Client.from_config(cfg, timeout=15)
                try:
                    version, settings = (0, {}) if push else client.get_settings()
                    if version > cfg.settings_version:
                        self.pulled.emit(version, settings)
                    elif push or version == 0:
                        self.pushed.emit(client.put_settings(remote.synced(cfg)))
                finally:
                    client.close()
            except remote.ServerError as exc:
                print(f"Shared settings were not synchronised: {exc}")

        self._in_background(work)

    def _use_server_settings(self, version: int, settings: dict) -> None:
        from . import remote

        try:
            cfg = remote.with_synced(config_mod.load(self.config_path), settings, version)
        except (ValueError, TypeError) as exc:
            print(f"The server's shared settings could not be used: {exc}")
            return
        config_mod.save(cfg, self.config_path)
        self.cfg = cfg
        self.controller.apply_config(cfg)
        print(f"Shared settings updated from the server (version {version}).")

    def _remember_version(self, version: int) -> None:
        self.cfg.settings_version = version
        try:
            saved = config_mod.load(self.config_path)
        except ValueError:
            return
        saved.settings_version = version
        config_mod.save(saved, self.config_path)

    # -- "What it heard": for working out why a phrase or command was not recognised --
    def remember_heard(self, transcript: str, outcome: str) -> None:
        self.recent.appendleft((time.strftime("%H:%M:%S"), transcript, outcome))
        if self.heard_dialog is not None:
            self.heard_dialog.fill(self.recent)

    def open_heard(self) -> None:
        from .dialogs import HeardDialog

        if self.heard_dialog is None:
            self.heard_dialog = HeardDialog()
            self.heard_dialog.setWindowIcon(self.icons[ctl.READY])
            self.heard_dialog.finished.connect(lambda: setattr(self, "heard_dialog", None))
        self.heard_dialog.fill(self.recent)
        self.heard_dialog.show()
        self.heard_dialog.raise_()
        self.heard_dialog.activateWindow()

    def open_macros(self) -> None:
        from .macros_ui import MacrosDialog

        if self.macros_dialog is not None:
            self.macros_dialog.raise_()
            self.macros_dialog.activateWindow()
            return
        from .text import alternatives

        reserved = {alt: "a voice command" for p in self.cfg.voice_commands.values() for alt in alternatives(p)}
        reserved.update({alt: "a shortcut" for p in self.cfg.shortcuts for alt in alternatives(p)})
        client_factory = None
        if self.cfg.server_enabled and edition.NETWORKED:
            from . import remote

            cfg = self.cfg
            client_factory = lambda: remote.Client.from_config(cfg, timeout=15)  # noqa: E731
        dialog = self.macros_dialog = MacrosDialog(self.macro_store, self.macros, reserved,
                                                   client_factory=client_factory)
        dialog.setWindowIcon(self.icons[ctl.READY])
        dialog.accepted.connect(lambda: self.use_macros(dialog.macros))
        dialog.finished.connect(self._macros_closed)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _macros_closed(self) -> None:
        self.macros_dialog.deleteLater()
        self.macros_dialog = None

    def use_macros(self, macros: list[dict]) -> None:
        self.macros = macros
        self.controller.set_macros(macros)

    # -- "correct that" and "add word" ------------------------------------------------
    def handle_request(self, kind: str, last_typed: str) -> None:
        from .dialogs import AddWordDialog, CorrectionDialog

        target = winfocus.foreground()  # the window being dictated into
        popup = self.popup = CorrectionDialog(last_typed) if kind == "correct" else AddWordDialog()
        popup.setWindowIcon(self.icons[ctl.READY])
        popup.finished.connect(lambda result: self._request_done(kind, popup, last_typed, target, bool(result)))
        popup.show()
        winfocus.focus(int(popup.winId()))
        popup.activateWindow()

    def _request_done(self, kind: str, popup, last_typed: str, target, saved: bool) -> None:
        self.popup = None
        popup.deleteLater()
        winfocus.focus(target)
        if not saved:
            self.controller.resume()
            return
        if kind == "correct":
            rule, new_text = popup.rule(), popup.text()
            if rule:
                self.learn(replacement=rule)
            # Give Windows a moment to hand the keyboard back before typing the fix.
            QTimer.singleShot(200, lambda: (self.controller.correct(last_typed, new_text), self.controller.resume()))
        else:
            word, sounds_like = popup.result_word()
            self.learn(word=word, replacement=(sounds_like, word) if sounds_like else None)
            self.controller.resume()

    def learn(self, word: str | None = None, replacement: tuple[str, str] | None = None) -> None:
        """Add to the vocabulary and/or the pronunciation rules, and use them at once."""
        try:
            cfg = config_mod.load(self.config_path)
        except ValueError:
            cfg = self.cfg
        if word and word not in cfg.vocabulary:
            cfg.vocabulary.append(word)
        if replacement:
            cfg.replacements[replacement[0]] = replacement[1]
        self.apply_settings(cfg)

    def on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger and self.enabled.isEnabled():  # left click
            self.controller.set_enabled(not self.enabled.isChecked())

    def exit(self) -> None:
        self.tray.hide()
        for window in (self.notice_window, self.status_window):
            if window is not None:
                window.close()
        self.controller.quit()
        QApplication.quit()


def run(cfg: Config, config_path: Path, log_path: Path | None) -> int:
    desktop.use_qt_platform(cfg)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    if desktop.already_running(config_path.parent):
        QMessageBox.information(None, "Dictation", "Dictation is already running. Look for its icon in the notification area.")
        return 1
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, "Dictation", "No notification area is available on this system.")
        return 1
    tray = Tray(cfg, config_path, log_path)
    tray.apply_autostart(cfg.start_at_login)
    return app.exec()
