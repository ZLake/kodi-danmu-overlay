import pathlib
import sys
import unittest
import threading
from xml.etree import ElementTree as ET

BASE = pathlib.Path(__file__).resolve().parents[1]/"service.danmu.overlay"
sys.path.insert(0, str(BASE/"resources/lib"))
from service_support import Settings, Signals, media_from_item, safe_filename


class ServiceSupportTests(unittest.TestCase):
    def test_url_tokens_never_become_filename(self):
        self.assertEqual(safe_filename("http://host/Videos/123/stream.mkv?api_key=secret"), "")
        self.assertEqual(safe_filename("http://host/abc/Name%20S01E02.mkv?api_key=secret|Header=secret"), "")
        self.assertEqual(safe_filename("/mnt/videos/Test.mkv"), "Test.mkv")
        self.assertEqual(safe_filename(r"C:\Media\Test.mkv"), "Test.mkv")
        self.assertFalse(safe_filename("https://host/ab12345678901234567.mkv"))

    def test_metadata_strict(self):
        movie = media_from_item({"type":"movie","title":"Example","file":"https://host/stream.mkv?k=secret"})
        self.assertEqual(movie.episode,-1)
        self.assertEqual(movie.filename,"")
        item = {"type":"episode","showtitle":"剧","season":2,"episode":11,"title":"标题","file":"/剧/S02E11.mkv"}
        ep = media_from_item(item)
        self.assertEqual((ep.show,ep.season,ep.episode,ep.filename),("剧",2,11,"S02E11.mkv"))
        self.assertIsNone(media_from_item(dict(item,episode=-1)))
        self.assertIsNone(media_from_item(dict(item,showtitle="")))
        self.assertIsNone(media_from_item({"type":"unknown","title":"anything"}))

    def test_default_disabled_and_font_ranges(self):
        cfg = Settings.read(lambda key:"")
        self.assertFalse(cfg.enabled)
        self.assertEqual(cfg.url,"")
        self.assertEqual(cfg.font_size,"small")
        self.assertEqual(cfg.opacity,80)
        self.assertEqual(cfg.layout_style(1920,1080)[1].font,"font13")
        for font in ("small","medium","large"):
            for area in ("25","33","40","50"):
                values = {"enabled":"true","api_url":"http://192.168.1.2:1234/token",
                          "font_size":font,"area":area,"opacity":"30"}
                cfg = Settings.read(lambda key:values.get(key,""))
                layout, style = cfg.layout_style(1920,1080)
                self.assertEqual(style.alpha,76)
                self.assertEqual(layout.bottom_rows,0)
                self.assertEqual(style.pool_size,24)
        broken = Settings.read(lambda key:"invalid")
        self.assertEqual(broken.density,8)

    def test_signals_coalesce_and_clear(self):
        s = Signals()
        threads = [threading.Thread(target=lambda e=e:[s.mark(e) for _ in range(500)])
                   for e in ("opening","started","ended","reset","settings")]
        for t in threads:t.start()
        for t in threads:t.join()
        events=s.take()
        self.assertTrue(all((events.opening,events.started,events.ended,events.reset,events.settings)))
        self.assertEqual(events.epoch,1500)
        empty=s.take()
        self.assertFalse(any((empty.opening,empty.started,empty.ended,empty.reset,empty.settings)))
        self.assertEqual(empty.epoch,1500)
        self.assertEqual(s.epoch(),1500)

    def test_declared_settings_and_service(self):
        root=ET.parse(BASE/"resources/settings.xml").getroot()
        defaults={s.attrib["id"]:s.findtext("default",default="") or "" for s in root.iter("setting")}
        cfg=Settings.read(lambda key:defaults[key])
        self.assertFalse(cfg.enabled)
        self.assertEqual(cfg.layout_style(1920,1080)[1].alpha,204)
        addon=ET.parse(BASE/"addon.xml").getroot()
        self.assertTrue(any(e.get("point")=="xbmc.service" and e.get("library")=="service.py" for e in addon.findall("extension")))
        self.assertTrue((BASE/"service.py").exists())


if __name__=="__main__":unittest.main()

