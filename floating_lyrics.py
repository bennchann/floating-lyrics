"""Floating Lyrics: synced lyrics for Spotify, always on top of the desktop."""
import os
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QFont, QFontMetricsF, QIcon,
                           QPainter, QPainterPath, QPen, QPixmap, QTextLayout, QTextOption)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from controls import ControlBar
from core import Clock, cached_lookup, line_at, parse_lrc
from settings import DEFAULTS, KEEP, load, save
from settings_window import SettingsWindow
from spotify import SpotifyWatcher
from updater import Updater, run_installer
from version import VERSION

APP = "Floating Lyrics"
DATA = Path(os.environ.get("APPDATA", Path.home() / ".config")) / "FloatingLyrics"
SETTINGS = DATA / "settings.json"
SHOW = "show"  # a file that a second start leaves for the running copy
FONTS = ["Segoe UI", "Microsoft JhengHei UI", "Microsoft YaHei UI", "Yu Gothic UI",
         "Malgun Gothic", "Noto Sans CJK TC"]
UPDATE_EVERY = 12 * 3600 * 1000  # ms
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class Finder(QObject):
    """Looks lyrics up in the background."""
    found = Signal(str, object)  # track key, result or None if offline

    def find(self, track):
        def work():
            try:
                result = cached_lookup(track, DATA / "lyrics")
            except Exception:
                result = None
            self.found.emit(track.key, result)
        threading.Thread(target=work, daemon=True).start()


