"""Pure Python bounded event scheduler. No Kodi APIs or network in this module.

Scroll comments move at one constant pixel velocity, regardless of text width.
This prevents overtaking by construction. Static comments occupy separate
lanes. Width estimation is intentionally conservative; verify skin font
metrics on the actual device before tuning it.
"""
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from heapq import heapify, heapreplace, heappush, heappop
from math import isfinite
from typing import NamedTuple
import unicodedata
from emote_tags import normalize_emote_tags

SCROLL = 1
BOTTOM = 4
TOP = 5
MAX_TEXT = 80
MAX_RAW_EVENTS = 40000
MAX_DURATION = 6 * 3600


class Comment(NamedTuple):
    t: float
    mode: int
    color: int
    text: str


class Placement(NamedTuple):
    t: float
    end: float
    mode: int
    text: str
    color: int
    y: int
    width: int
    x0: int
    x1: int

    def x_at(self, now):
        frac = max(0.0, min(1.0, (now - self.t) / (self.end - self.t)))
        return round(self.x0 + frac * (self.x1 - self.x0))


def normalize(raw):
    """Validate malformed input, escape Kodi text markup, bound work."""
    out = []
    for idx, row in enumerate(raw):
        if idx >= MAX_RAW_EVENTS:
            break
        if not isinstance(row, dict):
            continue
        try:
            p = str(row.get("p") or "").split(",", 3)
            ts = float(p[0])
            mode = int(float(p[1])) if len(p) > 1 else SCROLL
            color = int(float(p[2].split("[", 1)[0])) if len(p) > 2 else 0xffffff
            if not isfinite(ts) or ts < 0 or ts > MAX_DURATION:
                continue
        except (TypeError, ValueError, OverflowError, IndexError):
            continue
        if mode not in (SCROLL, TOP, BOTTOM):
            continue
        text = row.get("m")
        if not isinstance(text, str):
            continue
        text = "".join(" " if unicodedata.category(ch)[0] == "C" else ch
                       for ch in text[:MAX_TEXT]).strip()
        text = text.replace("[", "［").replace("]", "］")
        if not text:
            continue
        out.append(Comment(ts, mode, color if 0 < color <= 0xffffff else 0xffffff, text))
    out.sort(key=lambda c: c.t)
    return out


def estimated_width(text, em, emoji_font=False):
    # Latin uppercase/W etc. may approach 1em; use a conservative bound.
    # Even combining marks are counted to avoid underestimating fallback glyphs.
    width = 0.0
    for ch in text:
        # The optional face has emoji with up to 1.27em advance. Include
        # supplementary characters and verified BMP symbol ranges, including
        # combining enclosing keycap. Default layout is unchanged.
        if emoji_font:
            code = ord(ch)
            # Verified full-face advances for two wide punctuation glyphs.
            # The standard budget otherwise covers every encoded glyph.
            if code == 0x2E3A or code == 0x2E3B:
                width += em * (1.75 if code == 0x2E3A else 2.50)
                continue
            if (code > 0xffff or 0x2300 <= code <= 0x27ff or 0x2b00 <= code <= 0x2bff
                    or code in (0x20e3,0x2139,0x21a9,0x21aa)):
                width += em * 1.40
                continue
        width += em * (0.8 if ch.isascii() and ch.islower() else 1.15)
    return max(em, round(width) + 8)


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    em: int
    row_height: int
    area: float = 0.32
    scroll_seconds: float = 9.0  # time to cross screen, independent of label width
    static_seconds: float = 4.0
    gap: int = 20
    max_rows: int = 10
    top_rows: int = 1
    bottom_rows: int = 0  # default never draws over the dialogue subtitle region
    max_per_second: int = 12
    max_active: int = 24
    offset: float = 0.0
    emoji_font: bool = False

    def __post_init__(self):
        if not (64 <= self.width <= 8192 and 64 <= self.height <= 8192
                and 1 <= self.em <= 256 and self.em <= self.row_height <= self.height
                and 0.10 <= self.area <= 0.65
                and 3 <= self.scroll_seconds <= 30 and 1 <= self.static_seconds <= 15
                and 0 <= self.gap <= 256 and 1 <= self.max_rows <= 30
                and 0 <= self.top_rows <= 5 and 0 <= self.bottom_rows <= 5
                and 1 <= self.max_per_second <= 50 and 4 <= self.max_active <= 48
                and -60 <= self.offset <= 60):
            raise ValueError("invalid layout")
        if self.rows <= self.top_rows + self.bottom_rows:
            raise ValueError("not enough scroll lanes")

    @property
    def rows(self):
        return min(self.max_rows, max(1, int(self.height*self.area)//self.row_height))

    @property
    def velocity(self):
        return self.width / self.scroll_seconds


class Timeline:
    def __init__(self, placements, stats):
        self.events = tuple(placements)
        self.starts = tuple(p.t for p in placements)
        self.max_duration = max((p.end-p.t for p in placements), default=0.0)
        self.stats = dict(stats)

    def visible(self, now):
        lo = bisect_left(self.starts, now - self.max_duration)
        hi = bisect_right(self.starts, now)
        return [p for p in self.events[lo:hi] if p.end > now]

    def next_index(self, now):
        return bisect_right(self.starts, now)


def compile_timeline(comments, cfg):
    """Precompute once off the render path, O(n log lanes), bounded density."""
    # Each bank tracks earliest time a new comment can enter a lane.
    lanes = {
        TOP: [(0.0, i) for i in range(cfg.top_rows)],
        SCROLL: [(0.0, i) for i in range(cfg.top_rows, cfg.rows-cfg.bottom_rows)],
        BOTTOM: [(0.0, i) for i in range(cfg.rows-cfg.bottom_rows, cfg.rows)],
    }
    for q in lanes.values():
        heapify(q)
    out = []
    stats = Counter()
    active_ends = []
    second = -1
    sent = 0
    for c in comments:
        t = c.t + cfg.offset
        if t < 0:
            continue
        stats["input"] += 1
        new_second = int(t)
        if new_second != second:
            second, sent = new_second, 0
        if sent >= cfg.max_per_second:
            stats["density_drop"] += 1
            continue
        while active_ends and active_ends[0] <= t:
            heappop(active_ends)
        if len(active_ends) >= cfg.max_active:
            stats["capacity_drop"] += 1
            continue
        q = lanes[c.mode]
        if not q or q[0][0] > t:
            stats["lane_drop"] += 1
            continue
        _, row = q[0]
        text = normalize_emote_tags(c.text) if cfg.emoji_font else c.text
        width = estimated_width(text, cfg.em, cfg.emoji_font)
        # Long labels are discarded rather than truncating playback or overflowing.
        if width > cfg.width * 0.85:
            stats["width_drop"] += 1
            continue
        y = row * cfg.row_height + 2
        if c.mode == SCROLL:
            x0, x1 = cfg.width, -width - 4
            end = t + (x0-x1) / cfg.velocity
            free = t + (width+cfg.gap) / cfg.velocity
        else:
            x0 = x1 = max(0, (cfg.width-width)//2)
            end = t + cfg.static_seconds
            free = end
        heapreplace(q, (free, row))
        heappush(active_ends,end)
        out.append(Placement(t, end, c.mode, text, c.color, y, width, x0, x1))
        sent += 1
        stats["scheduled"] += 1
    return Timeline(out, stats)
