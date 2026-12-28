import pathlib,sys,unittest,threading,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"service.danmu.overlay/resources/lib"))
from schedule import *
from pipeline import Result
from controller import *
from resolver import Media
from worker import LatestWorker
from test_schedule import FakeControl,FakeWindow
from renderer import NativeRenderer

class FakeWorker:
    def __init__(self):
        self.generation=0
        self.pending=[]
        self.ready={}
        self.closed=False
    def submit(self,media,layout):
        self.generation+=1
        self.pending.append((self.generation,media,layout))
        return self.generation
    def cancel(self):self.generation+=1;self.ready.clear()
    def poll(self,generation):return self.ready.pop(generation,None)
    def close(self):self.closed=True;return True

class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.worker=FakeWorker()
        self.win=FakeWindow()
        self.comments=tuple(Comment(i*.5,SCROLL,0xffffff,"测试弹幕") for i in range(80))
        self.layout=Layout(1920,1080,42,65,area=.33,max_active=24)
        self.style=Style("font13",220)
        self.media=Media("测试剧","测试标题","",1,3,"x")
        self.created=[]
        def factory(layout,style):
            r=NativeRenderer(self.win,FakeControl,style.font,style.alpha,
                             style.pool_size,layout.row_height)
            self.created.append(r)
            return r
        self.ctrl=OverlayController(self.worker,factory)

    def ready(self):
        g=self.ctrl.generation
        self.worker.ready[g]=Result("ready",compile_timeline(self.comments,self.layout),
                                   self.comments,100)
        self.ctrl.tick(0,0)

    def test_loading_does_not_allocate_gui(self):
        self.ctrl.begin(self.media,self.layout,self.style)
        self.ctrl.tick(0,0)
        self.assertEqual(self.ctrl.status,"loading")
        self.assertFalse(self.win.controls)
        self.ready()
        self.assertEqual(len(self.win.controls),24)
        self.ctrl.end()
        self.assertFalse(self.win.controls)

    def test_style_only_no_network_or_replan(self):
        self.ctrl.begin(self.media,self.layout,self.style);self.ready()
        before=len(self.worker.pending)
        self.ctrl.reconfigure(self.layout,Style("font13",128))
        self.assertFalse(self.win.controls)
        self.ctrl.tick(1,1)
        self.assertEqual(len(self.worker.pending),before)
        self.assertEqual(self.win.controls[0].style["textColor"],"0x80FFFFFF")
        self.ctrl.end()

    def test_layout_change_reuses_existing_comments(self):
        self.ctrl.begin(self.media,self.layout,self.style);self.ready()
        self.ctrl.reconfigure(Layout(1920,1080,50,80),Style("font30",128))
        self.assertTrue(isinstance(self.worker.pending[-1][1],Replan))
        self.assertEqual(self.worker.pending[-1][1].comments,self.comments)
        self.assertFalse(self.win.controls)
        self.ctrl.close()

    def test_rapid_layout_changes_during_fetch_do_not_repeat_network(self):
        self.ctrl.begin(self.media,self.layout,self.style)
        original=self.ctrl.generation
        for em in range(43,50):
            self.ctrl.reconfigure(Layout(1920,1080,em,80),self.style)
        self.assertEqual(len(self.worker.pending),1)
        self.worker.ready[original]=Result("ready",compile_timeline(self.comments,self.layout),self.comments,9)
        self.ctrl.tick(0,0)
        self.assertEqual(len(self.worker.pending),2)
        self.assertTrue(isinstance(self.worker.pending[-1][1],Replan))
        self.assertEqual(self.worker.pending[-1][2].em,49)
        self.assertFalse(self.win.controls)
        self.ctrl.close()

    def test_pause_and_non_fullscreen_no_overlay(self):
        self.ctrl.begin(self.media,self.layout,self.style);self.ready()
        for i in range(1,31):self.ctrl.tick(i*.05,i*.05)
        self.assertTrue(any(c.visible for c in self.win.controls))
        self.ctrl.tick(1.55,1.55,visible=False)
        self.assertFalse(any(c.visible for c in self.win.controls))
        self.ctrl.tick(1.55,2,False)
        self.assertFalse(any(c.visible for c in self.win.controls))
        self.ctrl.close()

    def test_render_error_fails_closed(self):
        self.ctrl.begin(self.media,self.layout,self.style);self.ready()
        def broken(*a):raise RuntimeError("GPU unavailable")
        self.ctrl.renderer.show=broken
        for i in range(1,31):self.ctrl.tick(i*.05,i*.05)
        self.assertEqual(self.ctrl.status,"failed")
        self.assertFalse(self.win.controls)
        self.ctrl.close()

    def test_new_episode_clears_before_loading(self):
        self.ctrl.begin(self.media,self.layout,self.style);self.ready()
        self.ctrl.begin(Media("测试剧","next","",1,4,"y"),self.layout,self.style)
        self.assertFalse(self.win.controls)
        self.assertEqual(self.ctrl.status,"loading")
        self.ctrl.close()

    def test_replan_worker_no_pipeline_access(self):
        class Pipeline:
            def fetch(self,*a):raise AssertionError("should not call network")
        worker=LatestWorker(build_fetch(Pipeline()),budget=3)
        try:
            g=worker.submit(Replan(self.comments,7),self.layout)
            result=None
            deadline=time.monotonic()+1
            while result is None and time.monotonic()<deadline:
                result=worker.poll(g);time.sleep(.005)
            self.assertEqual(result.status,"ready")
            self.assertEqual(result.episode_id,7)
        finally:self.assertTrue(worker.close())

if __name__=="__main__":unittest.main()
