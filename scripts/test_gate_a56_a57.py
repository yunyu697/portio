"""A56 / A57 两条新门禁自己的单测：只测纯函数与「判据里的常量写错了就红」那几处。

真跑（下载、安装、改注册表）都在门禁脚本里，不进单测——CI 上没有安装器、也不该去改
runner 的系统主题。这里钉的是三件容易悄悄写错的事：
  1. 从清单里挑 setup 资产：只认 windows-x64 的 .exe，且要最新那条；
  2. 系统「下载」目录要从 User Shell Folders 解析（这台机器重定向到了 D 盘，猜会猜错）；
  3. 主题那条的注册表路径必须是 `...\\CurrentVersion\\Themes\\Personalize`——少一段
     `CurrentVersion` 就会打到一个不存在的键，门禁会在「读原值」那一步直接崩。
"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name):
    """导入门禁模块；依赖不全就跳过整组，而不是把 CI 弄红。

    这两条门禁只在 Windows 真机上跑，`ux_smoke` 还要 `websocket-client`。CI 的
    「进位规则单测」只装 Pillow，装不上就老实记 skipped，别报 error 冒充代码坏了。
    """
    try:
        spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    except ImportError as exc:  # 少了 websocket / paramiko 这类真机依赖
        raise unittest.SkipTest(f"这条门禁的依赖没装齐（{exc}），本机跳过")


class SetupAssetTest(unittest.TestCase):
    def setUp(self):
        self.mod = load("update_cycle_check")

    def test_picks_last_windows_exe(self):
        rows = [
            {"version": "1.4.8-Alpha4", "platform": "windows-x64", "asset": "Portio_a.exe", "bytes": 1, "sha256": "x"},
            {"version": "1.4.9-Alpha5", "platform": "linux-x64", "asset": "Portio_b.AppImage", "bytes": 2, "sha256": "y"},
            {"version": "1.4.9-Alpha5", "platform": "windows-x64", "asset": "Portio_c-setup.exe", "bytes": 3, "sha256": "z"},
            {"version": "1.4.9-Alpha5", "platform": "macos-universal", "asset": "Portio_d.dmg", "bytes": 4, "sha256": "w"},
        ]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "artifacts.json"
            p.write_text(json.dumps({"items": rows}), encoding="utf-8")
            self.mod.MANIFEST = str(p)
            got = self.mod.latest_windows_setup()
        self.assertEqual(got["asset"], "Portio_c-setup.exe")

    def test_no_windows_rows_means_none(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "artifacts.json"
            p.write_text(json.dumps({"items": [{"platform": "linux-x64", "asset": "a.AppImage"}]}), encoding="utf-8")
            self.mod.MANIFEST = str(p)
            self.assertIsNone(self.mod.latest_windows_setup())


class DownloadsDirTest(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "系统「下载」目录靠注册表 User Shell Folders 解析，只有 Windows 有")
    def test_resolves_to_existing_dir(self):
        mod = load("update_cycle_check")
        got = mod.known_downloads()
        self.assertTrue(os.path.isdir(got), got)
        # 不许把「猜的」当结果：真解析到了就必须是系统登记的那条
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        guid = "{374DE290-123F-4565-9164-39C4925E467B}"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            raw, _ = winreg.QueryValueEx(k, guid)
        self.assertEqual(os.path.normcase(got), os.path.normcase(os.path.expandvars(raw)))


class ThemeRegistryPathTest(unittest.TestCase):
    def test_personalize_path_has_current_version(self):
        mod = load("theme_live_check")
        self.assertEqual(
            mod.PERSONALIZE,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")

    def test_key_would_have_apps_use_light_theme(self):
        mod = load("theme_live_check")
        self.assertEqual(mod.APPS_LIGHT, "AppsUseLightTheme")


if __name__ == "__main__":
    unittest.main()
