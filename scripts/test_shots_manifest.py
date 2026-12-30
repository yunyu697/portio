#!/usr/bin/env python3
"""`shots.py` 的清单合并口径：重出基础图不许把别的脚本并进来的行吞掉。

背景：`shots.py` 只认识自己那 12 张基础场景，队列 / 转发 / 权限 / 历史 / 书签 / 配色
是 `alpha3_e2e.py` 拍完由 `merge_*.py` 并进来的。2026-12-07 之前这里是「整份重写」，
Alpha9 重出基础图时把 9 条历史证据一起写没了——图还在盘上，A31 只核条数对得上，
一路绿到发布。这里钉住三件事：别人的行留着、同名的就地换、永远不比旧清单短。
"""

import sys
import shutil
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shots as sh  # noqa: E402

VER = "1.2.6-Alpha9"
STAMP = "2026-12-07T14:00:00+08:00"


def row(name, size, theme="light"):
    return {"file": name, "scene": name, "theme": theme, "label": "说明",
            "width": 1180, "height": 690, "bytes": size}


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="portio-shots-")
        # 单测也要自己收：这条跑一次留一份，跑 RC 几十次就在盘上堆几十份（DT-2805）
        self.addCleanup(shutil.rmtree, self.dir, True)

    def touch(self, *names):
        """在临时出图目录里放上同名空文件。

        `merge_manifest` 现在会撤掉「场景已退役、盘上也没有」的行（免得清单指着不存在的图）。
        真实仓库里这些图都在盘上，所以用例也得把文件先放好，否则量到的是撤行而不是合并。
        """
        for name in names:
            Path(self.dir, name).write_bytes(b"")

    def merge(self, old, new):
        return sh.merge_manifest(old, new, VER, STAMP, (1180, 690), 2, self.dir)

    def test_keeps_rows_from_other_scripts(self):
        old = {"version": "1.2.6-Alpha8",
               "shots": [row("alpha4-split-light.png", 111), row("portio-light-main.png", 1)]}
        self.touch("alpha4-split-light.png", "portio-light-main.png", "portio-light-form.png")
        doc, replaced, prev_n, _ = self.merge(
            old, [row("portio-light-main.png", 2), row("portio-light-form.png", 3)])
        self.assertEqual([r["file"] for r in doc["shots"]],
                         ["alpha4-split-light.png", "portio-light-main.png", "portio-light-form.png"])
        self.assertEqual(doc["shots"][0]["bytes"], 111)
        self.assertEqual(doc["shots"][1]["bytes"], 2)
        self.assertEqual((replaced, prev_n), (1, 2))

    def test_never_shrinks_below_old(self):
        """旧写法「只写本轮 12 张」在这里会掉到 1 条，这就是 Alpha9 丢 9 条的现场。"""
        old = {"shots": [row("portio-light-files.png", 10), row("portio-light-editor.png", 20)]}
        self.touch("portio-light-files.png", "portio-light-editor.png", "portio-light-main.png")
        doc, replaced, prev_n, _ = self.merge(old, [row("portio-light-main.png", 30)])
        self.assertEqual(len(doc["shots"]), 3)
        self.assertEqual(replaced, 0)
        self.assertEqual(prev_n, 2)

    def test_order_of_untouched_rows_is_stable(self):
        old = {"shots": [row(f"keep-{i}.png", i) for i in range(5)]}
        self.touch(*[f"keep-{i}.png" for i in range(5)], "new.png")
        doc, _, _, _ = self.merge(old, [row("new.png", 99)])
        self.assertEqual([r["file"] for r in doc["shots"]],
                         [f"keep-{i}.png" for i in range(5)] + ["new.png"])

    def test_merge_is_idempotent(self):
        old = {"shots": [row("portio-light-main.png", 1)]}
        once, _, _, _ = self.merge(old, [row("portio-light-main.png", 2), row("portio-dark-main.png", 3)])
        twice, replaced, _, _ = self.merge(once, [row("portio-light-main.png", 2),
                                                  row("portio-dark-main.png", 3)])
        self.assertEqual([r["file"] for r in once["shots"]], [r["file"] for r in twice["shots"]])
        self.assertEqual(len(twice["shots"]), 2)
        self.assertEqual(replaced, 2)

    def test_no_old_manifest_means_all_new(self):
        doc, replaced, prev_n, _ = self.merge(None, [row("a.png", 1), row("b.png", 2)])
        self.assertEqual(len(doc["shots"]), 2)
        self.assertEqual((replaced, prev_n), (0, 0))

    def test_version_window_and_stamp_are_rewritten(self):
        doc, _, _, _ = self.merge({"version": "1.2.6-Alpha8", "generated": "x",
                                   "window": [1, 1], "scale": 1, "shots": []},
                                  [row("a.png", 1)])
        self.assertEqual((doc["version"], doc["generated"], doc["window"], doc["scale"]),
                         (VER, STAMP, [1180, 690], 2))

    def test_missing_files_are_named(self):
        keep = Path(self.dir) / "on-disk.png"
        keep.write_bytes(b"\x89PNG\r\n\x1a\n")
        doc, _, _, missing = self.merge({"shots": [row("on-disk.png", 8)]},
                                        [row("gone.png", 9)])
        self.assertEqual([r["file"] for r in doc["shots"]], ["on-disk.png", "gone.png"])
        self.assertIn("gone.png", missing)
        self.assertNotIn("on-disk.png", missing)

    def test_broken_manifest_reads_as_empty(self):
        bad = Path(self.dir) / "manifest.json"
        bad.write_text("{ 半截", encoding="utf-8")
        self.assertIsNone(sh.load_manifest(str(bad)))
        self.assertIsNone(sh.load_manifest(str(Path(self.dir) / "nope.json")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
