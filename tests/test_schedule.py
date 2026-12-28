import sys
import pathlib
import unittest
import random
import math
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/
                       'service.danmu.overlay/resources/lib'))
from schedule import *
from driver import Driver
from renderer import NativeRenderer

class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.layout=Layout(1920,1080,44,67,area=.33,max_rows=10,top_rows=1)
    def test_malformed_and_markup(self):
        raw=[None,{},{"p":"NaN,1,1","m":"bad"},{"p":"inf,1,1","m":"bad"},
             {"p":"2,1,16777215","m":"[COLOR red]文字\n"},
             {"p":"1,9,16777215","m":"unsupported"},
             {"p":"3,4,16777215","m":"X"*1000},
             {"p":"4,1,0","m":5}, {"p":"5,1,inf","m":"overflow"}]
        got=normalize(raw)
        self.assertEqual(len(got),2)
        self.assertIn("［COLOR red］",got[0].text)
        self.assertEqual(len(got[1].text),MAX_TEXT)
    def test_collision_invariant(self):
        rng=random.Random(1)
        comments=[Comment(i*.019,rng.choice([1,1,1,5,4]),0xffffff,
                          "哈"*rng.randint(1,22)) for i in range(12000)]
        result=compile_timeline(comments,self.layout)
        lanes=defaultdict(list)
        for p in result.events: lanes[p.y].append(p)
        for lane in lanes.values():
            for a,b in zip(lane,lane[1:]):
                if a.mode==SCROLL:
                    if b.t<a.end:
                        self.assertGreaterEqual(b.x_at(b.t)-a.x_at(b.t)-a.width,
                                                self.layout.gap-2)
                    self.assertAlmostEqual((a.x0-a.x1)/(a.end-a.t),self.layout.velocity)
                else:
                    self.assertGreaterEqual(b.t,a.end)
        self.assertTrue(result.events)
        self.assertTrue(result.stats["lane_drop"])
    def test_bound_and_seek(self):
        comments=[Comment(i/5,1,0xffffff,"弹幕") for i in range(1000)]
        result=compile_timeline(comments,self.layout)
        for t in [0,1,5,45,199,201,3,100]:
            self.assertEqual(result.visible(t),[p for p in result.events if p.t<=t<p.end])
            self.assertEqual(result.next_index(t),sum(p.t<=t for p in result.events))
    def test_density(self):
        cfg=Layout(1920,1080,44,67,area=.5,max_rows=10,top_rows=1,max_per_second=2)
        result=compile_timeline([Comment(i/1000,1,0xffffff,"短") for i in range(5000)],cfg)
        by_second=defaultdict(int)
        for p in result.events: by_second[int(p.t)]+=1
        self.assertTrue(all(n<=2 for n in by_second.values()))
        self.assertGreater(result.stats["density_drop"],0)
    def test_input_bound(self):
        self.assertEqual(len(normalize({"p":"1,1,1","m":"短"} for _ in range(MAX_RAW_EVENTS+5))),
                         MAX_RAW_EVENTS)
    def test_capacity_bound(self):
        cfg=Layout(1920,1080,30,40,area=.65,max_rows=30,top_rows=1,max_active=4)
        timeline=compile_timeline([Comment(i*.05,1,0xffffff,"弹幕") for i in range(500)],cfg)
        self.assertGreater(timeline.stats["capacity_drop"],0)
        self.assertLessEqual(max(len(timeline.visible(p.t)) for p in timeline.events),4)
    def test_bottom_default_excluded(self):
        t=compile_timeline([Comment(1,4,0xffffff,"test")],self.layout)
        self.assertEqual(len(t.events),0)

class FakeControl:
    def __init__(self,*args,**kw):
        self.attached=False
        self.visible=False
        self.style=kw
        self.text=""
        self.position=None
        self.animation=None
    def setVisible(self,v): self.visible=v
    def setPosition(self,x,y): self.position=(x,y)
    def setWidth(self,w): self.width=w
    def setLabel(self,t): self.text=t
    def setAnimations(self,a):
        if not self.attached: raise RuntimeError("must be attached first")
        self.animation=a

class FakeWindow:
    def __init__(self): self.controls=[]
    def addControls(self,ctls):
        self.controls.extend(ctls)
        for c in ctls: c.attached=True
    def removeControls(self,ctls):
        for c in ctls[:]: self.removeControl(c)
    def removeControl(self,c):
        self.controls.remove(c)
        c.attached=False

class RendererTests(unittest.TestCase):
    def setUp(self):
        self.win=FakeWindow()
        self.cfg=Layout(1920,1080,44,67,area=.33,max_rows=10,top_rows=1)
        self.timeline=compile_timeline([Comment(i*.4,1,0xffffff,"弹幕") for i in range(120)],self.cfg)
    def test_owned_pool_and_cleanup(self):
        r=NativeRenderer(self.win,FakeControl,"font13",128,2,67)
        self.assertEqual(len(self.win.controls),2)
        for p in self.timeline.events[:3]: r.show(p,p.t)
        self.assertEqual(r.dropped,1)
        self.assertEqual(len(r.active),2)
        ctl=r.active[0][2]
        self.assertEqual(ctl.style["textColor"],"0x80FFFFFF")
        self.assertIn("condition=true",ctl.animation[0][1])
        r.expire(60)
        self.assertEqual(len(r.free),2)
        self.assertFalse(any(c.visible for c in self.win.controls))
        r.close()
        self.assertFalse(self.win.controls)
    def test_driver_no_stale_comments_after_seek(self):
        r=NativeRenderer(self.win,FakeControl,"font13",200,12,67)
        d=Driver(self.timeline,r)
        d.tick(0,0)
        for i in range(1,21): d.tick(i/20,i/20)
        self.assertGreater(r.initiated,0)
        d.tick(20,1.1)
        self.assertEqual(len(r.active),0)
        d.tick(20.4,1.5)
        self.assertLessEqual(len(r.active),2)
        d.tick(20.4,2,False)
        self.assertFalse(r.active)
        self.assertFalse(any(c.visible for c in self.win.controls))
        r.close()
    def test_buffering_stall_clears_and_resumes(self):
        r=NativeRenderer(self.win,FakeControl,"font13",200,12,67)
        d=Driver(self.timeline,r)
        d.tick(0,0)
        for i in range(1,21): d.tick(i/20,i/20)
        self.assertTrue(r.active)
        for i in range(21,32): d.tick(1,i/20)
        self.assertTrue(d.stalled)
        self.assertFalse(r.active)
        # Normal playback advances again; no old messages reappear.
        d.tick(1.05,1.60)
        self.assertFalse(d.stalled)
        for i in range(1,9): d.tick(1.05+i*.05,1.60+i*.05)
        self.assertTrue(all(p[2].position is not None for p in r.active))
        r.close()

    def test_renderer_failure_cleans_own_controls(self):
        r=NativeRenderer(self.win,FakeControl,"font13",200,4,67)
        external=FakeControl()
        self.win.addControls([external])
        p=self.timeline.events[1]
        r.show(p,p.t)
        r.close()
        self.assertEqual(self.win.controls,[external])

if __name__=='__main__':
    unittest.main()
