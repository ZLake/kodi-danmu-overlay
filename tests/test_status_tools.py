"""Actual diagnostic entry point with synthetic Kodi and controlled API."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

BASE=Path(__file__).resolve().parents[1]/"service.danmu.overlay"

class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.playing=False
        self.messages=[]
        self.network=[]
        self.builtins=[]
        self.props="active"
        self.font_pending=""
        addon=SimpleNamespace(getLocalizedString=lambda n:str(n),
                             getSetting=lambda k:{"api_url":"http://192.0.2.1:9321/example-token"}.get(k,""))
        dialog=SimpleNamespace(ok=lambda *a:self.messages.append(a),
                               notification=lambda *a:self.messages.append(a),yesno=lambda *_:True)
        xbmc=SimpleNamespace(Player=lambda:SimpleNamespace(isPlayingVideo=lambda:self.playing),
                             executebuiltin=lambda *a:self.builtins.append(a))
        xbmcgui=SimpleNamespace(Dialog=lambda:dialog,Window=lambda _:SimpleNamespace(getProperty=lambda key:self.font_pending if key=="DanmuOverlay.FontReloadPending" else self.props,
                               clearProperty=lambda key:setattr(self,"font_pending","")))
        with patch.dict(sys.modules,dict(xbmc=xbmc,xbmcgui=xbmcgui,xbmcaddon=SimpleNamespace(Addon=lambda _:addon))):
            spec=importlib.util.spec_from_file_location("status_test_target",BASE/"status_tools.py")
            self.mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.mod)
        self.mod.DanmuClient=lambda url,**kw:SimpleNamespace(check_connection=lambda cancel,deadline:self.network.append((url,deadline)))

    def test_status_is_local_and_does_not_call_network(self):
        self.mod.run("status")
        self.assertEqual(self.messages[0][0],"32410")
        self.assertFalse(self.network)
        self.assertFalse(self.builtins)

    def test_idle_check_and_playing_refusal(self):
        self.playing=True
        self.mod.run("check")
        self.mod.run("reload")
        self.assertFalse(self.network)
        self.assertFalse(self.builtins)
        self.playing=False
        self.mod.run("check")
        self.assertEqual(len(self.network),1)
        self.assertEqual(self.messages[-1],("32411","32442"))
        self.mod.run("reload")
        self.assertEqual(self.builtins,[("ReloadSkin",)])

    def test_font_reload_does_not_prematurely_clear_pending(self):
        self.font_pending="1"
        self.mod.run("reload")
        self.assertEqual(self.builtins,[("ReloadSkin",)])
        self.assertEqual(self.font_pending,"1")

    def test_refuses_to_display_unknown_error_details(self):
        def client(*args,**kwargs):
            raise self.mod.DanmuError("private example-token endpoint")
        self.mod.DanmuClient=client
        self.mod.run("check")
        self.assertNotIn("example-token",repr(self.messages))
        self.assertIn("32441",repr(self.messages))

    def test_actions_reference_existing_scripts_and_translations(self):
        root=ET.parse(BASE/"resources/settings.xml").getroot()
        for setting in root.findall(".//setting[@type='action']"):
            action=setting.findtext("data")
            self.assertTrue(action and action.startswith("RunScript("))
            script=action.split("/")[-1].split(",")[0].split(")")[0]
            self.assertTrue((BASE/script).exists(),action)
            label=setting.get("label")
            for po in (BASE/"resources/language").glob("*/strings.po"):
                self.assertIn('msgctxt "#'+label+'"',po.read_text())
