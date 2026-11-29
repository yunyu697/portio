"""A50 的纯逻辑：装完那份在不在、版本对不对、拉起结论怎么翻。"""

import tempfile
import unittest
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rc  # noqa: E402


class InstalledVerdictTest(unittest.TestCase):
    def test_missing_install_is_unverified(self):
        status, detail = rc.installed_launch_verdict(
            False, "1.1.9-RC1", "1.1.9-RC1", (rc.PASS, "窗口在"))
        self.assertEqual(status, rc.SKIP)
        self.assertIn("还没安装", detail)

    def test_wrong_registry_version_fails(self):
        status, detail = rc.installed_launch_verdict(
            True, "1.1.8-RC1", "1.1.9-RC1", (rc.PASS, "窗口在"))
        self.assertEqual(status, rc.FAIL)
        self.assertIn("1.1.8-RC1", detail)

    def test_pass_names_installed_version(self):
        status, detail = rc.installed_launch_verdict(
            True, "1.1.9-RC1", "1.1.9-RC1", (rc.PASS, "窗口标题 'Portio'，撑过 8s 没退"))
        self.assertEqual(status, rc.PASS)
        self.assertIn("安装版 1.1.9-RC1", detail)

    def test_empty_registry_version_still_judges_launch(self):
        status, detail = rc.installed_launch_verdict(
            True, "", "1.1.9-RC1", (rc.FAIL, "窗口标题里出现 ERR:"))
        self.assertEqual(status, rc.FAIL)
        self.assertIn("ERR:", detail)

    def test_launch_failure_is_not_masked_by_version(self):
        status, _ = rc.installed_launch_verdict(
            True, "1.1.9-RC1", "1.1.9-RC1", (rc.FAIL, "起来 4s 内自己退出了"))
        self.assertEqual(status, rc.FAIL)


class InstalledPathTest(unittest.TestCase):
    def test_path_uses_localappdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Portio" / "portio-app.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"x")
            self.assertEqual(rc.installed_app_exe({"LOCALAPPDATA": tmp}), exe)

    def test_no_file_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(rc.installed_app_exe({"LOCALAPPDATA": tmp}))


if __name__ == "__main__":
    unittest.main()
