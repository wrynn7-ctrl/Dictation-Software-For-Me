"""The dictation server and the client that talks to it, over real HTTPS on this machine."""
import base64
import threading
from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("cryptography")

from dictation import config, controller as ctl, remote
from dictation_server import tls
from dictation_server.app import Service, make_server
from dictation_server.store import Store


class FakeEngine:
    device = "cuda"

    def __init__(self):
        self.calls = []

    def transcribe(self, audio, language, punctuation, vocabulary):
        self.calls.append((len(audio), language, punctuation, vocabulary))
        return f" heard {len(audio)} samples"


@pytest.fixture
def server(tmp_path):
    store = Store(tmp_path / "server.db", scrypt_n=2 ** 4)
    store.set_user("Wren", "correct horse")
    engine = FakeEngine()
    cert, key = tls.ensure_certificate(tmp_path)
    httpd = make_server(Service(store, engine, "test"), "127.0.0.1", 0, cert, key)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"https://127.0.0.1:{httpd.server_address[1]}"
    yield type("Server", (), {"url": url, "store": store, "engine": engine,
                              "fingerprint": tls.fingerprint(cert), "folder": tmp_path})
    httpd.shutdown()
    httpd.server_close()


def sign_in(server, name="Laptop", key="device.key"):
    key_file = server.folder / key
    device_id, user = remote.enroll(server.url, server.fingerprint, "wren", "correct horse", name, key_file)
    return remote.Client(server.url, server.fingerprint, device_id, key_file), device_id


def test_sign_in_and_transcribe(server):
    assert remote.server_identity(server.url) == server.fingerprint  # self-made certificate: must be pinned
    client, device_id = sign_in(server)
    assert client.ping() == {"user": "wren", "device": "Laptop", "version": "test", "runs_on": "cuda"}
    audio = np.linspace(-1, 1, 8000, dtype=np.float32)
    assert client.transcribe(audio, "en", "spoken", ["EMDR"]) == " heard 8000 samples"
    assert server.engine.calls == [(8000, "en", "spoken", ["EMDR"])]
    assert client.transcribe(audio[:100], "en", "auto", []) == " heard 100 samples"  # same connection reused
    assert server.store.device(device_id)["last_seen"]


def test_wrong_password_and_lockout(server):
    for _ in range(5):
        with pytest.raises(remote.ServerError, match="Wrong user name or password"):
            remote.enroll(server.url, server.fingerprint, "wren", "nope nope", "x", server.folder / "k")
    with pytest.raises(remote.ServerError, match="Too many wrong passwords"):  # even the right one must wait
        remote.enroll(server.url, server.fingerprint, "wren", "correct horse", "x", server.folder / "k")
    assert not (server.folder / "k").exists() and not server.store.devices()
    with pytest.raises(remote.ServerError, match="Wrong user name or password"):
        remote.enroll(server.url, server.fingerprint, "nobody", "whatever1", "x", server.folder / "k")


def test_impostor_server_is_refused(server):
    with pytest.raises(remote.ServerError, match="identity has changed"):
        remote.enroll(server.url, "0" * 64, "wren", "correct horse", "x", server.folder / "k")
    assert not server.store.devices()  # the password never left this device
    with pytest.raises(remote.ServerError):  # no pin and not a trusted certificate either
        remote.enroll(server.url, "", "wren", "correct horse", "x", server.folder / "k")


def test_unsigned_forged_and_replayed_requests(server):
    client, device_id = sign_in(server)
    conn = remote._connect(server.url, server.fingerprint, 10)

    def send(headers, body=b"", path="/ping", method="GET"):
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        response.read()
        return response.status

    assert send({}) == 401  # no signature at all
    good = client._headers("GET", "/ping", b"")
    assert send(good) == 200
    assert send(good) == 401  # the very same request again: replay
    assert send(client._headers("GET", "/ping", b""), path="/settings") == 401  # signed for another path
    stolen = client._headers("PUT", "/settings", b'{"settings": {}}')
    assert send(stolen, b'{"settings": {"shortcuts": {"a": "b"}}}', "/settings", "PUT") == 401  # body altered
    old = client._headers("GET", "/ping", b"")
    forged = dict(old, **{"X-Time": "1000000000.0"})
    assert send(forged) == 401
    other, _ = sign_in(server, "Other", "other.key")
    mixed = dict(other._headers("GET", "/ping", b""), **{"X-Device": device_id})
    assert send(mixed) == 401  # another device's key
    conn.close()


