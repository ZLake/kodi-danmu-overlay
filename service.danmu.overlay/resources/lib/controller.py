"""Pure orchestration for the future Kodi service; not enabled by the probe.

The adapter must call these methods on its own service loop, never concurrently
from Kodi callbacks. Callbacks post compact lifecycle signals instead.
No playback controls/subtitle methods are ever passed into this controller.
"""
from dataclasses import dataclass

from client import checkpoint
from schedule import compile_timeline
from pipeline import Result
from driver import Driver


@dataclass(frozen=True)
class Style:
    font: str
    alpha: int
    pool_size: int = 24

    def __post_init__(self):
        if not self.font or not 0<=self.alpha<=255 or not 4<=self.pool_size<=48:
            raise ValueError("invalid style")


@dataclass(frozen=True)
class Replan:
    comments: tuple
    episode_id: int


def build_fetch(pipeline):
    """Route a style/layout re-plan to the same bounded worker, without HTTP."""
    def fetch(request,layout,cancel,deadline):
        if isinstance(request,Replan):
            checkpoint(cancel,deadline)
            timeline=compile_timeline(request.comments,layout)
            checkpoint(cancel,deadline)
            return Result("ready" if timeline.events else "filtered",timeline,request.comments,request.episode_id,
                          from_cache=True)
        return pipeline.fetch(request,layout,cancel,deadline)
    return fetch


class OverlayController:
    def __init__(self,worker,renderer_factory):
        self.worker=worker
        self.renderer_factory=renderer_factory
        self.media=None
        self.layout=None
        self.style=None
        self.generation=None
        self.planned_layout=None
        self.result=None
        self.renderer=None
        self.driver=None
        self.status="idle"
        self.failed=False

    def _dispose(self):
        renderer=self.renderer
        self.renderer=self.driver=None
        if renderer is not None:
            try:
                renderer.close()
            except Exception:
                # Never propagate addon cleanup failure into Kodi playback.
                pass

    def _fail(self):
        self._dispose()
        self.worker.cancel()
        self.generation=None
        self.failed=True
        self.status="failed"

    @staticmethod
    def _validate(layout,style):
        if style.pool_size<layout.max_active:
            raise ValueError("renderer capacity smaller than timeline limit")

    def begin(self,media,layout,style):
        self._validate(layout,style)
        self.end()
        self.media,self.layout,self.style=media,layout,style
        self.status="loading"
        self.failed=False
        try:
            self.generation=self.worker.submit(media,layout)
            self.planned_layout=layout
        except Exception:
            self._fail()

    def end(self):
        self._dispose()
        self.worker.cancel()
        self.generation=None
        self.planned_layout=None
        self.result=None
        self.media=self.layout=self.style=None
        self.failed=False
        self.status="idle"

    def reconfigure(self,layout,style):
        """A layout re-plan stays off the GUI thread and reuses current comments.
        Style-only changes (e.g. opacity) don't query or parse NAS data.
        """
        self._validate(layout,style)
        if self.media is None or self.failed:
            return
        if self.layout==layout and self.style==style:
            return
        old_layout=self.layout
        self.layout,self.style=layout,style
        self._dispose()  # no stale labels or focus during a style change
        if old_layout!=layout:
            # Repeated settings changes during a pending fetch/re-plan do not
            # restart network activity. The result is recompiled once against
            # the latest desired layout when it arrives.
            if self.generation is None:
                try:
                    if self.result is not None and self.result.comments:
                        job=Replan(self.result.comments,self.result.episode_id)
                    else:
                        job=self.media
                    self.result=None
                    self.generation=self.worker.submit(job,layout)
                    self.planned_layout=layout
                    self.status="loading"
                except Exception:
                    self._fail()
        elif self.result and self.result.status=="ready":
            self.status="ready"

    def tick(self,media_time,wall,running=True,visible=True,paused=False,resync=False):
        if self.media is None or self.failed:
            return
        try:
            if self.generation is not None:
                result=self.worker.poll(self.generation)
                if result is not None:
                    self.generation=None
                    if (result.status in ("ready","filtered") and self.planned_layout!=self.layout
                            and result.comments):
                        job=Replan(result.comments,result.episode_id)
                        self.generation=self.worker.submit(job,self.layout)
                        self.planned_layout=self.layout
                        self.result=None
                        self.status="loading"
                    else:
                        self.result=result
                        self.status=result.status
                        if self.status=="ready" and not result.timeline.events:
                            self.status="filtered"
            if not visible:
                # Avoid forcing a window/dialog or drawing through UI.
                if self.driver:
                    self.driver.reset()
                return
            if resync and self.driver and (running or paused):
                self.driver.snapshot(media_time,wall,freeze=paused)
                return
            if paused:
                if self.driver:
                    self.driver.tick(media_time,wall,running=False,paused=True)
                elif self.result is not None and self.result.status=="ready" and self.result.timeline.events:
                    # Recreate only the bounded currently visible comments after
                    # a style/layout change while paused (no fake comments).
                    self.renderer=self.renderer_factory(self.layout,self.style)
                    self.driver=Driver(self.result.timeline,self.renderer)
                    self.driver.snapshot(media_time,wall)
                    self.status="active"
                return
            if not running:
                if self.driver:
                    self.driver.reset()
                return
            if self.result is None or self.result.status!="ready" or not self.result.timeline.events:
                return
            if self.renderer is None:
                # Only instantiate when there is useful data and fullscreen
                # video is actually running. No preallocation on Kodi Home.
                self.renderer=self.renderer_factory(self.layout,self.style)
                self.driver=Driver(self.result.timeline,self.renderer)
                self.status="active"
            self.driver.tick(media_time,wall,running)
        except Exception:
            self._fail()

    def close(self):
        self.end()
        return self.worker.close()
