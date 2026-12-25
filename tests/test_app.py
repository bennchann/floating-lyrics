import hashlib
import io

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

import floating_lyrics
import settings_window
import updater
from controls import LINGER, ControlBar
from core import Track, line_at, parse_lrc
from settings import DEFAULTS, load
from spotify import SpotifyWatcher

ALL = {"previous", "play", "pause", "stop", "next"}


@pytest.fixture(scope="session")
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ui(qt, tmp_path, monkeypatch):
    monkeypatch.setattr(floating_lyrics, "DATA", tmp_path)
    monkeypatch.setattr(floating_lyrics, "SETTINGS", tmp_path / "settings.json")
    return floating_lyrics.App()


def test_lyrics():
    lines = parse_lrc("[00:01.50]one\n[00:03.00]two")
    assert lines == [(1.5, "one"), (3.0, "two")]
    assert [line_at(lines, t) for t in (0, 2, 9)] == [-1, 0, 1]


# ----- buttons -----

def test_buttons_send_commands(qt):
    bar, sent = ControlBar(), []
    bar.command.connect(sent.append)
    bar.show()
    for playing in (False, True):
        bar.set_state(playing, ALL)
        for b in bar.buttons.values():
            QTest.mouseClick(b, Qt.LeftButton)
    assert sent == ["previous", "play", "stop", "next", "previous", "pause", "stop", "next"]


def test_unavailable_button_does_nothing(qt):
    bar, sent = ControlBar(), []
    bar.command.connect(sent.append)
    bar.show()
    bar.set_state(True, ALL - {"previous"})
    QTest.mouseClick(bar.buttons["previous"], Qt.LeftButton)
    assert sent == []


def test_buttons_follow_the_mouse(qt):
    bar, lyrics = ControlBar(), QRect(100, 100, 400, 100)
    bar.follow(lyrics, True, QPoint(5, 5))
    assert not bar.isVisible()
    bar.follow(lyrics, True, QPoint(200, 150))
    assert bar.isVisible() and bar.y() == 200
    bar.follow(lyrics, True, bar.geometry().center())
    assert bar.isVisible()
    bar._seen -= LINGER + 1
    bar.follow(lyrics, True, QPoint(5, 5))
    assert not bar.isVisible()
    bar.follow(lyrics, False, QPoint(200, 150))
    assert not bar.isVisible()


def test_buttons_stay_on_screen(qt):
    bar, area = ControlBar(), QRect(0, 0, 800, 600)
    for lyrics in (QRect(100, 495, 400, 100), QRect(-300, 200, 400, 100), QRect(0, 0, 800, 600)):
        bar.place(lyrics, area)
        assert area.contains(bar.geometry())


class Op:
    def __init__(self, value=True):
        self.value = value

    def get(self):
        return self.value


class Session:
    source_app_user_model_id = "Spotify.exe"

    def __init__(self, status=4):
        self.status, self.calls = status, []

    def get_playback_info(self):
        return type("Info", (), {"playback_status": self.status})()

    def __getattr__(self, name):
        if not name.startswith("try_"):
            raise AttributeError(name)
        return lambda *a: self.calls.append((name, *a)) or Op()


@pytest.mark.parametrize("command, status, calls", [
    ("previous", 4, [("try_skip_previous_async",)]),
    ("next", 4, [("try_skip_next_async",)]),
    ("play", 5, [("try_play_async",)]),
    ("pause", 4, [("try_pause_async",)]),
    ("stop", 4, [("try_pause_async",), ("try_change_playback_position_async", 0)]),
    ("stop", 5, [("try_change_playback_position_async", 0)]),
])
def test_commands_reach_spotify(command, status, calls):
    session = Session(status)
    assert SpotifyWatcher._act(session, command)
    assert session.calls == calls


def test_no_spotify():
    assert not SpotifyWatcher._act(None, "play")


def test_app_wiring(ui):
    ui.on_update(Track("Song", "Artist"), True, 1.0, 0.0, 1)
    ui.watcher.controls.emit(ALL)
    assert ui.bar.buttons["play"].shape == "pause"
    ui.bar.buttons["play"].click()
    assert ui.watcher._commands.get_nowait() == "pause"
    ui.tick()


# ----- settings -----

