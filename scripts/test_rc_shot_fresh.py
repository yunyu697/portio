"""A31 第二条（截图对着当前这套界面）的单测。

判据取**界面内容指纹**：清单里每条的 `ui` 要等于 `ui/` 现在的内容指纹
（`shots_manifest.ui_fingerprint()`，行尾归一后的哈希）。

几种情形都得钉住：指纹对得上 → 绿；某张停在旧指纹 → 红并点名；清单里没有指纹
（`--sync` 对齐来的）→ 红；空清单 → 跳过。另外两条是这一轮的教训（DT-2215）：
`git add`/提交把 ui 的 mtime 刷成提交那一刻，指纹不能跟着变；
CRLF 与 LF 是同一份界面，指纹也不能变。

真跑的现场是两处：1.4.9-Alpha9 的 `shots.py --sync` 把版本串与字节数全对齐、图一张没重拍，
A31 判 PASS（DT-1946）；1.4.10-Alpha3 收口时用「拍摄时刻 vs ui 最后改动」，
提交一次之后 157 张全被判旧（DT-2215）——时间口径被 git 顺手改了，内容才是真凭据。
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rc  # noqa: E402
import shots_manifest  # noqa: E402

OLD = "0000000000000000"


def git(repo, *args):
    got = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if got.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 失败：{got.stderr.strip()}")
    return got.stdout.strip()


class ShotFreshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "ui" / "skins").mkdir(parents=True)
        (self.root / "docs" / "shots").mkdir(parents=True)
        (self.root / "ui" / "skins" / "hig.css").write_text("a{}\n", encoding="utf-8", newline="\n")
        (self.root / "ui" / "index.html").write_text(
            "<title>Portio 1.0.0-Alpha1</title>\n", encoding="utf-8", newline="\n")
        (self.root / "docs" / "shots" / "portio-light-main.png").write_bytes(b"\x89PNG\r\n\x1a\nx")
        self.ui_dir = self.root / "ui"
        self.want = shots_manifest.ui_fingerprint(str(self.ui_dir))
        self.manifest = {"version": "1.0", "shots": [
            {"file": "portio-light-main.png", "bytes": 9, "ui": self.want},
        ]}

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, manifest=None):
        return rc.shots_follow_ui(manifest or self.manifest, self.root / "docs" / "shots", self.root)

    def test_fingerprint_ok_is_pass(self):
        status, text = self.check()
        self.assertEqual(status, rc.PASS, text)
        self.assertIn(self.want, text)

    def test_fingerprint_mismatch_is_fail(self):
        self.manifest["shots"][0]["ui"] = OLD
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("portio-light-main.png", text)
        self.assertIn("重拍", text)

    def test_missing_fingerprint_is_fail(self):
        # `--sync` 只对齐字节、不落指纹：清单看着新，但一张没重拍
        del self.manifest["shots"][0]["ui"]
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("没有界面指纹", text)

    def test_two_shots_one_stale_is_fail(self):
        self.manifest["shots"].append({"file": "portio-light-menu.png", "bytes": 10, "ui": OLD})
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("portio-light-menu.png", text)
        self.assertNotIn("portio-light-main.png", text)

    def test_manifest_without_shots_is_skip(self):
        status, text = rc.shots_follow_ui({"shots": []}, self.root / "docs" / "shots", self.root)
        self.assertEqual(status, rc.SKIP, text)

    def test_ui_change_after_shots_is_fail(self):
        # 拍完之后界面又改了：同一份清单必须红（不用提交、不用碰 mtime）
        (self.root / "ui" / "skins" / "hig.css").write_text(
            "a{color:red}\n", encoding="utf-8", newline="\n")
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("portio-light-main.png", text)

    # ---- DT-2215 的两条回归：时间口径被 git 顺手改了，内容口径不该跟着翻 ----

    def test_git_commit_does_not_change_fingerprint(self):
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "界面 + 一张图")
        # 提交会规范化行尾、刷新 mtime；内容没变，指纹与结论都该照旧
        got = shots_manifest.ui_fingerprint(str(self.ui_dir))
        self.assertEqual(got, self.want)
        status, text = self.check()
        self.assertEqual(status, rc.PASS, text)

    def test_crlf_and_lf_are_the_same_ui(self):
        for rel in ("ui/index.html", "ui/skins/hig.css"):
            path = self.root / rel
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(shots_manifest.ui_fingerprint(str(self.ui_dir)), self.want)
        status, text = self.check()
        self.assertEqual(status, rc.PASS, text)

    def test_new_stylesheet_changes_fingerprint(self):
        # 新加一份 css 就是换了界面：指纹必须变，别漏掉新文件
        (self.root / "ui" / "skins" / "extra.css").write_text("b{}\n", encoding="utf-8")
        self.assertNotEqual(shots_manifest.ui_fingerprint(str(self.ui_dir)), self.want)


class ShotsStampTest(unittest.TestCase):
    """拍图脚本要落拍摄时刻与界面指纹：只对字节数不够，A31 要看图是不是这套界面拍的。"""

    def test_shots_py_writes_stamp_and_ui(self):
        src = (Path(__file__).parent / "shots.py").read_text(encoding="utf-8")
        self.assertIn('"takenAt": stamp', src)
        self.assertIn('"ui": ui_stamp', src)
        self.assertIn("stamp = datetime.now(timezone(timedelta(hours=8)))", src)
        self.assertIn("ui_stamp = shots_manifest.ui_fingerprint()", src)

    def test_sync_does_not_touch_stamp_or_ui(self):
        src = (Path(__file__).parent / "shots.py").read_text(encoding="utf-8")
        start = src.index('if "--sync" in argv:')
        end = src.index("return 0", start)
        block = src[start:end]
        self.assertNotIn('"takenAt"]', block)
        self.assertNotIn("takenAt =", block)
        self.assertNotIn('"ui"]', block)

    def test_manifest_module_writes_both(self):
        # 记账本体在 shots_manifest.py（三份 e2e 共用），断言落在真正写字的那一处，
        # 不能钉在某个调用方身上——谁搬走一次就假红。
        src = (Path(__file__).parent / "shots_manifest.py").read_text(encoding="utf-8")
        self.assertIn('"takenAt": stamp', src)
        self.assertIn('row["takenAt"] = stamp', src)
        self.assertIn('"ui": ui', src)
        self.assertIn('row["ui"] = ui', src)
        self.assertIn("ui = ui_fingerprint()", src)

    def test_e2e_entrypoints_book_their_shots(self):
        here = Path(__file__).parent
        for name in ("alpha3_e2e.py", "files_e2e.py"):
            shot = self._shot_body((here / name).read_text(encoding="utf-8"), name)
            self.assertIn("sync_manifest_bytes", shot, f"{name} 的 shot() 没记账")
        a4 = (here / "alpha4_e2e.py").read_text(encoding="utf-8")
        self.assertIn("a3.App(", a4)
        # 谁都不许自己另抄一份时刻或指纹，否则与清单口径漂移
        for name in ("alpha3_e2e.py", "alpha4_e2e.py", "files_e2e.py"):
            text = (here / name).read_text(encoding="utf-8")
            self.assertNotIn("takenAt", text, f"{name} 自己写了一遍 takenAt")
            self.assertNotIn("ui_fingerprint", text, f"{name} 自己算了一遍指纹")

    @staticmethod
    def _shot_body(src, name):
        """取 `def shot(self` 之后的一小段，够断言就行。"""
        i = src.index("def shot(self")
        j = src.find("\n    def ", i + 10)
        return src[i:j if j > 0 else i + 2000]


if __name__ == "__main__":
    unittest.main()
