"""Reproducible synthetic workload. Host numbers aren't a TV benchmark."""
import pathlib,sys,time,random,statistics,tracemalloc,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'service.danmu.overlay/resources/lib'))
from schedule import *
from driver import Driver
from renderer import NativeRenderer
from test_schedule import FakeWindow, FakeControl

cfg=Layout(1920,1080,42,62,max_rows=10,top_rows=1,area=.4,scroll_seconds=8,max_per_second=10)
rng=random.Random(2026)
data=[{"p":f"{i*.05},1,16777215","m":"测试弹幕"*rng.randint(1,9)} for i in range(40000)]
def measure(fn, rounds=5):
    times=[]
    for _ in range(rounds):
        start=time.perf_counter()
        result=fn()
        times.append((time.perf_counter()-start)*1000)
    return result, round(statistics.median(times),2)
comments, parse_ms=measure(lambda:normalize(data))
timeline, layout_ms=measure(lambda:compile_timeline(comments,cfg))
win=FakeWindow(); renderer=NativeRenderer(win,FakeControl,"font13",200,36,62)
driver=Driver(timeline,renderer)
times=[]
for i in range(40000):
    now=i*.05
    t=time.perf_counter_ns()
    driver.tick(now,now)
    times.append((time.perf_counter_ns()-t)/1e6)
renderer.close()
tracemalloc.start()
timeline2=compile_timeline(normalize(data),cfg)
_,peak=tracemalloc.get_traced_memory()
tracemalloc.stop()
print(json.dumps(dict(inputs=len(data),parsed=len(comments),schedule=timeline.stats,
    parse_ms_median=parse_ms,layout_ms_median=layout_ms,
    simulation_ticks=len(times),tick_p50_ms=round(statistics.median(times),4),
    tick_p99_ms=round(sorted(times)[int(len(times)*.99)],4),
    max_active=renderer.max_active,pool_drops=renderer.dropped,
    approximate_python_peak_mib=round(peak/(1024*1024),2)),ensure_ascii=False,indent=2))
