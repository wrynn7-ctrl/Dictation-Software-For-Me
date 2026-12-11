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
