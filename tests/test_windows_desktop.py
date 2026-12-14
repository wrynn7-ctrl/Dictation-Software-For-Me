"""Checks on a real Windows desktop that the app's small windows really appear."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs the Windows desktop")


def test_status_window_and_notice_are_really_on_screen():
    env = {**os.environ, "QT_QPA_PLATFORM": "windows", "PYTHONPATH": str(Path(__file__).parent.parent)}
    done = subprocess.run([sys.executable, str(Path(__file__).with_name("desktop_probe.py"))],
                          capture_output=True, text=True, timeout=60, env=env)
    print(done.stdout, done.stderr)
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    print(json.dumps(seen, indent=1))
    width, height = seen["screen"]
    for name in ("status", "notice"):
        window = seen[name]
        assert window["qt_visible"] and window["os_visible"], name
        left, top, right, bottom = window["rect"]
        assert 0 <= left < right <= width + 50 and 0 <= top < bottom <= height + 100, (name, window["rect"])
        assert window["topmost"], name
        assert not window["took_focus"], name
        assert max(window["pixel"]) < 90, (name, "its dark background is not what is on screen", window["pixel"])
