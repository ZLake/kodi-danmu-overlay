"""Playback-time cursor; no polling of all comments or video-frame loops.

GUI animations use wall time, not the video clock. On explicit pause freeze active labels at video-clock positions; resume
restarts only their remaining native animations. Seek, buffering, rate changes
and discontinuities still clear/rebase.
"""
class Driver:
    def __init__(self, timeline, renderer, max_launch_per_tick=5,
                 stall_seconds=0.35, drift_seconds=0.45):
        self.timeline = timeline
        self.renderer = renderer
        self.max_launch_per_tick = max_launch_per_tick
        self.stall_seconds = stall_seconds
        self.drift_seconds = drift_seconds
        self.index = 0
        self.last_time = None
        self.last_wall = None
        self.anchor_time = None
        self.anchor_wall = None
        self.progress_wall = None
        self.stalled = False
        self.skipped = 0
        self.rebases = 0
        self.frozen_at = None

    def reset(self):
        self.renderer.clear()
        self.last_time = self.last_wall = None
        self.anchor_time = self.anchor_wall = self.progress_wall = None
        self.stalled = False
        self.frozen_at = None

    def _rebase(self, now, wall):
        self.renderer.clear()
        self.index = self.timeline.next_index(now)
        self.anchor_time, self.anchor_wall = now, wall
        self.progress_wall = wall
        self.rebases += 1

    def snapshot(self, now, wall, freeze=True):
        """Restore the bounded current frame after reconfiguration while paused."""
        self._rebase(now, wall)
        for p in self.timeline.visible(now)[:len(self.renderer.pool)]:
            self.renderer.show(p, now)
        if freeze:
            self.renderer.freeze(now)
        self.frozen_at = now if freeze else None
        self.last_time, self.last_wall = now, wall

    def tick(self, now, wall, running=True, paused=False):
        if paused:
            if self.frozen_at is not None and abs(now-self.frozen_at)>self.drift_seconds:
                # A seek while paused must not leave older comments visible,
                # even if Kodi's seek event did not reach the service.
                self.reset()
                return
            if self.frozen_at is None and self.last_time is not None:
                # Never freeze comments from a just-seeked/old timeline.
                if abs(now-self.last_time)>self.drift_seconds:
                    self.reset()
                else:
                    self.renderer.freeze(now)
                    self.frozen_at = now
            return
        if not running:
            if self.last_time is not None:
                self.reset()
            return
        if self.frozen_at is not None:
            if now < self.frozen_at-.06 or now-self.frozen_at>self.drift_seconds:
                self._rebase(now,wall)
            else:
                self.renderer.resume(now)
                self.anchor_time,self.anchor_wall=now,wall
                self.progress_wall=wall
            self.frozen_at=None
            self.last_time,self.last_wall=now,wall
            self.stalled=False
        elif self.last_time is None:
            self._rebase(now,wall)
        else:
            delta=now-self.last_time
            wall_delta=wall-self.last_wall
            if delta < -0.06 or abs(delta-wall_delta)>self.drift_seconds:
                # Explicit seeks normally trigger Kodi callbacks as well.
                self._rebase(now,wall)
                self.stalled=False
            elif self.stalled:
                if delta > 0.015:
                    self._rebase(now,wall)
                    self.stalled=False
                else:
                    self.last_time,self.last_wall=now,wall
                    return
            else:
                if delta>0.015:
                    self.progress_wall=wall
                # Consecutive tiny deltas during buffering may not violate
                # one-tick drift; aggregate against a monotonic anchor.
                drift=(now-self.anchor_time)-(wall-self.anchor_wall)
                if wall-self.progress_wall>=self.stall_seconds:
                    self.renderer.clear()
                    self.stalled=True
                    self.last_time,self.last_wall=now,wall
                    return
                if abs(drift)>self.drift_seconds:
                    self._rebase(now,wall)
                elif wall-self.anchor_wall>5:
                    # Re-anchor only after the clock has stayed aligned.
                    self.anchor_time,self.anchor_wall=now,wall
        self.renderer.expire(now)
        events = self.timeline.events
        limit = 0
        while self.index < len(events) and events[self.index].t <= now:
            p = events[self.index]
            self.index += 1
            if limit >= self.max_launch_per_tick or now - p.t > 0.50:
                self.skipped += 1
                continue
            self.renderer.show(p, now)
            limit += 1
        self.last_time = now
        self.last_wall = wall
