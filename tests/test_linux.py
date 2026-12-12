"""The Linux hotkey, typing and desktop integration, with stand-ins for the devices."""
import struct
import sys

import pytest

from dictation import engine, linux_input as li, macros, startup

A, B, C, S, U, SHIFT, CTRL = 30, 48, 46, 31, 22, 42, 29
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="needs Linux device files")


def test_plain_and_shifted_keys():
    assert li.key_events("ab") == [(A, 1), (A, 0), (B, 1), (B, 0)]
    assert li.key_events("A") == [(SHIFT, 1), (A, 1), (A, 0), (SHIFT, 0)]
    assert li.key_events("?") == [(SHIFT, 1), (53, 1), (53, 0), (SHIFT, 0)]
    assert li.key_events("a\r\nb\b") == [(A, 1), (A, 0), (28, 1), (28, 0), (B, 1), (B, 0), (14, 1), (14, 0)]
    typed = "The quick brown fox, jumps over 13 lazy dogs: \"yes\" (no) & 50% @home! #1 a/b\\c [x] {y} <z> ~`^*_+=-;'|$"
    assert all(ch in li.PLAIN or ch in li.SHIFTED for ch in typed)  # everything on a US keyboard is covered
    assert len(set(li.PLAIN.values())) == len(li.PLAIN) == 48


def test_other_characters_use_the_unicode_method():
    events = li.key_events("é")  # U+00E9
    assert events[:6] == [(CTRL, 1), (SHIFT, 1), (U, 1), (U, 0), (SHIFT, 0), (CTRL, 0)]
    assert events[6:] == [(18, 1), (18, 0), (10, 1), (10, 0), (57, 1), (57, 0)]  # e, 9, Space
    assert len(li.key_events("—")) == 6 + 4 * 2 + 2  # U+2014


def test_key_combinations():
    assert li.combo_events("ctrl+s") == [(CTRL, 1), (S, 1), (S, 0), (CTRL, 0)]
    assert li.combo_events("ctrl+shift+f5") == [(CTRL, 1), (SHIFT, 1), (63, 1), (63, 0), (SHIFT, 0), (CTRL, 0)]
    assert li.combo_events("win+left") == [(125, 1), (105, 1), (105, 0), (125, 0)]
    assert li.combo_events("alt+f12")[1] == (88, 1) and li.combo_events("f13")[0] == (183, 1)


LISTING = """\
I: Bus=0019 Vendor=0000 Product=0001 Version=0000
N: Name="Power Button"
H: Handlers=kbd event0
B: EV=3
B: KEY=8000 10000000000000 0

I: Bus=0011 Vendor=0001 Product=0001 Version=ab41
N: Name="AT Translated Set 2 keyboard"
H: Handlers=sysrq kbd event3 leds
B: EV=120013
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe

I: Bus=0003 Vendor=046d Product=c52b Version=0111
N: Name="Logitech USB Receiver Mouse"
H: Handlers=mouse0 event5
B: KEY=ffff0000 0 0 0 0

I: Bus=0006 Vendor=1d1c Product=0001 Version=0001
N: Name="Dictation virtual keyboard"
H: Handlers=sysrq kbd event9
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe
"""


def test_only_real_keyboards_are_watched():
    assert li.keyboards(LISTING) == ["/dev/input/event3"]  # not the power button, mouse or our own keyboard


def make_listener(tmp_path, combo, mode, actions):
    device = tmp_path / "event3"
    device.write_bytes(b"")
    return li.Listener(combo, mode, actions.append, find=lambda: [str(device)]), device


@linux_only
def test_hotkey_from_key_events(tmp_path):
    actions = []
    listener, _ = make_listener(tmp_path, "ctrl+shift+space", "hold", actions)
    for code, value in [(97, 1), (54, 1), (57, 1), (57, 2), (57, 2)]:  # right Ctrl, right Shift, Space held
        listener.feed(code, value)
    assert actions == ["start"] and li._held_modifiers == {97, 54}
    listener.feed(57, 0)
    assert actions == ["start", "stop"]
    listener.feed(54, 0)
    listener.feed(97, 0)
    assert not li._held_modifiers
    listener.feed(57, 1)  # Space alone is just typing
    listener.feed(57, 0)
    assert actions == ["start", "stop"]

    actions.clear()
    listener, _ = make_listener(tmp_path, "f9", "toggle", actions)
    for _ in range(2):
        listener.feed(67, 1)
        listener.feed(67, 0)
    assert actions == ["start", "stop"]


