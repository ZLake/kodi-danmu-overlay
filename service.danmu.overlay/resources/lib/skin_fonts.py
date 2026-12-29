"""Skin-independent, pure font-profile selection.

Inspect only declared aliases. Prefer the original, measured aliases when
present; otherwise choose regular text fonts nearest our intended sizes.
No media paths, network, native extensions or skin writes.
"""
from xml.etree import ElementTree as ET
from functools import lru_cache
from pathlib import Path
import hashlib
import os
import stat
import re

TARGETS = {"small":30, "medium":38, "large":48}
FONT_RELOAD_PENDING = "DanmuOverlay.FontReloadPending"
MAX_FONT_BYTES = 32 * 1024 * 1024
MAX_XML_BYTES = 4 * 1024 * 1024
EMOJI_FILE = "DanmuOverlayEmojiBMP.ttf"
EMOJI_SHA256 = "ab2d71003c6c1d2048688ab9559fae4e8b599875a3d432d216d856b8b7de6490"
EMOJI_ALIASES = {slot: "DanmuOverlayEmojiBMP" + slot.title() for slot in TARGETS}
HEIGHTS = (480, 576, 720, 1080, 2160)


def _font_stat(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


@lru_cache(maxsize=8)
def _hash_matches(path, identity, expected):
    """Verify one local file version; never retain or hash it per render tick."""
    try:
        with path.open("rb") as stream:
            if _font_stat(os.fstat(stream.fileno())) != identity:
                return False
            checksum = hashlib.sha256()
            remaining = identity[2]
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                if not chunk:
                    return False
                checksum.update(chunk)
                remaining -= len(chunk)
            return (not stream.read(1) and _font_stat(os.fstat(stream.fileno())) == identity
                    and checksum.hexdigest() == expected)
    except OSError:
        return False


def verified_emoji_font(path, expected=EMOJI_SHA256):
    """Fail closed on a substituted, incomplete, non-local or nonregular font."""
    try:
        path = Path(path)
        if not path.is_absolute() or path.is_symlink():
            return False
        st = path.stat()
        if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= MAX_FONT_BYTES:
            return False
        return _hash_matches(path, _font_stat(st), expected)
    except (TypeError, ValueError, OSError):
        return False


def emoji_profile(xml, nominal_height=1080):
    """Opt in only when all fontsets declare our exact, dedicated face/aliases.

    The caller separately verifies the exact font hash, and never mutates XML
    from playback. Incomplete/stale installs fall back to the original profile.
    """
    if nominal_height not in HEIGHTS:
        return {}
    try:
        root = ET.fromstring(xml)
    except (TypeError, ET.ParseError):
        return {}
    sets = root.findall(".//fontset")
    if not sets:
        return {}
    out = {}
    for slot, alias in EMOJI_ALIASES.items():
        wanted = round(TARGETS[slot] * nominal_height / 1080)
        for fs in sets:
            found = [f for f in fs.findall("font") if f.findtext("name") == alias]
            if len(found) != 1:
                return {}
            f = found[0]
            if (f.findtext("filename") != EMOJI_FILE or f.findtext("size") != str(wanted)
                    or f.findtext("style", "normal").lower() != "normal"
                    or f.findtext("aspect", "1.0") not in ("1", "1.0")):
                return {}
        out[slot] = (alias, wanted / nominal_height)
    return out


def add_emoji_aliases(xml, nominal_height=1080):
    """Add only three aliases per fontset; preserve all original bytes.

    Called solely by explicit maintenance. Fail closed on ambiguous layout,
    preexisting aliases or invalid XML; this is not a generic XML rewriter.
    """
    if nominal_height not in HEIGHTS or not isinstance(xml, str):
        raise ValueError("unsupported font layout")
    if re.search(r"<!DOCTYPE|<!ENTITY", xml, re.I):
        raise ValueError("unsupported XML declaration")
    root = ET.fromstring(xml)
    sets = root.findall(".//fontset")
    if not sets or len(re.findall(r"</fontset\s*>", xml)) != len(sets):
        raise ValueError("ambiguous fontset layout")
    if any(f.findtext("name") in EMOJI_ALIASES.values() for fs in sets for f in fs.findall("font")):
        raise ValueError("dedicated aliases already exist")
    nl = "\r\n" if "\r\n" in xml else "\n"
    rows = []
    for slot, alias in EMOJI_ALIASES.items():
        size = round(TARGETS[slot] * nominal_height / 1080)
        rows.append(f"    <font><name>{alias}</name><filename>{EMOJI_FILE}</filename>"
                    f"<size>{size}</size><style>normal</style></font>" + nl)
    new = re.sub(r"</fontset\s*>", lambda match: "".join(rows) + match.group(0), xml)
    if not emoji_profile(new, nominal_height):
        raise ValueError("dedicated font aliases failed verification")
    return new
PREFERRED = {"small":("font13",), "medium":("Medium","font38","font37","font36"),
             "large":("Large","font48","font45")}


def pick_fonts(xml, nominal_height=1080):
    if nominal_height not in HEIGHTS:
        nominal_height=1080
    try:
        root=ET.fromstring(xml)
    except (TypeError,ET.ParseError):
        return {}
    sets=[]
    for fs in root.findall(".//fontset"):
        found={}
        for f in fs.findall("font"):
            name=f.findtext("name") or ""
            try:
                size=float(f.findtext("size","0"))*1080/nominal_height
            except (TypeError,ValueError):
                continue
            if name and name not in EMOJI_ALIASES.values() and 8<=size<=200:
                found[name]=(size,(f.findtext("style") or "").lower())
        if found:
            sets.append(found)
    if not sets:
        return {}
    names=set(sets[0])
    for fs in sets[1:]:
        names.intersection_update(fs)
    candidates=[]
    for name in sorted(names):
        size,style=sets[0][name]
        if re.search(r"(icon|symbol|logo|lyric|weather|clock|narrow|condensed)",name,re.I):
            continue
        if "uppercase" in style or "lowercase" in style:
            continue
        candidates.append((size,name))
    if not candidates:
        return {}
    out={}
    for slot,target in TARGETS.items():
        priority=PREFERRED[slot]
        def score(item):
            size,name=item
            return (abs(size-target), priority.index(name) if name in priority else len(priority), name)
        # Preserve a known alias when it is within 15% of desired size.
        matching=[(sz,n) for sz,n in candidates if n in priority and abs(sz-target)<=target*.15]
        size,name=min(matching or candidates,key=score)
        # Conservative measured line width/height follows the declared font size.
        out[slot]=(name,size/1080)
    return out
