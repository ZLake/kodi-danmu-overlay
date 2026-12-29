"""Build optional OFL monochrome emoji face from pinned upstream font binaries.

Developer-only command, never invoked by Kodi or by playback. Install
fonttools==4.51.0 in a separate build environment. Download exact upstream
inputs listed in docs/EMOJI_FONT.md; hash checking rejects any other input.
"""
import argparse
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from fontTools import subset
from fontTools.merge import Merger
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.varLib.instancer import instantiateVariableFont

BASE_SHA256 = '990c807e79c25662a5a9ecf7f971baeb2bf2eab9a559e5ecf15cdfdb8561d21f'
EMOJI_SHA256 = 'de6c18832938afc99caf132b39d6a30a19bac7f2e812e28db2535b4608d27551'
DATE = 3860000000  # stable OpenType timestamp; prevents timestamp-dependent output
OUT = 'DanmuOverlayEmojiBMP.ttf'
COPYRIGHT = 'Copyright 2014-2021 Adobe (http://www.adobe.com/), with Reserved Font Name Source; Copyright 2013 Google LLC.'


def verify(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('source font SHA-256 mismatch')


def prune(font, chars, features):
    opts = subset.Options()
    opts.layout_features = features
    sub = subset.Subsetter(options=opts)
    sub.populate(unicodes=chars)
    sub.subset(font)
    for tag in ('vhea','vmtx','STAT','gasp','BASE','DSIG'):
        if tag in font:
            del font[tag]
    font.recalcTimestamp = False
    font['head'].modified = DATE
    font['head'].created = DATE


def build(base_path, emoji_path, out_dir):
    verify(base_path, BASE_SHA256)
    verify(emoji_path, EMOJI_SHA256)
    base = instantiateVariableFont(TTFont(base_path), {'wght':400}, inplace=True)
    chars = set(base.getBestCmap())
    # The full upstream CJK font has 65,535 glyphs (OpenType maximum). Keep
    # every encoded character and horizontal common layout features, but drop
    # unused regional alternate glyphs; default CJK glyph forms are SC.
    prune(base, chars, ['ccmp','liga','kern','mark','mkmk'])
    assert set(base.getBestCmap()) == chars
    emoji = instantiateVariableFont(TTFont(emoji_path), {'wght':400}, inplace=True)
    scale_upem(emoji, base['head'].unitsPerEm)
    new = set(emoji.getBestCmap()) - chars
    prune(emoji, new, ['*'])
    with TemporaryDirectory() as temp:
        temp = Path(temp)
        base.save(temp/'base.ttf')
        emoji.save(temp/'emoji.ttf')
        merged = Merger().merge([str(temp/'base.ttf'), str(temp/'emoji.ttf')])
    # All old family aliases removed; reserved names only remain in copyright.
    names = {0:COPYRIGHT,1:'Danmu Overlay Emoji',2:'Regular',3:'DanmuOverlayEmoji-1.0',4:'Danmu Overlay Emoji Regular',
             5:'Version 1.0',6:'DanmuOverlayEmoji-Regular',13:'SIL Open Font License, Version 1.1',14:'https://openfontlicense.org/',
             16:'Danmu Overlay Emoji',17:'Regular',18:'Danmu Overlay Emoji Regular',25:'DanmuOverlayEmoji'}
    merged['name'].names = [n for n in merged['name'].names if n.nameID not in names and n.nameID not in (8,9,11,12,20,21,22)]
    for key,val in names.items():
        merged['name'].setName(val,key,3,1,1033)
        merged['name'].setName(val,key,1,0,0)
    merged['head'].created = merged['head'].modified = DATE
    merged.recalcTimestamp = False
    cb,ca = merged.getBestCmap(),base.getBestCmap()
    assert chars <= set(cb) and new <= set(cb)
    assert all(merged['hmtx'].metrics[cb[c]][0] == base['hmtx'].metrics[ca[c]][0] for c in chars)
    # FontTools merges vertical metrics across faces. Keep the base line box
    # since the Kodi control pool has a fixed, conservative row height.
    for key in ('ascent','descent','lineGap'):
        setattr(merged['hhea'],key,getattr(base['hhea'],key))
    for key in ('sTypoAscender','sTypoDescender','sTypoLineGap','usWinAscent','usWinDescent'):
        setattr(merged['OS/2'],key,getattr(base['OS/2'],key))
    assert all(merged['hhea'].__dict__[k] == base['hhea'].__dict__[k] for k in ('ascent','descent','lineGap'))
    assert all(c in cb for c in (0x1f644,0x1f602))
    # Re-check a conservative horizontal width bound used by the scheduler.
    max_emoji = max(merged['hmtx'].metrics[cb[c]][0] for c in new) / merged['head'].unitsPerEm
    print('CJK codepoints:',len(chars),'emoji added:',len(new),'max emoji advance/em:',max_emoji)
    assert max_emoji <= 1.40
    out_dir.mkdir(parents=True,exist_ok=True)
    output=out_dir/OUT
    # Kodi's native GUI label path can lose supplementary characters even
    # when a font contains their glyphs. Create a BMP-only presentation
    # alias for each encoded emoji in this range. The original Unicode cmap,
    # input, cache and scheduling text remain unchanged. The font's BMP
    # private-use area is verified unoccupied before creating aliases.
    merged.save(output)
    mapped = TTFont(output)
    cmap = mapped.getBestCmap()
    aliases = {c: 0xE000 + c - 0x1F000 for c in cmap if 0x1F000 <= c <= 0x1FAFF}
    assert not set(aliases.values()) & set(cmap)
    for table in mapped['cmap'].tables:
        if table.isUnicode():
            table.cmap.update({target: cmap[source] for source, target in aliases.items()})
    mapped.recalcTimestamp = False
    mapped.save(output)
    # The committed mapping is generated from this exact cmap, then checked
    # during any font rebuild to catch unintended font/runtime divergence.
    mapping_path = Path(__file__).resolve().parents[1] / 'service.danmu.overlay/resources/lib/emoji_bmp.py'
    from runpy import run_path
    assert run_path(str(mapping_path))['EMOJI_BMP'] == aliases
    # Audit all original encoded glyph advances against the real scheduler.
    # This validates individual advance widths, not full shaping/kerning.
    import sys
    sys.path.insert(0, str(mapping_path.parent))
    try:
        from schedule import estimated_width
        upem = mapped['head'].unitsPerEm
        for codepoint, glyph in cmap.items():
            advance = mapped['hmtx'].metrics[glyph][0] / upem
            budget = (estimated_width(chr(codepoint), 1000, True) - 8) / 1000
            assert budget + 0.001 >= advance, f'width bound U+{codepoint:04X}'
        from emote_tags import EMOTE_TAGS
        assert all(ord(glyph) in cmap for tag in EMOTE_TAGS.values() for glyph in tag)
    finally:
        sys.path.pop(0)
    print('BMP aliases:', len(aliases))
    print(hashlib.sha256(output.read_bytes()).hexdigest(),output.name,output.stat().st_size)
    return output

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base',type=Path)
    parser.add_argument('emoji',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    build(args.base,args.emoji,args.out)
