"""Playback buttons that appear under the lyrics when the mouse is over them."""
import time

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QApplication, QHBoxLayout, QWidget

LABELS = {"previous": "Previous", "play": "Play", "pause": "Pause",
          "stop": "Stop (back to the start)", "next": "Next"}
LINGER = 0.6  # seconds the buttons stay after the mouse leaves


class Button(QAbstractButton):
    def __init__(self, shape, parent):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)  # repaint when the mouse enters or leaves
        self.set_shape(shape)

    def set_shape(self, shape):
        self.shape = shape
        self.setToolTip(LABELS[shape])
        self.setAccessibleName(LABELS[shape])
        self.update()

    def sizeHint(self):
        return QSize(40, 34)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        if self.isEnabled() and self.underMouse():
            p.setBrush(QColor(255, 255, 255, 60 if self.isDown() else 30))
            p.drawRoundedRect(self.rect(), 5, 5)
        p.setBrush(QColor(244, 244, 241, 255 if self.isEnabled() else 80))
        p.translate(self.width() / 2, self.height() / 2)
        if self.shape == "previous":
            p.scale(-1, 1)  # the mirror image of "next"
        if self.shape == "play":
            p.drawPolygon(QPolygonF([QPointF(-5, -8), QPointF(8, 0), QPointF(-5, 8)]))
        elif self.shape == "pause":
            p.drawRect(QRectF(-6, -7.5, 4, 15))
            p.drawRect(QRectF(2, -7.5, 4, 15))
        elif self.shape == "stop":
            p.drawRect(QRectF(-6.5, -6.5, 13, 13))
        else:
            p.drawPolygon(QPolygonF([QPointF(-7, -7), QPointF(4, 0), QPointF(-7, 7)]))
            p.drawRect(QRectF(4.5, -7, 2.5, 14))


class ControlBar(QWidget):
    """A window of its own, so it can be clicked while the lyrics let clicks through."""
    command = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                            | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)  # this window is never the active one
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 3, 4, 3)
        row.setSpacing(2)
        self.buttons = {}
        for name in ("previous", "play", "stop", "next"):
            b = self.buttons[name] = Button(name, self)
            b.clicked.connect(lambda _=False, b=b: self.command.emit(b.shape))
            row.addWidget(b)
        self.adjustSize()
        self._seen = 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(16, 17, 18, 235))
        p.drawRoundedRect(self.rect(), 6, 6)

    def set_state(self, playing, can):
        """can: the names of the actions Spotify accepts at the moment."""
        toggle = self.buttons["play"]
        shape = "pause" if playing else "play"
        if toggle.shape != shape:
            toggle.set_shape(shape)
        for button in self.buttons.values():
            button.setEnabled(button.shape in can)

    def place(self, lyrics: QRect, area: QRect):
        """Just below the lyrics, or above them when there is no room."""
        x = lyrics.center().x() - self.width() // 2
        y = lyrics.bottom() + 1
        if y + self.height() > area.bottom() + 1:
            y = lyrics.top() - self.height()
        if y < area.top():
            y = lyrics.bottom() + 1 - self.height()
        x = min(max(x, area.left()), area.right() + 1 - self.width())
        self.move(x, y)

    def follow(self, lyrics: QRect, wanted, mouse=None):
        """Called on every tick. Shows the buttons while the mouse is over the lyrics."""
        mouse = mouse or QCursor.pos()
        now = time.monotonic()
        over = lyrics.contains(mouse) or (self.isVisible() and self.geometry().contains(mouse))
        if over:
            self._seen = now
        if not wanted or now - self._seen > LINGER:
            self.hide()
            return
        screen = QApplication.screenAt(lyrics.center()) or QApplication.primaryScreen()
        self.place(lyrics, screen.availableGeometry())
        if not self.isVisible():
            self.show()
