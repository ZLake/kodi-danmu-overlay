"""Mock Kodi adapter entry point and verify only add-on settings are touched."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]/"service.danmu.overlay"

class Dialog:
    def __init__(self,*args):self.props={};self.focus=410;self.labels={};self.closed=False
    def getControl(self,cid):return SimpleNamespace(setLabel=lambda value:self.labels.__setitem__(cid,value))
    def setProperty(self,key,value):self.props[key]=value
    def clearProperty(self,key):self.props.pop(key,None)
    def setFocusId(self,cid):self.focus=cid
    def getFocusId(self):return self.focus
    def close(self):self.closed=True

class QuickEntryTests(unittest.TestCase):
    def setUp(self):
        self.values={"enabled":"true","opacity":"80","font_size":"small","api_url":"https://example.test/secret-token"}
        self.writes=[]
        self.notifications=[]
        def set_setting(key,value):
            self.writes.append((key,value))
            self.values[key]=value
        addon=SimpleNamespace(getSetting=lambda k:self.values.get(k,""),setSetting=set_setting,
                              getLocalizedString=lambda i:"localized-"+str(i))
        xbmc=SimpleNamespace(executeJSONRPC=lambda s:self.notifications.append(json.loads(s)))
        xbmcaddon=SimpleNamespace(Addon=lambda _:addon)
        xbmcgui=SimpleNamespace(WindowXMLDialog=Dialog)
        with patch.dict(sys.modules,dict(xbmc=xbmc,xbmcaddon=xbmcaddon,xbmcgui=xbmcgui)):
            spec=importlib.util.spec_from_file_location("quick_menu_test_target",BASE/"quick_menu.py")
            self.module=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.module)
        self.dialog=self.module.QuickMenu()
        self.dialog.onInit()

    def test_remote_adjustments_persist_only_selected_fields(self):
        self.dialog.setFocusId(411)
        self.dialog.onAction(SimpleNamespace(getId=lambda:2))
        self.assertEqual(self.values["opacity"],"90")
        self.dialog.onAction(SimpleNamespace(getId=lambda:1))
        self.assertEqual(self.values["opacity"],"80")
        self.dialog.onClick(412)
        self.assertEqual(self.values["font_size"],"medium")
        self.dialog.onClick(410)
        self.assertEqual(self.values["enabled"],"false")
        self.assertEqual([k for k,v in self.writes],["opacity","opacity","font_size","enabled"])
        self.assertTrue(all(n["method"]=="JSONRPC.NotifyAll" for n in self.notifications))
        self.assertNotIn("secret-token",json.dumps(self.notifications))
        self.assertEqual(self.values["api_url"],"https://example.test/secret-token")
        self.dialog.onClick(419)
        self.assertTrue(self.dialog.closed)

    def test_back_and_noop(self):
        self.dialog.setFocusId(419)
        self.dialog.onAction(SimpleNamespace(getId=lambda:1))
        self.assertEqual(self.writes,[])
        self.dialog.onAction(SimpleNamespace(getId=lambda:92))
        self.assertTrue(self.dialog.closed)