@linux_only
def test_listener_reads_a_device_and_reports_missing_permission(tmp_path):
    import os
    import time

    actions = []
    read_end, write_end = os.pipe()
    os.set_blocking(read_end, False)
    with pytest.raises(OSError, match="linux/setup.sh"):
        li.Listener("f9", "hold", actions.append, find=lambda: [])  # no readable keyboard at all

    device = tmp_path / "event3"
    device.write_bytes(b"")
    listener = li.Listener("f9", "hold", actions.append, find=lambda: [str(device)], rescan=60)
    os.close(listener._open[str(device)])
    listener._open[str(device)] = read_end  # stand in for the keyboard
    listener.start()
    event = struct.Struct("llHHi")
    os.write(write_end, event.pack(0, 0, 4, 4, 458818) + event.pack(0, 0, 1, 67, 1) + event.pack(0, 0, 0, 0, 0))
    os.write(write_end, event.pack(0, 0, 1, 67, 0))
    deadline = time.monotonic() + 3
    while actions != ["start", "stop"] and time.monotonic() < deadline:
        time.sleep(0.01)
    listener.stop()
    os.close(write_end)
    assert actions == ["start", "stop"]


@linux_only
def test_virtual_keyboard_writes_key_events(tmp_path, monkeypatch):
    import fcntl

    calls = []
    monkeypatch.setattr(fcntl, "ioctl", lambda fd, request, arg=0: calls.append((request, arg)))
    device = tmp_path / "uinput"
    device.write_bytes(b"")
    keyboard = li.VirtualKeyboard(str(device), settle=0)
    assert calls[0] == (0x40045564, 1) and calls[-1] == (0x5501, 0)  # key events enabled … device created
    setup = [arg for request, arg in calls if request == 0x405C5503][0]
    assert len(setup) == 92 and b"Dictation virtual keyboard" in setup
    assert {A, SHIFT, 57, 28, 183} <= {arg for request, arg in calls if request == 0x40045565}

    keyboard.send(li.key_events("A"), gap=0)
    event = struct.Struct("llHHi")
    written = [event.unpack_from(device.read_bytes(), i)[2:] for i in range(0, 8 * 24, 24)]
    assert written == [(1, SHIFT, 1), (0, 0, 0), (1, A, 1), (0, 0, 0), (1, A, 0), (0, 0, 0), (1, SHIFT, 0), (0, 0, 0)]
    with pytest.raises(OSError, match="linux/setup.sh"):
        li.VirtualKeyboard(str(tmp_path / "missing"))


@pytest.mark.skipif(sys.platform != "linux", reason="Linux desktop integration")
def test_start_at_login(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert not startup.is_enabled()
    startup.set_enabled(True)
    entry = (tmp_path / "autostart" / "dictation.desktop").read_text()
    assert startup.is_enabled() and "-m dictation" in entry and f"Path={startup.LAUNCHER.parent}" in entry
    startup.set_enabled(False)
    startup.set_enabled(False)  # already off: no error
    assert not startup.is_enabled()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux desktop integration")
def test_macro_open_step(tmp_path, monkeypatch):
    import subprocess

    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: started.append(args))
    macros.open_target("python3 -c pass")
    macros.open_target("https://mail.google.com")
    macros.open_target(str(tmp_path))
    assert started == [["python3", "-c", "pass"], ["xdg-open", "https://mail.google.com"], ["xdg-open", str(tmp_path)]]
    with pytest.raises(OSError, match="Could not find"):
        macros.open_target("no-such-program-here")


def test_nvidia_library_order():
    names = ["libcudnn_ops.so.9", "libcublas.so.12", "libcudnn.so.9", "libnvblas.so.12", "libcublasLt.so.12",
             "libcudnn_cnn.so.9", "libcudnn.so", "README"]
    assert engine.linux_load_order(names) == [
        "libcublasLt.so.12", "libcublas.so.12", "libcudnn.so.9", "libcudnn_cnn.so.9", "libcudnn_ops.so.9"]