def test_revoked_device_is_locked_out(server):
    client, device_id = sign_in(server)
    assert client.ping()["device"] == "Laptop"
    assert server.store.revoke(device_id)
    with pytest.raises(remote.ServerError, match="not signed in") as failure:
        client.ping()
    assert failure.value.status == 401


def test_settings_follow_the_user_not_the_device(server):
    desktop, _ = sign_in(server, "Desktop", "a.key")
    laptop, _ = sign_in(server, "Laptop", "b.key")
    assert desktop.get_settings() == (0, {})
    cfg = replace(config.Config(), shortcuts={"sig": "Kind regards"}, vocabulary=["EMDR"], hotkey="f9")
    assert desktop.put_settings(remote.synced(cfg)) == 1
    version, settings = laptop.get_settings()
    assert version == 1 and "hotkey" not in settings
    mine = remote.with_synced(replace(config.Config(), hotkey="f8"), settings, version)
    assert mine.shortcuts == {"sig": "Kind regards"} and mine.vocabulary == ["EMDR"]
    assert mine.hotkey == "f8" and mine.settings_version == 1  # the device's own settings are untouched

    server.store.set_user("other", "another password")
    key_file = server.folder / "c.key"
    device_id, _ = remote.enroll(server.url, server.fingerprint, "other", "another password", "PC", key_file)
    stranger = remote.Client(server.url, server.fingerprint, device_id, key_file)
    assert stranger.get_settings() == (0, {})  # accounts do not see each other's settings


def test_macro_catalog(server):
    desktop, _ = sign_in(server, "Desktop", "a.key")
    laptop, _ = sign_in(server, "Laptop", "b.key")
    steps = [{"do": "text", "value": "Client verified to be at home."}]
    desktop.share_macro("location note", steps)
    desktop.share_macro("location note", steps + [{"do": "keys", "value": "enter"}])  # same phrase: replaced
    (item,) = laptop.catalog()
    assert item["phrase"] == "location note" and len(item["steps"]) == 2 and item["from_device"] == "Desktop"
    laptop.delete_macro(item["id"])
    assert desktop.catalog() == []
    with pytest.raises(remote.ServerError, match="No such macro"):
        laptop.delete_macro(item["id"])


def test_remote_engine_in_the_controller(server):
    client, device_id = sign_in(server)
    cfg = replace(config.Config(), server_enabled=True, server_url=server.url,
                  server_fingerprint=server.fingerprint, server_device_id=device_id,
                  server_key_file=str(server.folder / "device.key"), vocabulary=["Lyza"], punctuation="both")
    engine = ctl._default_engine(cfg)
    assert isinstance(engine, remote.RemoteEngine)
    assert engine.transcribe(np.zeros(1600, dtype=np.float32)) == " heard 1600 samples"
    assert server.engine.calls[-1] == (1600, "en", "both", ["Lyza"])


def test_server_down_is_reported_clearly(server, tmp_path):
    client, device_id = sign_in(server)
    cfg = replace(config.Config(), server_enabled=True, server_url="https://127.0.0.1:9",
                  server_fingerprint=server.fingerprint, server_device_id=device_id,
                  server_key_file=str(server.folder / "device.key"))
    engine = remote.RemoteEngine(cfg)  # starting up without the server is allowed…
    with pytest.raises(remote.ServerError, match="Could not reach the dictation server"):
        engine.transcribe(np.zeros(1600, dtype=np.float32))  # …but dictating says why it failed
    with pytest.raises(remote.ServerError, match="not signed in"):
        remote.Client.from_config(config.Config())


