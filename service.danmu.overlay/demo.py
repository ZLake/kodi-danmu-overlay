"""Manual A/B/A synthetic probe. No auto playback hooks, network or media changes."""
import os
import sys
import time
import random
import statistics

import xbmc
import xbmcgui

ROOT = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(ROOT, "resources", "lib"))
from schedule import Layout, Comment, compile_timeline
from renderer import NativeRenderer
from driver import Driver

TAG = "[danmu-overlay-probe] "
DURATION = 48
POOL_COUNT = 24
PHASES=((8,"baseline"),(24,"small"),(40,"large"),(48,"recovery"))


class Player(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.revision = 0
        self.paused = False
        self.stopped = False
        self.normal_speed = True

    def onPlayBackPaused(self):
        self.paused = True
        self.revision += 1

    def onPlayBackResumed(self):
        self.paused = False
        self.revision += 1

    def onPlayBackSeek(self, time, seekOffset):
        self.revision += 1

    def onPlayBackSpeedChanged(self, speed):
        self.normal_speed = speed == 1
        self.revision += 1

    def onAVStarted(self):
        self.stopped = True

    def onPlayBackStopped(self):
        self.stopped = True

    def onPlayBackEnded(self):
        self.stopped = True

    def onPlayBackError(self):
        self.stopped = True


def log(message, level=xbmc.LOGINFO):
    xbmc.log(TAG+message, level)


def info_sample():
    # Available in upstream Kodi 22 exact source; no paths or private media metadata.
    return {
        "guiFPS":xbmc.getInfoLabel("System.FPS"),
        "videoDecoder":xbmc.getInfoLabel("Player.Process(VideoDecoder)"),
        "videoQueue":xbmc.getInfoLabel("Player.Process(VideoQueueLevel)"),
        "subtitleDecoder":xbmc.getInfoLabel("Player.Process(SubtitleDecoder)"),
        "hdr":xbmc.getInfoLabel("VideoPlayer.HdrType"),
        "buffering":xbmc.getCondVisibility("Player.Caching"),
    }


def phase_at(elapsed):
    return next((name for end,name in PHASES if elapsed<end),"done")


class Metrics:
    def __init__(self,name,wall,video_time):
        self.name=name
        self.wall=wall
        self.video_time=video_time
        self.process=time.process_time()
        self.thread=getattr(time,"thread_time",time.process_time)()
        self.samples=[]
        self.ticks=[]
        self.last_sample=wall-1

    def sample(self,now):
        if now-self.last_sample>=1:
            self.samples.append(info_sample())
            self.last_sample=now

    def finish(self,wall,video_time,renderer=None):
        elapsed=max(.001,wall-self.wall)
        ticks=sorted(self.ticks)
        fps=[]
        for s in self.samples:
            try: fps.append(float(s["guiFPS"]))
            except (ValueError,TypeError): pass
        log("PHASE %s sec=%.2f media_advance=%.3f cpu_one_core_pct=%.2f "
            "script_thread_pct=%.2f tick_p99_ms=%.4f tick_max_ms=%.4f "
            "gui_fps_median=%s buffering_samples=%d samples=%d decoder=%r "
            "subtitle=%r hdr=%r shown=%d pool_drops=%d max_active=%d" % (
            self.name,elapsed,video_time-self.video_time,
            (time.process_time()-self.process)/elapsed*100,
            (getattr(time,"thread_time",time.process_time)()-self.thread)/elapsed*100,
            ticks[min(len(ticks)-1,int(len(ticks)*.99))] if ticks else 0,
            ticks[-1] if ticks else 0,
            round(statistics.median(fps),2) if fps else "unavailable",
            sum(s["buffering"] for s in self.samples),len(self.samples),
            sorted(set(s["videoDecoder"] for s in self.samples)),
            sorted(set(s["subtitleDecoder"] for s in self.samples)),
            sorted(set(s["hdr"] for s in self.samples)),
            renderer.initiated if renderer else 0,renderer.dropped if renderer else 0,
            renderer.max_active if renderer else 0))


def main():
    player=Player()
    monitor=xbmc.Monitor()
    if not player.isPlayingVideo() or xbmcgui.getCurrentWindowId()!=12005:
        log("requires fullscreen video; no changes")
        return
    window=xbmcgui.Window(12005)
    w,h=window.getWidth(),window.getHeight()
    # Aliases can be overridden after verifying active skin Font.xml.
    fonts=["font13","font30"]
    for i,val in enumerate(sys.argv[1:3]):
        fonts[i]=val
    alpha=(230,128)
    metrics=None
    driver=None
    pools={}
    layouts={}
    active=None
    phase=None
    initial_wall=time.monotonic()
    last_revision=player.revision
    now=player.getTime()
    log("BEGIN %dx%d fonts=%r duration=%ds" % (w,h,fonts,DURATION))
    rng=random.Random(2026)
    try:
        while not monitor.abortRequested() and not player.stopped and player.isPlayingVideo():
            wall=time.monotonic()
            elapsed=wall-initial_wall
            if elapsed>=DURATION or xbmcgui.getCurrentWindowId()!=12005:
                break
            now=player.getTime()
            new_phase=phase_at(elapsed)
            if new_phase!=phase:
                if metrics:
                    metrics.finish(wall,now,active)
                if active:
                    active.clear()
                active=driver=None
                phase=new_phase
                metrics=Metrics(phase,wall,now)
                if phase in ("small","large"):
                    if not pools:
                        create_start=time.perf_counter()
                        # Both pools attached before applying native animation.
                        # All inactive controls remain hidden, and no skin is modified.
                        for i,name in enumerate(("small","large")):
                            em=max(20,int(h*(.028 if i==0 else .045)))
                            rh=int(em*1.65)
                            layouts[name]=Layout(w,h,em,rh,area=.33,max_rows=6,
                                              top_rows=1,max_per_second=8,scroll_seconds=8)
                            pools[name]=NativeRenderer(window,xbmcgui.ControlLabel,fonts[i],
                                                       alpha[i],POOL_COUNT,rh)
                        log("pool_create_ms=%.2f" % ((time.perf_counter()-create_start)*1000))
                    active=pools[phase]
                    comments=[]
                    for i in range(40):
                        t=now+1+i*.32
                        mode=5 if i%11==0 else 1
                        comments.append(Comment(t,mode,0xffffff,
                                      "%s %02d %s" % ("清晰流畅",i,rng.choice(
                                                   ["弹幕测试","原画独立","不卡顿"]))))
                    timeline=compile_timeline(comments,layouts[phase])
                    driver=Driver(timeline,active)
                    log("preset %s timeline=%r" % (phase,timeline.stats))
                elif phase=="recovery":
                    # Return to actual clean baseline, not just hidden pools.
                    for pool in pools.values():
                        pool.close()
                    pools.clear()
            start_ns=time.perf_counter_ns()
            if driver:
                if player.revision!=last_revision:
                    driver.reset()
                    last_revision=player.revision
                # Caching is sampled for metrics; cumulative clock drift
                # also clears animations if buffering isn't announced.
                driver.tick(now,wall,not player.paused and player.normal_speed)
            metrics.ticks.append((time.perf_counter_ns()-start_ns)/1e6)
            metrics.sample(wall)
            if monitor.waitForAbort(.05):
                break
    except Exception as exc:
        log("FAIL "+type(exc).__name__+": "+str(exc),xbmc.LOGERROR)
    finally:
        if metrics:
            metrics.finish(time.monotonic(),now,active)
        for pool in pools.values():
            pool.close()
        log("END")
if __name__=="__main__":
    main()
