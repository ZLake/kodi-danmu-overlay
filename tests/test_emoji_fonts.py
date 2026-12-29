import pathlib, sys, unittest
from xml.etree import ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'service.danmu.overlay/resources/lib'))
from skin_fonts import add_emoji_aliases, emoji_profile, pick_fonts, EMOJI_FILE, EMOJI_ALIASES
from schedule import estimated_width

BASE='''<?xml version="1.0" encoding="utf-8"?>
<fonts><fontset id="Default"><font><name>font13</name><filename>base.ttf</filename><size>30</size></font></fontset>
<fontset id="Arial"><!--keep me--><font><name>font13</name><filename>arial.ttf</filename><size>30</size></font></fontset></fonts>'''

class EmojiFontTests(unittest.TestCase):
    def test_add_only_aliases(self):
        patched=add_emoji_aliases(BASE)
        self.assertEqual(set(emoji_profile(patched)),set(EMOJI_ALIASES))
        self.assertIn('<!--keep me-->',patched)
        for a,b in zip(ET.fromstring(BASE).findall('fontset'),ET.fromstring(patched).findall('fontset')):
            self.assertEqual(ET.tostring(a[0]),ET.tostring(b[0]).strip())
            self.assertEqual(len(b),len(a)+3)
        self.assertEqual(pick_fonts(BASE),pick_fonts(patched))
    def test_missing_wrong_and_duplicate(self):
        self.assertEqual(emoji_profile(BASE),{})
        patched=add_emoji_aliases(BASE)
        self.assertEqual(emoji_profile(patched.replace(EMOJI_FILE,'unknown.ttf',1)),{})
        self.assertEqual(emoji_profile(patched.replace('</fontset>','<font><name>DanmuOverlayEmojiBMPSmall</name></font></fontset>',1)),{})
        with self.assertRaises(ValueError): add_emoji_aliases(patched)
    def test_scaled_and_bad_xml(self):
        self.assertAlmostEqual(emoji_profile(add_emoji_aliases(BASE,720),720)['medium'][1],25/720)
        self.assertEqual(emoji_profile('<bad>'),{})
        with self.assertRaises(ValueError): add_emoji_aliases('<!DOCTYPE fonts>'+BASE)
        with self.assertRaises(ValueError): add_emoji_aliases(BASE+'<!-- </fontset> -->')
    def test_font_hash_fail_closed_and_changed_stat_invalidates_cache(self):
        import tempfile, hashlib
        from pathlib import Path
        from skin_fonts import verified_emoji_font
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.ttf'
            good = b'known-good'
            expected = hashlib.sha256(good).hexdigest()
            path.write_bytes(good)
            self.assertTrue(verified_emoji_font(path, expected))
            self.assertTrue(verified_emoji_font(path, expected))
            path.write_bytes(b'other-data')
            self.assertFalse(verified_emoji_font(path, expected))
            link = Path(tmp) / 'link.ttf'
            link.symlink_to(path)
            self.assertFalse(verified_emoji_font(link, expected))
            self.assertFalse(verified_emoji_font(Path(tmp) / 'missing.ttf', expected))

    def test_width_covers_verified_emoji(self):
        self.assertGreaterEqual(estimated_width('😂'*3,38,True),144)
        self.assertEqual(estimated_width('中文',38,True),estimated_width('中文',38))
        self.assertEqual(estimated_width('😂'*3,38),round(3*38*1.15)+8)
        self.assertGreaterEqual(estimated_width('☕'*3,38,True),144)
        self.assertGreaterEqual(estimated_width('⸺',1000,True)-8,1680)
        self.assertGreaterEqual(estimated_width('⸻',1000,True)-8,2460)


