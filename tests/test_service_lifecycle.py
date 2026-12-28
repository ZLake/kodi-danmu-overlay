"""Independent regression of service.run using synthetic Kodi and a virtual clock.

No actual player, endpoint, Kodi installation or wall-clock sleeps are required.
"""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch
from dataclasses import replace

BASE=Path(__file__).resolve().parents[1]/"service.danmu.overlay"


def drive(scenario, playback_ticks=None):
    t=[0.0]; player=[None]; transition=[False]; blank=[False]; fault=[False]; opened=[False]
    metadata_calls=[]; ticks=[]; clears=[]; states=[]; starts=[]
    pause_state=[False]
    sys.path.insert(0,str(BASE/"resources/lib"))
    from resolver import Media
    A=Media("Series","A","",1,1,"",item_id=44)
    B=Media("Series","B","",1,2,"",item_id=45)
    A_REVISED=replace(A,title="A revised",filename="renamed.mkv")
    def label(m):return m.title if m else None
    class Monitor:
        def abortRequested(self):return t[0]>=(50 if scenario=="retry" else 12)
        def waitForAbort(self,sec):
            t[0]+=sec
            if scenario in ("replace","stale_metadata","changed_url","missing","stale_label","same_id_conflict","hard_same","epoch_race","silent","hard_handoff","hard_io_error","reused_id","hard_false") and t[0]>=3 and not transition[0]:
                transition[0]=True;blank[0]=scenario not in ("silent","epoch_race","hard_same","hard_handoff","hard_io_error","reused_id","hard_false")
                if scenario in ("hard_same","hard_handoff","hard_io_error","hard_false"):player[0].onPlayBackStarted();player[0].onAVStarted()
                elif scenario not in ("missing","silent","epoch_race","reused_id"):player[0].onAVStarted()
            if scenario=="osd_playback":
                actual_pause=6<=t[0]<8 or 10.5<=t[0]<11.5
                if actual_pause!=pause_state[0]:
                    pause_state[0]=actual_pause
                    (player[0].onPlayBackPaused if actual_pause else player[0].onPlayBackResumed)()
            if scenario=="opening_wait" and t[0]>=4 and not fault[0]:
                fault[0]=True;player[0].onAVStarted()
            return self.abortRequested()
    class Player:
        def __init__(self):player[0]=self
        def getPlayingFile(self):
            if scenario=="hard_io_error" and transition[0] and not fault[0]:
                fault[0]=True;raise RuntimeError("Kodi path temporarily unavailable")
            if blank[0]:
                blank[0]=False;return ""
            if scenario in ("provisional","provisional_fullscreen","slow_handoff","slow_blank_handoff","plugin_stays","plugin_no_clock","hard_handoff","opening_wait"):
                delay=2.6 if scenario in ("slow_handoff","slow_blank_handoff") else 3 if scenario=="hard_handoff" else 1.1
                if scenario=="slow_blank_handoff" and 2.6<=t[0]<3.0:return ""
                if scenario in ("plugin_stays","plugin_no_clock","opening_wait") or t[0]<delay:return "plugin://example.test/item"
                return "http://example.test/stream"
            return "remote-test/other" if scenario in ("changed_url","stale_label","same_id_conflict") and transition[0] else "remote-test/stream"
        def isPlayingVideo(self):
            if scenario=="hard_false" and transition[0] and not fault[0]:
                fault[0]=True;return False
            if scenario=="idle_replay" and 3<=t[0]<5:return False
            return True
        def getTime(self):
            if scenario=="transient" and t[0]>=3 and not fault[0]:
                fault[0]=True;raise RuntimeError("transient player read")
            if scenario=="osd_playback":
                return t[0]-min(max(t[0]-6,0),2)-min(max(t[0]-10.5,0),1)
            return 0.0 if scenario=="plugin_no_clock" else t[0] if not transition[0] else t[0]-3
    class Controller:
        def __init__(self):
            self.status="idle"; self.result=self.driver=None; self.media=None
        def begin(self,media,*args):
            self.media=media; starts.append((round(t[0],2),label(media)))
            self.status="error" if scenario=="retry" else "active"
        def end(self):
            clears.append((round(t[0],2),label(self.media)))
            self.media=None;self.status="idle"
        def close(self):self.end()
        def tick(self,*args,**kw):
            ticks.append((round(t[0],2),label(self.media)))
            if playback_ticks is not None:
                media_time, wall, running, visible = args
                playback_ticks.append((round(wall,2),media_time,running,visible,kw.get("paused",False),kw.get("resync",False)))
    xbmc=types.SimpleNamespace(Player=Player,Monitor=Monitor,LOGINFO=1,LOGWARNING=2,
                                log=lambda *_:None,getCondVisibility=lambda cond:scenario=="osd_playback" and cond=="Player.Paused" and pause_state[0])
    def current_dialog():
        if scenario=="osd_playback" and 3<=t[0]<10:
            return 12901 if t[0]<5 else 13000
        return 0
    xbmcgui=types.SimpleNamespace(
        getCurrentWindowId=lambda:12005 if scenario!="provisional" or t[0]>=1.3 else 10000,
        getCurrentWindowDialogId=current_dialog,
        Window=lambda _:types.SimpleNamespace(setProperty=lambda k,v:states.append(v),getProperty=lambda k:"1" if k=="danmu.overlay.quick" else ""))
    addon=types.SimpleNamespace(getSetting=lambda k:{"enabled":"true","api_url":"dummy"}.get(k,""))
    with patch.dict(sys.modules,dict(xbmc=xbmc,xbmcaddon=types.SimpleNamespace(Addon=lambda *_:addon),
                                     xbmcgui=xbmcgui,xbmcvfs=types.SimpleNamespace())):
        spec=importlib.util.spec_from_file_location("service_lifecycle_under_test",BASE/"service.py")
        subject=importlib.util.module_from_spec(spec);spec.loader.exec_module(subject)
        def meta():
            metadata_calls.append(round(t[0],2))
            if scenario=="late" and t[0]<6:return None
            if scenario=="idle_replay" and 3<=t[0]<5:return None
            if scenario in ("stale_metadata","changed_url","missing") and transition[0] and t[0]<5:
                return A
            if scenario in ("stale_label","hard_handoff","hard_io_error","hard_false") and transition[0] and t[0]<8:return A_REVISED
            if scenario=="same_id_conflict" and transition[0] and t[0]<8:return replace(A,episode=2,title="conflicting")
            if scenario=="hard_same":return A
            if scenario=="reused_id" and transition[0]:return replace(A,show="Other Series",title="conflict")
            if scenario=="opening_wait" and not opened[0]:
                opened[0]=True;player[0].onPlayBackStarted()
            if scenario=="epoch_race" and not fault[0] and t[0]>=1.5:
                fault[0]=True;player[0].onAVStarted()
                return A
            return B if transition[0] else A
        subject.time=types.SimpleNamespace(monotonic=lambda:t[0])
        subject.active_font_profile=lambda:None
        subject.make_controller=lambda *_:Controller()
        subject.dimensions=lambda:(1920,1080)
        subject.current_media=meta
        subject.run()
    return metadata_calls,ticks,clears,starts,states


