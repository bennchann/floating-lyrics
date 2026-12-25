"""What can be changed, and how it is kept between runs."""
import json
import re

DEFAULTS = {
    # text
    "font": "", "bold": True, "italic": False, "size": 30, "align": "center",
    "color": "#ffffff", "outline_color": "#000000", "outline": 13,
    "next": True, "next_size": 62, "next_color": "#d6d6d2",
    # background
    "bg_color": "#101112", "transparency": 20, "corners": 6, "panel": False,
    # window
    "width": 100, "locked": False, "buttons": True, "pos": None,
    "told": False,  # that closing the lyrics leaves the app running
    "offsets": {},
}
LIMITS = {"size": (14, 90), "outline": (0, 25), "next_size": (40, 100),
          "transparency": (0, 100), "corners": (0, 40), "width": (50, 200)}
ALIGN = ("left", "center", "right")
KEEP = ("pos", "locked", "offsets", "told")  # not part of the look, so a reset leaves them
OLD_SIZES = {"Small": 22, "Medium": 30, "Large": 40, "Extra large": 54}  # version 1


def _valid(name, value):
    if name in LIMITS:
        return type(value) is int
    if name == "align":
        return value in ALIGN
    if name.endswith("color"):
        return isinstance(value, str) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))
    if name == "pos":
        return value is None or (isinstance(value, list) and len(value) == 2
                                 and all(type(v) is int for v in value))
    return isinstance(value, type(DEFAULTS[name]))


def load(path):
    """The saved settings, with the default for anything missing or damaged."""
    try:
        saved = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    if isinstance(saved.get("size"), str):
        saved["size"] = OLD_SIZES.get(saved["size"])
    s = dict(DEFAULTS, offsets={})
    s.update({k: v for k, v in saved.items() if k in DEFAULTS and _valid(k, v)})
    for name, (low, high) in LIMITS.items():
        s[name] = min(high, max(low, s[name]))
    return s


def save(settings, path):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, ensure_ascii=False, indent=1), "utf-8")
    except OSError:
        pass
