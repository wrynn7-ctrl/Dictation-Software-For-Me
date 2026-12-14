"""A small always-on-top box that shows what dictation is doing.

It never takes the keyboard away from the window being dictated into. Drag it
anywhere; double-click it to hide it (the tray menu brings it back).
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

SHOWN_IN = ("loading", "recording", "transcribing", "sleeping", "error")  # hidden while idle or off
LABELS = {"loading": "Loading…", "recording": "Listening", "transcribing": "Transcribing…",
          "sleeping": "Asleep", "error": "Not working"}


class StatusWindow(QWidget):
    moved = Signal(int, int)  # dragged to a new place
    dismissed = Signal()  # double-clicked: the user wants it gone

    def __init__(self, colors: dict[str, str], position: list[int] | None = None):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.X11BypassWindowManagerHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setToolTip("Drag to move. Double-click to hide (the tray menu shows it again).")
        self.setFixedSize(176, 42)
        self._colors, self._state, self._text = colors, "off", ""
        self._grab: QPoint | None = None
        self._dragged = False
        self.place(position)

    def place(self, position: list[int] | None) -> None:
        """Go to the remembered spot, or to the bottom centre of the main screen if that spot is off-screen."""
        if position and any(screen.availableGeometry().contains(QPoint(*position))
                            for screen in QGuiApplication.screens()):
            self.move(*position)
            return
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 60)

    def show_state(self, state: str, text: str | None = None) -> None:
        self._state, self._text = state, text or LABELS.get(state, "")
        if state in SHOWN_IN:
            self.update()
            self.show()
        else:
            self.hide()

    def preview(self, text: str = "Status window", ms: int = 5000) -> None:
        """Show briefly while nothing is happening, so switching it on is seen to work and it can be dragged."""
        if self._state in SHOWN_IN:
            return
        state = self._state
        self._text = text
        self.update()
        self.show()
        QTimer.singleShot(ms, lambda: self.show_state(self._state) if self._state == state else None)

    def paintEvent(self, event) -> None:
        colour = QColor(self._colors.get(self._state, "#7a7a7a"))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # A white rim and then a rim in the state's colour, so the box stands out on any wallpaper.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("white"))
        painter.drawRoundedRect(self.rect(), 9, 9)
        painter.setBrush(colour)
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
        painter.setBrush(QColor(28, 28, 28))
        painter.drawRoundedRect(self.rect().adjusted(4, 4, -4, -4), 6, 6)
        painter.setBrush(colour)
        painter.drawEllipse(14, self.height() // 2 - 7, 14, 14)
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("white"))
        painter.drawText(self.rect().adjusted(38, 0, -10, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._text)

    # -- dragging -----------------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grab = event.globalPosition().toPoint() - self.pos()
            self._dragged = False

    def mouseMoveEvent(self, event) -> None:
        if self._grab is not None:
            self.move(event.globalPosition().toPoint() - self._grab)
            self._dragged = True

    def mouseReleaseEvent(self, event) -> None:
        if self._grab is not None and self._dragged:
            self.moved.emit(self.x(), self.y())
        self._grab = None

    def mouseDoubleClickEvent(self, event) -> None:
        self.dismissed.emit()


class NoticeWindow(QWidget):
    """The app's own pop-up for messages that matter (server lost, model loading, errors).

    Windows can swallow ordinary notifications (Do Not Disturb, full-screen programs,
    notifications switched off for the app), so these are drawn by the app itself.
    Never takes the keyboard; click it to dismiss it.
    """

    WIDTH, KEEP = 380, 3  # pixels; how many messages are shown at once

    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.X11BypassWindowManagerHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("NoticeWindow { background: #202020; border: 1px solid #d98a00; }"
                           "QLabel { color: white; }")
        self._title = QLabel("<b>Dictation</b>&nbsp;&nbsp;<span style='color:#aaaaaa'>(click to close)</span>")
        self._body = QLabel()
        self._body.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.addWidget(self._title)
        layout.addWidget(self._body)
        self.setFixedWidth(self.WIDTH)
        self.messages: list[str] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

    @staticmethod
    def seconds_for(message: str) -> int:
        """Long enough to read: about 15 characters a second, between 8 and 30 seconds."""
        return max(8, min(30, len(message) // 15 + 4))

    def show_message(self, message: str) -> None:
        self.messages = (self.messages + [message])[-self.KEEP:]
        self._body.setText("\n\n".join(self.messages))
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 16, area.bottom() - self.height() - 16)
        self.show()
        self._timer.start(self.seconds_for(message) * 1000)

    def dismiss(self) -> None:
        self._timer.stop()
        self.messages = []
        self.hide()

    def mousePressEvent(self, event) -> None:
        self.dismiss()