def test_addresses():
    assert remote.normalize_url("192.168.1.50") == "https://192.168.1.50:8765"
    assert remote.normalize_url(" server.lan:9000/ ") == "https://server.lan:9000"
    assert remote.normalize_url("http://localhost:8765") == "http://localhost:8765"
    for bad in ("", "http://192.168.1.50", "ftp://x", "https://"):
        with pytest.raises(remote.ServerError):
            remote.normalize_url(bad)
    assert remote.security_code("0123456789abcdef" + "0" * 48) == "0123-4567-89AB-CDEF"
    assert tls.security_code("0123456789abcdef" + "0" * 48) == "0123-4567-89AB-CDEF"


def test_account_rules(tmp_path):
    store = Store(tmp_path / "s.db", scrypt_n=2 ** 4)
    with pytest.raises(ValueError, match="at least 8"):
        store.set_user("wren", "short")
    with pytest.raises(ValueError, match="letters"):
        store.set_user("../x", "long enough")
    store.set_user("wren", "first password")
    store.set_user("wren", "second password")  # changing a password keeps the account
    assert store.check_password("wren", "first password") is None
    assert store.check_password("WREN", "second password") == 1
    assert store.users() == ["wren"]


# -- the settings window and the tray ------------------------------------------------
import os  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_sign_in_from_settings(app, server, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from dictation import settings

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warnings.append(text))
    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: [], key_folder=server.folder)
    assert "not signed in" in dialog.server_status.text() and not dialog.sign_out_button.isEnabled()
    dialog.server_on.setChecked(True)
    with pytest.raises(ValueError, match="Sign this device in"):
        dialog.new_config()

    codes = []
    box = settings.SignInDialog("", "", server.folder, confirm=lambda code: codes.append(code) or False)
    box.address.setText(server.url)
    box.user.setText("wren")
    box.password.setText("correct horse")
    box.accept()  # the user says the security code does not match
    assert codes == [tls.security_code(server.fingerprint)] and box.result_fields is None
    assert not server.store.devices()  # so nothing was sent

    box = settings.SignInDialog("", "", server.folder, confirm=lambda code: True)
    box.address.setText(server.url)
    box.user.setText("wren")
    box.password.setText("wrong password")
    box.accept()
    assert warnings == ["Wrong user name or password."] and box.result_fields is None
    box.password.setText("correct horse")
    box.device_name.setText("Laptop")
    box.accept()
    assert box.password.text() == ""  # not kept in the window
    fields = box.result_fields
    assert fields["server_user"] == "wren" and fields["server_fingerprint"] == server.fingerprint

    dialog._server = fields
    dialog._show_server()
    assert "Signed in" in dialog.server_status.text()
    cfg = dialog.new_config()
    assert cfg.server_enabled and remote.Client.from_config(cfg).ping()["device"] == "Laptop"
    dialog._sign_out()
    cfg = dialog.new_config()
    assert not cfg.server_enabled and cfg.server_device_id == ""


