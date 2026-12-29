"""Opt-in maintenance for the verified optional font. Never runs in playback."""
import os
from pathlib import Path
import sys
from xml.etree.ElementTree import ParseError
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

sys.path.insert(0,os.path.join(os.path.dirname(__file__),'resources','lib'))
from font_maintenance import install, restore, read_bounded, digest, MAX_FONT_BYTES
from skin_fonts import EMOJI_SHA256, FONT_RELOAD_PENDING

ID='service.danmu.overlay'
SKIN='skin.arctic.zephyr.mod'
# Reproducible optional OFL artifact. Exact SHA, not an arbitrary font loader.
FONT_SHA256=EMOJI_SHA256


def idle():
    return not xbmc.Player().isPlayingVideo()


def _maintenance_pending(action):
    # Mark before any XML write, so a failure or media-opening race falls
    # back to an original font until a full Kodi restart. A verified no-op
    # installation can retain the prior activation status.
    window=xbmcgui.Window(10000)
    previous=window.getProperty(FONT_RELOAD_PENDING)
    window.setProperty(FONT_RELOAD_PENDING, '1')
    result=action()
    if result=='already_installed' and not previous:
        window.clearProperty(FONT_RELOAD_PENDING)
    return result


def run(restoring=False):
    if not idle():
        raise ValueError('stop video before font maintenance')
    if xbmc.getSkinDir()!=SKIN:
        raise ValueError('unreviewed skin for automatic font maintenance')
    root=Path(xbmcvfs.translatePath('special://home/addons/'+SKIN+'/'))
    profile=Path(xbmcvfs.translatePath(xbmcaddon.Addon(ID).getAddonInfo('profile')))
    source=root/'1080i'/'Font.xml'
    fonts=root/'fonts'
    backup=profile/'font-backup'
    if restoring:
        return _maintenance_pending(lambda:restore(source, fonts, backup, FONT_SHA256, idle))
    addon=xbmcaddon.Addon(ID)
    selected=xbmcgui.Dialog().browseSingle(1,addon.getLocalizedString(32451),'files','.ttf',False,False,'')
    if not selected:
        return 'cancelled'
    translated=xbmcvfs.translatePath(selected)
    # The font must be a local file chosen by the user. No URL or credential
    # goes into logs; no automatic download or remote font parsing.
    if '://' in translated:
        raise ValueError('copy the verified font to a local file first')
    path=Path(translated)
    if not path.is_absolute() or path.suffix.lower()!='.ttf':
        raise ValueError('not a local TrueType font')
    font=read_bounded(path,MAX_FONT_BYTES)
    if digest(font)!=FONT_SHA256:
        raise ValueError("invalid or unverified font")
    return _maintenance_pending(lambda:install(source,fonts,backup,font,FONT_SHA256,idle))


if __name__=='__main__':
    addon=xbmcaddon.Addon(ID)
    try:
        result=run(len(sys.argv)>1 and sys.argv[1]=='restore')
        if result!='cancelled':
            xbmc.log('[danmu-overlay] dedicated font maintenance '+result+'; restart Kodi',xbmc.LOGINFO)
            xbmcgui.Dialog().notification(addon.getLocalizedString(32400),addon.getLocalizedString(32452))
    except (ValueError,OSError,UnicodeError,ParseError) as exc:
        # Do not disclose paths, file names, or credentials from an exception.
        xbmc.log('[danmu-overlay] dedicated font maintenance refused: '+type(exc).__name__,xbmc.LOGWARNING)
        xbmcgui.Dialog().notification(addon.getLocalizedString(32400),addon.getLocalizedString(32453))
