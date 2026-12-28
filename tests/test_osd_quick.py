import pathlib, sys, unittest
from xml.etree import ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE=ROOT/"service.danmu.overlay"
sys.path.insert(0,str(BASE/"resources/lib"))
from service_support import overlay_visible, quick_value, QUICK_FIELDS
from skin_patch import patch, ACTION, MARKER
import test_controller

class OSDTests(unittest.TestCase):
    def test_video_dialogs(self):
        for d in (0, 9999, 12005, 12901, 10115, 10104, 10114, 10142):
            self.assertTrue(overlay_visible(12005,d))
        self.assertFalse(overlay_visible(10000,12901))
        self.assertFalse(overlay_visible(12005,13000))
        self.assertTrue(overlay_visible(12005,13000,True))
        self.assertFalse(overlay_visible(12005,10100,True))
        self.assertFalse(overlay_visible(10000,13003,True))

    def test_quick_values(self):
        values = {f[0]:f[2][0] for f in QUICK_FIELDS}
        get=lambda key:values.get(key,"")
        for field in QUICK_FIELDS:
            self.assertEqual(quick_value(get,field,-1)[0],field[2][0])
            self.assertEqual(quick_value(get,field,1)[0],field[2][1])
            values[field[0]]=field[2][-1]
            self.assertEqual(quick_value(get,field,1)[0],field[2][-1])
            self.assertEqual(quick_value(get,field,1,True)[0],field[2][0])

    def test_skin_split_adjacency_and_unrelated_content(self):
        refs=ROOT/"tests/fixtures"
        self.source=(refs/"skin_contract.xml").read_text()
        self.defaults=(refs/"skin_defaults.xml").read_text()
        result=patch(self.source,self.defaults)
        self.assertEqual(result.count(MARKER),3)
        self.assertEqual(patch(result,self.defaults),result)
        old,new=ET.fromstring(self.source),ET.fromstring(result)
        for e, n in zip(old,new):
            if e.get("name") not in ("OSD1","OSD2"):
                # Exact structure for every unrelated include, including OSD3.
                self.assertEqual(ET.tostring(e),ET.tostring(n))
        for name,oldid,newid,width in (("OSD1","3","8991",216),("OSD2","3","8992",140),("OSD2","230","8993",200)):
            group=new.find("include[@name='"+name+"']").find(".//control[@id='100']")
            children=group.findall("control")
            index=next(i for i,c in enumerate(children) if c.get("id")==oldid)
            subs,danmu=children[index:index+2]
            self.assertEqual(danmu.get("id"),newid)
            self.assertEqual(subs.findtext("onclick"),"Action(ShowSubtitles)")
            self.assertEqual(danmu.findtext("onclick"),ACTION)
            controls=children[index-2:index+2]
            self.assertEqual(sum(int(c.findtext("width")) for c in controls),3*width)
            self.assertTrue(all(c.findtext("textoffsetx")=="0" for c in controls))
        with self.assertRaises(ValueError):
            patch(self.source.replace("Action(ShowSubtitles)","Action(Unknown)",1),self.defaults)
        with self.assertRaises(ValueError):
            patch(self.source,self.defaults.replace('>200</constant>','>199</constant>'))

    def test_reference_skin_if_available(self):
        refs=ROOT/"references/arctic-osd"
        if not (refs/"Includes_OSD.xml").exists():
            self.skipTest("optional local upstream reference is not distributed")
        original=(refs/"Includes_OSD.xml").read_text()
        defaults=(refs/"Defaults.xml").read_text()
        self.assertEqual(patch(original,defaults).count(MARKER),3)

    def test_panel_navigation(self):
        root=ET.parse(BASE/"resources/skins/Default/1080i/DanmuQuickMenu.xml").getroot()
        ids={c.get("id") for c in root.iter("control") if c.get("type")=="button"}
        self.assertEqual(ids,{"410","411","412","413","414","415","419"})
        for c in root.iter("control"):
            if c.get("type")=="button":
                self.assertTrue(all(c.findtext(tag) in ids for tag in ("onup","ondown","onleft","onright")))

class OSDControllerTests(unittest.TestCase):
    def setUp(self):
        test_controller.ControllerTests.setUp(self)

    def ready(self):
        test_controller.ControllerTests.ready(self)

    def tearDown(self):
        self.ctrl.close()

    def test_paused_style_change_while_osd_open(self):
        from controller import Style
        self.ctrl.begin(self.media,self.layout,self.style);self.ready()
        for i in range(1,31):
            self.ctrl.tick(i*.05,i*.05)
        n=len(self.ctrl.renderer.active)
        self.assertGreater(n,0)
        self.ctrl.tick(1.5,1.5,False,overlay_visible(12005,12901),paused=True)
        self.assertEqual(len(self.ctrl.renderer.active),n)
        self.ctrl.tick(1.5,10,False,overlay_visible(12005,13000,True),paused=True)
        self.assertEqual(len(self.ctrl.renderer.active),n)
        self.assertTrue(self.ctrl.renderer.frozen)
        before=len(self.worker.pending)
        self.ctrl.reconfigure(self.layout,Style("font13",128))
        self.ctrl.tick(1.5,10.01,False,True,paused=True)
        self.assertEqual(len(self.worker.pending),before)
        self.assertTrue(self.ctrl.renderer.frozen)
        self.assertGreater(len(self.ctrl.renderer.active),0)
        self.assertEqual(self.ctrl.renderer.pool[0].style["textColor"],"0x80FFFFFF")
        self.ctrl.close()

    def test_explicit_resync_reframes_at_current_video_time(self):
        self.ctrl.begin(self.media,self.layout,self.style);self.ready()
        for i in range(1,31):
            self.ctrl.tick(i*.05,i*.05)
        self.ctrl.tick(1.5,1.5,False,True,paused=True)
        self.ctrl.tick(8,8,True,True,resync=True)
        self.assertFalse(self.ctrl.renderer.frozen)
        self.assertEqual(self.ctrl.driver.last_time,8)
        self.assertTrue(all(entry[3].t<=8<entry[3].end for entry in self.ctrl.renderer.active))
        self.assertTrue(self.ctrl.renderer.active)
        self.ctrl.close()
