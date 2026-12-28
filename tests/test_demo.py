import sys, pathlib, types, importlib.util, unittest, time
from unittest.mock import patch
from test_schedule import FakeControl,FakeWindow

ADDON=pathlib.Path(__file__).resolve().parents[1]/"service.danmu.overlay"

class FakeClock:
    def __init__(self):self.t=0.0
    def monotonic(self):return self.t
    def process_time(self):return self.t*.10
    def thread_time(self):return self.t*.005
    def perf_counter_ns(self):return time.perf_counter_ns()
    def perf_counter(self):return time.perf_counter()

class DemoTests(unittest.TestCase):
    def setup_demo(self,fullscreen=True,stop_after=60):
        clock=FakeClock()
        logs=[]
        win=FakeWindow()
        win.getWidth=lambda:1920
        win.getHeight=lambda:1080
        class Player:
            def __init__(self): pass
            def isPlayingVideo(self): return clock.t<stop_after
            def getTime(self):return clock.t
        class Monitor:
            def abortRequested(self):return False
            def waitForAbort(self,seconds):clock.t+=seconds;return False
        xbmc=types.SimpleNamespace(Player=Player,Monitor=Monitor,
                LOGINFO=0,LOGERROR=1,log=lambda msg,level:logs.append(msg),
                getInfoLabel=lambda name:"60" if name=="System.FPS" else "fixture",
                getCondVisibility=lambda name:False)
        xbmcgui=types.SimpleNamespace(Window=lambda _:win,
                  ControlLabel=FakeControl,getCurrentWindowId=lambda:12005 if fullscreen else 10000)
        with patch.dict(sys.modules,{"xbmc":xbmc,"xbmcgui":xbmcgui}):
            spec=importlib.util.spec_from_file_location("demo_test",ADDON/"demo.py")
            mod=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        mod.time=clock
        return mod,logs,win

    def test_full_a_b_a_and_cleanup(self):
        mod,logs,win=self.setup_demo()
        mod.main()
        self.assertTrue(any("PHASE baseline" in x for x in logs))
        self.assertTrue(any("PHASE small" in x and "shown=" in x for x in logs))
        self.assertTrue(any("PHASE large" in x for x in logs))
        self.assertTrue(any("PHASE recovery" in x for x in logs))
        self.assertFalse(any("FAIL" in x for x in logs))
        self.assertFalse(win.controls)
        self.assertTrue(logs[-1].endswith("END"))

    def test_interrupted_playback_cleanup(self):
        mod,logs,win=self.setup_demo(stop_after=13)
        mod.main()
        self.assertFalse(win.controls)
        self.assertTrue(logs[-1].endswith("END"))
        self.assertFalse(any("FAIL" in x for x in logs))

    def test_no_fullscreen_no_controls(self):
        mod,logs,win=self.setup_demo(fullscreen=False)
        mod.main()
        self.assertFalse(win.controls)
        self.assertEqual(len(logs),1)
        self.assertIn("requires fullscreen",logs[0])

if __name__=="__main__":unittest.main()