def test_sign_in_from_the_terminal(tmp_path, monkeypatch, capsys):
    import getpass
    import threading

    pytest.importorskip("cryptography")
    from dictation import app, config
    from dictation_server import tls
    from dictation_server.app import Service, make_server
    from dictation_server.store import Store

    store = Store(tmp_path / "server.db", scrypt_n=2 ** 4)
    store.set_user("wren", "correct horse")
    cert, key = tls.ensure_certificate(tmp_path)
    httpd = make_server(Service(store, object(), "test"), "127.0.0.1", 0, cert, key)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    address = f"127.0.0.1:{httpd.server_address[1]}"
    path = tmp_path / "device" / "config.json"
    try:
        answers = iter(["n"])
        monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
        assert app.main(["--config", str(path), "--sign-in", address]) == 1  # the code did not match
        assert tls.security_code(tls.fingerprint(cert)) in capsys.readouterr().out and not store.devices()

        answers = iter(["y", "wren"])
        monkeypatch.setattr(getpass, "getpass", lambda prompt="": "correct horse")
        assert app.main(["--config", str(path), "--sign-in", address]) == 0
    finally:
        httpd.shutdown()
        httpd.server_close()
    cfg = config.load(path)
    assert cfg.server_enabled and cfg.server_user == "wren" and cfg.server_fingerprint == tls.fingerprint(cert)
    assert store.devices()[0]["id"] == cfg.server_device_id and (path.parent / cfg.server_key_file).exists()


# -- choosing how text is entered --------------------------------------------------------
def test_text_is_split_by_method():
    can = li.UinputSender.can_type
    assert li.plan("Hi there.\nOK", can, "keys") == [("type", "Hi there.\nOK")]
    assert li.plan("café—x", can, "keys") == [("type", "caf"), ("unicode", "é"), ("unicode", "—"), ("type", "x")]
    assert li.plan("café—x", can, "keys+paste") == [("type", "caf"), ("paste", "é—"), ("type", "x")]
    assert li.plan("Hi é\b\nx", can, "paste") == [("paste", "Hi é"), ("type", "\b\n"), ("paste", "x")]
    assert li.plan("é", lambda ch: True, "keys") == [("type", "é")]  # xdotool can type anything itself


class FakeSender:
    def __init__(self, typeable=li.UinputSender.can_type):
        self.did, self.can_type = [], typeable
    def type(self, text): self.did.append(("type", text))
    def combo(self, combo): self.did.append(("combo", combo))


@pytest.fixture
def linux_settings(monkeypatch):
    for name in ("keys", "text", "paste_keys", "hotkey"):
        monkeypatch.setattr(li.settings, name, getattr(li.Settings, name))
    li.reset()
    yield li.settings
    li.reset()


def test_typing_with_each_text_method(linux_settings, monkeypatch):
    sender, clipboard = FakeSender(), []
    monkeypatch.setitem(li._senders, "uinput", sender)

    def fake_clipboard(action, text=None):
        clipboard.append((action, text))
        return "what I copied earlier" if action == "read" else None

    real = li._Paster
    monkeypatch.setattr(li, "_Paster", lambda s: real(s, clipboard=fake_clipboard, sleep=lambda t: None))

    li.type_text("café")
    assert sender.did == [("type", "caf"), ("combo", "ctrl+shift+u"), ("type", "e9 ")] and clipboard == []

    sender.did.clear()
    monkeypatch.setattr(li.settings, "text", "keys+paste")
    li.type_text("café ok")
    assert sender.did == [("type", "caf"), ("combo", "ctrl+v"), ("type", " ok")]
    assert clipboard == [("read", None), ("copy", "é"), ("copy", "what I copied earlier")]  # clipboard put back

    sender.did.clear()
    clipboard.clear()
    monkeypatch.setattr(li.settings, "text", "paste")
    monkeypatch.setattr(li.settings, "paste_keys", "shift+insert")
    li.type_text("Hello.\nBye")
    assert sender.did == [("combo", "shift+insert"), ("type", "\n"), ("combo", "shift+insert")]
    assert clipboard == [("read", None), ("copy", "Hello."), ("primary", "Hello."), ("copy", "Bye"),
                         ("primary", "Bye"), ("copy", "what I copied earlier")]

    sender.did.clear()
    li.press_keys("ctrl+s")
    assert sender.did == [("combo", "ctrl+s")]


