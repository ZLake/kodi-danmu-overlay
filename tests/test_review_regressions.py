"""Targeted regressions for independent review findings."""
import pathlib,sys,time,threading,unittest
from unittest.mock import Mock
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"service.danmu.overlay/resources/lib"))
from service_support import safe_filename,media_from_item
from resolver import Media,verified,_accept,resolve
from pipeline import Pipeline,Result
from client import DanmuError,DanmuClient
from schedule import Layout,Timeline
from controller import OverlayController,Style,build_fetch
from test_controller import FakeWorker

class MatchingPrivacyTests(unittest.TestCase):
    def test_remote_paths_never_become_match_candidates(self):
        secret="path-credential-example"
        for path in [f"https://example.test/media/{secret}.mkv",
                     f"plugin://example.addon/{secret}",f"smb://user:secret@host/share/{secret}.mkv",
                     f"\\\\server\\share\\{secret}.mkv",f"special://profile/{secret}/file.mkv",
                     f"https://example.test/{secret}?auth=token|Authorization=abc"]:
            self.assertEqual(safe_filename(path),"")
            media=media_from_item(dict(type="episode",showtitle="Series",title="Episode",season=1,episode=1,file=path))
            self.assertTrue(media)
            self.assertEqual(media.filename,"")
            self.assertTrue(all(secret not in c for c in media.candidates()))
        self.assertEqual(safe_filename("/mnt/media/Example.mkv"),"Example.mkv")
        self.assertEqual(safe_filename("C:\\Media\\Example.mkv"),"Example.mkv")
        self.assertIsNone(media_from_item(dict(type="movie",title=f"https://example.test/{secret}")))

    def test_movie_year_known_and_ambiguous_missing_year(self):
        old=dict(episodeId=1,animeTitle="Example (1980)【电影】from bilibili",typeDescription="电影",episodeTitle="Example")
        new=dict(episodeId=2,animeTitle="Example (2020)【电影】from bilibili",typeDescription="电影",episodeTitle="Example")
        missing=dict(episodeId=3,animeTitle="Example",typeDescription="电影",episodeTitle="Example")
        conflict=dict(new,year=1990)
        input_item=dict(type="movie",id=54321,title="Example",year=2020)
        m=media_from_item(input_item)
        self.assertEqual(m.year,2020)
        self.assertEqual(m.item_id,54321)
        self.assertEqual(_accept(m,[old,new,missing,conflict]),[2])
        self.assertIn("2020",m.candidates()[0])
        unknown=media_from_item(dict(input_item,year=0))
        self.assertEqual(_accept(unknown,[old,new]),[])
        self.assertEqual(_accept(unknown,[new,missing]),[])
        c=Mock();c.match.return_value=[old,new]
        self.assertEqual(resolve(c,unknown,threading.Event(),time.monotonic()+1),[])
        c.search.assert_not_called()

    def test_conflicting_episode_number_rejected(self):
        m=Media("Series","Episode","",1,3,"")
        x=dict(episodeId=1,animeTitle="Series",typeDescription="anime")
        for label in ("S01E04 第3集","第3集 S01E04","Episode 4 第3集","第3集 第4集"):
            self.assertIsNone(verified(m,dict(x,episodeTitle=label)),label)
        self.assertEqual(verified(m,dict(x,episodeTitle="S01E03 第3集")),1)
        self.assertIsNone(verified(m,dict(x,episodeTitle="S02E03 第3集")))

    def test_connection_probe_contains_no_media_metadata(self):
        c=DanmuClient("http://127.0.0.1:1234")
        c._request=Mock(return_value={"animes":[]})
        self.assertTrue(c.check_connection(threading.Event(),time.monotonic()+1))
        self.assertIn("__danmu_overlay_connectivity_probe__",c._request.call_args.args[1])
        c._request.return_value={}
        with self.assertRaises(DanmuError):c.check_connection(threading.Event(),time.monotonic()+1)

class FakeCache:
    def __init__(self):self.values={}
    def key(self,*args):return repr(args)
    def get(self,key,*args):return self.values.get(key)
    def put(self,key,value,ttl):self.values[key]=value

class PipelineStatusTests(unittest.TestCase):
    def setUp(self):
        self.cfg=Layout(1920,1080,30,49)
        self.media=Media("Series","Episode","",1,1,"")
        self.client=Mock(source_id="test-source")
        self.client.match.return_value=[
           dict(episodeId=11,animeTitle="Series",episodeTitle="第1集",typeDescription="anime"),
           dict(episodeId=12,animeTitle="Series",episodeTitle="第1集",typeDescription="anime")]
        self.cache=FakeCache()
    def fetch(self):
        return Pipeline(self.client,self.cache).fetch(self.media,self.cfg,threading.Event(),time.monotonic()+5)
    def test_all_unavailable_not_empty(self):
        self.client.comments.side_effect=DanmuError("HTTP 503")
        self.assertEqual(self.fetch().status,"error")
        self.assertFalse(any("v2-match" in k for k in self.cache.values))
    def test_filtered_source_falls_back_to_visible(self):
        self.client.comments.side_effect=[[{"p":"1,4,16777215","m":"bottom"}],[{"p":"1,1,16777215","m":"normal"}]]
        r=self.fetch()
        self.assertEqual(r.status,"ready")
        self.assertEqual(r.episode_id,12)
        self.assertEqual(self.client.comments.call_count,2)
        self.assertTrue(any("v2-match" in k and v==12 for k,v in self.cache.values.items()))
    def test_only_filtered_source_no_renderer_no_match_cache(self):
        self.client.comments.return_value=[{"p":"1,4,16777215","m":"bottom"}]
        r=self.fetch()
        self.assertEqual(r.status,"filtered")
        self.assertFalse(r.timeline.events)
        self.assertFalse(any("v2-match" in k for k in self.cache.values))
        worker=FakeWorker()
        renderer=Mock()
        ctl=OverlayController(worker,renderer)
        ctl.begin(self.media,self.cfg,Style("font13",204))
        worker.ready[ctl.generation]=r
        ctl.tick(1,1)
        self.assertEqual(ctl.status,"filtered")
        renderer.assert_not_called()
        # Even a malformed ready result with zero layout events must not allocate.
        ctl.begin(self.media,self.cfg,Style("font13",204))
        worker.ready[ctl.generation]=Result("ready",Timeline([],{}))
        ctl.tick(1,1)
        self.assertEqual(ctl.status,"filtered")
        renderer.assert_not_called()
        ctl.close()