class Overlay(QWidget):
    def __init__(self, settings):
        super().__init__()
        self.s = settings
        self.current = self.following = ""
        self.dim = False
        self.open = True
        self._drag = None
        self.setWindowTitle(APP)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.apply()

    def apply(self):
        """Apply size and lock state."""
        flags = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                 | Qt.WindowDoesNotAcceptFocus)
        if self.s["locked"]:
            flags |= Qt.WindowTransparentForInput  # clicks go to whatever is behind
        self.setWindowFlags(flags)
        self.setCursor(Qt.ArrowCursor if self.s["locked"] else Qt.SizeAllCursor)
        self.fit_window()
        if self.s["pos"]:
            self.move(*self.s["pos"])
        if not self.s["pos"] or not self._on_screen():
            area = QApplication.primaryScreen().availableGeometry()
            self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 40)
        self.set_anchor()
        self.setVisible(self.open)

    def set_anchor(self):
        """Resizing grows from the bottom centre, so the text stays where it was put."""
        g = self.geometry()
        self._anchor = (g.x() + g.width() / 2, g.y() + g.height())

    def fit_window(self):
        px = self.s["size"]
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        self.resize(min(round(px * 0.3 * self.s["width"]), screen.availableGeometry().width() - 40), round(px * 4.9))

    def resize_text(self):
        self.fit_window()
        x, bottom = self._anchor
        self.move(round(x - self.width() / 2), round(bottom - self.height()))
        if self.s["pos"]:
            self.s["pos"] = [self.x(), self.y()]
        self.update()

    def _on_screen(self):
        middle = self.geometry().center()
        return any(s.availableGeometry().contains(middle) for s in QApplication.screens())

    def set_text(self, current, following="", dim=False):
        if (current, following, dim) != (self.current, self.following, self.dim):
            self.current, self.following, self.dim = current, following, dim
            self.update()

    def _font(self, px, weight):
        f = QFont()
        f.setFamilies([self.s["font"], *FONTS] if self.s["font"] else FONTS)
        f.setItalic(self.s["italic"])
        f.setPixelSize(max(9, round(px)))
        f.setWeight(weight)
        return f

    def _wrap(self, text, font, width):
        layout = QTextLayout(text, font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        rows = []
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(width)
            rows.append(text[line.textStart():line.textStart() + line.textLength()].strip())
        layout.endLayout()
        return rows

    def _fit(self, text, px, weight, width, max_rows):
        """Shrink a long line until it fits, rather than cutting words off."""
        while True:
            font = self._font(px, weight)
            rows = self._wrap(text, font, width)
            if len(rows) <= max_rows or px < 12:
                return font, rows[:max_rows]
            px *= 0.93

    def _colour(self, name, alpha):
        colour = QColor(self.s[name])
        colour.setAlpha(alpha)
        return colour

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.s["locked"] or (self.s["panel"] and self.current):
            p.setPen(Qt.NoPen)
            alpha = round(255 * (100 - self.s["transparency"]) / 100)
            if not self.s["locked"]:
                alpha = max(alpha, 3)  # fully clear pixels could not be clicked or dragged
            p.setBrush(self._colour("bg_color", alpha))
            p.drawRoundedRect(self.rect(), self.s["corners"], self.s["corners"])
        px = self.s["size"]
        strong, normal = ((QFont.DemiBold, QFont.Medium) if self.s["bold"]
                          else (QFont.Normal, QFont.Normal))
        margin = px * 0.7
        width = self.width() - margin * 2
        blocks = []
        if self.current:
            blocks.append((*self._fit(self.current, px, strong, width, 2),
                           self._colour("color", 150 if self.dim else 255)))
        if self.following and self.s["next"]:
            blocks.append((*self._fit(self.following, px * self.s["next_size"] / 100,
                                      normal, width, 1),
                           self._colour("next_color", 110 if self.dim else 215)))
        gap = px * 0.22
        total = sum(QFontMetricsF(f).height() * len(r) for f, r, _ in blocks)
        y = (self.height() - total - gap * max(0, len(blocks) - 1)) / 2
        for font, rows, colour in blocks:
            m = QFontMetricsF(font)
            for row in rows:
                path = QPainterPath()
                spare = width - m.horizontalAdvance(row)
                x = margin + spare * {"left": 0, "center": 0.5, "right": 1}[self.s["align"]]
                path.addText(QPointF(x, y + m.ascent()), font, row)
                path.setFillRule(Qt.WindingFill)
                if self.s["outline"]:  # keeps the words readable on any background
                    outline = self._colour("outline_color", round(colour.alpha() * 0.8))
                    thick = max(1.0, font.pixelSize() * self.s["outline"] / 100)
                    p.strokePath(path, QPen(outline, thick, Qt.SolidLine,
                                            Qt.RoundCap, Qt.RoundJoin))
                p.fillPath(path, colour)
                y += m.height()
            y += gap

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        if self._drag is not None:
            self._drag = None
            self.s["pos"] = [self.x(), self.y()]
            self.set_anchor()
            save(self.s, SETTINGS)


def autostart(enable=None):
    """Read (None) or change whether the app starts with Windows."""
    if sys.platform != "win32":
        return False
    import winreg
    access = winreg.KEY_READ | winreg.KEY_WRITE
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, access) as key:
        if enable is None:
            try:
                winreg.QueryValueEx(key, "FloatingLyrics")
                return True
            except FileNotFoundError:
                return False
        if enable:
            if getattr(sys, "frozen", False):
                command = f'"{sys.executable}"'
            else:
                exe = Path(sys.executable).with_name("pythonw.exe")
                command = f'"{exe}" "{Path(__file__).resolve()}"'
            winreg.SetValueEx(key, "FloatingLyrics", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "FloatingLyrics")
            except FileNotFoundError:
                pass
    return bool(enable)


