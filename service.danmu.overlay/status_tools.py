"""User-triggered diagnostics and safe maintenance. No playback mutations."""
import os
import sys
import time
import xbmc
import xbmcaddon
import xbmcgui

sys.path.insert(0,os.path.join(os.path.dirname(__file__),"resources","lib"))
from client import DanmuClient,DanmuError
from cancellation import CancelSignal
from service_support import Settings,STATUS_PROPERTY,STATUS_LABELS

ID="service.danmu.overlay"


def run(command="status"):
    addon=xbmcaddon.Addon(ID)
    t=addon.getLocalizedString
    dialog=xbmcgui.Dialog()
    if command=="status":
        code=xbmcgui.Window(10000).getProperty(STATUS_PROPERTY)
        dialog.ok(t(32410),t(STATUS_LABELS.get(code,32432)))
        return
    # Diagnostics and skin reload are explicit actions only while idle.
    if xbmc.Player().isPlayingVideo():
        dialog.ok(t(32400),t(32438))
        return
    if command=="reload":
        if dialog.yesno(t(32415),t(32439)):
            if not xbmc.Player().isPlayingVideo():
                # Keep the native asynchronous reload path. Some Kodi
                # versions defer actual skin loading from modal settings;
                # font maintenance's pending property is not cleared here.
                # Restart Kodi after a font change for guaranteed activation.
                xbmc.executebuiltin("ReloadSkin")
        return
    if command!="check":
        return
    settings=Settings.read(addon.getSetting)
    if not settings.url:
        dialog.ok(t(32411),t(32422))
        return
    dialog.notification(t(32411),t(32440))
    try:
        client=DanmuClient(settings.url,socket_timeout=5,require_numeric_host=not settings.allow_hostname)
        client.check_connection(CancelSignal(),time.monotonic()+8)
    except DanmuError as exc:
        # DanmuError messages originating in this client are deliberately
        # sanitized. Never show the configured URL, response or metadata.
        message=str(exc)
        if message not in ("invalid API URL","numeric LAN address required","unexpected search response","unexpected match response","API business error",
                           "network or protocol error","request deadline exceeded","server did not return valid JSON",
                           "unexpected server response","response too large","unsupported encoding","invalid response length") and not (message.startswith("HTTP ") and message[5:].isdigit()):
            message=t(32430)
        dialog.ok(t(32411),t(32441)+" ("+message+")")
        return
    except (OSError,ValueError,RuntimeError):
        dialog.ok(t(32411),t(32441))
        return
    dialog.ok(t(32411),t(32442))


if __name__=="__main__":
    run(sys.argv[1] if len(sys.argv)>1 else "status")
