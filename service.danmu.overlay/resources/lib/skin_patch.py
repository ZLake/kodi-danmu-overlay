"""Narrow, fail-closed patch for Arctic Zephyr Reloaded's native video OSD.

No automatic apply. Preserve exact original bytes, and only touch reviewed
subtitle controls and corresponding navigation. Unknown layout fails closed.
"""
import re
from xml.etree import ElementTree as ET

ADDON = "service.danmu.overlay"
HAS = "System.HasAddon(" + ADDON + ")"
ACTION = "RunScript(special://home/addons/" + ADDON + "/quick_menu.py)"
MARKER = "<!-- danmu-overlay quick entry -->"
IDS = ("8991", "8992", "8993")


def _one(matches, message):
    if len(matches) != 1:
        raise ValueError(message)
    return matches[0]


def _include(source, name):
    return _one(list(re.finditer(r'(?ms)^    <include name="' + name +
              r'">.*?^    </include>', source)), "unsupported include "+name)


def _button(segment, control_id):
    return _one(list(re.finditer(r'(?ms)^                <control type="button" id="' +
          control_id + r'">.*?^                </control>', segment)),
          "unsupported subtitle button "+control_id)


def _resize_button(segment, control_id, width, visibility, expected_include, description, action):
    match = _button(segment, control_id)
    old = match.group(0)
    el = ET.fromstring(old)
    if (el.findtext("description") != description or el.findtext("onclick") != action
            or expected_include not in [i.text for i in el.findall("include")]
            or el.findtext("visible") != visibility
            or el.findtext("width") not in (None,"OSDLabelsWidthWide")
            or el.find("textoffsetx") is not None):
        raise ValueError("unexpected left button layout")
    indent = "                    "
    existing = el.findtext("width")
    if existing:
        edited = old.replace("<width>"+existing+"</width>", "<width>"+str(width)+"</width>",1)
    else:
        edited = old.replace(indent+"<onclick>", indent+"<width>"+str(width)+"</width>\n"+indent+"<onclick>",1)
    edited=edited.replace(indent+"<onclick>",indent+"<textoffsetx>0</textoffsetx>\n"+indent+"<onclick>",1)
    return segment[:match.start()]+edited+segment[match.end():]


def _half_button(segment, original, new_id, width, visibility=None):
    match = _button(segment, original)
    old = match.group(0)
    el = ET.fromstring(old)
    if el.findtext("onclick") != "Action(ShowSubtitles)" or el.findtext("description") != "Subs":
        raise ValueError("subtitle anchor differs")
    expected_include = "DefOSDButtons" if new_id == "8991" else "DefOSDButtonsNewOSD"
    if expected_include not in [i.text for i in el.findall("include")]:
        raise ValueError("subtitle styling differs")
    if el.findtext("visible") != visibility:
        raise ValueError("subtitle visibility differs")
    # Divide the three original equal-width cells into four, preserving
    # the total group width. Native Defaults.xml has 30px horizontal padding,
    # which made 108px half cells truncate even short localized labels.
    cell = 3*width//4
    audio,video = ("210","220") if original=="230" else ("1","2")
    for cid,desc,action in ((audio,"Audio","ActivateWindow(124)"),
                            (video,"Video Settings","ActivateWindow(123)")):
        segment = _resize_button(segment,cid,cell,visibility,expected_include,desc,action)
    segment = _resize_button(segment,original,cell,visibility,expected_include,"Subs","Action(ShowSubtitles)")
    match = _button(segment,original)
    edited = match.group(0)
    indent = "                    "
    # Reuse native styling; preserve neighboring control coordinates by splitting
    # the existing group, including the wide layout's resolved constant.
    items = [
        '<control type="button" id="'+new_id+'">',
        '<description>Danmu quick settings</description>',
        '<align>left</align>',
        '<label>$ADDON[service.danmu.overlay 32401]</label>',
        '<width>'+str(3*width-3*cell)+'</width>',
        '<textoffsetx>0</textoffsetx>',
        '<onclick>'+ACTION+'</onclick>',
        '<include>'+expected_include+'</include>',
        '<visible>'+((visibility+" + ") if visibility else "")+HAS+'</visible>',
    ]
    if visibility:
        items.append('<include>Animation.OSD.Wide.Short</include>')
    items.append('</control>')
    new = "\n                " + MARKER + "\n                " + items[0] + "\n"
    new += "\n".join(indent+x for x in items[1:-1]) + "\n                " + items[-1]
    segment = segment[:match.start()] + edited + new + segment[match.end():]
    if visibility:
        anchor = '<onleft condition="'+visibility+'">'+original+'</onleft>'
        link = '<onleft condition="'+visibility+' + '+HAS+'">'+new_id+'</onleft>'
    else:
        anchor = '<onleft>'+original+'</onleft>'
        link = '<onleft condition="'+HAS+'">'+new_id+'</onleft>'
    if segment.count(anchor) != 1:
        raise ValueError("center navigation differs")
    return segment.replace(anchor, link+"\n                "+anchor, 1)


def patch(source, defaults):
    root = ET.fromstring(source)
    def width(name):
        items = root.findall('include[@name="'+name+'"]/width')
        return int(_one(items,"unexpected skin button width").text)
    standard, short = width("DefOSDButtons"), width("DefOSDButtonsNewOSD")
    wide = int(_one(ET.fromstring(defaults).findall(".//constant[@name='OSDLabelsWidthWide']"),"unknown wide width").text)
    if (standard,short,wide) != (216,140,200):
        raise ValueError("unreviewed button widths")
    if MARKER in source:
        if source.count(MARKER)==3 and all(len(root.findall(".//control[@id='"+i+"']"))==1 and root.find(".//control[@id='"+i+"']").findtext("textoffsetx")=="0" for i in IDS):
            return source
        raise ValueError("partial patch; restore original first")
    if any(root.findall(".//control[@id='"+i+"']") for i in IDS):
        raise ValueError("assigned control id collision")
    for name, changes in (
        ("OSD1", [("3","8991",standard,None)]),
        ("OSD2", [("3","8992",short,"$EXP[VideoOSDShort]"),("230","8993",wide,"$EXP[VideoOSDWide]")])):
        region = _include(source,name)
        original = region.group(0)
        segment = original
        for change in changes:
            segment = _half_button(segment,*change)
        source = source[:region.start()] + segment + source[region.end():]
    modified = ET.fromstring(source)
    for name, oldid, newid in (("OSD1","3","8991"),("OSD2","3","8992"),("OSD2","230","8993")):
        inc = modified.find('include[@name="'+name+'"]')
        group = _one([g for g in inc.iter("control") if g.get("id")=="100" and g.get("type")=="grouplist"],"left group")
        buttons = [c.get("id") for c in group.findall("control")]
        if buttons[buttons.index(oldid)+1] != newid:
            raise ValueError("not adjacent to subtitle")
    return source
