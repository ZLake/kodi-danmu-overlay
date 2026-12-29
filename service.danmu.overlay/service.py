"""Automatic, independent video overlay. Never writes playback or subtitles."""
import json
import os
import sys
import time

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "resources", "lib"))
from cache import DiskCache
from client import DanmuClient, DanmuError
from controller import OverlayController, build_fetch
from pipeline import Pipeline
from renderer import NativeRenderer
from service_support import (Settings, Signals, media_from_item, overlay_visible,
                             QUICK_PROPERTY, SETTINGS_MESSAGE, STATUS_PROPERTY, STATUS_LABELS,
                             stable_media_equal, candidate_eligible, plugin_path)
from worker import LatestWorker
from skin_fonts import (pick_fonts, emoji_profile, EMOJI_FILE, verified_emoji_font,
                        FONT_RELOAD_PENDING, MAX_XML_BYTES)

ID = "service.danmu.overlay"
TAG = "[danmu-overlay] "
VIDEO_WINDOW = 12005
# Kodi/Jellyfin can expose a temporary plugin URL even in fullscreen.
IDENTITY_SETTLE_SECONDS = 1.5  # debounce, not sufficient evidence of item identity
ACTIVE_METADATA_INTERVAL = 2.0


def log(message, level=xbmc.LOGINFO):
    xbmc.log(TAG + message, level)


class Player(xbmc.Player):
    def __init__(self, signals):
        super().__init__()
        self.signals = signals
        self._trick_play = False
        self._pause_hint_until = 0.0

    def onPlayBackStarted(self):
        self.signals.mark("opening")

    def onAVStarted(self):
        self._pause_hint_until = 0.0
        self.signals.mark("started")

    def onPlayBackStopped(self):
        self.signals.mark("ended")

    def onPlayBackEnded(self):
        self.signals.mark("ended")

    def onPlayBackError(self):
        self.signals.mark("ended")

    def onPlayBackPaused(self):
        # Polling GUI conditions can straddle the pause transition. Preserve
        # comments until the authoritative condition has caught up.
        self._pause_hint_until = time.monotonic() + .5

    def onPlayBackResumed(self):
        self._pause_hint_until = 0.0

    def paused(self, now):
        return now < self._pause_hint_until or xbmc.getCondVisibility("Player.Paused")

    def onPlayBackSeek(self, time, seekOffset):
        self.signals.mark("reset")

    def onPlayBackSpeedChanged(self, speed):
        # Kodi may signal 0/1 on ordinary pause/resume. Only trick-play
        # transitions invalidate timeline positions; active pause freezes.
        trick = speed not in (0,1)
        if trick or self._trick_play:
            self.signals.mark("reset")
        self._trick_play = trick


class Monitor(xbmc.Monitor):
    def __init__(self, signals):
        super().__init__()
        self.signals = signals

    def onSettingsChanged(self):
        self.signals.mark("settings")

    def onNotification(self, sender, method, data):
        if sender == ID and method == "Other." + SETTINGS_MESSAGE:
            self.signals.mark("settings")


def current_media():
    # JSON-RPC is local, read-only, and called only during identity discovery.
    def rpc(method, params=None):
        request = {"jsonrpc": "2.0", "method": method, "id": 1, "params": params or {}}
        return json.loads(xbmc.executeJSONRPC(json.dumps(request))).get("result")
    players = rpc("Player.GetActivePlayers") or []
    video = next((p for p in players if p.get("type") == "video"), None)
    if not video:
        return None
    result = rpc("Player.GetItem", {"playerid": video["playerid"],
                 "properties": ["title", "originaltitle", "showtitle", "season", "episode", "year", "file"]})
    return media_from_item((result or {}).get("item") or {})


def fullscreen_visible():
    window, dialog = xbmcgui.getCurrentWindowId(), xbmcgui.getCurrentWindowDialogId()
    if window != VIDEO_WINDOW:
        return False
    own = False
    if 13000 <= dialog <= 13099:
        try:
            own = xbmcgui.Window(dialog).getProperty(QUICK_PROPERTY) == "1"
        except (RuntimeError, ValueError):
            pass
    return overlay_visible(window, dialog, own)


