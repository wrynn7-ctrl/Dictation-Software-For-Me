"""Shows the status window and the notice pop-up on the real desktop and reports
what the operating system says about them. Run by test_windows_desktop.py."""
import ctypes
import json
import sys
from ctypes import wintypes

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

app = QApplication([])
from dictation import tray  # noqa: E402
from dictation.status_window import NoticeWindow, StatusWindow  # noqa: E402

user32 = ctypes.windll.user32
before = user32.GetForegroundWindow()
status = StatusWindow(tray.COLORS)
status.show_state("recording")
notice = NoticeWindow()
notice.show_message("The dictation server cannot be reached.")


def describe(widget) -> dict:
    hwnd = int(widget.winId())
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    screen = app.primaryScreen()
    centre = screen.grabWindow(0).toImage().pixelColor(
        int((widget.x() + widget.width() - 12)), int(widget.y() + widget.height() // 2))
    return {
        "qt_visible": widget.isVisible(), "os_visible": bool(user32.IsWindowVisible(hwnd)),
        "rect": [rect.left, rect.top, rect.right, rect.bottom],
        "qt_pos": [widget.x(), widget.y(), widget.width(), widget.height()],
        "pixel": [centre.red(), centre.green(), centre.blue()],
        "topmost": bool(user32.GetWindowLongW(hwnd, -20) & 0x8),
        "took_focus": user32.GetForegroundWindow() == hwnd,
    }


def report() -> None:
    area = app.primaryScreen().availableGeometry()
    print(json.dumps({"platform": app.platformName(), "screen": [area.width(), area.height()],
                      "foreground_unchanged": user32.GetForegroundWindow() == before,
                      "status": describe(status), "notice": describe(notice)}))
    sys.stdout.flush()
    app.quit()


QTimer.singleShot(1500, report)
app.exec()
