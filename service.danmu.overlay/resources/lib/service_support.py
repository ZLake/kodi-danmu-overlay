"""Kodi-independent helpers for the production service."""
from dataclasses import dataclass
import re
import threading

from resolver import Media, norm
from schedule import Layout
from controller import Style
from skin_fonts import EMOJI_ALIASES

FONTS = {"small": ("font13", .028), "medium": ("Medium", .035),
         "large": ("Large", .045)}
GENERIC = re.compile(r"^(?:stream|video|master|index|playback|default)(?:\.[a-z0-9]+)?$", re.I)


def safe_filename(value):
    """Only an absolute, genuinely local filesystem basename.

    Remote/special/plugin/UNC paths may carry credentials anywhere in their
    path. Do not decode or mine them, even if they resemble a movie filename.
    """
    if not isinstance(value, str) or not value or "|" in value:
        return ""
    if "://" in value or value.startswith(("//", "\\")):
        return ""
    local = value.startswith("/") or bool(re.match(r"^[A-Za-z]:[\\/]", value))
    if not local or "?" in value or "#" in value:
        return ""
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    if GENERIC.fullmatch(name) or re.fullmatch(r"[a-f0-9-]{16,}(?:\.[a-z0-9]+)?", name, re.I):
        return ""
    return name[:300]


def safe_metadata(value):
    """Reject URL/absolute-path-looking labels from a streaming provider."""
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if "://" in value or value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", value):
        return ""
    return value[:400]

def media_from_item(item):
    """Never guess an episode or treat unknown streams as movies."""
    if not isinstance(item, dict):
        return None
    if item.get("type") == "episode":
        media = Media.from_info({"tvshow": safe_metadata(item.get("showtitle")),
                                 "title": safe_metadata(item.get("title") or item.get("label")),
                                 "originaltitle": safe_metadata(item.get("originaltitle")),
                                 "season": item.get("season"), "episode": item.get("episode"),
                                 "filename": safe_filename(item.get("file")), "item_id": item.get("id")})
        return media if media.show and media.season >= 1 and media.episode >= 1 else None
    if item.get("type") == "movie":
        media = Media.from_info({"title": safe_metadata(item.get("title") or item.get("label")),
                                 "originaltitle": safe_metadata(item.get("originaltitle")),
                                 "filename": safe_filename(item.get("file")),
                                 "year": item.get("year"), "item_id": item.get("id")})
        return media if media.title or media.originaltitle else None
    return None


def _episode(media):
    return media.episode > 0


def _item_id(media):
    return media.item_id if type(media.item_id) is int and media.item_id > 0 else None


def _movie_titles(media):
    return {norm(value) for value in (media.title, media.originaltitle)} - {""}


def stable_media_equal(left, right, require_id=False):
    """Positive evidence that two observations identify the same media.

    Titles of individual episodes and filenames are deliberately excluded.
    An ID shared across inconsistent season/episode/year data is not evidence.
    """
    if left is None or right is None or _episode(left) != _episode(right):
        return False
    a,b=_item_id(left),_item_id(right)
    if a and b and a!=b:
        return False
    if require_id and (not a or a!=b):
        return False
    if _episode(left):
        if (left.season,left.episode)!=(right.season,right.episode):
            return False
        # A reused/stale ID must never override contradictory series metadata.
        return bool(norm(left.show) and norm(left.show)==norm(right.show))
    if left.year>=1800 and right.year>=1800 and left.year!=right.year:
        return False
    return bool(_movie_titles(left)&_movie_titles(right))


def may_be_previous(candidate, previous):
    """Conservative old-item guard: overlapping IDs OR semantic identity.

    A shared ID with inconsistent metadata is ambiguous, not a confirmed new
    item. Even with different IDs, identical episode coordinates could be
    duplicate library representations; do not treat that as a safe switch.
    """
    if candidate is None or previous is None or _episode(candidate)!=_episode(previous):
        return False
    a,b=_item_id(candidate),_item_id(previous)
    if a and a==b:
        return True
    if _episode(candidate):
        return ((candidate.season,candidate.episode)==(previous.season,previous.episode)
                and bool(norm(candidate.show)) and norm(candidate.show)==norm(previous.show))
    if candidate.year>=1800 and previous.year>=1800 and candidate.year!=previous.year:
        return False
    return bool(_movie_titles(candidate)&_movie_titles(previous))


def candidate_eligible(candidate,previous,handoff=None,recovery=None):
    if candidate is None:
        return False
    return (not may_be_previous(candidate,previous)
            or (handoff is not None and stable_media_equal(candidate,handoff,require_id=True))
            or (recovery is not None and stable_media_equal(candidate,recovery)))


def plugin_path(path):
    """Classify only the scheme; never parse, store or log credentials."""
    return isinstance(path,str) and path.lower().startswith("plugin://")


