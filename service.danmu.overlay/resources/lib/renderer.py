"""Native Kodi label pool. Only the service's main loop calls GUI methods.

Kodi's C++ ControlLabel stores style at creation; setLabel only updates text.
Pre-create bounded pools. Conditional one-shot animation is recreated per
launch to trigger from its false initial state. No per-video-frame Python.
"""
from collections import deque
import heapq

from schedule import SCROLL
from skin_fonts import EMOJI_ALIASES
from emoji_bmp import display_text


class NativeRenderer:
    def __init__(self, window, control_factory, font, alpha, count, row_height):
        if not 1 <= count <= 48:
            raise ValueError("pool limit")
        self.window = window
        self.pool = []
        self.free = deque()
        self.active = []
        self.seq = 0
        self.dropped = 0
        self.initiated = 0
        self.max_active = 0
        self.row_height = row_height
        self.emoji_bmp = font in EMOJI_ALIASES.values()
        self.frozen = False
        try:
            for _ in range(count):
                ctl = control_factory(0, 0, 128, row_height, "", font=font,
                                      textColor="0x%02XFFFFFF" % alpha)
                ctl.setVisible(False)
                self.pool.append(ctl)
            # Batch GUI calls; no mutation to the player's subtitle track.
            window.addControls(self.pool)
            self.free.extend(self.pool)
        except Exception:
            self.close()
            raise

    def expire(self, now):
        while self.active and self.active[0][0] <= now:
            _, _, ctl, _ = heapq.heappop(self.active)
            ctl.setVisible(False)
            ctl.setAnimations([])
            self.free.append(ctl)

    @staticmethod
    def _animate(ctl, p, now, x):
        if p.mode == SCROLL:
            # Kodi animations remain native; only a launch/resume creates one.
            ctl.setAnimations([("Conditional", "effect=slide start=0,0 end=%d,0 time=%d "
                                "condition=true reversible=false tween=linear" %
                                (p.x1-x, max(1, round((p.end-now)*1000))))])
        else:
            ctl.setAnimations([])

    def freeze(self, now):
        if self.frozen:
            return
        self.expire(now)
        for _, _, ctl, p in self.active:
            if p.mode == SCROLL:
                # Native animation advances on wall clock; replace it with
                # the corresponding fixed position on the video clock.
                ctl.setAnimations([])
                ctl.setPosition(p.x_at(now), p.y)
        self.frozen = True

    def resume(self, now):
        if not self.frozen:
            return
        self.expire(now)
        for _, _, ctl, p in self.active:
            if p.mode == SCROLL:
                x = p.x_at(now)
                ctl.setPosition(x, p.y)
                self._animate(ctl,p,now,x)
        self.frozen = False

    def show(self, p, now):
        if now >= p.end:
            return False
        if not self.free:
            self.dropped += 1
            return False
        ctl = self.free.popleft()
        try:
            x = p.x_at(now)
            ctl.setPosition(x, p.y)
            ctl.setWidth(p.width)
            ctl.setLabel(display_text(p.text) if self.emoji_bmp else p.text)
            self._animate(ctl,p,now,x)
            ctl.setVisible(True)
        except Exception:
            # Outer script fails closed and removes only its own controls.
            try:
                ctl.setVisible(False)
            finally:
                raise
        self.seq += 1
        self.initiated += 1
        heapq.heappush(self.active, (p.end, self.seq, ctl, p))
        self.max_active = max(self.max_active, len(self.active))
        return True

    def clear(self):
        self.frozen = False
        while self.active:
            _, _, ctl, _ = heapq.heappop(self.active)
            ctl.setVisible(False)
            ctl.setAnimations([])
            self.free.append(ctl)

    def close(self):
        for ctl in self.pool:
            try:
                ctl.setVisible(False)
            except Exception:
                pass
        try:
            self.window.removeControls(self.pool)
        except Exception:
            for ctl in self.pool:
                try:
                    self.window.removeControl(ctl)
                except Exception:
                    pass
        self.frozen = False
        self.pool.clear()
        self.active.clear()
        self.free.clear()