def test_tray_shares_settings_between_devices(app, server, tmp_path):
    from test_tray import FakeController

    from dictation import tray

    def device(name):
        folder = tmp_path / name
        folder.mkdir()
        key_file = folder / "device.key"
        device_id, _ = remote.enroll(server.url, server.fingerprint, "wren", "correct horse", name, key_file)
        cfg = replace(config.Config(), server_enabled=True, server_url=server.url, server_user="wren",
                      server_fingerprint=server.fingerprint, server_device_id=device_id, server_key_file=str(key_file))
        return cfg, folder / "config.json"

    def start(cfg, path):
        config.save(cfg, path)
        t = tray.Tray.__new__(tray.Tray)
        t._in_background = lambda work: work()  # run at once, so the test can look at the result
        t.__init__(cfg, path, None, controller_factory=FakeController)
        return t

    cfg, path = device("Desktop")
    desktop = start(replace(cfg, shortcuts={"sig": "Kind regards"}, hotkey="f9"), path)
    assert server.store.settings(1)[0] == 1  # the first device's settings became the shared copy
    assert config.load(path).settings_version == 1

    cfg, path2 = device("Laptop")
    laptop = start(replace(cfg, hotkey="f8"), path2)
    saved = config.load(path2)
    assert saved.shortcuts == {"sig": "Kind regards"} and saved.hotkey == "f8" and saved.settings_version == 1
    assert laptop.controller.calls[-1][0] == "config" and laptop.controller.cfg.shortcuts == {"sig": "Kind regards"}

    laptop.learn(word="EMDR")  # a change on the laptop goes up to the server…
    assert server.store.settings(1) == (2, remote.synced(laptop.cfg))
    assert config.load(path2).settings_version == 2
    laptop.apply_settings(replace(laptop.cfg, hotkey="f7"))  # …but a device-only change does not
    assert server.store.settings(1)[0] == 2

    desktop.exit()
    again = start(config.load(path), path)  # …and reaches the desktop next time it starts
    assert config.load(path).vocabulary == ["EMDR"] and config.load(path).hotkey == "f9"
    again.exit()
    laptop.exit()


def test_macro_catalog_window(app, server, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from dictation import macros_ui
    from dictation.macros import FileKeyStore, MacroStore

    shown = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: shown.append(text))
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: shown.append(text))
    monkeypatch.setattr(macros_ui.CatalogDialog, "exec", lambda self: 0)
    client, _ = sign_in(server, "Desktop")
    note = {"phrase": "location note", "steps": [{"do": "text", "value": "Client verified to be at home."}]}
    store = MacroStore(server.folder / "macros.json", FileKeyStore(server.folder / "macro.key"), scrypt_n=2 ** 4)
    desk = macros_ui.MacrosDialog(store, [note], client_factory=lambda: client)
    desk.share()
    assert shown == ["Select a macro to share first."]
    desk.table.selectRow(0)
    desk.share()
    assert "server catalog" in shown[-1] and client.catalog()[0]["from_device"] == "Desktop"

    # Someone with access to the server plants a macro this app would never allow.
    server.store.put_catalog(1, "open chrome", [{"do": "format disk", "value": "c:"}], "Desktop")
    laptop, _ = sign_in(server, "Laptop", "b.key")
    catalog = macros_ui.CatalogDialog(laptop.catalog(), laptop)
    assert catalog.table.rowCount() == 2
    planted = [i["phrase"] for i in catalog.items].index("open chrome")
    catalog.table.selectRow(planted)
    catalog.import_selected()
    assert "cannot be imported" in shown[-1] and catalog.imported == []
    catalog.table.selectRow(1 - planted)
    catalog.import_selected()
    assert catalog.imported == [note]
    catalog.table.selectRow(planted)
    catalog.delete_selected()
    assert [m["phrase"] for m in laptop.catalog()] == ["location note"]

    lap = macros_ui.MacrosDialog(store, [], client_factory=lambda: laptop)
    monkeypatch.setattr(macros_ui.CatalogDialog, "exec", lambda self: (self.table.selectRow(0), self.import_selected()))
    lap.open_catalog()
    assert lap.macros == [note] and lap.table.rowCount() == 1  # listed, but only saved with the passphrase
    labels = lambda d: {b.text() for b in d.findChildren(macros_ui.QPushButton)}  # noqa: E731
    assert "Server catalog…" in labels(lap) and "Server catalog…" not in labels(macros_ui.MacrosDialog(store, []))


