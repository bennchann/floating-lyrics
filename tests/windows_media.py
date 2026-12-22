"""Windows only: the buttons against the real media controls, with a stand-in player."""
import os
import sys
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication
from winrt.runtime import ApartmentType, init_apartment
from winrt.windows.media import (MediaPlaybackStatus, MediaPlaybackType,
                                 SystemMediaTransportControlsButton as Key)
from winrt.windows.media.playback import MediaPlayer

from spotify import SpotifyWatcher

init_apartment(ApartmentType.MULTI_THREADED)
player = MediaPlayer()
player.command_manager.is_enabled = False
media = player.system_media_transport_controls
media.is_enabled = media.is_play_enabled = media.is_pause_enabled = True
media.is_next_enabled = media.is_previous_enabled = True
shown = media.display_updater
shown.type = MediaPlaybackType.MUSIC
shown.music_properties.title, shown.music_properties.artist = "Test song", "Test artist"
shown.update()
media.playback_status = MediaPlaybackStatus.PLAYING

pressed, songs, can = [], [], []


def on_press(_, args):
    pressed.append(args.button)
    if args.button == Key.PAUSE:
        media.playback_status = MediaPlaybackStatus.PAUSED
    if args.button == Key.PLAY:
        media.playback_status = MediaPlaybackStatus.PLAYING


media.add_button_pressed(on_press)
app = QCoreApplication([])
watcher = SpotifyWatcher(app="python")
watcher.update.connect(lambda track, playing, *_: songs.append((track, playing)))
watcher.controls.connect(can.append)
watcher.failed.connect(lambda why: sys.exit(f"FAILED: {why}"))
watcher.start()


def wait(what, ready):
    end = time.monotonic() + 15
    while not ready():
        assert time.monotonic() < end, f"{what}: {songs[-1:]} {can[-1:]} {pressed}"
        app.processEvents()
        time.sleep(0.05)
    print("ok:", what, flush=True)  # the script ends without a normal exit


wait("song is read", lambda: songs and songs[-1][0] and songs[-1][0].title == "Test song")
wait("playing", lambda: songs[-1][1])
wait("buttons are available",
     lambda: can and can[-1] == {"previous", "play", "pause", "stop", "next"})
for name, key in (("next", Key.NEXT), ("previous", Key.PREVIOUS), ("pause", Key.PAUSE),
                  ("play", Key.PLAY), ("stop", Key.PAUSE)):
    pressed.clear()
    watcher.send(name)
    wait(name, lambda: key in pressed)
os._exit(0)
