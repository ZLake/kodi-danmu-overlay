import sys,pathlib,threading,time,tempfile,json,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"service.danmu.overlay/resources/lib"))
from client import DanmuClient,DanmuError,Cancelled,episode_id,validate_json_shape
from resolver import Media,verified,resolve
from cache import DiskCache
from pipeline import Pipeline,Result
from worker import LatestWorker
from schedule import Layout

def episode(n=3,season=2,eid=200,show="测试剧"):
    return dict(episodeId=eid, animeTitle=f"{show} 第{season}季",
                episodeTitle=f"第{n}集",typeDescription="TV")

class MockHandler(BaseHTTPRequestHandler):
    # Fixtures are entirely synthetic; no actual media or external sources.
    calls=[]
    mode="normal"
    hanging=threading.Event()
    release=threading.Event()
    def log_message(self,*a): pass
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length",0)))
        self.dispatch()
    def do_GET(self): self.dispatch()
    def dispatch(self):
        path=urlsplit(self.path).path
        MockHandler.calls.append(path)
        if not path.startswith("/secret-test/"):
            self.send_error(401); return
        if MockHandler.mode=="redirect":
            self.send_response(302); self.send_header("Location","/other"); self.end_headers();return
        if MockHandler.mode=="hang":
            MockHandler.hanging.set()
            MockHandler.release.wait(5)
            try:
                self.send_response(200);self.end_headers();self.wfile.write(b'{"comments":[]}')
            except (BrokenPipeError,ConnectionResetError):
                pass
            return
        if MockHandler.mode=="slow":
            time.sleep(.3)
            content=b'{"comments":[]}'
            try:
                self.send_response(200);self.end_headers();self.wfile.write(content)
            except BrokenPipeError:
                pass
            return
        if MockHandler.mode=="unbounded":
            self.send_response(200);self.end_headers()
            try:self.wfile.write(b"x"*8192)
            except BrokenPipeError:pass
            return
        if MockHandler.mode=="oversize":
            self.send_response(200); self.send_header("Content-Length","999999999")
            self.end_headers(); return
        if MockHandler.mode=="trickle":
            try:
                for byte in b"HTTP/1.1 200 OK\r\nContent-Length: 15\r\n\r\n":
                    self.wfile.write(bytes([byte]));self.wfile.flush();time.sleep(.06)
            except (BrokenPipeError,ConnectionResetError):pass
            return
        if MockHandler.mode=="business":
            content=b'{ "success": false, "isMatched": false, "animes": [], "comments": [] }'
        elif MockHandler.mode=="malformed":
            content=b"{}"
        elif MockHandler.mode=="empty":
            content=b'{ "success": true, "isMatched": false, "animes": [], "comments": [] }'
        elif MockHandler.mode=="bad":
            content=b"[Script Info]\nASS not expected"
        elif path.endswith("/match"):
            content=json.dumps({"success":True,"isMatched":True,
                "matches":[episode(n=1,season=1,eid=100),episode()]}).encode()
        elif path.endswith("/search/episodes"):
            content=json.dumps({"success":True,"animes":[{
                "animeId":2,"animeTitle":"测试剧 第2季","typeDescription":"TV",
                "episodes":[{"episodeId":200,"episodeTitle":"第3集"}]}]}).encode()
        elif path.endswith("/comment/200"):
            content=json.dumps({"count":2,"comments":[{"p":"1,1,16777215","m":"模拟测试"},
                     {"p":"3,5,16777215","m":"显示正常"}]}).encode()
        else:
            self.send_error(404);return
        self.send_response(200);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(content)));self.end_headers()
        try:self.wfile.write(content)
        except BrokenPipeError:pass

class ClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),MockHandler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base="http://127.0.0.1:%d/secret-test"%cls.server.server_port
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def setUp(self):
        MockHandler.mode="normal";MockHandler.calls.clear()
        self.client=DanmuClient(self.base,max_response=4096)
        self.cancel=threading.Event();self.deadline=time.monotonic()+3
    def test_match_and_comments(self):
        got=self.client.match("测试剧 S02E03",self.cancel,self.deadline)
        self.assertEqual([x["episodeId"] for x in got],[100,200])
        self.assertEqual(len(self.client.comments(200,self.cancel,self.deadline)),2)
        self.assertEqual(self.client.search("测试剧",3,self.cancel,self.deadline)[0]["episodeId"],200)
    def test_no_redirect_or_token_leak(self):
        MockHandler.mode="redirect"
        with self.assertRaises(DanmuError) as ctx:
            self.client.match("x",self.cancel,self.deadline)
        self.assertEqual(str(ctx.exception),"HTTP 302")
        self.assertNotIn("secret-test",str(ctx.exception))
        self.assertEqual(len(MockHandler.calls),1)
    def test_response_cap_and_non_json(self):
        for mode in ["oversize","bad","unbounded"]:
            MockHandler.mode=mode
            with self.assertRaises(DanmuError):
                self.client.match("x",self.cancel,self.deadline)
    def test_short_deadline_sanitized(self):
        MockHandler.mode="slow"
        client=DanmuClient(self.base,socket_timeout=.12)
        started=time.monotonic()
        with self.assertRaises(DanmuError) as ctx:
            client.comments(200,self.cancel,started+.12)
        self.assertLess(time.monotonic()-started,.5)
        self.assertNotIn("secret-test",str(ctx.exception))

    def test_trickling_headers_respect_total_budget(self):
        MockHandler.mode="trickle"
        client=DanmuClient(self.base,socket_timeout=.12)
        started=time.monotonic()
        with self.assertRaisesRegex(DanmuError,"deadline"):
            client.comments(200,self.cancel,started+.3)
        self.assertLess(time.monotonic()-started,.75)

    def test_business_failure_and_malformed_response_are_not_empty(self):
        for mode in ("business","malformed"):
            MockHandler.mode=mode
            for call in (lambda:self.client.match("x",self.cancel,self.deadline),
                         lambda:self.client.search("x",1,self.cancel,self.deadline),
                         lambda:self.client.comments(200,self.cancel,self.deadline),
                         lambda:self.client.check_connection(self.cancel,self.deadline)):
                with self.assertRaises(DanmuError):call()
        MockHandler.mode="empty"
        self.assertEqual(self.client.match("x",self.cancel,self.deadline),[])
        self.assertEqual(self.client.search("x",1,self.cancel,self.deadline),[])
        self.assertTrue(self.client.check_connection(self.cancel,self.deadline))

    def test_match_error_not_misreported_as_no_match(self):
        class Unknown:
            def match(self,*args):raise DanmuError("network or protocol error")
            def search(self,*args):return []
        media=Media("测试剧","分集标题","",2,3,"测试剧.S02E03")
        with self.assertRaises(DanmuError):
            resolve(Unknown(),media,self.cancel,self.deadline)

    def test_worker_cancels_real_blocking_http_header_read(self):
        MockHandler.mode="hang"
        MockHandler.hanging.clear()
        MockHandler.release.clear()
        client=DanmuClient(self.base,socket_timeout=10,require_numeric_host=True)
        def fetch(media,layout,cancel,deadline):
            client.comments(200,cancel,deadline)
            return Result("ready")
        w=LatestWorker(fetch,budget=20)
        try:
            g=w.submit("x",None)
            self.assertTrue(MockHandler.hanging.wait(1))
            start=time.monotonic()
            self.assertTrue(w.close(timeout=.8))
            self.assertLess(time.monotonic()-start,.8)
            self.assertIsNone(w.poll(g))
        finally:
            MockHandler.release.set()
            w.close()

    def test_cancel_before_io(self):
        self.cancel.set()
        with self.assertRaises(Cancelled):
            self.client.match("x",self.cancel,self.deadline)
        self.assertEqual(MockHandler.calls,[])
    def test_pipeline_and_cache_hit(self):
        media=Media("测试剧","分集标题","",2,3,"测试剧.S02E03")
        cfg=Layout(1920,1080,42,64)
        with tempfile.TemporaryDirectory() as temp:
            cache=DiskCache(temp)
            p=Pipeline(self.client,cache)
            result=p.fetch(media,cfg,self.cancel,self.deadline)
            self.assertEqual(result.status,"ready")
            self.assertEqual(result.episode_id,200)
            self.assertEqual(len(result.timeline.events),2)
            count=len(MockHandler.calls)
            result2=p.fetch(media,cfg,self.cancel,self.deadline)
            self.assertEqual(result2.status,"ready")
            self.assertTrue(result2.from_cache)
            self.assertEqual(len(MockHandler.calls),count)
            self.assertEqual(result.timeline.events,result2.timeline.events)
    def test_json_shape_guard_rejects_object_amplification_before_decode(self):
        with self.assertRaisesRegex(DanmuError,"encoding"):
            validate_json_shape('{"comments":[]}'.encode("utf-16"),self.cancel,self.deadline)
        raw=b'{"comments":['+b'{},'*100000+b'{}]}'
        with self.assertRaisesRegex(DanmuError,"structure too large"):
            validate_json_shape(raw,self.cancel,self.deadline)
        normal=json.dumps({"comments":[{"p":"1,1,1","m":'quoted "{}[],:\\\"'}]*40000}).encode()
        validate_json_shape(normal,self.cancel,self.deadline)
        with self.assertRaisesRegex(DanmuError,"structure too large"):
            validate_json_shape(b'['*40+b']'*40,self.cancel,self.deadline)

    def test_invalid_url_or_id(self):
        for url in ["ftp://localhost", "http://a:b@localhost","http://foo/path?token=x"]:
            with self.assertRaises(DanmuError):DanmuClient(url)
        with self.assertRaises(DanmuError):DanmuClient("http://locallab",require_numeric_host=True)
        for value in ["../etc/passwd",True,0,-1,1e12]:
            self.assertIsNone(episode_id(value))

