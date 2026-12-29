import pathlib, sys, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'service.danmu.overlay/resources/lib'))
from emote_tags import normalize_emote_tags, EMOTE_TAGS
from emoji_bmp import EMOJI_BMP, display_text
from schedule import normalize, compile_timeline, Layout, estimated_width

class EmoteTests(unittest.TestCase):
    def test_known_and_repeated(self):
        self.assertEqual(normalize_emote_tags("［EMO了］［EMO了］［EMO了］"), "😔😔😔")
        self.assertEqual(normalize_emote_tags("[打call了]〖打CALL了〗［打call了］"), "🙌🙌🙌")
        self.assertEqual(normalize_emote_tags("狗头 [狗头]"), "狗头 🐶")
    def test_unknown_markup_and_brackets(self):
        for value in ("［3］", "［COLOR red］", "[N刷]", "[不存在]", "[EMO了］", "[EMO了\n]", "〖打卡-打〗"):
            self.assertEqual(normalize_emote_tags(value), value)
    def test_width_matches_semantic_text_and_default_is_unchanged(self):
        comments=normalize([{"p":"1,1,16777215","m":"好看［EMO了］［EMO了］［EMO了］"}])
        before=comments[0].text
        base=Layout(1920,1080,38,63)
        dedicated=Layout(1920,1080,38,63,emoji_font=True)
        original=compile_timeline(comments,base).events[0]
        mapped=compile_timeline(comments,dedicated).events[0]
        self.assertEqual(original.text,before)
        self.assertEqual(comments[0].text,before)
        self.assertEqual(mapped.text,"好看😔😔😔")
        self.assertEqual(mapped.width,estimated_width(mapped.text,38,True))
        self.assertLess(mapped.width,original.width)
        self.assertEqual(display_text(mapped.text), "好看"+chr(EMOJI_BMP[ord("😔")])*3)
    def test_supported_supplemental_glyphs(self):
        for value in EMOTE_TAGS.values():
            for char in value:
                if ord(char)>0xffff:
                    self.assertIn(ord(char), EMOJI_BMP)
