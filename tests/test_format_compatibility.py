"""Synthetic protocol coverage; no real comment text or third-party script in tests.

Document the current compatibility boundary rather than claiming effects that
are not rendered. Change expectations only with the corresponding implementation.
"""
import json
import pathlib
import sys
import unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"service.danmu.overlay/resources/lib"))
from schedule import normalize,compile_timeline,Layout
from renderer import NativeRenderer
from test_schedule import FakeControl,FakeWindow


class FormatCompatibilityTests(unittest.TestCase):
    def test_mode_boundary_and_no_effect_code_execution(self):
        raw=[{"p":f"1,{mode},16711680","m":"test"} for mode in range(1,10)]
        raw.extend([
            {"p":"2,7,16777215","m":json.dumps([.2,.3,"0-1",4,"positioned",35,0,.8,.5,2000,0,True,"Example Font"])},
            {"p":"3,8,16777215","m":"throw new Error('must not execute')"},
            {"p":"4,9,16777215","m":"def text { content = 'must not execute'; }"},
        ])
        self.assertEqual({c.mode for c in normalize(raw)},{1,4,5})
        self.assertEqual(len(normalize(raw)),3)

    def test_markup_control_safety_and_unicode_boundary(self):
        rows=[{"p":"1,1,16777215","m":"中日한글 café \U0001F600 [COLOR red]\u202e"},
              {"p":"2,1,16777215","m":"e\u0301 + \U00020BB7"},
              {"p":"3,1,16777215","m":"\U0001F469\u200d\U0001F4BB"},
              {"p":"NaN,1,16777215","m":"invalid"},
              {"p":"5,1,NaN","m":"invalid"}]
        out=normalize(rows)
        self.assertEqual(len(out),3)
        self.assertIn("［COLOR red］",out[0].text)
        self.assertNotIn("\u202e",out[0].text)
        self.assertIn("\u0301",out[1].text)
        self.assertIn("\U00020BB7",out[1].text)
        # Current sanitizer removes all format controls, including ZWJ. This
        # preserves safety but means some compound emoji are split.
        self.assertNotIn("\u200d",out[2].text)

    def test_color_parsed_but_not_rendered_in_current_version(self):
        comments=normalize([{"p":"1,1,16711680","m":"red"},{"p":"2,1,0","m":"black"}])
        self.assertEqual(comments[0].color,0xff0000)
        self.assertEqual(comments[1].color,0xffffff) # current black fallback
        cfg=Layout(1920,1080,30,49)
        placement=compile_timeline(comments,cfg).events[0]
        r=NativeRenderer(FakeWindow(),FakeControl,"font13",204,24,49)
        try:
            r.show(placement,placement.t)
            self.assertEqual(r.active[0][2].style["textColor"],"0xCCFFFFFF")
        finally:r.close()

    def test_bottom_mode_absent_by_default_to_protect_subtitles(self):
        cfg=Layout(1920,1080,30,49,bottom_rows=0)
        out=compile_timeline(normalize([{"p":"1,4,16777215","m":"bottom"}]),cfg)
        self.assertEqual(len(out.events),0)
        self.assertEqual(out.stats["lane_drop"],1)