class EmojiDisplayTests(unittest.TestCase):
    def test_mapping_matches_device_observations(self):
        from emoji_bmp import display_text, EMOJI_BMP
        self.assertEqual(len(EMOJI_BMP), 1437)
        self.assertEqual(display_text("测试一🙄"), "测试一" + chr(0xE644))
        self.assertEqual(display_text("测试二😂😂😂"), "测试二" + chr(0xE602)*3)
        self.assertEqual(display_text("中文・日本語・한국어 [打call了] ☕"), "中文・日本語・한국어 [打call了] ☕")
        self.assertEqual(display_text("𠮷"), "𠮷")
        self.assertEqual(len(set(EMOJI_BMP.values())), len(EMOJI_BMP))

    def test_renderer_only_translates_dedicated_font(self):
        from renderer import NativeRenderer
        from test_schedule import FakeWindow, FakeControl
        # Test without assumptions about FakeControl's label storage.
        p = type("Presentation", (), {"end":10, "width":300, "text":"测试😂", "mode":1,
                 "x_at":lambda self, now:100, "y":10, "x1":-300})()
        class Capture(FakeControl):
            def setLabel(self, label):
                self.seen_label = label
                super().setLabel(label)
        for font, wanted in (("font13", "测试😂"), (EMOJI_ALIASES["small"], "测试"+chr(0xE602))):
            renderer = NativeRenderer(FakeWindow(), Capture, font, 200, 2, 60)
            self.assertTrue(renderer.show(p, 1))
            self.assertEqual(renderer.pool[0].seen_label, wanted)
            self.assertEqual(p.text, "测试😂")
            renderer.close()


class ActiveFontProfileTests(unittest.TestCase):
    def test_service_fails_closed_on_pending_or_wrong_font(self):
        import importlib.util, hashlib, tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        from skin_fonts import verified_emoji_font, FONT_RELOAD_PENDING
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            fonts = root/'fonts'
            fonts.mkdir()
            (root/'1080i').mkdir()
            font = fonts/EMOJI_FILE
            font.write_bytes(b'known-good')
            expected=hashlib.sha256(font.read_bytes()).hexdigest()
            xml = root/'1080i'/'Font.xml'
            xml.write_text(add_emoji_aliases(BASE),encoding='utf-8')
            pending = ['']
            skin = ['skin.arctic.zephyr.mod']
            def local(path):
                return str(root/path.split('special://skin/',1)[1])
            xbmc=SimpleNamespace(Player=type('Player',(),{}),Monitor=type('Monitor',(),{}),
                                 LOGINFO=1,getSkinDir=lambda:skin[0])
            gui=SimpleNamespace(Window=lambda _:SimpleNamespace(getProperty=lambda key:pending[0] if key==FONT_RELOAD_PENDING else ''))
            vfs=SimpleNamespace(translatePath=local,exists=lambda p:pathlib.Path(local(p)).exists(),
                                File=lambda p:open(local(p),encoding='utf-8'))
            with patch.dict(sys.modules,dict(xbmc=xbmc,xbmcgui=gui,xbmcaddon=SimpleNamespace(),xbmcvfs=vfs)):
                spec=importlib.util.spec_from_file_location('service_font_profile',ROOT/'service.danmu.overlay/service.py')
                subject=importlib.util.module_from_spec(spec)
                spec.loader.exec_module(subject)
            with patch.object(subject,'verified_emoji_font',lambda path:verified_emoji_font(path,expected)):
                profile=subject.active_font_profile()
                self.assertEqual(profile['medium'][0],EMOJI_ALIASES['medium'])
                pending[0]='1'
                self.assertIsNone(subject.active_font_profile())
                pending[0]=''
                font.write_bytes(b'wrong-font')
                self.assertIsNone(subject.active_font_profile())
                font.write_bytes(b'known-good')
                xml.write_text(BASE,encoding='utf-8')
                self.assertIsNone(subject.active_font_profile())
                xml.write_text(add_emoji_aliases(BASE),encoding='utf-8')
                skin[0]='skin.other'
                self.assertNotIn(EMOJI_ALIASES['medium'],[x[0] for x in subject.active_font_profile().values()])
