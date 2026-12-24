"""A31 第二条（截图跟着 UI 改动走）的单测。

判据取**拍摄时刻**：清单里每条的 `takenAt` 要晚于 `ui/` 最后一次改动的时刻
（干净时是最后一次提交的提交时刻，工作区里还有没提交的 ui 改动时取那些文件的 mtime）。
几种情形都得钉住：刚拍的 → 绿；拍在改动之前 → 红；清单没有拍摄时刻（`--sync` 对齐来的）→ 红；
ui 改了还没提交时用 mtime 当锚，别被旧提交时刻盖过去。

真跑的现场是 1.4.9-Alpha9：`shots.py --sync` 把清单的版本串与字节数全对齐，
14 张设置页图却仍是修前那一版，A31 判 PASS（DT-1946）。
Alpha10 第一版判据取 git 拓扑，把「重拍后字节没变」的 16 张判成旧的（假红），
所以改成看拍摄时刻。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rc  # noqa: E402

OLD = "2020-01-01T00:00:00+08:00"


def stamp(offset_seconds: int = 0) -> str:
    """现在（可前后偏移）的拍摄时刻，格式跟 `shots.py` 落的一致。"""
    now = datetime.now(timezone(timedelta(hours=8)))
    return (now + timedelta(seconds=offset_seconds)).isoformat(timespec="seconds")


def git(repo, *args, env=None):
    full = dict(os.environ)
    full.update(env or {})
    got = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", env=full)
    if got.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 失败：{got.stderr.strip()}")
    return got.stdout.strip()


class ShotFreshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "ui").mkdir()
        (self.root / "docs" / "shots").mkdir(parents=True)
        (self.root / "ui" / "hig.css").write_text("a{}\n", encoding="utf-8")
        # 版本串住在 ui/index.html 的标题里（`set_version.py` 就改这一行）
        (self.root / "ui" / "index.html").write_text(
            "<title>Portio 1.0.0-Alpha1</title>\n", encoding="utf-8")
        (self.root / "docs" / "shots" / "portio-light-main.png").write_bytes(b"\x89PNG\r\n\x1a\nx")
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "初版：ui + 一张图")
        self.manifest = {"version": "1.0", "shots": [
            {"file": "portio-light-main.png", "bytes": 9, "takenAt": stamp()},
        ]}

    def tearDown(self):
        self.tmp.cleanup()

    def check(self):
        return rc.shots_follow_ui(self.manifest, self.root / "docs" / "shots", self.root)

    def test_shot_after_ui_commit_is_pass(self):
        status, text = self.check()
        self.assertEqual(status, rc.PASS, text)
        self.assertIn("之后", text)

    def test_shot_before_ui_change_is_fail(self):
        # 图是 2020 年拍的，ui 前一刻才改：图是旧界面，必须红
        self.manifest["shots"][0]["takenAt"] = OLD
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("portio-light-main.png", text)
        self.assertIn("重拍", text)

    def test_missing_taken_at_is_fail(self):
        # `--sync` 只对齐字节、不盖时刻：清单看着新，但一张没重拍
        del self.manifest["shots"][0]["takenAt"]
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("没有拍摄时刻", text)

    def test_broken_taken_at_is_fail(self):
        self.manifest["shots"][0]["takenAt"] = "昨天下午"
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("没有拍摄时刻", text)

    def test_uncommitted_ui_change_uses_mtime(self):
        # ui 改了还没提交：锚点是文件的 mtime，不是旧提交时刻——旧图照样得红
        (self.root / "ui" / "hig.css").write_text("a{color:red}\n", encoding="utf-8")
        self.manifest["shots"][0]["takenAt"] = OLD
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        # 同一处改动之后重拍：绿
        self.manifest["shots"][0]["takenAt"] = stamp(60)
        status, text = self.check()
        self.assertEqual(status, rc.PASS, text)
        self.assertIn("未提交改动", text)

    def test_two_shots_one_stale_is_fail(self):
        # 一张新拍、一张停在旧时刻：红要红在旧的那张上，别被新图带过去
        self.manifest["shots"].append(
            {"file": "portio-light-menu.png", "bytes": 10, "takenAt": OLD})
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)
        self.assertIn("portio-light-menu.png", text)
        self.assertNotIn("portio-light-main.png", text)

    def test_not_a_repo_is_skip(self):
        # 关键：这个目录不能在 self.root 里——那本身就是 setUp 建的仓库，子目录当然算 work tree
        with tempfile.TemporaryDirectory() as other:
            out = Path(other)
            status, text = rc.shots_follow_ui(self.manifest, out, out)
        self.assertEqual(status, rc.SKIP, text)
        self.assertIn("git", text)

    def test_manifest_without_shots_is_skip(self):
        status, text = rc.shots_follow_ui({"shots": []}, self.root / "docs" / "shots", self.root)
        self.assertEqual(status, rc.SKIP, text)

    # ---- 版本串不是界面改动（2026-12-24 实测：每版都因此假红） ----

    def _commit_at(self, when: str, msg: str):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", msg,
            env={"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when})

    def test_version_bump_commit_does_not_move_anchor(self):
        # 10:00 真改界面 → 11:00 只换版本串。锚点必须停在 10:00，
        # 否则「图拍在 10:30」会被 11:00 顶掉：155 张全判旧。
        (self.root / "ui" / "hig.css").write_text("a{color:red}\n", encoding="utf-8")
        self._commit_at("2026-12-24T10:00:00+08:00", "界面：加红")
        (self.root / "ui" / "index.html").write_text(
            "<title>Portio 1.0.0-Alpha2</title>\n", encoding="utf-8")
        self._commit_at("2026-12-24T11:00:00+08:00", "版本串：Alpha2")
        anchor, why = rc.ui_change_anchor(self.root)
        want = datetime(2026, 12, 24, 10, 0, 0,
                        tzinfo=timezone(timedelta(hours=8))).timestamp()
        self.assertAlmostEqual(anchor, want, delta=1, msg=why)
        self.manifest["shots"][0]["takenAt"] = "2026-12-24T10:30:00+08:00"
        status, text = self.check()
        self.assertEqual(status, rc.PASS, text)

    def test_ui_change_after_version_bump_still_counts(self):
        # 反过来：11:00 真的改了界面，10:30 的图仍然是旧的——别把版本串的豁免用成万能挡箭牌
        (self.root / "ui" / "index.html").write_text(
            "<title>Portio 1.0.0-Alpha2</title>\n", encoding="utf-8")
        self._commit_at("2026-12-24T10:00:00+08:00", "版本串：Alpha2")
        (self.root / "ui" / "hig.css").write_text("a{color:blue}\n", encoding="utf-8")
        self._commit_at("2026-12-24T11:00:00+08:00", "界面：改蓝")
        self.manifest["shots"][0]["takenAt"] = "2026-12-24T10:30:00+08:00"
        status, text = self.check()
        self.assertEqual(status, rc.FAIL, text)

    def test_only_version_bump_recognizes_both_ways(self):
        (self.root / "ui" / "index.html").write_text(
            "<title>Portio 1.0.0-Alpha2</title>\n", encoding="utf-8")
        self._commit_at("2026-12-24T10:00:00+08:00", "版本串：Alpha2")
        sha = git(self.root, "rev-parse", "HEAD")
        self.assertTrue(rc._only_version_bump(sha, self.root))
        (self.root / "ui" / "hig.css").write_text("a{color:red}\n", encoding="utf-8")
        self._commit_at("2026-12-24T11:00:00+08:00", "界面：加红")
        self.assertFalse(rc._only_version_bump(git(self.root, "rev-parse", "HEAD"), self.root))


class ShotsTakenAtTest(unittest.TestCase):
    """shots.py 与 e2e 都要给每条落拍摄时刻：只对字节数不够，A31 要看图是不是本版拍的。"""

    def test_shots_py_writes_taken_at(self):
        src = (Path(__file__).parent / "shots.py").read_text(encoding="utf-8")
        self.assertIn('"takenAt": stamp', src)
        self.assertIn("stamp = datetime.now(timezone(timedelta(hours=8)))", src)

    def test_sync_does_not_touch_taken_at(self):
        src = (Path(__file__).parent / "shots.py").read_text(encoding="utf-8")
        start = src.index('if "--sync" in argv:')
        end = src.index("return 0", start)
        block = src[start:end]
        self.assertNotIn('"takenAt"]', block)
        self.assertNotIn("takenAt =", block)

    def test_e2e_writes_taken_at(self):
        # 记账本体在 shots_manifest.py（三份 e2e 共用），断言要落在真正写字的那一处，
        # 不能钉在某个调用方身上——谁搬走一次就假红。
        here = Path(__file__).parent
        src = (here / "shots_manifest.py").read_text(encoding="utf-8")
        self.assertIn('"takenAt": stamp', src)
        self.assertIn('row["takenAt"] = stamp', src)
        # 每个拍图入口都得把图交给它：alpha3 与 files 各自有 App.shot；
        # alpha4 用的是 a3.App（同一个 shot），所以只认「借 a3 拍」。
        for name in ("alpha3_e2e.py", "files_e2e.py"):
            shot = self._shot_body((here / name).read_text(encoding="utf-8"), name)
            self.assertIn("sync_manifest_bytes", shot, f"{name} 的 shot() 没记账")
        a4 = (here / "alpha4_e2e.py").read_text(encoding="utf-8")
        self.assertIn("a3.App(", a4)
        # 谁都不许自己另抄一份时刻，否则与清单口径漂移
        for name in ("alpha3_e2e.py", "alpha4_e2e.py", "files_e2e.py"):
            text = (here / name).read_text(encoding="utf-8")
            self.assertNotIn("takenAt", text, f"{name} 自己写了一遍 takenAt")

    @staticmethod
    def _shot_body(src, name):
        """取 `def shot(self` 之后的一小段，够断言就行。"""
        i = src.index("def shot(self")
        j = src.find("\n    def ", i + 10)
        return src[i:j if j > 0 else i + 2000]


if __name__ == "__main__":
    unittest.main()
