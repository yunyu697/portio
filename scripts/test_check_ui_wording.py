#!/usr/bin/env python3
"""check_ui_wording.py 的单测：判据本身不能靠「跑一遍看看」。

几条必须钉住的边界：
1. 宽词不误伤——「站点」「重点」里有「点」，不能红；「正文 13」这类规格句不能红。
2. 「请先删除一条」是规范约束，「先删一条」是口语，两者只差一个字，判据要分得开。
3. Windows 用户名占位路径 `C:\\Users\\你\\...` 是惯例写法，不算第二人称训导。
4. `wording-ok` 标记同行与上一行都生效，空理由不算交代。
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_ui_wording as gate  # noqa: E402


def _root(tmp: Path, html: str = "<p>正常文案</p>", js: str = 'const a = "正常文案";') -> Path:
    (tmp / "ui").mkdir(parents=True, exist_ok=True)
    (tmp / "ui" / "index.html").write_text(html, encoding="utf-8")
    (tmp / "ui" / "main.js").write_text(js, encoding="utf-8")
    return tmp


class WordingGateTest(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def hits(self):
        return gate.survey(self.root)["hits"]

    def test_clean_text_passes(self):
        _root(self.root, "<p>尚未连接会话。点击左上角「+」新建连接。</p>",
              'toast("请先连接会话，命令历史才有内容");')
        self.assertEqual(self.hits(), [])

    def test_casual_verb_is_red(self):
        _root(self.root, js='toast("点一下这里继续");')
        got = self.hits()
        self.assertEqual([h[2] for h in got], ["点一下"])

    def test_wide_word_not_misjudged(self):
        _root(self.root, "<p>站点与重点：返回一个值</p>", 'el.title = "重点站点";')
        self.assertEqual(self.hits(), [])

    def test_please_delete_passes_but_plain_delete_is_red(self):
        _root(self.root, js='toast("请先删除一条再添加");')
        self.assertEqual(self.hits(), [])
        _root(self.root, js='toast("先删一条再添加");')
        self.assertEqual([h[2] for h in self.hits()], ["先删"])

    def test_windows_placeholder_path_passes(self):
        _root(self.root, html='<input placeholder="C:\\Users\\你\\.ssh\\id_ed25519">',
              js='el.placeholder = "C:\\\\Users\\\\你\\\\项目";')
        self.assertEqual(self.hits(), [])

    def test_marker_on_same_or_previous_line(self):
        _root(self.root, js='toast("点一下"); // wording-ok: 内部调试串，不上界面')
        self.assertEqual(self.hits(), [])
        _root(self.root, js='// wording-ok: 内部调试串，不上界面\ntoast("点一下");')
        self.assertEqual(self.hits(), [])
        _root(self.root, js='// wording-ok:\ntoast("点一下");')
        self.assertEqual(len(self.hits()), 1, "空理由不算交代")

    def test_tail_particle_is_red(self):
        _root(self.root, js='toast("已保存吧");')
        self.assertEqual(len(self.hits()), 1)


if __name__ == "__main__":
    unittest.main()