class RealServiceLifecycleTests(unittest.TestCase):
    def test_osd_does_not_pause_playing_overlay(self):
        playback=[]
        drive("osd_playback", playback)
        # OSD open while playing; true pause while it remains open; resume
        # with OSD still open; finally dismiss it. Avoid boundary rounding.
        for lo,hi,paused in ((3.2,4.8,False),(5.2,5.8,False),(6.2,7.8,True),(8.2,9.8,False),(10.1,10.45,False),(10.65,11.35,True),(11.65,11.95,False)):
            rows=[row for row in playback if lo<=row[0]<hi]
            self.assertGreater(len(rows),2)
            for wall,clock,running,visible,frozen,resync in rows:
                self.assertTrue(visible)
                self.assertEqual(frozen,paused,(wall,clock))
                self.assertEqual(running,not paused)
                self.assertFalse(resync)
                self.assertAlmostEqual(clock,wall-min(max(wall-6,0),2)-min(max(wall-10.5,0),1),delta=.02)

    def test_same_url_replace_temporary_empty_url(self):
        _,ticks,clears,starts,states=drive("replace")
        self.assertTrue(any(t<3 and m=="A" for t,m in ticks))
        invalidated=next(t for t,m in clears if t>=3 and m=="A")
        self.assertFalse(any(t>=invalidated and m=="A" for t,m in ticks))
        self.assertTrue(any(t>=3 and m=="A" for t,m in clears))
        self.assertEqual(ticks[-1][1],"B")
        self.assertEqual([s[1] for s in starts],["A","B"])
        self.assertIn("waiting_metadata",states)

    def test_stale_metadata_after_avstart(self):
        for scenario in ("stale_metadata","changed_url"):
            _,ticks,clears,starts,_=drive(scenario)
            invalidated=next(t for t,m in clears if t>=3 and m=="A")
            self.assertFalse(any(t>=invalidated and m=="A" for t,m in ticks),scenario)
            self.assertFalse(any(invalidated<=t<5 for t,m in ticks),scenario)
            self.assertEqual(ticks[-1][1],"B")
            self.assertEqual([s[1] for s in starts],["A","B"])

    def test_late_metadata_is_not_permanently_lost(self):
        polls,ticks,_,starts,_=drive("late")
        self.assertTrue(any(t>=6 for t in polls))
        self.assertEqual([s[1] for s in starts],["A"])
        self.assertEqual(ticks[-1][1],"A")
        self.assertLess(len(polls),22)

    def test_retry_budget_and_backoff(self):
        _,_,_,starts,states=drive("retry")
        self.assertEqual(len(starts),3)
        self.assertGreaterEqual(starts[1][0]-starts[0][0],10)
        self.assertGreaterEqual(starts[2][0]-starts[1][0],30)
        self.assertIn("error",states)

    def test_transient_player_error_recovers_same_media(self):
        _,ticks,clears,starts,_=drive("transient")
        self.assertTrue(any(t>=3 and m=="A" for t,m in clears))
        self.assertEqual([m for _,m in starts],["A","A"])
        self.assertEqual(ticks[-1][1],"A")

    def test_missing_replace_callback_and_blank_url(self):
        _,ticks,clears,starts,_=drive("missing")
        invalidated=next(t for t,m in clears if t>=3 and m=="A")
        self.assertFalse(any(t>=invalidated and m=="A" for t,m in ticks))
        self.assertEqual(ticks[-1][1],"B")

    def test_provisional_plugin_url_to_stream_before_fullscreen(self):
        _,ticks,_,starts,_=drive("provisional")
        self.assertEqual([m for _,m in starts],["A"])
        self.assertEqual(ticks[-1][1],"A")

    def test_provisional_url_change_after_fullscreen_before_settle(self):
        _,ticks,_,starts,_=drive("provisional_fullscreen")
        self.assertEqual([m for _,m in starts],["A"])
        self.assertGreaterEqual(starts[0][0],2.6)
        self.assertEqual(ticks[-1][1],"A")

    def test_late_plugin_handoff_after_render_started(self):
        _,ticks,clears,starts,_=drive("slow_handoff")
        self.assertTrue(starts)
        self.assertEqual(ticks[-1][1],"A")
        self.assertTrue(any(t>=2.6 and m=="A" for t,m in clears))
        self.assertGreaterEqual(len(starts),2)

    def test_persistent_plugin_requires_advancing_clock(self):
        _,ticks,_,starts,_=drive("plugin_stays")
        self.assertEqual(ticks[-1][1],"A")
        _,ticks,_,starts,_=drive("plugin_no_clock")
        self.assertEqual(starts,[])
        self.assertEqual(ticks,[])

    def test_stale_title_change_and_conflicting_id_never_commit(self):
        for scenario in ("stale_label","same_id_conflict"):
            _,ticks,clears,starts,_=drive(scenario)
            self.assertEqual([m for _,m in starts],["A","B"],scenario)
            invalidated=next(t for t,m in clears if t>=3 and m=="A")
            self.assertFalse(any(t>=invalidated and m!="B" for t,m in ticks))
            self.assertEqual(ticks[-1][1],"B")

    def test_explicit_opening_same_id_remains_fail_closed(self):
        _,ticks,clears,starts,_=drive("hard_same")
        self.assertEqual([m for _,m in starts],["A"])
        invalidated=next(t for t,m in clears if t>=3 and m=="A")
        self.assertFalse(any(t>=invalidated for t,m in ticks))

    def test_silent_same_url_metadata_switch_detected(self):
        _,ticks,clears,starts,_=drive("silent")
        self.assertEqual([m for _,m in starts],["A","B"])
        self.assertEqual(ticks[-1][1],"B")

    def test_callback_during_confirmation_does_not_commit_old_candidate(self):
        _,ticks,clears,starts,_=drive("epoch_race")
        self.assertFalse(any(t<=1.6 for t,_ in starts))
        self.assertEqual(ticks[-1][1],"B")

    def test_hard_opening_disallows_plugin_handoff_exemption(self):
        _,ticks,clears,starts,_=drive("hard_handoff")
        self.assertEqual([m for _,m in starts],["A","B"])
        invalidated=next(t for t,m in clears if t>=3 and m=="A")
        self.assertFalse(any(t>=invalidated and m!="B" for t,m in ticks))

    def test_opening_waits_for_av_started_even_when_plugin_clock_advances(self):
        _,ticks,_,starts,_=drive("opening_wait")
        self.assertEqual([m for _,m in starts],["A"])
        self.assertGreaterEqual(starts[0][0],4)

    def test_late_plugin_handoff_with_blank_path_gap(self):
        _,ticks,clears,starts,_=drive("slow_blank_handoff")
        self.assertEqual([m for _,m in starts],["A","A"])
        self.assertEqual(ticks[-1][1],"A")
        self.assertTrue(any(t>=2.6 and m=="A" for t,m in clears))

    def test_hard_event_survives_path_read_exception(self):
        _,ticks,clears,starts,_=drive("hard_io_error")
        self.assertEqual([m for _,m in starts],["A","B"])
        invalidated=next(t for t,m in clears if t>=3 and m=="A")
        self.assertFalse(any(t>=invalidated and m!="B" for t,m in ticks))

    def test_reused_id_conflicting_series_clears_overlay(self):
        _,ticks,clears,starts,_=drive("reused_id")
        self.assertEqual([m for _,m in starts],["A"])
        invalidated=next(t for t,m in clears if t>=3 and m=="A")
        self.assertFalse(any(t>=invalidated for t,m in ticks))

    def test_single_false_after_avstart_does_not_forget_previous_media(self):
        _,ticks,clears,starts,_=drive("hard_false")
        self.assertEqual([m for _,m in starts],["A","B"])
        invalidated=next(t for t,m in clears if t>=3 and m=="A")
        self.assertFalse(any(t>=invalidated and m!="B" for t,m in ticks))

    def test_true_idle_replay_same_media_can_recover(self):
        _,ticks,clears,starts,_=drive("idle_replay")
        self.assertEqual([m for _,m in starts],["A","A"])
        self.assertEqual(ticks[-1][1],"A")
