# Floating Lyrics

Synced lyrics for the Spotify desktop app, floating on top of your Windows desktop.

**[Download the installer](https://github.com/bennchann/floating-lyrics/releases/latest/download/FloatingLyrics-Setup.exe)** (Windows 10 or 11, 64-bit). It isn't signed, so Windows may show "Windows protected your PC". Click **More info**, then **Run anyway**.

- Point at the lyrics for previous, play/pause, stop and next buttons.
- Lyrics early or late? The − and + buttons beside them move the timing by 0.1 seconds. Hold to keep going, and click the number to reset. It is saved for each song.
- The last two buttons open the settings (font, colours, outline, background, width and more) and close the lyrics window. The app stays in the tray: click its icon to open the lyrics again.
- Left-click the tray icon to lock the lyrics, so clicks pass through them. The buttons still work.
- Right-click the tray icon for the settings, lock and updates.
- The app checks for new versions and installs them when you click the notification.

It reads and controls Spotify through Windows' own media controls, so it needs no Spotify login. Lyrics come from [LRCLIB](https://lrclib.net).

## Releasing

Raise the number in `version.py` and merge to `main`. GitHub Actions builds the installer, tests it on Windows and publishes the release.