def test_settings_window_changes_everything(ui):
    ui.open_settings()
    c = ui.window.controls
    c["font"].currentFontChanged.emit(QFont("Some Font"))
    for name in ("size", "outline", "next_size", "transparency", "corners", "width"):
        c[name].setValue(c[name].maximum())
        assert ui.s[name] == c[name].maximum()
    for name in ("bold", "italic", "next", "buttons", "panel", "locked"):
        before = ui.s[name]
        c[name].click()
        assert ui.s[name] != before
    c["align"].setCurrentIndex(2)
    ui.window.changed.emit("color", "#ff0000")
    assert (ui.s["font"], ui.s["align"], ui.s["color"]) == ("Some Font", "right", "#ff0000")
    assert c["color"].text() == "#ff0000" and ui.lock.isChecked()
    assert set(c) == set(DEFAULTS) - {"pos", "offsets", "told"}  # nothing was forgotten


def test_settings_change_what_is_drawn(ui):
    ui.overlay.set_text("Lyrics", "Next")
    seen = [ui.overlay.grab().toImage()]
    for name, value in (("size", 50), ("bold", False), ("align", "left"), ("color", "#ff0000"),
                        ("outline_color", "#00ff00"), ("outline", 0), ("next_size", 90),
                        ("next_color", "#0000ff"), ("next", False), ("bg_color", "#ffff00"),
                        ("transparency", 60), ("corners", 30), ("width", 60)):
        ui.change(name, value)
        image = ui.overlay.grab().toImage()
        assert image != seen[-1], name
        seen.append(image)
    ui.reset_look()
    assert ui.overlay.grab().toImage() == seen[0]


def test_reset_keeps_timing_and_place(ui):
    ui.s.update(pos=[5, 6], offsets={"a": 1.0}, color="#123456")
    ui.overlay.apply()
    ui.reset_look()
    assert (ui.s["pos"], ui.s["offsets"], ui.s["color"]) == ([5, 6], {"a": 1.0}, "#ffffff")


def test_cancelling_a_colour_puts_it_back(ui, monkeypatch):
    def cancel(picker):
        picker.setCurrentColor(QColor("#ff0000"))
        assert ui.s["color"] == "#ff0000"  # shown while choosing
        return 0
    monkeypatch.setattr(settings_window.QColorDialog, "exec", cancel)
    ui.open_settings()
    ui.window.controls["color"].click()
    assert ui.s["color"] == "#ffffff"


def test_old_and_damaged_settings(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"size": "Large", "transparency": 45, "offsets": {"a": 0.5}}')
    s = load(path)
    assert (s["size"], s["transparency"], s["offsets"]) == (40, 45, {"a": 0.5})
    path.write_text('{"size": 900, "color": "red", "align": 3, "bold": "x", "pos": [1], "zz": 1}')
    assert load(path) == {**DEFAULTS, "size": 90}
    path.write_text("[]")
    assert load(path) == DEFAULTS


# ----- closing to the tray -----

def test_close_and_open_again(ui, monkeypatch):
    told = []
    monkeypatch.setattr(ui.tray, "showMessage", lambda *a: told.append(a))
    ui.bar.window_buttons["close"].click()
    assert not ui.overlay.isVisible() and len(told) == 1
    ui.change("size", 40)
    ui.recentre()
    ui.tick()
    assert not ui.overlay.isVisible()  # nothing brings it back by accident
    ui.tray.activated.emit(QSystemTrayIcon.Trigger)
    assert ui.overlay.isVisible() and not ui.s["locked"]
    ui.tray.activated.emit(QSystemTrayIcon.Trigger)
    assert ui.s["locked"]
    ui.toggle.trigger()
    assert not ui.overlay.isVisible() and len(told) == 1  # said only once
    ui.toggle.trigger()
    assert ui.overlay.isVisible()


def test_starting_again_opens_the_window(ui):
    ui.set_open(False)
    ui.answer_second_start()
    assert not ui.overlay.isVisible()
    (floating_lyrics.DATA / floating_lyrics.SHOW).touch()
    ui.answer_second_start()
    assert ui.overlay.isVisible() and not (floating_lyrics.DATA / floating_lyrics.SHOW).exists()