def normal_playback():
    # isPlayingVideo has already established an active player. Player.Playing
    # and Player.Paused are not an atomic snapshot; requiring both can reset
    # the pool during the interval before the pause event is published.
    return not xbmc.getCondVisibility("Player.Caching | Player.Forwarding | Player.Rewinding")


def dimensions():
    window = xbmcgui.Window(VIDEO_WINDOW)
    return window.getWidth(), window.getHeight()


def active_font_profile():
    """Called once per media identity, never per overlay tick."""
    # Preserve the measured Arctic layout unless the user explicitly installs
    # all dedicated aliases and the face. No per-tick checks or skin writes.
    arctic = xbmc.getSkinDir() == "skin.arctic.zephyr.mod"
    dedicated = False
    if arctic:
        try:
            if not xbmcgui.Window(10000).getProperty(FONT_RELOAD_PENDING):
                font = xbmcvfs.translatePath("special://skin/fonts/" + EMOJI_FILE)
                dedicated = verified_emoji_font(font)
        except (RuntimeError, OSError, ValueError):
            pass
        if not dedicated:
            return None
    layouts = (("1080i",1080),) if arctic else (("xml",1080),("1080i",1080),
                   ("720p",720),("16x9",720),("PAL",576),("NTSC",480))
    for folder, height in layouts:
        path="special://skin/"+folder+"/Font.xml"
        if not xbmcvfs.exists(path):
            continue
        try:
            f=xbmcvfs.File(path)
            try:
                raw=f.read(MAX_XML_BYTES + 1)
            finally:
                f.close()
            if len(raw.encode("utf-8") if isinstance(raw, str) else raw) > MAX_XML_BYTES:
                continue
            if dedicated and folder == "1080i":
                profile=emoji_profile(raw,height)
                if profile:
                    return profile
            if arctic:
                return None
            profile=pick_fonts(raw,height)
            if profile:
                return profile
        except (RuntimeError,OSError,ValueError):
            continue
    if arctic:
        return None
    # Common Kodi alias; do not assume Arctic-only Medium/Large aliases.
    return {slot:("font13",.028) for slot in ("small","medium","large")}


def make_controller(settings, addon):
    client = DanmuClient(settings.url, require_numeric_host=not settings.allow_hostname)
    root = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
    cache = DiskCache(os.path.join(root, "cache"))
    worker = LatestWorker(build_fetch(Pipeline(client, cache)), workers=2, budget=40)
    def renderer(layout, style):
        return NativeRenderer(xbmcgui.Window(VIDEO_WINDOW), xbmcgui.ControlLabel,
                              style.font, style.alpha, style.pool_size, layout.row_height)
    return OverlayController(worker, renderer)