def test_portal_and_xdotool_senders():
    class Keyboard:
        calls = []
        def send(self, calls): self.calls += calls

    portal = li.PortalSender(Keyboard())
    assert portal.can_type("a") and portal.can_type("~") and not portal.can_type("é") and not portal.can_type("—")
    portal.type("A\n")
    assert Keyboard.calls == [("sym", 65, 1), ("sym", 65, 0), ("code", 28, 1), ("code", 28, 0)]
    Keyboard.calls.clear()
    portal.combo("ctrl+v")
    assert Keyboard.calls == [("code", 29, 1), ("code", 47, 1), ("code", 47, 0), ("code", 29, 0)]

    ran = []
    xdo = li.XdotoolSender(run=ran.append)
    xdo.type("Hi é\b\nok")
    xdo.combo("ctrl+shift+f5")
    xdo.combo("win+left")
    assert ran == [["type", "--clearmodifiers", "--delay", "1", "--", "Hi é"], ["key", "--clearmodifiers", "BackSpace"],
                   ["key", "--clearmodifiers", "Return"], ["type", "--clearmodifiers", "--delay", "1", "--", "ok"],
                   ["key", "--clearmodifiers", "ctrl+shift+F5"], ["key", "--clearmodifiers", "super+Left"]]


@linux_only
def test_toggle_command(tmp_path):
    import time

    actions, path = [], str(tmp_path / "dictation.sock")
    assert not li.send_toggle(path)  # the app is not running
    listener = li.CommandListener("hold", actions.append, path)
    listener.start()
    assert li.send_toggle(path) and li.send_toggle(path) and li.send_toggle(path)
    deadline = time.monotonic() + 3
    while len(actions) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    listener.stop()
    assert actions == ["start", "stop", "start"]


def test_linux_choices_are_saved_and_checked(tmp_path):
    from dataclasses import replace

    from dictation import config

    cfg = replace(config.Config(), linux_keys="portal", linux_text="keys+paste", linux_hotkey="command")
    config.save(cfg, tmp_path / "c.json")
    assert config.load(tmp_path / "c.json").linux_keys == "portal"
    li.configure(cfg, tmp_path)
    assert (li.settings.keys, li.settings.text, li.settings.hotkey) == ("portal", "keys+paste", "command")
    assert li.settings.token_file == tmp_path / "portal.token"
    li.configure(config.Config(), tmp_path)
    with pytest.raises(ValueError, match="linux_text"):
        replace(config.Config(), linux_text="telepathy").validate()


# -- GNOME's portals, against a stand-in desktop service on a private message bus --------
@pytest.fixture
def desktop_bus():
    import shutil
    import subprocess
    import threading

    jeepney = pytest.importorskip("jeepney")
    if sys.platform != "linux" or not shutil.which("dbus-daemon"):
        pytest.skip("needs dbus-daemon")
    from jeepney import DBusAddress, HeaderFields, MessageType, message_bus, new_method_return, new_signal
    from jeepney.io.blocking import Proxy, open_dbus_connection

    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE)
    address = daemon.stdout.readline().decode().strip()
    conn = open_dbus_connection(bus=address)
    Proxy(message_bus, conn).RequestName("org.freedesktop.portal.Desktop")
    state = type("Desktop", (), {"address": address, "keys": [], "selected": {}, "bound": [], "versions": {
        "org.freedesktop.portal.RemoteDesktop": 2, "org.freedesktop.portal.GlobalShortcuts": 1}, "decline": False,
        "session": "/org/freedesktop/portal/desktop/session/test/1", "fail_keys": 0})()
    stop = threading.Event()

    def respond(message, results, code=0):
        sender = message.header.fields[HeaderFields.sender][1:].replace(".", "_")
        options = message.body[-1]
        path = f"/org/freedesktop/portal/desktop/request/{sender}/{options['handle_token'][1]}"
        conn.send(new_method_return(message, "o", (path,)))
        conn.send(new_signal(DBusAddress(path, interface="org.freedesktop.portal.Request"), "Response",
                             "ua{sv}", (code, results)))

    def serve():
        while not stop.is_set():
            try:
                message = conn.receive(timeout=0.1)
            except TimeoutError:
                continue
            if message.header.message_type != MessageType.method_call:
                continue
            member = message.header.fields[HeaderFields.member]
            if member == "Register":
                conn.send(new_method_return(message))
            elif member == "Get":
                conn.send(new_method_return(message, "v", (("u", state.versions.get(message.body[0], 0)),)))
            elif member == "CreateSession":
                respond(message, {"session_handle": ("s", state.session)})
            elif member == "SelectDevices":
                state.selected = {k: v[1] for k, v in message.body[1].items()}
                respond(message, {})
            elif member == "Start":
                respond(message, {"devices": ("u", 1), "restore_token": ("s", "remembered-approval")},
                        code=1 if state.decline else 0)
            elif member == "BindShortcuts":
                state.bound = [(name, {k: v[1] for k, v in props.items()}) for name, props in message.body[1]]
                respond(message, {})
            elif member.startswith("NotifyKeyboard"):
                state.keys.append((member[14:].lower(), message.body[2], message.body[3]))
                conn.send(new_method_return(message))

    def emit(member, session=None):
        conn.send(new_signal(DBusAddress("/org/freedesktop/portal/desktop",
                                         interface="org.freedesktop.portal.GlobalShortcuts"),
                             member, "osta{sv}", (session or state.session, "dictate", 0, {})))

    state.emit = emit
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    yield state
    stop.set()
    thread.join(2)
    conn.close()
    daemon.terminate()
    daemon.wait(5)