def test_only_update_notifications_install(ui, monkeypatch):
    ran = []
    monkeypatch.setattr(ui, "install_update", lambda: ran.append(1))
    ui.close_lyrics()
    ui.tray.messageClicked.emit()
    assert not ran and ui.overlay.isVisible()
    ui.on_checked({"version": "9.0.0", "url": "", "sha256": ""}, "")
    ui.tray.messageClicked.emit()
    assert ran


# ----- timing -----

def test_timing_buttons(ui):
    song = Track("Song", "Artist")
    ui.on_update(song, True, 1.0, 0.0, 1)
    ui.tick()
    assert not ui.bar.timing["sooner"].isEnabled()  # no lyrics to move yet
    ui.on_lyrics(song.key, {"kind": "synced", "lrc": "[00:01.00]one\n[00:01.30]two"})
    ui.tick()
    assert ui.overlay.current == "one"
    for _ in range(3):
        ui.bar.timing["sooner"].click()
    ui.tick()
    assert ui.s["offsets"] == {song.key: 0.3}
    assert ui.bar.value.text() == "+0.3 s" and ui.overlay.current == "two"
    ui.bar.timing["later"].click()
    assert ui.s["offsets"] == {song.key: 0.2}
    ui.bar.value.click()
    ui.tick()
    assert ui.s["offsets"] == {} and ui.bar.value.text() == "0.0 s"


def test_holding_a_timing_button_repeats(qt):
    bar, moved = ControlBar(), []
    bar.shift.connect(moved.append)
    bar.set_timing(0, True)
    bar.show()
    QTest.mousePress(bar.timing["later"], Qt.LeftButton)
    QTest.qWait(750)
    QTest.mouseRelease(bar.timing["later"], Qt.LeftButton)
    assert len(moved) >= 3 and set(moved) == {-0.1}


def test_timing_is_per_song(ui):
    first, second = Track("One", "Artist"), Track("Two", "Artist")
    ui.on_update(first, True, 1.0, 0.0, 1)
    ui.shift(0.1)
    ui.tick()
    assert ui.bar.value.text() == "+0.1 s"
    ui.on_update(second, True, 0.0, 0.0, 2)
    ui.tick()
    assert ui.bar.value.text() == "0.0 s"


# ----- updates -----

def release(tag="v9.0.0", **changes):
    asset = {"name": updater.SETUP, "digest": "sha256:AB",
             "browser_download_url": updater.DOWNLOADS + f"{tag}/{updater.SETUP}", **changes}
    return {"tag_name": tag, "assets": [asset]}


def test_which_release_is_an_update():
    assert updater.newer(release(), "1.2.0")["version"] == "9.0.0"
    assert updater.newer(release("v1.10.0"), "1.9.0")
    assert not updater.newer(release("v1.2.0"), "1.2.0")
    assert not updater.newer(release("v1.1.0"), "1.2.0")
    assert not updater.newer(release(digest=None), "1.2.0")
    assert not updater.newer(release(browser_download_url="https://example.com/x.exe"), "1.2.0")


def test_download_is_verified(tmp_path):
    good = {"url": "", "sha256": hashlib.sha256(b"setup").hexdigest()}
    path = updater.download(good, tmp_path, lambda _: io.BytesIO(b"setup"))
    assert path.read_bytes() == b"setup"
    with pytest.raises(ValueError):
        updater.download(good, tmp_path, lambda _: io.BytesIO(b"tampered"))
    assert not path.exists()


def test_update_flow(ui, monkeypatch):
    ui.update_item.setVisible(True)  # as in the installed app
    ran, quits = [], []
    monkeypatch.setattr(ui.updater, "download", ran.append)
    monkeypatch.setattr(floating_lyrics, "run_installer", ran.append)
    monkeypatch.setattr(floating_lyrics.QApplication, "quit", lambda: quits.append(1))
    update = {"version": "9.0.0", "url": "", "sha256": ""}
    ui.on_checked(update, "")
    assert "9.0.0" in ui.update_item.text()
    ui.install_update()
    ui.install_update()  # a second click while downloading is ignored
    assert ran == [update]
    ui.on_downloaded(None, "offline")
    assert ui.update_item.isEnabled() and not quits
    ui.on_downloaded("setup.exe", "")
    assert ran[-1] == "setup.exe" and quits