def run():
    signals = Signals()
    player = Player(signals)
    monitor = Monitor(signals)
    ctrl = settings = identity = media = layout_key = None
    next_metadata = next_geometry = next_identity = 0.0
    identity_started = candidate_since = 0.0
    previous_media = handoff_expected = recovery_expected = pending_handoff = pending_origin = None
    av_seen = awaiting_av = awaiting_start = session_pending = False
    idle_since = None
    idle_confirmed = False
    plugin_clock = None
    plugin_advancing = False
    next_active_metadata = 0.0
    metadata_misses = 0
    retry_at = None
    retry_count = 0
    font_profile = None
    last_status = ""
    was_frozen = False
    last_visible = None
    refresh = True
    last_published = None

    def publish_state(code):
        nonlocal last_published
        # Enumerated codes only. No URL, file path, title, response or credentials.
        if code not in STATUS_LABELS or code == last_published:
            return
        try:
            xbmcgui.Window(10000).setProperty(STATUS_PROPERTY,code)
            last_published=code
        except (AttributeError,RuntimeError,ValueError):
            pass

    log("service started; playback untouched")
    try:
        while not monitor.abortRequested():
            events = signals.take()
            boundary = events.opening or events.ended
            replace = boundary or events.started
            reset, settings_changed = events.reset, events.settings
            now = time.monotonic()
            if refresh or settings_changed:
                addon = xbmcaddon.Addon(ID)
                new = Settings.read(addon.getSetting)
                source_changed = (settings is None or
                                  (new.enabled, new.url, new.allow_hostname) != (settings.enabled, settings.url, settings.allow_hostname))
                settings = new
                if source_changed:
                    if ctrl:
                        ctrl.close()
                        ctrl = None
                    if not new.enabled:
                        publish_state("disabled")
                    elif not new.url:
                        publish_state("no_endpoint")
                    else:
                        try:
                            ctrl = make_controller(settings, addon)
                            publish_state("idle")
                        except (DanmuError, OSError, ValueError):
                            publish_state("configuration_error")
                            log("invalid or unavailable local API configuration", xbmc.LOGWARNING)
                    identity = media = layout_key = None
                    previous_media = handoff_expected = recovery_expected = pending_handoff = pending_origin = None
                    av_seen = awaiting_av = awaiting_start = session_pending = False
                    idle_since = None
                    idle_confirmed = False
                    plugin_clock = None
                    plugin_advancing = False
                    metadata_misses = 0
                    retry_at = None
                    retry_count = 0
                    next_identity = 0.0
                next_geometry = 0.0
                refresh = False
            if not ctrl:
                monitor.waitForAbort(.5)
                continue
            # First consume lifecycle boundaries BEFORE any fallible Kodi I/O.
            # The previously committed item is quarantined even if getPlayingFile
            # or isPlayingVideo throws immediately after a new-item callback.
            try:
                if replace:
                    committed=media if layout_key is not None else None
                    had_av=av_seen
                    if committed is not None:
                        previous_media=committed
                    if boundary or (events.started and had_av):
                        pending_handoff=pending_origin=None
                    elif committed is not None and plugin_path(identity):
                        pending_handoff,pending_origin=committed,identity
                    handoff_expected=recovery_expected=None
                    ctrl.end()
                    identity=media=layout_key=None
                    if events.last_event=="ended":
                        session_pending=False
                        awaiting_start=True
                        awaiting_av=av_seen=False
                    elif events.last_event=="opening":
                        session_pending=True
                        awaiting_start=False
                        awaiting_av=True
                        av_seen=False
                    elif events.last_event=="started":
                        session_pending=True
                        awaiting_start=awaiting_av=False
                        av_seen=True
                    plugin_clock=None
                    plugin_advancing=False
                    metadata_misses=0
                    identity_started=now
                    retry_at=None
                    retry_count=0
                    next_identity=next_metadata=next_geometry=next_active_metadata=now
                    last_status=""
                    last_visible=None
                    was_frozen=False
                    publish_state("waiting_metadata")
                if not player.isPlayingVideo():
                    # One False can occur while Kodi hands over a stream, even
                    # after AVStarted. Never discard the replacement guard on
                    # that observation. Clear only after a real confirmed idle
                    # (continuous non-playing plus RPC reports no video item).
                    committed=media if layout_key is not None else None
                    if committed is not None:
                        previous_media=committed
                        if not replace and plugin_path(identity):
                            pending_handoff,pending_origin=committed,identity
                    if identity is not None or layout_key is not None:
                        ctrl.end()
                    identity=media=layout_key=None
                    recovery_expected=handoff_expected=None
                    plugin_clock=None
                    plugin_advancing=False
                    metadata_misses=0
                    retry_at=None
                    retry_count=0
                    if idle_since is None:
                        idle_since=now
                        idle_confirmed=False
                    if (not session_pending and not idle_confirmed
                            and now-idle_since>=.7 and current_media() is None
                            and signals.epoch()==events.epoch):
                        previous_media=pending_handoff=pending_origin=None
                        awaiting_av=awaiting_start=av_seen=False
                        idle_confirmed=True
                    publish_state("waiting_metadata" if session_pending else "idle")
                    monitor.waitForAbort(.35)
                    continue
                idle_since=None
                idle_confirmed=False
                # Raw identity stays in memory. Source changes with no callback
                # also invalidate all previous controls/work before metadata I/O.
                key=identity
                if identity is None or now>=next_identity:
                    key=player.getPlayingFile() or None
                    next_identity=now+.25
                if key!=identity:
                    committed=media if layout_key is not None else None
                    if committed is not None:
                        previous_media=committed
                        if plugin_path(identity) and (key is None or not plugin_path(key)):
                            pending_handoff,pending_origin=committed,identity
                        else:
                            pending_handoff=pending_origin=None
                    # An uncommitted known plugin origin can survive an empty
                    # path until its final stream. A different plugin origin or
                    # any explicit hard/opening event revokes this exemption.
                    if plugin_path(key) and key!=pending_origin:
                        pending_handoff=pending_origin=None
                    handoff_expected=(pending_handoff if key and not plugin_path(key) else None)
                    recovery_expected=None
                    ctrl.end()
                    identity,media,layout_key=key,None,None
                    plugin_clock=None
                    plugin_advancing=False
                    metadata_misses=0
                    font_profile=active_font_profile() if key else None
                    identity_started=now
                    retry_at=None
                    retry_count=0
                    next_metadata=next_geometry=next_active_metadata=now
                    last_status=""
                    last_visible=None
                    was_frozen=False
                    publish_state("waiting_metadata")
                    log("playback identity changed; previous overlay cleared")
                if not key or awaiting_start:
                    publish_state("waiting_metadata")
                    monitor.waitForAbort(.15)
                    continue
                if reset:
                    if ctrl.driver:
                        ctrl.driver.reset()
                        log("playback discontinuity; overlay reset")
                visible = fullscreen_visible()
                # The local metadata recheck is deliberately low-frequency;
                # it also catches a same-URL switch missing all player callbacks.
                if layout_key is not None and now >= next_active_metadata:
                    next_active_metadata = now + ACTIVE_METADATA_INTERVAL
                    observed = current_media()
                    if observed is None:
                        metadata_misses += 1
                    else:
                        metadata_misses = 0
                    changed = observed is not None and not stable_media_equal(observed,media)
                    if changed or metadata_misses >= 2:
                        previous_media = media
                        # Repeated incomplete RPC observations are recoverable
                        # only on the unchanged path with no lifecycle boundary.
                        recovery_expected = None if changed else media
                        handoff_expected = pending_handoff = pending_origin = None
                        ctrl.end()
                        media = layout_key = None
                        was_frozen = False
                        last_status = ""
                        identity_started = now
                        next_metadata = next_geometry = now
                        retry_at = None
                        retry_count = 0
                        publish_state("waiting_metadata")
                # Keep persistent plugin URLs usable, but require actual clock
                # advancement (and stable metadata/path) before submitting.
                if plugin_path(key) and layout_key is None and not plugin_advancing:
                    clock = player.getTime()
                    if plugin_clock is None or clock < plugin_clock:
                        plugin_clock = clock
                    elif clock-plugin_clock >= .5:
                        plugin_advancing=True
                if media is None and now >= next_metadata:
                    elapsed = now - identity_started
                    next_metadata = now + (.5 if elapsed < 5 else 2.0 if elapsed < 30 else 5.0)
                    candidate = current_media()
                    if candidate_eligible(candidate,previous_media,handoff_expected,recovery_expected):
                        media = candidate
                        candidate_since = now
                        log("metadata candidate accepted; awaiting confirmation")
                    elif last_status != "waiting_metadata":
                        log("metadata unavailable or not yet changed; overlay idle")
                        last_status = "waiting_metadata"
                ready_to_submit = (media is not None and visible and layout_key is None
                                   and now - identity_started >= IDENTITY_SETTLE_SECONDS
                                   and now - candidate_since >= .35
                                   and not awaiting_av and (not plugin_path(key) or plugin_advancing))
                if ready_to_submit:
                    # Two coherent item observations, exact raw path and no
                    # newer callback epoch before committing a worker job.
                    confirmed = current_media()
                    if (not stable_media_equal(confirmed,media) or not candidate_eligible(confirmed,previous_media,handoff_expected,recovery_expected)
                        or player.getPlayingFile()!=key or signals.epoch()!=events.epoch):
                        media = None
                        next_metadata = now + .5
                        ready_to_submit = False
                    else:
                        media=confirmed
                if (media is not None and visible and now >= next_geometry
                        and (layout_key is not None or ready_to_submit)):
                    next_geometry = now + 1.0
                    cfg = settings.layout_style(*dimensions(), font_profile=font_profile)
                    if cfg != layout_key:
                        if layout_key is None:
                            if signals.epoch()!=events.epoch:
                                continue
                            ctrl.begin(media, *cfg)
                            if signals.epoch()!=events.epoch:
                                ctrl.end()
                                continue
                            previous_media = handoff_expected = recovery_expected = pending_handoff = pending_origin = None
                            session_pending = False
                            metadata_misses = 0
                            next_active_metadata = now + ACTIVE_METADATA_INTERVAL
                            publish_state("loading")
                        else:
                            ctrl.reconfigure(*cfg)
                        layout_key = cfg
                if signals.epoch()!=events.epoch:
                    continue
                if layout_key is not None and ctrl.status not in ('unmatched', 'empty', 'filtered', 'failed', 'error'):
                    # Non-modal OSD visibility is independent of playback state.
                    paused = visible and player.paused(now)
                    running = visible and not paused and normal_playback()
                    # Read a second time only during a transition when the
                    # playback predicate was false; never clear on a race.
                    if visible and not running and not paused:
                        paused = player.paused(time.monotonic())
                    if last_visible is not visible:
                        log("fullscreen=%s dialog=%d" % (visible,xbmcgui.getCurrentWindowDialogId()))
                        last_visible = visible
                    video_time = player.getTime() if running or paused else 0.0
                    if signals.epoch()!=events.epoch:
                        continue
                    ctrl.tick(video_time, now, running, visible, paused=paused)
                    frozen = bool(ctrl.driver and ctrl.driver.frozen_at is not None)
                    if frozen != was_frozen:
                        log(("frozen visible=%d" % len(ctrl.renderer.active)) if frozen else "unfrozen")
                        was_frozen = frozen
                if layout_key is not None and ctrl.status != last_status:
                    message = "state=" + ctrl.status
                    if ctrl.status == "active" and ctrl.result is not None:
                        message += " timeline=%d source_cache=%s" % (len(ctrl.result.timeline.events),ctrl.result.from_cache)
                    log(message)
                    last_status = ctrl.status
                    publish_state(ctrl.status)
                    if ctrl.status == "error" and retry_count < 2:
                        retry_at = now + (10 if retry_count == 0 else 30)
                    elif ctrl.status != "error":
                        retry_at = None
                if (visible and media is not None and layout_key is not None
                        and ctrl.status == "error" and retry_at is not None and now >= retry_at):
                    retry_count += 1
                    retry_at = None
                    ctrl.begin(media, *layout_key)
                    publish_state("loading")
                    last_status = ""
                terminal = ctrl.status in ("unmatched","empty","filtered","failed","error")
                monitor.waitForAbort(.05 if visible and ctrl.status == 'active' else .35 if terminal else .2)
            except (RuntimeError, ValueError, OSError, TypeError):
                # A transient player/read exception is not proof of a new
                # item. Clear our controls, but preserve only an already
                # established replacement guard; the same item may recover.
                ctrl.end()
                # Keep the last committed identity as a guard if a replacement
                # occurs on the next observation, but revalidate the same item.
                if layout_key is not None and media is not None:
                    previous_media = media
                    recovery_expected = media if not replace and signals.epoch()==events.epoch else None
                    pending_handoff = pending_origin = None
                layout_key = None
                identity_started = now
                next_metadata = next_geometry = now
                retry_at = None
                publish_state("waiting_metadata")
                monitor.waitForAbort(.35)
    finally:
        if ctrl:
            ctrl.close()
        publish_state("offline")
        log("service ended")


if __name__ == "__main__":
    run()