def test_gnome_keyboard_permission(desktop_bus, tmp_path):
    from dictation import linux_portal as lp

    assert lp.available("RemoteDesktop", desktop_bus.address) == 2
    assert lp.available("Wallpaper", desktop_bus.address) == 0
    token = tmp_path / "portal.token"
    keyboard = lp.RemoteKeyboard(token, bus=desktop_bus.address, prompt_wait=5)
    sender = li.PortalSender(keyboard)
    sender.type("Hi\n")
    assert desktop_bus.keys == [("keysym", 72, 1), ("keysym", 72, 0), ("keysym", 105, 1), ("keysym", 105, 0),
                                ("keycode", 28, 1), ("keycode", 28, 0)]
    assert desktop_bus.selected["types"] == 1 and desktop_bus.selected["persist_mode"] == 2
    assert "restore_token" not in desktop_bus.selected and token.read_text() == "remembered-approval"
    sender.combo("ctrl+v")
    assert desktop_bus.keys[-4:] == [("keycode", 29, 1), ("keycode", 47, 1), ("keycode", 47, 0), ("keycode", 29, 0)]
    keyboard.close()

    again = lp.RemoteKeyboard(token, bus=desktop_bus.address, prompt_wait=5)
    again.send([("sym", 97, 1), ("sym", 97, 0)])
    assert desktop_bus.selected["restore_token"] == "remembered-approval"  # so GNOME need not ask again
    again.close()

    desktop_bus.decline = True
    refused = lp.RemoteKeyboard(None, bus=desktop_bus.address, prompt_wait=5)
    with pytest.raises(lp.PortalError, match="declined"):
        refused.send([("sym", 97, 1)])


def test_gnome_shortcut_hotkey(desktop_bus):
    import time

    from dictation import linux_portal as lp

    def wait_for(actions, expected):
        deadline = time.monotonic() + 3
        while actions != expected and time.monotonic() < deadline:
            time.sleep(0.01)
        assert actions == expected

    actions = []
    listener = lp.ShortcutListener("ctrl+shift+space", "hold", actions.append, bus=desktop_bus.address, prompt_wait=5)
    assert desktop_bus.bound == [("dictate", {"description": "Start or stop dictation",
                                              "preferred_trigger": "CTRL+SHIFT+space"})]
    listener.start()
    desktop_bus.emit("Activated")
    desktop_bus.emit("Deactivated")
    desktop_bus.emit("Activated", session="/org/freedesktop/portal/desktop/session/other/9")  # someone else's
    wait_for(actions, ["start", "stop"])
    listener.stop()

    actions = []
    listener = lp.ShortcutListener("f9", "continuous", actions.append, bus=desktop_bus.address, prompt_wait=5)
    listener.start()
    for member in ("Activated", "Deactivated", "Activated", "Deactivated"):
        desktop_bus.emit(member)
    wait_for(actions, ["start", "stop"])  # each press flips; releases are ignored
    listener.stop()

    desktop_bus.versions["org.freedesktop.portal.GlobalShortcuts"] = 0
    with pytest.raises(lp.PortalError, match="recent GNOME"):
        lp.ShortcutListener("f9", "hold", actions.append, bus=desktop_bus.address)


