"""Playback, timing and window buttons that appear under the lyrics when the mouse is over them."""
import time

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QApplication, QHBoxLayout, QWidget

LABELS = {"previous": "Previous", "play": "Play", "pause": "Pause",
          "stop": "Stop (back to the start)", "next": "Next",
          "later": "Lyrics are early: show them later (hold to keep going)",
          "sooner": "Lyrics are late: show them sooner (hold to keep going)",
          "settings": "Settings", "close": "Close (stays in the tray)"}
STEP = 0.1  # seconds per press of a timing button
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
        if self.shape == "settings":  # two sliders
            for y, knob in ((-4, 3), (4, -3)):
                p.drawRect(QRectF(-8, y - 1, 16, 2))
                p.drawEllipse(QPointF(knob, y), 3.5, 3.5)
        elif self.shape == "close":
            for angle in (45, 90):
                p.rotate(angle)
                p.drawRect(QRectF(-8, -1.1, 16, 2.2))
        elif self.shape == "play":
            p.drawPolygon(QPolygonF([QPointF(-5, -8), QPointF(8, 0), QPointF(-5, 8)]))
        elif self.shape == "pause":
            p.drawRect(QRectF(-6, -7.5, 4, 15))
            p.drawRect(QRectF(2, -7.5, 4, 15))
        elif self.shape == "stop":
            p.drawRect(QRectF(-6.5, -6.5, 13, 13))
        elif self.shape in ("later", "sooner"):
            p.drawRect(QRectF(-6, -1.25, 12, 2.5))  # minus
            if self.shape == "sooner":
                p.drawRect(QRectF(-1.25, -6, 2.5, 12))  # and plus
        else:
            p.drawPolygon(QPolygonF([QPointF(-7, -7), QPointF(4, 0), QPointF(-7, 7)]))
            p.drawRect(QRectF(4.5, -7, 2.5, 14))


class TimingValue(QAbstractButton):
    """The current song's timing change. Clicking it goes back to zero."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setToolTip("Lyrics timing for this song. Click to reset")
        font = QFont("Segoe UI")
        font.setPixelSize(13)
        self.setFont(font)
        self.set_value(0)

    def set_value(self, seconds):
        self.setText(f"{seconds:+.1f} s" if seconds else "0.0 s")
        self.setAccessibleName(f"Lyrics timing {self.text()}")
        self.update()

    def sizeHint(self):
        return QSize(56, 34)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.isEnabled() and self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 60 if self.isDown() else 30))
            p.drawRoundedRect(self.rect(), 5, 5)
        p.setPen(QColor(244, 244, 241, 255 if self.isEnabled() else 80))
        p.drawText(self.rect(), Qt.AlignCenter, self.text())


class ControlBar(QWidget):
    """A window of its own, so it can be clicked while the lyrics let clicks through."""
    command = Signal(str)
    settings = Signal()
    closed = Signal()
    shift = Signal(object)  # seconds to move the lyrics by, or None to reset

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
        row.addSpacing(17)  # holds the dividing line
        self.timing = {}
        for name, by in (("later", -STEP), ("sooner", STEP)):
            b = self.timing[name] = Button(name, self)
            b.setAutoRepeat(True)
            b.setAutoRepeatDelay(400)
            b.setAutoRepeatInterval(100)
            b.clicked.connect(lambda _=False, by=by: self.shift.emit(by))
        self.value = TimingValue(self)
        self.value.clicked.connect(lambda: self.shift.emit(None))
        for widget in (self.timing["later"], self.value, self.timing["sooner"]):
            row.addWidget(widget)
        row.addSpacing(17)
        self.window_buttons = {}
        for name, signal in (("settings", self.settings), ("close", self.closed)):
            b = self.window_buttons[name] = Button(name, self)
            b.clicked.connect(lambda _=False, signal=signal: signal.emit())
            row.addWidget(b)
        self.set_state(False, set())
        self.set_timing(0, False)
        self.adjustSize()
        self._seen = 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(16, 17, 18, 235))
        p.drawRoundedRect(self.rect(), 6, 6)
        p.setBrush(QColor(255, 255, 255, 50))
        for left, right in ((self.buttons["next"], self.timing["later"]),
                            (self.timing["sooner"], self.window_buttons["settings"])):
            middle = (left.geometry().right() + right.x()) / 2
            p.drawRect(QRectF(middle, 11, 1, self.height() - 22))

    def set_timing(self, seconds, usable):
        """usable: whether this song has synced lyrics to move."""
        if self.value.text() != (f"{seconds:+.1f} s" if seconds else "0.0 s"):
            self.value.set_value(seconds)
        for widget in (*self.timing.values(), self.value):
            widget.setEnabled(usable)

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
