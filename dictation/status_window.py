"""A small always-on-top box that shows what dictation is doing.

It never takes the keyboard away from the window being dictated into. Drag it
anywhere; double-click it to hide it (the tray menu brings it back).
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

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
        self.setFixedSize(150, 34)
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

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(32, 32, 32, 225))
        painter.drawRoundedRect(self.rect(), 8, 8)
        painter.setBrush(QColor(self._colors.get(self._state, "#7a7a7a")))
        painter.drawEllipse(11, 11, 12, 12)
        painter.setPen(QColor("white"))
        painter.drawText(self.rect().adjusted(32, 0, -8, 0),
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