def test_trigger_names():
    from dictation import linux_portal as lp

    assert lp.trigger("ctrl+shift+space") == "CTRL+SHIFT+space" and lp.trigger("f9") == "F9"
    assert lp.trigger("win+alt+a") == "ALT+LOGO+a" and lp.trigger("pause") == "Pause"
    assert lp.keysym("a") == 0x61 and lp.keysym("é") == 0xE9 and lp.keysym("—") == 0x01002014


# -- the Troubleshooting tab -------------------------------------------------------------
def test_troubleshooting_tab(monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication, QTabWidget

    from dictation import config, diagnose, settings

    app = QApplication.instance() or QApplication([])
    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: [])
    tabs = dialog.findChild(QTabWidget)
    assert tabs.tabText(tabs.count() - 1) == "Troubleshooting"
    dialog.linux_keys.setCurrentIndex(dialog.linux_keys.findData("portal"))
    dialog.linux_text.setCurrentIndex(dialog.linux_text.findData("keys+paste"))
    dialog.linux_paste_keys.setCurrentIndex(dialog.linux_paste_keys.findData("shift+insert"))
    dialog.linux_hotkey.setCurrentIndex(dialog.linux_hotkey.findData("command"))
    cfg = dialog.new_config()
    assert (cfg.linux_keys, cfg.linux_text, cfg.linux_paste_keys, cfg.linux_hotkey) == (
        "portal", "keys+paste", "shift+insert", "command")

    seen = []
    monkeypatch.setattr(diagnose, "run", lambda cfg: seen.append(cfg) or [
        (diagnose.OK, "Microphone", "2 found"), (diagnose.FAIL, "Pasting", "Needs wl-clipboard")])
    dialog._run_checks()
    assert seen[0].linux_keys == "portal"  # the unsaved choices are what gets checked
    assert dialog.check_results.toPlainText() == "OK    Microphone: 2 found\nFAIL  Pasting: Needs wl-clipboard"

    typed = []
    dialog._test_typing(typer=typed.append, delay_ms=0)
    assert not dialog.test_typing_button.isEnabled()
    app.processEvents()
    assert typed == [dialog.TEST_SENTENCE] and dialog.test_typing_button.isEnabled()
    assert "should read" in dialog.check_results.toPlainText()

    def broken(text):
        raise OSError("Cannot create a virtual keyboard")
    dialog._test_typing(typer=broken, delay_ms=0)
    app.processEvents()
    assert "Typing failed: Cannot create a virtual keyboard" in dialog.check_results.toPlainText()


@linux_only
def test_checks_report_what_is_missing(monkeypatch):
    from dataclasses import replace

    from dictation import config, diagnose, linux_portal

    monkeypatch.setattr(linux_portal, "available", lambda name, bus="SESSION": 0)
    monkeypatch.setattr(diagnose, "_microphone", lambda: (diagnose.OK, "Microphone", "1 found"))
    results = {title: (status, detail) for status, title, detail in diagnose.run(config.Config())}
    assert results["Speech model"][0] == diagnose.INFO
    assert results["Keys: GNOME permission"][0] == diagnose.INFO  # not chosen, so only a note
    chosen = replace(config.Config(), linux_keys="portal", linux_hotkey="portal", linux_text="paste")
    results = {title: (status, detail) for status, title, detail in diagnose.run(chosen)}
    assert results["Keys: GNOME permission"][0] == diagnose.FAIL  # chosen and not available: a problem
    assert results["Hotkey: GNOME shortcut"][0] == diagnose.FAIL
    assert "FAIL  Keys: GNOME permission" in diagnose.as_text(diagnose.run(chosen))


# -- X11: a real (invisible) X display, real xdotool ---------------------------------------
@pytest.fixture
def x11(monkeypatch):
    import shutil
    import subprocess
    import time

    pytest.importorskip("Xlib")
    if sys.platform != "linux" or not (shutil.which("Xvfb") and shutil.which("xdotool")):
        pytest.skip("needs Xvfb and xdotool")
    from Xlib import display
    from Xlib.error import DisplayError

    name = ":93"
    server = subprocess.Popen(["Xvfb", name, "-screen", "0", "640x480x24"], stderr=subprocess.DEVNULL)
    monkeypatch.setenv("DISPLAY", name)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    for _ in range(100):
        try:
            display.Display(name).close()
            break
        except (DisplayError, OSError):
            time.sleep(0.05)
    yield name
    server.terminate()
    server.wait(5)