def test_command_line(tmp_path, monkeypatch, capsys):
    import getpass

    from dictation_server import __main__ as cli

    data = ["--data", str(tmp_path)]
    assert cli.main(data + ["serve"]) == 1 and "No accounts yet" in capsys.readouterr().out
    answers = iter(["long enough", "different one", "long enough", "long enough"])
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(answers))
    assert cli.main(data + ["add-user", "Wren"]) == 1 and "differ" in capsys.readouterr().out
    assert cli.main(data + ["add-user", "Wren"]) == 0
    store = Store(tmp_path / "server.db")
    user_id = store.check_password("wren", "long enough")
    device_id = store.add_device(user_id, "Laptop", b"k" * 32)
    assert cli.main(data + ["devices"]) == 0
    listing = capsys.readouterr().out
    assert device_id in listing and "Laptop" in listing and "REVOKED" not in listing
    assert cli.main(data + ["revoke", device_id]) == 0
    cli.main(data + ["devices"])
    assert "REVOKED" in capsys.readouterr().out


def test_standalone_edition_has_no_server_features(app, server, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QTabWidget

    from test_tray import FakeController

    from dictation import edition, macros_ui, settings, tray
    from dictation.engine import FasterWhisperEngine

    client, device_id = sign_in(server)
    signed_in = replace(config.Config(), server_enabled=True, server_url=server.url, server_user="wren",
                        server_fingerprint=server.fingerprint, server_device_id=device_id,
                        server_key_file=str(server.folder / "device.key"), shortcuts={"sig": "Kind regards"})
    path = tmp_path / "config.json"
    config.save(signed_in, path)
    tabs = lambda d: [d.findChild(QTabWidget).tabText(i) for i in range(d.findChild(QTabWidget).count())]  # noqa: E731
    assert "Server" in tabs(settings.SettingsDialog(signed_in, microphones=lambda: []))

    monkeypatch.setattr(edition, "NETWORKED", False)
    cfg = config.load(path)
    assert not cfg.server_enabled and cfg.shortcuts == {"sig": "Kind regards"}  # settings from the other edition still load
    dialog = settings.SettingsDialog(signed_in, microphones=lambda: [])
    assert "Server" not in tabs(dialog) and not dialog.new_config().server_enabled

    made = []
    monkeypatch.setattr(FasterWhisperEngine, "__init__", lambda self, cfg: made.append(cfg))
    ctl._default_engine(signed_in)  # even a hand-edited settings file cannot switch the server on
    assert made == [signed_in]

    t = tray.Tray.__new__(tray.Tray)
    t._in_background = lambda work: work()
    t.__init__(signed_in, path, None, controller_factory=FakeController)
    t.apply_settings(replace(signed_in, vocabulary=["EMDR"]))
    assert server.store.settings(1) == (0, {})  # nothing was sent to the server
    seen = []
    monkeypatch.setattr(macros_ui, "MacrosDialog", lambda *a, **k: seen.append(k) or (_ for _ in ()).throw(RuntimeError))
    with pytest.raises(RuntimeError):
        t.open_macros()
    assert seen == [{"client_factory": None}]
    t.macros_dialog = None
    t.exit()


def test_falls_back_to_this_computer_when_the_server_is_down(server):
    client, device_id = sign_in(server)
    cfg = replace(config.Config(), server_enabled=True, server_url=server.url, server_fallback=True,
                  server_fingerprint=server.fingerprint, server_device_id=device_id,
                  server_key_file=str(server.folder / "device.key"), vocabulary=["Lyza"])

    class Local:
        loaded = 0
        def __init__(self, cfg): Local.loaded += 1; self.cfg = cfg
        def transcribe(self, audio): return f" local {len(audio)} {self.cfg.vocabulary}"

    now, notices = [1000.0], []
    engine = remote.RemoteEngine(cfg, local_factory=Local, clock=lambda: now[0])
    engine.on_notice = notices.append
    audio = np.zeros(1600, dtype=np.float32)
    assert engine.transcribe(audio) == " heard 1600 samples" and Local.loaded == 0  # server up: local never loaded

    good_url = engine.client.url
    engine.client.url = "https://127.0.0.1:9"  # the server goes away
    engine.client.close()
    assert engine.transcribe(audio) == " local 1600 ['Lyza']"
    assert Local.loaded == 1 and len(notices) == 1 and "cannot be reached" in notices[0]
    assert "be patient" in notices[0] and "about 30 seconds" in notices[0]  # the model has to load first
    engine.cfg = replace(cfg, vocabulary=["EMDR"])  # a settings change reaches the local model too
    assert engine.transcribe(audio) == " local 1600 ['EMDR']"
    assert Local.loaded == 1 and len(notices) == 1  # loaded once, told once

    engine.client.url = good_url  # the server returns, but it is not asked again for a minute
    calls = len(server.engine.calls)
    now[0] += 30
    assert engine.transcribe(audio).startswith(" local") and len(server.engine.calls) == calls
    now[0] += 31
    assert engine.transcribe(audio) == " heard 1600 samples"
    assert notices[-1] == "The dictation server is back; using it again." and len(notices) == 2

    engine.client.url = "https://127.0.0.1:9"  # down again while still within…
    engine.client.close()
    now[0] += 61
    assert engine.transcribe(audio).startswith(" local") and len(notices) == 3
    assert "be patient" not in notices[2] and "until it is back" in notices[2]  # already loaded: no wait this time


def test_no_fallback_when_off_or_when_the_server_refuses(server):
    client, device_id = sign_in(server)
    cfg = replace(config.Config(), server_enabled=True, server_url=server.url, server_fallback=True,
                  server_fingerprint=server.fingerprint, server_device_id=device_id,
                  server_key_file=str(server.folder / "device.key"))
    local = lambda cfg: pytest.fail("the local model must not be used")  # noqa: E731
    audio = np.zeros(1600, dtype=np.float32)

    engine = remote.RemoteEngine(cfg, local_factory=local)
    server.store.revoke(device_id)  # signed out on the server: the user needs to know, not be silently covered for
    with pytest.raises(remote.ServerError, match="not signed in"):
        engine.transcribe(audio)

    client2, device2 = sign_in(server, "Other", "other.key")
    off = replace(cfg, server_fallback=False, server_url="https://127.0.0.1:9", server_device_id=device2,
                  server_key_file=str(server.folder / "other.key"))
    engine = remote.RemoteEngine(off, local_factory=local)
    with pytest.raises(remote.ServerError, match="Could not reach"):
        engine.transcribe(audio)


def test_fallback_setting_and_controller_notice(app, server):
    from dictation import settings

    dialog = settings.SettingsDialog(config.Config(), microphones=lambda: [])
    assert not dialog.server_fallback.isChecked() and not dialog.new_config().server_fallback
    dialog.server_fallback.setChecked(True)
    assert dialog.new_config().server_fallback

    class Engine:
        on_notice = print
        device = "cuda"

    notices = []
    controller = ctl.Controller(config.Config(), on_state=lambda s: None, on_notice=notices.append,
                                engine_factory=lambda cfg: Engine(), recorder_factory=lambda cfg: None)
    assert controller._load_engine()
    controller._engine.on_notice("server gone")
    assert notices == ["server gone"]


def test_fallback_says_when_it_runs_on_the_processor(server):
    client, device_id = sign_in(server)
    cfg = replace(config.Config(), server_enabled=True, server_url="https://127.0.0.1:9", server_fallback=True,
                  server_fingerprint=server.fingerprint, server_device_id=device_id,
                  server_key_file=str(server.folder / "device.key"))

    class Slow:
        device = "cpu"
        def __init__(self, cfg): self.cfg = cfg
        def transcribe(self, audio): return " local"

    notices = []
    engine = remote.RemoteEngine(cfg, local_factory=Slow)
    engine.on_notice = notices.append
    audio = np.zeros(1600, dtype=np.float32)
    assert engine.transcribe(audio) == " local" and engine.transcribe(audio) == " local"
    assert len(notices) == 2 and "running on the processor" in notices[1]  # said once, not for every phrase

    notices.clear()
    engine = remote.RemoteEngine(replace(cfg, engine="parakeet-v2"), local_factory=Slow)  # Parakeet is fine there
    engine.on_notice = notices.append
    assert engine.transcribe(audio) == " local" and len(notices) == 1