class ResolverTests(unittest.TestCase):
    def test_never_choose_wrong_episode(self):
        m=Media("测试剧","分集标题","",2,3,"测试剧.S02E03")
        for i in (episode(3,1),episode(1,2),episode(3,2,100,"其他剧"),
                  {"episodeId":999,"episodeTitle":"第3集","animeTitle":"测试剧"}):
            self.assertIsNone(verified(m,i))
        self.assertEqual(verified(m,episode()),200)
    def test_conflicting_explicit_episode_or_season_tokens(self):
        m=Media("测试剧","title","",1,3,"x")
        for title in ("第3集 Episode 4","S01E03 Episode 4","第3集S02E03"):
            i=episode(season=1);i["episodeTitle"]=title
            self.assertIsNone(verified(m,i),title)

    def test_chinese_season(self):
        m=Media("测试剧","分集标题","",2,3,"x")
        i=episode()
        i["animeTitle"]="测试剧 第二季"
        i["episodeTitle"]="Episode 03"
        self.assertEqual(verified(m,i),200)
    def test_season_one_no_explicit_season(self):
        m=Media("测试剧","title","",1,1,"x")
        self.assertEqual(verified(m,dict(animeTitle="测试剧",episodeId=1,
                                         episodeTitle="第1话",typeDescription="TV")),1)
    def test_movie_validation(self):
        m=Media("","测试电影","Test Movie",-1,-1,"x")
        i=dict(animeTitle="测试电影",episodeId=1,episodeTitle="正片",typeDescription="MV")
        self.assertIsNone(verified(m,i))
        i["typeDescription"]="电影"
        self.assertEqual(verified(m,i),1)
    def test_no_metadata_no_movie(self):
        m=Media("","测试剧","",-1,0,"x")
        i=dict(animeTitle="测试剧",episodeId=1,episodeTitle="正片",typeDescription="电影")
        self.assertIsNone(verified(m,i))

