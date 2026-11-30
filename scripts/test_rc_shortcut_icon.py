"""A51 的纯逻辑：快捷方式图标到底指没指到本版 ico。"""

import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rc  # noqa: E402


class ShortcutIconVerdictTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.icon = self.tmp / "Portio" / "icons" / "portio-1.2.1-RC1.ico"
        self.icon.parent.mkdir(parents=True)
        self.exe = self.tmp / "Portio" / "portio-app.exe"
        self.exe.write_bytes(b"exe")

    def tearDown(self):
        self._tmp.cleanup()

    def _write_icon(self, size: int = 4096):
        self.icon.write_bytes(b"i" * size)
        return self.icon

    def _link(self, icon=None, target=None, name="Portio.lnk"):
        return {
            "path": str(self.tmp / name),
            "target": str(target or self.exe),
            "icon": f"{icon or self.icon},0",
        }

    def test_wrong_registry_version_fails(self):
        self._write_icon()
        status, detail = rc.shortcut_icon_verdict(
            "1.2.0-RC1", "1.2.1-RC1", self.icon, self.icon.stat().st_size,
            [self._link()], self.exe)
        self.assertEqual(status, rc.FAIL)
        self.assertIn("1.2.0-RC1", detail)

    def test_missing_icon_fails(self):
        status, detail = rc.shortcut_icon_verdict(
            "1.2.1-RC1", "1.2.1-RC1", self.icon, 0, [self._link()], self.exe)
        self.assertEqual(status, rc.FAIL)
        self.assertIn("不在", detail)

    def test_empty_icon_fails(self):
        self._write_icon(0)
        status, detail = rc.shortcut_icon_verdict(
            "1.2.1-RC1", "1.2.1-RC1", self.icon, 0, [self._link()], self.exe)
        self.assertEqual(status, rc.FAIL)
        self.assertIn("空的", detail)

    def test_no_shortcuts_is_unverified(self):
        self._write_icon()
        status, detail = rc.shortcut_icon_verdict(
            "1.2.1-RC1", "1.2.1-RC1", self.icon, self.icon.stat().st_size, [], self.exe)
        self.assertEqual(status, rc.SKIP)
        self.assertIn("没有", detail)

    def test_good_links_pass(self):
        self._write_icon()
        links = [self._link(name="Portio 桌面.lnk"), self._link(name="Portio 开始菜单.lnk")]
        status, detail = rc.shortcut_icon_verdict(
            "1.2.1-RC1", "1.2.1-RC1", self.icon, self.icon.stat().st_size, links, self.exe)
        self.assertEqual(status, rc.PASS)
        self.assertIn("2 个快捷方式", detail)

    def test_icon_pointing_back_to_exe_fails(self):
        self._write_icon()
        link = self._link()
        link["icon"] = ",0"
        status, detail = rc.shortcut_icon_verdict(
            "1.2.1-RC1", "1.2.1-RC1", self.icon, self.icon.stat().st_size, [link], self.exe)
        self.assertEqual(status, rc.FAIL)
        self.assertIn("图标指向", detail)

    def test_target_elsewhere_fails(self):
        self._write_icon()
        status, detail = rc.shortcut_icon_verdict(
            "1.2.1-RC1", "1.2.1-RC1", self.icon, self.icon.stat().st_size,
            [self._link(target=self.tmp / "old.exe")], self.exe)
        self.assertEqual(status, rc.FAIL)
        self.assertIn("目标", detail)

    def test_icon_path_comparison_is_case_insensitive(self):
        self._write_icon()
        link = self._link(icon=Path(str(self.icon).upper()))
        status, _ = rc.shortcut_icon_verdict(
            "1.2.1-RC1", "1.2.1-RC1", self.icon, self.icon.stat().st_size, [link], self.exe)
        self.assertEqual(status, rc.PASS)


class ShortcutIconPathTest(unittest.TestCase):
    def test_path_uses_localappdata_and_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = rc.shortcut_icon_path({"LOCALAPPDATA": tmp}, "1.2.1-RC1")
            self.assertEqual(p, Path(tmp) / "Portio" / "icons" / "portio-1.2.1-RC1.ico")

    def test_no_localappdata_is_none(self):
        self.assertIsNone(rc.shortcut_icon_path({}, "1.2.1-RC1"))


if __name__ == "__main__":
    unittest.main()