class App(QObject):
    def __init__(self):
        super().__init__()
        self.s = load(SETTINGS)
        self.clock = Clock()
        self.track = None
        self.lines = []
        self.notice = ""
        self.notice_until = 0.0
        self.retry_at = None
        self.overlay = Overlay(self.s)
        self.bar = ControlBar()
        self.updater = Updater()
        self.new_version = None
        self.window = None  # the settings window, made when first opened
        self.click_updates = False
        self.asked = False  # whether the person started this update check
        self.save_soon = QTimer(self, interval=400, singleShot=True)
        self.save_soon.timeout.connect(lambda: save(self.s, SETTINGS))
        self.menu = self._menu()
        self.overlay.customContextMenuRequested.connect(self.open_menu)
        self.tray = QSystemTrayIcon(icon(), self)
        self.tray.setToolTip(APP)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_clicked)
        self.tray.show()
        self.finder = Finder()
        self.finder.found.connect(self.on_lyrics)
        self.watcher = SpotifyWatcher()
        self.watcher.update.connect(self.on_update)
        self.watcher.controls.connect(lambda can: self.bar.set_state(self.clock.playing, can))
        self.watcher.refused.connect(lambda _: self.say("Spotify didn't respond to that", 2))
        self.bar.command.connect(self.watcher.send)
        self.bar.shift.connect(self.shift)
        self.bar.settings.connect(self.open_settings)
        self.bar.closed.connect(self.close_lyrics)
        self.second_start = QTimer(self, interval=500)
        self.second_start.timeout.connect(self.answer_second_start)
        self.second_start.start()
        self.updater.checked.connect(self.on_checked)
        self.updater.downloaded.connect(self.on_downloaded)
        self.tray.messageClicked.connect(self.notification_clicked)
        self.watcher.failed.connect(
            lambda why: self.say(f"Can't read Windows media controls. {why}", 1e9))
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self.tick)
        self.say("Waiting for Spotify", 1e9)

    def start(self):
        self.timer.start()
        self.watcher.start()
        if getattr(sys, "frozen", False):  # only the installed app can update itself
            self.update_timer = QTimer(self, interval=UPDATE_EVERY)
            self.update_timer.timeout.connect(self.updater.check)
            self.update_timer.start()
            QTimer.singleShot(5000, self.updater.check)

    # ----- menu -----

    def _menu(self):
        m = QMenu()
        m.setStyleSheet(
            "QMenu{background:#1b1c1e;color:#e9e9e6;border:1px solid #34363a;padding:4px}"
            "QMenu::item{padding:6px 28px}QMenu::item:selected{background:#303236}"
            "QMenu::item:disabled{color:#85878a}"
            "QMenu::separator{height:1px;background:#34363a;margin:4px 8px}")

        self.toggle = m.addAction("Close lyrics window", lambda: (
            self.close_lyrics() if self.overlay.open else self.set_open(True)))
        self.lock = QAction("Lock (clicks pass through)", m, checkable=True,
                            checked=self.s["locked"])
        self.lock.toggled.connect(lambda on: self.change("locked", on))
        m.addAction(self.lock)
        m.addAction("Settings...", self.open_settings)
        m.addSeparator()
        self.timing = m.addMenu("Timing for this song")
        self.timing.addAction("Lyrics are late: show 0.5 s sooner", lambda: self.shift(0.5))
        self.timing.addAction("Lyrics are early: show 0.5 s later", lambda: self.shift(-0.5))
        self.timing.addAction("Reset", lambda: self.shift(None))
        m.addAction("Move back to bottom centre", self.recentre)
        m.addSeparator()
        self.update_item = m.addAction("Check for updates", self.update_clicked)
        self.update_item.setVisible(getattr(sys, "frozen", False))  # installed app only
        about = m.addAction(f"Version {VERSION}")
        about.setEnabled(False)
        m.addAction("Quit", QApplication.quit)
        return m

    def open_menu(self, point):
        self.menu.popup(self.overlay.mapToGlobal(point))
        self.menu.activateWindow()  # so that clicking elsewhere closes it

    def change(self, name, value):
        """The one place where a setting changes, from the menu or the settings window."""
        if self.s[name] == value:
            return
        self.s[name] = value
        if name in ("bg_color", "transparency", "corners") and self.s["locked"]:
            self.s["panel"] = True  # otherwise the change could not be seen
        self.show_settings(resized=name in ("size", "width"), relocked=name == "locked")

    def show_settings(self, resized=True, relocked=True):
        if resized:
            self.overlay.resize_text()
        if relocked:
            self.overlay.apply()
        self.overlay.update()
        self.lock.setChecked(self.s["locked"])
        if self.window:
            self.window.refresh()
        self.save_soon.start()

    def reset_look(self):
        self.s.update({k: v for k, v in DEFAULTS.items() if k not in KEEP})
        self.show_settings(relocked=False)

    def open_settings(self):
        if not self.window:
            self.window = SettingsWindow(self.s, autostart(), FONTS[0])
            self.window.changed.connect(self.change)
            self.window.reset.connect(self.reset_look)
            self.window.recentre.connect(self.recentre)
            self.window.autostart.connect(autostart)
            self.window.setAttribute(Qt.WA_QuitOnClose, False)
        self.set_open(True)  # so that changes can be seen
        self.window.refresh()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    # ----- closing to the tray -----

    def set_open(self, is_open):
        self.overlay.open = is_open
        self.overlay.setVisible(is_open)
        self.toggle.setText("Close lyrics window" if is_open else "Open lyrics window")
        if not is_open:
            self.bar.hide()

    def close_lyrics(self):
        self.set_open(False)
        if not self.s["told"]:
            self.s["told"] = True
            self.save_soon.start()
            self.notify("Floating Lyrics is still running",
                        "Click its icon next to the clock to open the lyrics again.")

    def tray_clicked(self, why):
        if why != QSystemTrayIcon.Trigger:
            return
        if self.overlay.open:
            self.lock.toggle()
        else:
            self.set_open(True)

    def notify(self, title, text, updates=False):
        """updates: whether clicking the notification installs the new version."""
        self.click_updates = updates
        self.tray.showMessage(title, text)

    def notification_clicked(self):
        if self.click_updates:
            self.install_update()
        elif not self.overlay.open:
            self.set_open(True)

    def answer_second_start(self):
        """Starting the app again, such as from the Start menu, opens the window."""
        try:
            (DATA / SHOW).unlink()
        except OSError:
            return
        self.set_open(True)

    def shift(self, by):
        if not self.track:
            return
        offsets = self.s["offsets"]
        value = 0 if by is None else round(offsets.get(self.track.key, 0) + by, 1)
        if value:
            offsets[self.track.key] = value
        else:
            offsets.pop(self.track.key, None)
        self.save_soon.start()  # holding a button changes this many times a second
        self.tray.setToolTip(f"{APP}: timing {value:+.1f} s" if value else APP)

    def recentre(self):
        self.s["pos"] = None
        save(self.s, SETTINGS)
        self.overlay.apply()

    # ----- updates -----

    def update_clicked(self):
        if self.new_version:
            self.install_update()
        else:
            self.asked = True
            self.updater.check()

    def on_checked(self, update, error):
        asked, self.asked = self.asked, False
        if update:
            known = self.new_version and self.new_version["version"] == update["version"]
            self.new_version = update
            self.update_item.setText(f"Update to version {update['version']}")
            if asked or not known:
                self.notify(f"{APP} {update['version']} is ready",
                            "Click here to update. The app will restart.", updates=True)
        elif asked:
            self.tell("Couldn't check for updates" if error else "You have the latest version")

    def install_update(self):
        if self.new_version and self.update_item.isEnabled():
            self.update_item.setEnabled(False)
            self.update_item.setText("Downloading update...")
            self.updater.download(self.new_version)

    def on_downloaded(self, path, error):
        try:
            if error:
                raise OSError(error)
            run_installer(path)
        except OSError:
            self.update_item.setEnabled(True)
            self.update_item.setText(f"Update to version {self.new_version['version']}")
            self.tell("The update didn't download. Please try again.")
            return
        QApplication.quit()  # the installer replaces the files and reopens the app

    # ----- playback -----

    def tell(self, text):
        """An answer to something the person did, wherever they can see it."""
        if self.overlay.open:
            self.say(text, 5)
        else:
            self.notify(APP, text)

    def say(self, text, seconds=5.0):
        self.notice, self.notice_until = text, time.monotonic() + seconds

    def on_update(self, track, playing, pos, age, stamp):
        if track is None:
            if self.track is not None:
                self.track, self.lines, self.retry_at = None, [], None
                self.say("Waiting for Spotify", 1e9)
                self.bar.set_state(False, set())
                self.bar.set_timing(0, False)
            return
        self.clock.update(track.key, playing, pos, age, stamp)
        if self.track is None or track.key != self.track.key:
            self.track, self.lines = track, []
            self.say(f"{track.title} \u00b7 {track.artist}" if track.artist else track.title, 1e9)
            # Give Windows a moment to report the new song's length.
            self.retry_at = time.monotonic() + 0.8
        else:
            self.track = track

    def on_lyrics(self, key, result):
        if not self.track or key != self.track.key:
            return  # the song changed while we were looking
        if result is None:
            self.say("Can't reach the lyrics service. Trying again shortly.")
            self.retry_at = time.monotonic() + 20
            return
        if result["kind"] == "synced":
            self.lines = parse_lrc(result["lrc"])
        if self.lines:
            self.notice_until = 0
        elif result["kind"] == "instrumental":
            self.say("Instrumental")
        else:
            self.say("No synced lyrics for this song")

    def show_sample(self):
        """With no lyrics on screen, the settings window needs something to act on."""
        if self.window and self.window.isVisible():
            self.overlay.set_text("This is how the lyrics look", "And this is the next line")

    def tick(self):
        now = time.monotonic()
        if self.track:
            self.bar.set_timing(self.s["offsets"].get(self.track.key, 0), bool(self.lines))
        # With no song, a locked window is invisible, so it should not grow buttons.
        self.bar.follow(self.overlay.geometry(), self.overlay.open and self.s["buttons"]
                        and (self.track is not None or not self.s["locked"]))
        if self.retry_at and now >= self.retry_at and self.track:
            self.retry_at = None
            self.finder.find(self.track)
        if now < self.notice_until:
            # "Waiting" stays out of the way once the window is locked.
            idle = self.track is None and self.s["locked"] and self.notice.startswith("Waiting")
            self.overlay.set_text("" if idle else self.notice, dim=True)
            self.show_sample()
            return
        if not self.lines:
            self.overlay.set_text("")
            self.show_sample()
            return
        pos = self.clock.position() + self.s["offsets"].get(self.track.key, 0)
        i = line_at(self.lines, pos)
        current = self.lines[i][1] if i >= 0 else ""
        after = next((w for _, w in self.lines[i + 1:] if w), "")
        self.overlay.set_text(current or "\u266a", after, dim=not self.clock.playing)


