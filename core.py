"""Song matching, lyric parsing and the playback clock. No Windows or UI code here."""
import bisect
import hashlib
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

API = "https://lrclib.net/api/"
USER_AGENT = "FloatingLyrics (personal desktop overlay)"


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    album: str = ""
    duration: float = 0.0  # seconds, 0 if unknown

    @property
    def key(self):
        # Duration is left out because Spotify can report it a moment late.
        return f"{self.title}\n{self.artist}\n{self.album}"


# ---------- lyrics ----------

_STAMP = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")
_OFFSET = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.I)


def parse_lrc(text):
    """LRC text -> sorted [(seconds, line)]. Blank lines are kept: they mark gaps."""
    m = _OFFSET.search(text)
    shift = int(m.group(1)) / 1000 if m else 0.0
    out = []
    for raw in text.splitlines():
        stamps = _STAMP.findall(raw)
        if not stamps:
            continue
        words = re.sub(r"<\d+:\d+(?:\.\d+)?>", "", _STAMP.sub("", raw)).strip()
        for mins, secs in stamps:
            t = int(mins) * 60 + float(secs.replace(":", "."))
            out.append((max(0.0, t - shift), words))
    out.sort(key=lambda x: x[0])
    return out


def line_at(lines, pos):
    """Index of the line being sung at pos, or -1 before the first one."""
    return bisect.bisect_right([t for t, _ in lines], pos) - 1


# ---------- lookup ----------

def clean_title(title):
    """Drop suffixes Spotify adds, such as '- Remastered 2011' or '(feat. X)'."""
    words = r"(?:feat|ft|with|remaster|remastered|mono|stereo|version|edit|bonus|from)"
    t = re.sub(rf"\s*[\(\[][^\)\]]*\b{words}\b[^\)\]]*[\)\]]", "", title, flags=re.I)
    t = re.sub(rf"\s+-\s+[^-]*\b{words}\b.*$", "", t, flags=re.I)
    return t.strip() or title


def _norm(s):
    s = unicodedata.normalize("NFKD", s).casefold()
    return "".join(c for c in s if c.isalnum())


def _first_artist(artist):
    return re.split(r"\s*[,;]\s*", artist)[0].strip() or artist


def _get(path, **params):
    url = API + path + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def pick(results, track):
    """Best search result: right artist, right title, close in length, synced first."""
    title = _norm(clean_title(track.title))
    artist = _norm(_first_artist(track.artist))
    good = []
    for r in results or []:
        rt, ra = _norm(clean_title(r.get("trackName") or "")), _norm(r.get("artistName") or "")
        if rt != title or not ra or not (artist in ra or ra in artist):
            continue
        gap = abs((r.get("duration") or 0) - track.duration) if track.duration else 0
        if gap > 4:
            continue  # a different recording would drift out of time
        good.append((not r.get("syncedLyrics"), gap, r))
    return min(good, key=lambda g: g[:2])[2] if good else None


def lookup(track, get=_get):
    """-> {'kind': 'synced'|'plain'|'instrumental'|'none', 'lrc': str}. Raises if offline."""
    artist = _first_artist(track.artist)
    hit = get("get", track_name=track.title, artist_name=track.artist,
              album_name=track.album, duration=round(track.duration))
    if not (hit and (hit.get("syncedLyrics") or hit.get("instrumental"))):
        found = get("search", track_name=clean_title(track.title), artist_name=artist)
        better = pick(found, track)
        if better and (not hit or better.get("syncedLyrics")):
            hit = better
    if not hit:
        return {"kind": "none", "lrc": ""}
    if hit.get("syncedLyrics"):
        return {"kind": "synced", "lrc": hit["syncedLyrics"]}
    if hit.get("instrumental"):
        return {"kind": "instrumental", "lrc": ""}
    return {"kind": "plain" if hit.get("plainLyrics") else "none", "lrc": ""}


def cached_lookup(track, folder: Path):
    """Only synced hits are kept, so songs without lyrics get retried another day."""
    name = hashlib.sha1(f"{track.key}\n{round(track.duration)}".encode()).hexdigest()
    path = folder / f"{name}.json"
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        pass
    result = lookup(track)
    if result["kind"] == "synced":
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result), "utf-8")
        except OSError:
            pass
    return result


# ---------- playback clock ----------

class Clock:
    """Runs between the occasional position reports that Spotify gives Windows.

    A report is (position, age): where playback was, and how many seconds ago.
    """

    def __init__(self, now=time.monotonic):
        self._now = now
        self._pos = 0.0
        self._at = now()
        self._stamp = None
        self._key = None
        self.playing = False

    def position(self):
        return self._pos + (self._now() - self._at if self.playing else 0.0)

    def _anchor(self, pos):
        self._pos, self._at = max(0.0, pos), self._now()

    def update(self, key, playing, pos, age, stamp):
        """stamp identifies the report, so the same one is never applied twice."""
        first, changed = self._key is None, key != self._key
        fresh = stamp != self._stamp
        if not 0 <= age < 24 * 3600:
            age = 0.0  # Windows gives a 1601 date when the player sent no time
        if changed:
            self._key = key
            # Just after a skip, Windows may still hold the old song's position.
            stale = not first and (not fresh or (pos > 5 and age > 1.5))
            self._anchor(0.0 if stale else pos + (age if playing else 0.0))
        elif fresh:
            self._anchor(pos + (age if playing else 0.0))
        elif playing != self.playing:
            self._anchor(self.position())  # freeze or resume where we are
        self._stamp, self.playing = stamp, playing
