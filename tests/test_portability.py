import pathlib,sys,unittest
from xml.etree import ElementTree as ET
BASE=pathlib.Path(__file__).resolve().parents[1]/"service.danmu.overlay"
sys.path.insert(0,str(BASE/"resources/lib"))
from skin_fonts import pick_fonts
from service_support import Settings, QUICK_FIELDS, quick_value
from client import DanmuClient, DanmuError

def fonts(rows):
    return "<fontset>"+"".join("<font><name>%s</name><size>%s</size></font>"%(n,s) for n,s in rows)+"</fontset>"

class PortabilityTests(unittest.TestCase):
    def test_skin_specific_names_and_resolution(self):
        xml="<fonts>"+fonts([("SmallText",20),("Body",25),("Title",32),("Icon",25)])+"</fonts>"
        result=pick_fonts(xml,720)
        self.assertEqual([result[s][0] for s in ("small","medium","large")],["SmallText","Body","Title"])
        self.assertAlmostEqual(result["large"][1],48/1080)

    def test_only_aliases_common_to_fontsets(self):
        xml="<fonts>"+fonts([("shared",32),("font13",30)])+fonts([("shared",32),("other",38)])+"</fonts>"
        self.assertEqual({v[0] for v in pick_fonts(xml).values()},{"shared"})
        self.assertEqual(pick_fonts("invalid"),{})

    def test_settings_and_secure_hostname_opt_in(self):
        settings=Settings.read(lambda _: "")
        self.assertFalse(settings.allow_hostname)
        values={"allow_hostname":"true","api_url":"https://danmu.example.test/prefix"}
        settings=Settings.read(lambda k:values.get(k,""))
        self.assertTrue(settings.allow_hostname)
        self.assertEqual(DanmuClient(settings.url,require_numeric_host=False).host,"danmu.example.test")
        with self.assertRaises(DanmuError):
            DanmuClient(settings.url,require_numeric_host=True)
        # Configurable names do not enable redirected tokens or userinfo.
        with self.assertRaises(DanmuError):
            DanmuClient("https://secret@danmu.example.test/")

    def test_localization_all_ids_have_en_and_zh(self):
        labels={32400,32401,32402,32403,32409}
        for _,label,_,options in QUICK_FIELDS:
            labels.add(label)
            labels.update(v for v in options if isinstance(v,int))
        for locale in ("en_gb","zh_cn"):
            source=(BASE/"resources/language"/("resource.language."+locale)/"strings.po").read_text()
            for n in labels:
                self.assertEqual(source.count('msgctxt "#%d"'%n),1,n)
        value,label=quick_value(lambda k:"true" if k=="enabled" else "",QUICK_FIELDS[0],localize=lambda i:"translated-"+str(i))
        self.assertEqual(value,"true")
        self.assertEqual(label,"translated-32404     translated-32406")

    def test_no_personal_defaults(self):
        root=ET.parse(BASE/"resources/settings.xml").getroot()
        self.assertIsNone(root.find(".//setting[@id='api_url']/default").text)
        self.assertEqual(root.findtext(".//setting[@id='enabled']/default"),"false")