def icon():
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1b1c1e"))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 10, 10)
    p.setBrush(QColor("#ffffff"))
    p.drawRect(QRectF(12, 23, 40, 8))
    p.setBrush(QColor("#8d8f92"))
    p.drawRect(QRectF(18, 38, 28, 6))
    p.end()
    return QIcon(pix)


def selftest(report):
    """Used by the build: start everything for a moment, then write down any problem."""
    problems = []
    if sys.platform == "win32":
        # The app loads these on first use, so a build that left one out would look fine.
        import winrt.windows.foundation
        import winrt.windows.foundation.collections
        import winrt.windows.media.control
        import winrt.windows.storage.streams  # noqa: F401
    ui = App()
    ui.watcher.failed.connect(problems.append)
    ui.watcher.start()
    ui.timer.start()
    ui.open_settings()
    QTimer.singleShot(4000, QApplication.quit)
    QApplication.exec()
    Path(report).write_text(f"{VERSION} " + ("; ".join(problems) or "ok"), "utf-8")
    return 1 if problems else 0


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(icon())
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest":
        return selftest(sys.argv[2])
    DATA.mkdir(parents=True, exist_ok=True)
    guard = QLockFile(str(DATA / "running.lock"))
    guard.setStaleLockTime(0)
    if not guard.tryLock(200):
        (DATA / SHOW).touch()
        return 0  # already running, and now asked to open its window
    (DATA / SHOW).unlink(missing_ok=True)
    ui = App()
    ui.start()
    code = app.exec()
    save(ui.s, SETTINGS)
    guard.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