class CacheTests(unittest.TestCase):
    def test_ttl_lru_file_bounds_and_unrelated_data(self):
        with tempfile.TemporaryDirectory() as temp:
            now=[100]
            cache=DiskCache(temp,max_entries=2,max_bytes=4096,clock=lambda:now[0])
            keys=[cache.key("source",i) for i in range(4)]
            unrelated=pathlib.Path(temp)/"keep.txt";unrelated.write_text("keep")
            self.assertTrue(cache.put(keys[0],[1],5))
            self.assertTrue(cache.put(keys[1],[2],5))
            self.assertEqual(cache.get(keys[0]),[1])
            self.assertTrue(cache.put(keys[2],[3],15))
            self.assertEqual(len(list(pathlib.Path(temp).glob("dm_*.json"))),2)
            self.assertIsNone(cache.get(keys[1]))
            now[0]+=6
            self.assertIsNone(cache.get(keys[0]))
            self.assertEqual(cache.get(keys[2]),[3])
            self.assertTrue(unrelated.exists())
    def test_corrupt_cache_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            cache=DiskCache(temp)
            key=cache.key("x")
            p=pathlib.Path(temp)/("dm_"+key+".json");p.write_text("broken")
            self.assertIsNone(cache.get(key))
            self.assertTrue(cache.put(key,{"x":1},60))
            self.assertEqual(cache.get(key),{"x":1})
    def test_local_cache_amplification_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            cache=DiskCache(temp)
            key=cache.key("x")
            p=pathlib.Path(temp)/("dm_"+key+".json")
            p.write_bytes(b'{"schema":1,"expires":9999999999,"value":['+b'{},'*100000+b'{}]}')
            self.assertIsNone(cache.get(key))

    def test_cache_keys_no_delimiter_collision(self):
        self.assertNotEqual(DiskCache.key("a|b","c"),DiskCache.key("a","b|c"))

class WorkerTests(unittest.TestCase):
    def test_latest_wins_stale_results_discarded(self):
        old_started=threading.Event()
        old_release=threading.Event()
        def fetch(media,layout,cancel,deadline):
            if media=="old":
                old_started.set()
                old_release.wait(1)
            return Result("ready",detail=media)
        w=LatestWorker(fetch,budget=3)
        try:
            gen1=w.submit("old",None)
            self.assertTrue(old_started.wait(1))
            started=time.perf_counter()
            gen2=w.submit("new",None)
            self.assertLess(time.perf_counter()-started,0.05)
            end=time.monotonic()+1
            r=None
            while time.monotonic()<end and r is None:
                r=w.poll(gen2);time.sleep(.005)
            self.assertEqual(r.detail,"new")
            old_release.set()
            self.assertIsNone(w.poll(gen1))
        finally:
            old_release.set()
            self.assertTrue(w.close())
    def test_pending_bounded_under_rapid_seek(self):
        release=threading.Event()
        count=[0]
        def fetch(media,layout,cancel,deadline):
            count[0]+=1
            release.wait(1)
            return Result("ready",detail=str(media))
        w=LatestWorker(fetch,budget=3)
        try:
            for i in range(1000):
                g=w.submit(i,None)
                stat=w.stats()
                self.assertLessEqual(stat["pending"],1)
                self.assertLessEqual(stat["running"],2)
            release.set()
            end=time.monotonic()+2
            r=None
            while time.monotonic()<end and r is None:
                r=w.poll(g);time.sleep(.005)
            self.assertEqual(r.detail,"999")
            self.assertLess(count[0],10)
        finally:
            release.set()
            self.assertTrue(w.close())
    def test_cancel_suppresses_result(self):
        release=threading.Event()
        started=threading.Event()
        def fetch(*args):
            started.set();release.wait(1)
            return Result("ready")
        w=LatestWorker(fetch,budget=3)
        try:
            g=w.submit("x",None); self.assertTrue(started.wait(.5))
            w.cancel();release.set();time.sleep(.02)
            self.assertIsNone(w.poll(g))
        finally:
            release.set(); self.assertTrue(w.close())

if __name__=="__main__":unittest.main()
