"""settings_layout_check.py 的口径单测（真机那半截跑不起来，这里钉住判据本身）。

真机那一半要拉 exe、开 CDP，跑一次要一分钟，不适合塞进单测；但「哪八页」「键位轨怎么取代表值」
「判据编号有没有跟文档对齐」这些是纯数据，一处写歪了整条门禁就白跑，所以单独钉住。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import settings_layout_check as slc  # noqa: E402


class SectionsTest(unittest.TestCase):
    def test_eight_sections(self):
        # 设置左栏是八页：界面（外观、键位）、终端与站点（终端、传输、站点）、应用（更新、后台、关于）
        self.assertEqual(slc.SECS, ["look", "keys", "term", "move", "site", "upd", "bg", "about"])

    def test_every_section_has_a_measure_query(self):
        for sec in slc.SECS:
            self.assertIn("#setpane-" + sec, slc.MEAS % sec)


class TrackTest(unittest.TestCase):
    def test_two_columns_split(self):
        # 全局段两列：左列 7 个键位落在 644，右列 6 个落在 844
        vals = [644.0] * 7 + [844.0] * 6
        self.assertEqual(slc.track(vals, "left"), 644.0)
        self.assertEqual(slc.track(vals, "right"), 844.0)

    def test_one_track(self):
        # 半宽段只有一列：左取整簇均值，右也取整簇均值
        vals = [632.0, 632.0, 632.0]
        self.assertEqual(slc.track(vals, "left"), 632.0)
        self.assertEqual(slc.track(vals, "right"), 632.0)

    def test_single_value(self):
        self.assertEqual(slc.track([639.0], "left"), 639.0)
        self.assertEqual(slc.track([639.0], "right"), 639.0)

    def test_empty(self):
        self.assertIsNone(slc.track([], "left"))

    def test_two_lines_are_unequal(self):
        # 回退态实测：全局段左轨 644、抽屉段左轨 632，差 12——这一对必须被量成不等
        left_wide = slc.track([644.0] * 7 + [844.0] * 6, "left")
        left_half = slc.track([632.0] * 7, "left")
        self.assertGreater(abs(left_wide - left_half), 1)


class CodesTest(unittest.TestCase):
    def test_all_codes_documented(self):
        # 判据编号 L1–L11 必须在文件头的口径里逐条写清，否则读数红了没人知道钉的是什么
        doc = slc.__doc__ or ""
        for i in range(1, 12):
            self.assertIn("L%d " % i, doc, "文件头缺 L%d 的口径" % i)

    def test_measure_lists_narrow(self):
        # 「被压窄」的量化形态（宽 < 24 且高 > 60）必须在取数脚本里
        self.assertIn("b.width < 24 && b.height > 60", slc.MEAS)


if __name__ == "__main__":
    unittest.main()
