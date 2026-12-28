"""Candidate generation adapted from kodi.Plugin.danmuapi v0.2.7 (MIT; see LICENSE)."""
import re

_CLEAN_PATTERNS = [
    re.compile(r"剧场版\s*\d+"),                    # 剧场版29
    re.compile(r"[-_ ]?(1080p|720p|2160p|4k|480p)", re.IGNORECASE),
    re.compile(r"[-_ ]?(bdrip|bluray|web-dl|hdtv|x264|x265|hevc)", re.IGNORECASE),
]


def _clean_variants(name):
    """Extra match candidates with decorations removed.

    Measured against danmu_api: "名侦探柯南剧场版29 高速公路的堕天使-1080p"
    matches nothing, while the cleaned "名侦探柯南 高速公路的堕天使"
    (and even the bare "高速公路的堕天使") match fine.
    """
    variants = []
    # Fansub release names pack every segment into brackets, e.g.
    # "[银色子弹字幕组][名侦探柯南][剧场版29 高速公路的堕天使][BDRIP][1080P]".
    # Offer each bracket segment (cleaned) on its own, plus the show
    # segment combined with the title segment.
    segments = re.findall(r"[\[【]([^\]】]+)[\]】]", name)
    if segments:
        # Bracket release name: only the segments are usable. Cleaning
        # the whole string just mangles the brackets, and segments like
        # "[简繁日多语MKV]" or "[PGS]" are release tags, not titles.
        junk = re.compile(r"字幕组|简繁|繁简|简日|繁日|双语|多语|内嵌|外挂|PGS")
        cleaned_segments = []
        for segment in segments:
            if junk.search(segment):
                continue
            seg = segment
            for pattern in _CLEAN_PATTERNS:
                seg = pattern.sub("", seg)
            seg = re.sub(r"\s{2,}", " ", seg).strip(" -_")
            if seg:
                cleaned_segments.append(seg)
                variants.append(seg)
        # Fansub order is [group][show][title]..., so only combine a
        # leading segment (group/show position) with a later one.
        # Iterate by the later segment first so the show+title pair
        # lands early in the list.
        for j in range(1, len(cleaned_segments)):
            for i in range(min(j, 2)):
                combo = "%s %s" % (cleaned_segments[i], cleaned_segments[j])
                if combo not in variants:
                    variants.append(combo)
        return variants
    cleaned = name
    for pattern in _CLEAN_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" -_")
    if cleaned and cleaned != name:
        variants.append(cleaned)
    # Bare title after a "名侦探柯南"-style show prefix / colon.
    for sep in ("：", ":"):
        if sep in cleaned:
            tail = cleaned.split(sep, 1)[1].strip()
            if tail and tail != cleaned:
                variants.append(tail)
    parts = cleaned.split(" ", 1)
    if len(parts) == 2 and len(parts[0]) >= 2 and parts[1]:
        if parts[1] not in variants:
            variants.append(parts[1])
    return variants


def candidate_file_names(info):
    """Build match fileName candidates from a dict of video info.

    info keys: tvshow, title, originaltitle, season, episode, filename
    (basename without path is fine; danmu_api parses SxxExx itself).
    """
    candidates = []
    show = (info.get("tvshow") or "").strip()
    title = (info.get("title") or "").strip()
    season = info.get("season")
    episode = info.get("episode")
    try:
        season = int(season)
    except (TypeError, ValueError):
        season = -1
    try:
        episode = int(episode)
    except (TypeError, ValueError):
        episode = -1
    if show and episode > 0:
        if season > 0:
            candidates.append("%s S%02dE%02d" % (show, season, episode))
        else:
            candidates.append("%s E%02d" % (show, episode))
    filename = (info.get("filename") or "").strip()
    if filename:
        candidates.append(filename)
    if show and title and title != show:
        candidates.append("%s %s" % (show, title))
    if title:
        candidates.append(title)
    original = (info.get("originaltitle") or "").strip()
    if original and original not in candidates:
        candidates.append(original)
    # Cleaned variants (decorations removed) as fallbacks. A raw
    # bracket release name itself is not a candidate: danmu_api cannot
    # parse it, and the call would just waste seconds.
    expanded = []
    for name in candidates:
        if "[" not in name and "【" not in name:
            expanded.append(name)
        for variant in _clean_variants(name):
            if variant not in expanded:
                expanded.append(variant)
    # De-duplicate, keep order. Cap the list: every candidate costs a
    # match request against danmu_api, and a miss can take seconds.
    seen = set()
    unique = []
    for name in expanded:
        if name and name not in seen:
            seen.add(name)
            unique.append(name)
    # Drop candidates that are just the show part of a longer one
    # (e.g. a bare "名侦探柯南" next to "名侦探柯南 高速公路的堕天使").
    # Verified live: /match on a bare show name happily returns the
    # show's EPISODE 1 -- a wrong, silent match is worse than none.
    # (The search fallback may still use the bare name safely: there
    # the episode/movie filter applies to the results.)
    unique = [name for name in unique
              if not any(other != name and other.startswith(name + " ")
                         for other in unique)]
    return unique[:10]