def _until(actions, expected):
    import time

    deadline = time.monotonic() + 3
    while actions != expected and time.monotonic() < deadline:
        time.sleep(0.01)
    assert actions == expected


def test_x11_hotkey(x11):
    import subprocess
    import time

    xdo = lambda *args: subprocess.run(["xdotool", *args], check=True)  # noqa: E731
    actions = []
    listener = li.X11Listener("ctrl+shift+space", "hold", actions.append)
    listener.start()
    xdo("keydown", "ctrl+shift+space")
    _until(actions, ["start"])
    xdo("keyup", "ctrl+shift+space")
    _until(actions, ["start", "stop"])
    xdo("key", "space")  # without the modifiers it is just a space
    xdo("key", "ctrl+shift+a")
    time.sleep(0.2)
    assert actions == ["start", "stop"]
    with pytest.raises(OSError, match="already uses"):  # the key is taken, as it would be by another program
        li.X11Listener("ctrl+shift+space", "hold", actions.append)
    listener.stop()
    time.sleep(0.4)

    actions = []
    listener = li.X11Listener("f9", "toggle", actions.append)
    listener.start()
    xdo("key", "F9")
    xdo("key", "F9")
    _until(actions, ["start", "stop"])
    listener.stop()


def test_x11_typing_and_clipboard(x11, linux_settings, monkeypatch):
    import time

    from Xlib import X, display

    d = display.Display()
    window = d.screen().root.create_window(0, 0, 200, 100, 0, d.screen().root_depth, event_mask=X.KeyPressMask)
    window.map()
    d.sync()
    window.set_input_focus(X.RevertToParent, X.CurrentTime)
    d.sync()
    monkeypatch.setattr(li.settings, "keys", "xdotool")
    li.type_text("Hi, café!\n")
    li.press_keys("ctrl+s")
    time.sleep(0.4)
    presses = []
    while d.pending_events():
        event = d.next_event()
        if event.type == X.KeyPress:
            presses.append((event.detail, bool(event.state & X.ControlMask)))
    d.close()
    keys = [p for p in presses if p[0] not in (50, 62, 37, 105)]  # leave out Shift and Ctrl themselves
    assert len(keys) == len("Hi, café!\n") + 1 and keys[-1][1] and not any(ctrl for _, ctrl in keys[:-1])

    li._run_clipboard("copy", "kept é")
    assert li._run_clipboard("read") == "kept é"


def test_x11_is_chosen_on_first_start(tmp_path, monkeypatch):
    from dictation import config

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    cfg = config.load(tmp_path / "x11" / "config.json")
    assert (cfg.linux_keys, cfg.linux_hotkey) == ("xdotool", "x11")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    cfg = config.load(tmp_path / "wayland" / "config.json")
    assert (cfg.linux_keys, cfg.linux_hotkey) == ("uinput", "devices")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    assert config.load(tmp_path / "wayland" / "config.json").linux_keys == "uinput"  # an existing choice is kept


def test_x11_compatibility_is_chosen_for_the_status_window():
    from dataclasses import replace

    from dictation import config, desktop, diagnose

    wayland = {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
    off, on = config.Config(), replace(config.Config(), status_window=True)
    assert desktop.qt_platform(off, wayland, "linux") is None  # nothing needs it
    assert desktop.qt_platform(on, wayland, "linux") == "xcb;wayland"  # with Wayland as the fallback
    assert desktop.qt_platform(replace(off, linux_windows="x11"), wayland, "linux") == "xcb;wayland"
    assert desktop.qt_platform(replace(on, linux_windows="wayland"), wayland, "linux") is None
    assert desktop.qt_platform(on, {"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"}, "linux") is None  # already X11
    assert desktop.qt_platform(on, {"XDG_SESSION_TYPE": "wayland"}, "linux") is None  # no XWayland to use
    assert desktop.qt_platform(on, {**wayland, "QT_QPA_PLATFORM": "wayland"}, "linux") is None  # the user's own choice
    assert desktop.qt_platform(on, wayland, "win32") is None
    with pytest.raises(ValueError):
        replace(off, linux_windows="mir").validate()

    assert diagnose._status_window(on, "xcb")[0] == diagnose.OK
    status, _, advice = diagnose._status_window(on, "wayland")
    assert status == diagnose.WARN and ("start Dictation again" in advice or "XWayland" in advice)
    assert "Choose Automatic" in diagnose._status_window(replace(on, linux_windows="wayland"), "wayland")[2]
