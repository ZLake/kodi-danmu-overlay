"""Small, local Kodi dialog. Never controls playback or changes subtitles."""
import json
import os
import sys
import xbmc
import xbmcaddon
import xbmcgui

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "resources", "lib"))
from service_support import QUICK_FIELDS, quick_value, QUICK_PROPERTY, SETTINGS_MESSAGE

ID = "service.danmu.overlay"
FIRST = 410
CLOSE = 419


class QuickMenu(xbmcgui.WindowXMLDialog):
    def onInit(self):
        self.setProperty(QUICK_PROPERTY, "1")
        self.addon = xbmcaddon.Addon(ID)
        self.refresh()
        self.setFocusId(FIRST)

    def refresh(self):
        for i, field in enumerate(QUICK_FIELDS):
            self.getControl(FIRST+i).setLabel(quick_value(self.addon.getSetting, field, localize=self.addon.getLocalizedString)[1])

    def adjust(self, control, delta, cycle=False):
        if not FIRST <= control < FIRST+len(QUICK_FIELDS):
            return
        field = QUICK_FIELDS[control-FIRST]
        value, _ = quick_value(self.addon.getSetting, field, delta, cycle, self.addon.getLocalizedString)
        if value != self.addon.getSetting(field[0]):
            self.addon.setSetting(field[0], value)
            # Native settings callbacks plus a coalesced explicit notification;
            # no setting values, paths or tokens in the payload.
            xbmc.executeJSONRPC(json.dumps({"jsonrpc":"2.0", "id":1,
                "method":"JSONRPC.NotifyAll", "params":{"sender":ID,"message":SETTINGS_MESSAGE}}))
        self.refresh()

    def onClick(self, controlId):
        if controlId == CLOSE:
            self.close()
        else:
            self.adjust(controlId, 1, True)

    def onAction(self, action):
        aid = action.getId()
        if aid in (9, 10, 92):
            self.close()
        elif aid in (1, 2):
            self.adjust(self.getFocusId(), -1 if aid == 1 else 1)


def run():
    if not xbmc.Player().isPlayingVideo() or xbmcgui.getCurrentWindowId() != 12005:
        return
    home = xbmcgui.Window(10000)
    if home.getProperty(QUICK_PROPERTY) == "1":
        return
    dlg = QuickMenu("DanmuQuickMenu.xml", xbmcaddon.Addon(ID).getAddonInfo("path"), "Default", "1080i")
    home.setProperty(QUICK_PROPERTY, "1")
    try:
        dlg.setProperty(QUICK_PROPERTY, "1")
        dlg.doModal()
    finally:
        dlg.clearProperty(QUICK_PROPERTY)
        home.clearProperty(QUICK_PROPERTY)
        del dlg


if __name__ == "__main__":
    run()
