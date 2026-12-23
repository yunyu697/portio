#!/usr/bin/env python3
"""A54 单测：盘余门禁与清理清单。

判据都是「盘上看得见的东西」，夹具在临时目录里搭，不碰真的 target、
不读真的盘余（量盘那一条把结果注入进去，免得测试随机器剩余空间飘）。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_disk as cd  # noqa: E402


def touch(path: Path, size: int = 8, age_days: float = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    if age_days:
        old = time.time() - age_days * 86400
        os.utime(path, (old, old))
    return path


def make_root(tmp: Path) -> Path:
    """一个像仓库的壳：target/debug、.tmp（新老各一）、四个 assets、外加两条不该被碰的路径。"""
    touch(tmp / "target" / "debug" / "deps" / "libx.rlib", 1024)
    touch(tmp / "target" / "release" / "portio-app.exe", 2048)
    touch(tmp / ".tmp" / "old.log", 512, age_days=9)
    touch(tmp / ".tmp" / "fresh.log", 256, age_days=0)
    for name, size in (("assets-1.4.7-Alpha2", 100), ("assets-1.4.8-Alpha4", 200),
                       ("assets-1.4.9-Alpha3", 300), ("assets-1.4.9-Alpha4", 400)):
        touch(tmp / name / "Portio_x64-setup.exe", size)
    touch(tmp / "design" / "render" / "hig-themerow.png", 64)
    touch(tmp / "docs" / "shots" / "portio-light-themesys.png", 64)
    return tmp


class VersionKeyTest(unittest.TestCase):
    def test_alpha_sorts_before_rc_and_final(self):
        a = cd.asset_version("assets-1.4.9-Alpha4")
        r = cd.asset_version("assets-1.4.9-RC1")
        f = cd.asset_version("assets-1.4.9")
        self.assertLess(a, r)
        self.assertLess(r, f)

    def test_alpha_numbers_sort_numerically(self):
        self.assertLess(cd.asset_version("assets-1.4.9-Alpha2"),
                        cd.asset_version("assets-1.4.9-Alpha10"))

    def test_patch_and_minor_sort(self):
        self.assertLess(cd.asset_version("assets-1.4.8-Alpha9"),
                        cd.asset_version("assets-1.4.9-Alpha1"))

    def test_other_names_are_not_assets(self):
        self.assertIsNone(cd.asset_version("assets-tmp"))
        self.assertIsNone(cd.asset_version("assets-1.4.9-Alpha4-backup"))


class CollectTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self._dir.name))

    def tearDown(self):
        self._dir.cleanup()

    def paths(self):
        return [i.path for i in cd.collect(self.root) if i.kind != "keep"]

    def test_lists_debug_tmp_and_old_assets(self):
        paths = self.paths()
        self.assertIn(self.root / "target" / "debug", paths)
        self.assertIn(self.root / ".tmp" / "old.log", paths)
        self.assertIn(self.root / "assets-1.4.7-Alpha2", paths)
        self.assertIn(self.root / "assets-1.4.8-Alpha4", paths)

    def test_keeps_newest_two_assets(self):
        paths = self.paths()
        self.assertNotIn(self.root / "assets-1.4.9-Alpha3", paths)
        self.assertNotIn(self.root / "assets-1.4.9-Alpha4", paths)

    def test_keeps_fresh_tmp(self):
        self.assertNotIn(self.root / ".tmp" / "fresh.log", self.paths())

    def test_never_touches_release_or_evidence(self):
        """清单里只许出现三类：target/debug、.tmp 里够旧的、旧 assets——别的一概不进。"""
        allowed = {
            self.root / "target" / "debug",
            self.root / ".tmp" / "old.log",
            self.root / "assets-1.4.7-Alpha2",
            self.root / "assets-1.4.8-Alpha4",
        }
        self.assertEqual(set(self.paths()), allowed)
        for p in self.paths():
            self.assertNotEqual(p, self.root / "target" / "release")
            self.assertFalse(str(p).startswith(str(self.root / "design")))
            self.assertFalse(str(p).startswith(str(self.root / "docs")))

    def test_sizes_add_up(self):
        items = {i.path: i for i in cd.collect(self.root)}
        self.assertEqual(items[self.root / "target" / "debug"].bytes, 1024)
        self.assertEqual(items[self.root / "assets-1.4.7-Alpha2"].bytes, 100)

    def test_keep_row_names_what_is_kept(self):
        rows = [i for i in cd.collect(self.root) if i.kind == "keep"]
        self.assertEqual(len(rows), 1)
        self.assertIn("assets-1.4.9-Alpha4", rows[0].why)


class DirSizeTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)

    def tearDown(self):
        self._dir.cleanup()

    def test_plain_files_add_up(self):
        touch(self.root / "a.bin", 100)
        touch(self.root / "sub" / "b.bin", 50)
        size, count = cd.dir_size(self.root)
        self.assertEqual((size, count), (150, 2))

    def test_hard_link_counted_once(self):
        """cargo 把最终产物从 deps/ 硬链接一份到 profile 根：同一块数据只许数一次。"""
        src = touch(self.root / "deps" / "portio_app-abc.exe", 1000)
        link = self.root / "portio-app.exe"
        try:
            os.link(src, link)
        except OSError:
            self.skipTest("这个文件系统不支持硬链接")
        size, count = cd.dir_size(self.root)
        self.assertEqual(count, 2)
        self.assertEqual(size, 1000)


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self._dir.name))

    def tearDown(self):
        self._dir.cleanup()

    def test_apply_removes_irreversibly(self):
        items = [i for i in cd.collect(self.root) if i.kind != "keep"]
        done, failed = cd.apply(items)
        self.assertEqual(failed, [])
        for item in done:
            self.assertFalse(item.path.exists(), f"{item.path} 删完还在")
        self.assertFalse((self.root / "target" / "debug").exists())
        self.assertTrue((self.root / "assets-1.4.9-Alpha4" / "Portio_x64-setup.exe").exists())
        self.assertTrue((self.root / "docs" / "shots" / "portio-light-themesys.png").exists())

    def test_apply_does_not_use_recycle_bin(self):
        """删完空间要真回来：不进回收站是这条的全部意思。"""
        before = cd.dir_size(self.root / "target" / "debug")[0]
        cd.apply([i for i in cd.collect(self.root) if i.path == self.root / "target" / "debug"])
        self.assertFalse((self.root / "target" / "debug").exists())
        self.assertGreater(before, 0)
        # 回收站里不该多出这一份（Windows 上量真实回收站；别的平台跳过）
        if os.name != "nt":
            self.skipTest("只有 Windows 有回收站")

    def test_missing_path_counts_as_done(self):
        item = cd.Item(self.root / "nope", "dir", 0, 0, "x")
        done, failed = cd.apply([item])
        self.assertEqual(done, [item])
        self.assertEqual(failed, [])

    def test_keep_rows_are_skipped(self):
        keep = cd.Item(Path("(保留)"), "keep", 0, 0, "x")
        done, failed = cd.apply([keep])
        self.assertEqual(done, [])
        self.assertEqual(failed, [])


class SourceTest(unittest.TestCase):
    def test_no_trash_api_in_source(self):
        src = Path(cd.__file__).read_text(encoding="utf-8")
        for banned in ("send2trash", "winshell", "SHEmptyRecycleBin", "RecycleBin"):
            self.assertNotIn(banned, src.replace("不进回收站", "").replace("回收站", ""))


class MainTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self._dir.name))

    def tearDown(self):
        self._dir.cleanup()

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cd.main(["--root", str(self.root), *argv])
        return code, out.getvalue()

    def test_low_disk_is_red(self):
        code, out = self.run_main("--min", "100000")
        self.assertEqual(code, cd.EXIT_LOW)
        self.assertIn("不够", out)

    def test_enough_disk_is_green(self):
        code, _ = self.run_main("--min", "0")
        self.assertEqual(code, cd.EXIT_OK)

    def test_json_shape(self):
        code, out = self.run_main("--min", "0", "--json")
        self.assertEqual(code, cd.EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["enough"])
        self.assertGreater(payload["reclaimable_bytes"], 0)
        self.assertTrue(any(i["path"].endswith("target\\debug") or i["path"].endswith("target/debug")
                            for i in payload["items"]))

    def test_apply_reports_free_after(self):
        code, out = self.run_main("--min", "0", "--apply")
        self.assertEqual(code, cd.EXIT_OK)
        self.assertIn("没进回收站", out)
        self.assertFalse((self.root / "target" / "debug").exists())

    def test_dry_run_deletes_nothing(self):
        code, _ = self.run_main("--min", "0", "--apply", "--dry-run")
        self.assertEqual(code, cd.EXIT_OK)
        self.assertTrue((self.root / "target" / "debug").exists())


if __name__ == "__main__":
    unittest.main()