def int_setting(value, default, choices):
    try:
        parsed = int(value)
        return parsed if parsed in choices else default
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    enabled: bool
    url: str
    font_size: str
    opacity: int
    area: int
    density: int
    speed: int
    offset: int
    allow_hostname: bool = False

    @classmethod
    def read(cls, get):
        size = get("font_size")
        return cls(get("enabled").lower() == "true", get("api_url").strip(),
                   size if size in FONTS else "small",
                   int_setting(get("opacity"), 80, (30, 40, 50, 60, 70, 80, 90, 100)),
                   int_setting(get("area"), 33, (25, 33, 40, 50)),
                   int_setting(get("density"), 8, (4, 6, 8, 10, 12)),
                   int_setting(get("speed"), 8, (6, 8, 10, 12)),
                   int_setting(get("offset"), 0, (-30, -15, -10, -5, -3, -2, -1, 0, 1, 2, 3, 5, 10, 15, 30)),
                   get("allow_hostname").lower() == "true")

    def layout_style(self, width, height, font_profile=None):
        font, fraction = (font_profile or FONTS).get(self.font_size, FONTS[self.font_size])
        em = max(20, min(int(height*fraction), int(height*self.area/100/1.65)))
        row_height = int(em*1.65)
        rows = int(height*self.area/100)//row_height
        top = 1 if rows >= 2 else 0
        layout = Layout(width, height, em, row_height, area=self.area/100,
                        max_rows=6, top_rows=top, max_per_second=self.density,
                        scroll_seconds=self.speed, offset=self.offset, max_active=24,
                        emoji_font=font in EMOJI_ALIASES.values())
        return layout, Style(font, round(255*self.opacity/100), 24)


@dataclass(frozen=True)
class PlaybackSignals:
    opening: bool
    started: bool
    ended: bool
    reset: bool
    settings: bool
    epoch: int
    last_event: str


class Signals:
    """Coalesced, ordered lifecycle invalidation counter; no Kodi I/O here."""
    def __init__(self):
        self._lock = threading.Lock()
        self._opening = self._started = self._ended = False
        self._reset = self._settings = False
        self._epoch = 0
        self._last_event = ""

    def mark(self, event):
        with self._lock:
            if event in ("opening","started","ended"):
                self._epoch += 1
                self._last_event=event
                if event=="opening":
                    self._opening=True
                elif event=="started":
                    self._started=True
                else:
                    self._ended=True
            elif event == "reset":
                self._reset = True
            elif event == "settings":
                self._settings = True

    def epoch(self):
        with self._lock:
            return self._epoch

    def take(self):
        with self._lock:
            values=PlaybackSignals(self._opening,self._started,self._ended,
                                   self._reset,self._settings,self._epoch,self._last_event)
            self._opening=self._started=self._ended=False
            self._reset=self._settings=False
            self._last_event=""
            return values

# Keep the independent video overlay alive behind ordinary non-modal OSDs.
VIDEO_WINDOW = 12005
VIDEO_DIALOGS = frozenset((0, -1, 9999, VIDEO_WINDOW, 12901, 10115, 10104, 10114, 10142))
QUICK_PROPERTY = "danmu.overlay.quick"
SETTINGS_MESSAGE = "danmu.settings.changed"


def overlay_visible(window_id, dialog_id, own_quick=False):
    return window_id == VIDEO_WINDOW and (
        dialog_id in VIDEO_DIALOGS or (13000 <= dialog_id <= 13099 and own_quick))


QUICK_FIELDS = (
    ("enabled", 32404, ("false", "true"), (32405, 32406)),
    ("opacity", 32012, tuple(str(i) for i in range(30, 101, 10)),
     tuple(str(i) + "%" for i in range(30, 101, 10))),
    ("font_size", 32011, ("small", "medium", "large"), (32101, 32102, 32103)),
    ("density", 32407, ("4", "6", "8", "10", "12"), (32260, 32261, 32262, 32263, 32264)),
    ("area", 32013, ("25", "33", "40", "50"), ("25%", "33%", "40%", "50%")),
    ("speed", 32408, ("6", "8", "10", "12"), (32290, 32291, 32292, 32293)),
)


def quick_value(get, field, delta=0, cycle=False, localize=str):
    key, caption, values, labels = field
    parsed = Settings.read(get)
    v = str(getattr(parsed, key)).lower()
    index = values.index(v)
    if cycle:
        index = (index + delta) % len(values)
    else:
        index = max(0, min(len(values)-1, index+delta))
    label = labels[index]
    return values[index], localize(caption) + "     " + (localize(label) if isinstance(label,int) else label)

STATUS_PROPERTY = "danmu.overlay.status"
STATUS_LABELS = {
    "idle": 32420, "disabled": 32421, "no_endpoint": 32422,
    "configuration_error": 32423, "waiting_metadata": 32424,
    "loading": 32425, "active": 32426, "unmatched": 32427,
    "empty": 32428, "filtered": 32429, "error": 32430, "failed": 32431,
    "ready": 32425, "restarting": 32424, "offline": 32432,
}
