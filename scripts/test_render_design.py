#!/usr/bin/env python3
"""A55 单测：稿侧渲染的找帧与裁框口径。

渲染那一步要真浏览器，单测里不拉（拉一次几十秒，还随 Edge/Chrome 版本飘）；
这里钉的是「拿到图之后」的判据：怎么算一帧、帧号怎么取、裁框越界必须拒。
用 PIL 画几张纯色假页当夹具。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PIL import Image, ImageDraw  # noqa: E402

import render_design as rd  # noqa: E402

BG = (255, 255, 255)


TOP = 20   # 页面顶部留一条白边：底色取左上角那一像素，第一块内容不能压在第 0 行


def fake_page(bands: list[tuple[int, int]], *, width: int = 40) -> Image.Image:
    """白底 + 几条黑带：[(y1, y2)] 各画一条黑带，其余留白当分隔。坐标含顶部白边。"""
    height = (bands[-1][1] if bands else 0) + TOP + 20
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    for y1, y2 in bands:
        draw.rectangle([0, y1 + TOP, width - 1, y2 + TOP - 1], fill=(20, 20, 20))
    return img


class FrameTest(unittest.TestCase):
    def test_background_is_top_left_pixel(self):
        img = Image.new("RGB", (10, 10), (32, 33, 36))
        self.assertEqual(rd.page_background(img), (32, 33, 36))

    def test_two_bands_two_frames(self):
        img = fake_page([(0, 100), (120, 220)])
        self.assertEqual(rd.find_frames(img), [(TOP, TOP + 100), (TOP + 120, TOP + 220)])

    def test_thin_strip_is_not_a_frame(self):
        img = fake_page([(0, 100), (110, 115)])   # 第二块只有 5 行
        self.assertEqual(rd.find_frames(img), [(TOP, TOP + 100)])

    def test_one_off_noise_row_does_not_split(self):
        img = fake_page([(0, 100)])
        draw = ImageDraw.Draw(img)
        draw.point((20, TOP), fill=(255, 0, 0))    # 帧首行一个异色像素
        self.assertEqual(rd.find_frames(img), [(TOP, TOP + 100)])

    def test_name_letters(self):
        self.assertEqual(rd.human_name(0), "A")
        self.assertEqual(rd.human_name(4), "E")
        self.assertEqual(rd.human_name(26), "Z1")


class PickFrameTest(unittest.TestCase):
    FRAMES = [(151, 1535), (1571, 1747), (1749, 2955)]

    def test_pick_by_letter(self):
        self.assertEqual(rd.pick_frame(self.FRAMES, "b"), (1571, 1747))

    def test_pick_out_of_range(self):
        self.assertIsNone(rd.pick_frame(self.FRAMES, "E"))

    def test_pick_garbage(self):
        self.assertIsNone(rd.pick_frame(self.FRAMES, "1"))


class BoxTest(unittest.TestCase):
    def test_inside(self):
        self.assertTrue(rd.box_inside((568, 6521, 1806, 7131), (5831, 7215)))

    def test_touching_edges_counts(self):
        self.assertTrue(rd.box_inside((0, 5831, 10, 7215), (5831, 7215)))

    def test_outside_is_refused(self):
        self.assertFalse(rd.box_inside((568, 690, 1806, 1300), (5831, 7215)))

    def test_no_frame_means_no_check(self):
        self.assertTrue(rd.box_inside((0, 0, 10, 10), None))

    def test_parse_box(self):
        self.assertEqual(rd.parse_box("568, 6521, 1806, 7131"), (568, 6521, 1806, 7131))

    def test_parse_box_rejects_inverted(self):
        with self.assertRaises(Exception):
            rd.parse_box("100,100,50,200")

    def test_parse_size(self):
        self.assertEqual(rd.parse_size("1238x610"), (1238, 610))

    def test_parse_size_rejects_garbage(self):
        with self.assertRaises(Exception):
            rd.parse_size("big")


class EvidenceTest(unittest.TestCase):
    """已提交的稿侧帧必须还在、尺寸与对稿表写的一致。"""

    PNG = rd.ROOT / "design" / "render" / "hig-themerow.png"
    EXPECT = (1238, 610)

    def test_committed_frame_size(self):
        if not self.PNG.exists():
            self.skipTest("这一版还没出这张稿侧帧")
        with Image.open(self.PNG) as im:
            self.assertEqual(im.size, self.EXPECT)


if __name__ == "__main__":
    unittest.main()
