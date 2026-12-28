"""Skin-independent, pure font-profile selection.

Inspect only declared aliases. Prefer the original, measured aliases when
present; otherwise choose regular text fonts nearest our intended sizes.
No media paths, network, native extensions or skin writes.
"""
from xml.etree import ElementTree as ET
import re

TARGETS = {"small":30, "medium":38, "large":48}
PREFERRED = {"small":("font13",), "medium":("Medium","font38","font37","font36"),
             "large":("Large","font48","font45")}


def pick_fonts(xml, nominal_height=1080):
    if nominal_height not in (480,576,720,1080,2160):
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
            if name and 8<=size<=200:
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