class LiveLogVarFormatTests(unittest.TestCase):
    def test_observed_provider_labels_are_verified(self):
        from resolver import Media, verified, _accept
        m=Media("间谍过家家","行动代号“枭”","",1,1,"")
        def item(i,anime,ep,kind="动漫"):
            return {"episodeId":i,"animeTitle":anime,"episodeTitle":ep,"typeDescription":kind}
        a=item(4,"间谍过家家(2022)【动漫】from bilibili","【bilibili1】 第1话 任务1 <枭>行动")
        b=item(5,"间谍过家家（国语版）(2022)【动漫】from bilibili","【bilibili1】 第1话 任务1 <枭>行动")
        c=item(10,"间谍过家家 第1季（日语版）(2022)【2D动漫】from tencent","【qq】 间谍过家家 第1季[日语版] 第1话 “枭”行动")
        wrong=[
            item(2,"间谍过家家 第二季(2023)【动漫】from bilibili","【bilibili1】 第26话 任务26"),
            item(8,"间谍过家家 第2季（日语版）(2023)【2D动漫】from tencent","【qq】 间谍过家家 第2季[日语版] 第1话"),
            item(13,"间谍过家家合集(2022)【动漫】from youku","【youku】 第1集"),
            item(1,"间谍过家家 代号：白(2024)【电影】from bilibili","【bilibili1】 原版","电影"),
            item(18,"间谍过家家(2022)【动漫】from bilibili","【bilibili1】 第1话 第2话"),
        ]
        self.assertEqual([verified(m,x) for x in (a,b,c)],[4,5,10])
        self.assertTrue(all(verified(m,x) is None for x in wrong))
        self.assertEqual(_accept(m,[b,a,c]+wrong),[4,10,5])
        m2=Media("间谍过家家","分集","",2,1,"")
        self.assertEqual(verified(m2,wrong[1]),8)
        self.assertIsNone(verified(m2,a))

    def test_movie_provider_suffix(self):
        from resolver import Media, verified
        m=Media("","间谍过家家 代号：白","",-1,-1,"")
        self.assertEqual(verified(m,{"episodeId":1,"animeTitle":"间谍过家家 代号：白(2024)【电影】from bilibili","episodeTitle":"【bilibili1】 原版","typeDescription":"电影"}),1)

class PauseFreezeTests(unittest.TestCase):
    def setUp(self):
        from schedule import Comment, Layout, compile_timeline
        from test_schedule import FakeControl, FakeWindow
        from renderer import NativeRenderer
        from driver import Driver
        self.win=FakeWindow()
        cfg=Layout(1920,1080,30,49,area=.33)
        timeline=compile_timeline([Comment(.5,1,0xffffff,"scroll"),
                                   Comment(.6,5,0xffffff,"top"),
                                   Comment(1.1,1,0xffffff,"next")],cfg)
        self.r=NativeRenderer(self.win,FakeControl,"font13",200,24,49)
        self.d=Driver(timeline,self.r)
        self.d.tick(0,0)
        for i in range(1,21):
            self.d.tick(i/20,i/20)
        self.assertEqual(len(self.r.active),2)

    def tearDown(self):
        self.r.close()

    def test_pause_measures_video_position_not_wall_clock(self):
        self.d.tick(1.02,1.02,False,paused=True)
        self.assertEqual(len(self.r.active),2)
        self.assertTrue(self.r.frozen)
        snapshot=[(e[2].position,e[2].text,e[2].animation) for e in self.r.active]
        self.assertTrue(all(not e[2].animation for e in self.r.active))
        self.d.tick(1.02,600,False,paused=True)
        self.assertEqual(snapshot,[(e[2].position,e[2].text,e[2].animation) for e in self.r.active])
        self.d.tick(1.03,600.01,True)
        self.assertFalse(self.r.frozen)
        self.assertEqual(len(self.r.active),2)
        scroll=next(e for e in self.r.active if e[3].mode==1)
        self.assertTrue(scroll[2].animation)
        self.assertEqual(scroll[2].position,(scroll[3].x_at(1.03),scroll[3].y))
        self.assertIn("time=%d"%round((scroll[3].end-1.03)*1000),scroll[2].animation[0][1])
        self.d.tick(1.13,600.11,True)
        self.assertEqual(len(self.r.active),3)

    def test_seek_during_pause_drops_frozen_labels(self):
        self.d.tick(1.02,1.02,False,paused=True)
        self.d.tick(10,2,False,paused=True)
        self.assertFalse(self.r.active)
        self.assertFalse(self.r.frozen)
        self.d.tick(10.01,3,True)
        self.assertFalse(self.r.active)

    def test_resume_after_seek_without_event_drops_frozen_labels(self):
        self.d.tick(1.02,1.02,False,paused=True)
        self.d.tick(10,10,True)
        self.assertFalse(self.r.active)
        self.assertFalse(self.r.frozen)

    def test_explicit_reset_clears_frozen_labels_and_cursor(self):
        self.d.tick(1.02,1.02,False,paused=True)
        self.d.reset()
        self.assertFalse(self.r.active)
        self.assertFalse(self.r.frozen)
        self.d.tick(1.02,10,False,paused=True)
        self.assertFalse(self.r.active)
