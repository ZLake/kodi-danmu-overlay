"""Host benchmarks of scheduler & fake bridge. No Android GPU measurements."""
import pathlib,sys,time,random,statistics,tracemalloc,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'service.danmu.overlay/resources/lib'))
from schedule import *
from driver import Driver
from renderer import NativeRenderer
from test_schedule import FakeWindow, FakeControl

class CountControl(FakeControl):
    calls=0
    def setVisible(self,v):
        CountControl.calls+=1
        super().setVisible(v)
    def setPosition(self,x,y):
        CountControl.calls+=1
        super().setPosition(x,y)
    def setWidth(self,w):
        CountControl.calls+=1
        super().setWidth(w)
    def setLabel(self,t):
        CountControl.calls+=1
        super().setLabel(t)
    def setAnimations(self,a):
        CountControl.calls+=1
        super().setAnimations(a)

def profile(name,n,duration,burst=False):
    rng=random.Random(20261228)
    cfg=Layout(1920,1080,42,65,area=.34,max_rows=9,top_rows=1,max_per_second=12,scroll_seconds=8)
    raw=[]
    for i in range(n):
        t=rng.uniform(0,duration)
        if burst and i%2==0:
            t=rng.randrange(0,int(duration/15))*15+rng.random()
        msg="弹"*rng.randint(4,20)
        mode=5 if i%50==0 else 1
        raw.append({"p":f"{t:.3f},{mode},16777215","m":msg})
    start=time.perf_counter()
    parsed=normalize(raw)
    parse_ms=(time.perf_counter()-start)*1000
    start=time.perf_counter()
    timeline=compile_timeline(parsed,cfg)
    schedule_ms=(time.perf_counter()-start)*1000
    win=FakeWindow()
    CountControl.calls=0
    r=NativeRenderer(win,CountControl,"font13",200,24,65)
    d=Driver(timeline,r)
    times=[]
    max_calls_per_second=0
    second_calls=0
    for i in range(int(duration*20)+200):
        now=i*.05
        before=CountControl.calls
        start=time.perf_counter_ns()
        d.tick(now,now)
        times.append((time.perf_counter_ns()-start)/1e6)
        second_calls+=CountControl.calls-before
        if i%20==19:
            max_calls_per_second=max(max_calls_per_second,second_calls)
            second_calls=0
    count=r.initiated
    r.close()
    return dict(profile=name,inputs=n,duration_s=duration,parse_ms=round(parse_ms,2),
                schedule_ms=round(schedule_ms,2),scheduled=timeline.stats,
                displayed=count,display_pct=round(count/n*100,2),
                pool_drops=r.dropped,driver_drops=d.skipped,max_active=r.max_active,
                max_gui_calls_per_second=max_calls_per_second,
                p50_fake_tick_ms=round(statistics.median(times),5),
                p99_fake_tick_ms=round(sorted(times)[int(.99*len(times))],5))

res=[profile("normal",1000,1440),profile("busy",5000,1440,True),
     profile("extreme",40000,2000,True)]
print(json.dumps(res,indent=2,ensure_ascii=False))
