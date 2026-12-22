"""Reads and controls what Spotify is playing through Windows' own media controls (no Spotify login)."""
import queue
import threading
import time
from datetime import datetime, timezone

from PySide6.QtCore import QObject, Signal

from core import Track

PLAYING = 4  # GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING


class SpotifyWatcher(QObject):
    # Track or None, playing, position, age of that position, report id
    update = Signal(object, bool, float, float, object)
    controls = Signal(object)  # names of the actions Spotify accepts now
    failed = Signal(str)
    refused = Signal(str)  # an action that did not work

    def __init__(self, app="spotify"):
        super().__init__()
        self._app = app
        self._commands = queue.SimpleQueue()

    def send(self, command):
        """previous, play, pause, stop or next. Returns at once."""
        self._commands.put(command)

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            from winrt.runtime import ApartmentType, init_apartment
            from winrt.windows.media.control import (
                GlobalSystemMediaTransportControlsSessionManager as Manager,
            )
            init_apartment(ApartmentType.MULTI_THREADED)
            manager = Manager.request_async().get()
        except Exception as e:
            self.failed.emit(f"{type(e).__name__}: {e}")
            return
        while True:
            try:
                self._poll(manager)
            except Exception:
                pass  # Spotify closing mid-read; the next poll sorts it out
            try:
                command = self._commands.get(timeout=0.3)
            except queue.Empty:
                continue
            try:
                done = self._act(self._session(manager), command)
            except Exception:
                done = False
            if not done:
                self.refused.emit(command)
            time.sleep(0.1)  # let Spotify react before the next read

    def _session(self, manager):
        return next((s for s in manager.get_sessions()
                     if self._app in (s.source_app_user_model_id or "").lower()), None)

    @staticmethod
    def _act(session, command):
        if session is None:
            return False
        if command == "previous":
            return session.try_skip_previous_async().get()
        if command == "next":
            return session.try_skip_next_async().get()
        if command == "play":
            return session.try_play_async().get()
        # Players rarely offer a real stop, so stop is a pause and a return to the start.
        playing = int(session.get_playback_info().playback_status) == PLAYING
        done = session.try_pause_async().get() if playing else True
        if command == "stop" and done:
            session.try_change_playback_position_async(0).get()
        return done

    def _poll(self, manager):
        session = self._session(manager)
        info = session.try_get_media_properties_async().get() if session else None
        if not info or not info.title:
            self.update.emit(None, False, 0.0, 0.0, None)
            return
        line = session.get_timeline_properties()
        playback = session.get_playback_info()
        playing = int(playback.playback_status) == PLAYING
        can = playback.controls
        self.controls.emit({name for name, on in (
            ("previous", can.is_previous_enabled), ("next", can.is_next_enabled),
            ("play", can.is_play_enabled or can.is_play_pause_toggle_enabled),
            ("pause", can.is_pause_enabled or can.is_play_pause_toggle_enabled),
            ("stop", can.is_pause_enabled or not playing)) if on})
        pos = line.position.total_seconds()
        when = line.last_updated_time
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - when).total_seconds()
        track = Track(info.title, info.artist or "", info.album_title or "",
                      line.end_time.total_seconds())
        self.update.emit(track, playing, pos, age, (pos, when.timestamp()))
