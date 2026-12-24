#!/usr/bin/env python3
"""`check_ui_coverage.py`（A62）的单测：造小文档与小界面骨架，不碰真仓库。

钉的口径：
1. 两张表齐全、每行六个格子都有内容，缺一格就红并点名缺哪格；
2. 选择器列的 `.类` / `#id` 必须真在 index.html / main.js / 皮肤 CSS 里，找不到就红；
3. 选择器前有别的类名时不能误判（`.drop` 不能靠 `.drop-card` 蒙过去）；
4. 条款列必须是 `§N`，规范里没有第 N 节同样红；
5. 状态列只认 ✓ / ⚠ / ✗ 三种开头；
6. 结构反向：`body` / `main` 的直接子元素没登记就红，script/style/svg 不算；
7. 文档或界面文件不在 → 退 2。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ui_coverage as cv  # noqa: E402

TICK = chr(96)

HEAD = """# 覆盖矩阵

## 一、结构区域

| 元素 | 选择器 | 条款 | 关键数值 | 状态 | 缺口 |
| --- | --- | --- | --- | --- | --- |
"""

MID = """
## 二、控件与复合件

| 元素 | 选择器 | 条款 | 关键数值 | 状态 | 缺口 |
| --- | --- | --- | --- | --- | --- |
"""

SPEC = """# 规范

## 2. 色彩

## 3. 外观

## 4. 尺度
"""

INDEX = """<html><body>
<div class="bar"><button class="icon-btn">x</button></div>
<main class="stage"><section class="gate">hi</section></main>
<script>var a = 1;</script>
</body></html>
"""

CSS = """.bar { height: 44px; }
.stage { min-height: 0; }
.gate { padding: 24px; }
.drop-card { padding: 10px; }
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "ui" / "skins").mkdir(parents=True)
        (self.root / "docs" / "design-spec.md").write_text(SPEC, encoding="utf-8")
        (self.root / "ui" / "index.html").write_text(INDEX, encoding="utf-8")
        (self.root / "ui" / "main.js").write_text("document.querySelector('.gate');\n", encoding="utf-8")
        (self.root / "ui" / "skins" / "hig.css").write_text(CSS, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def row(self, sel: str = "`.bar`", sect: str = "§3", status: str = "✓", gap: str = "—", name: str = "顶栏") -> str:
        return f"| {name} | {sel} | {sect} | 高 44 | {status} | {gap} |\n"

    def doc(self, region: str = None, control: str = None) -> None:
        body = HEAD + (region if region is not None else self.row() + self.row("`.stage`", name="主区")
                       + self.row("`.gate`", name="门厅"))
        body += MID + (control if control is not None else self.row("`.icon-btn`", "§4", name="图标按钮"))
        (self.root / "docs" / "ui-coverage.md").write_text(body, encoding="utf-8")

    def run_main(self) -> int:
        return cv.main(root=self.root)


class Green(Base):
    def test_baseline_is_green(self) -> None:
        self.doc()
        self.assertEqual(self.run_main(), 0)

    def test_js_only_selector_ok(self) -> None:
        self.doc(control=self.row("`.gate`", "§4", "⚠", "窄窗未定", name="门厅"))
        self.assertEqual(self.run_main(), 0)


class Rows(Base):
    def test_missing_cell_is_red(self) -> None:
        self.doc(control="| 按钮 | 用 `.btn` | §4 | 高 28 | ✓ |  |\n")
        self.assertEqual(self.run_main(), 1)

    def test_wrong_cell_count_is_red(self) -> None:
        self.doc(control="| 按钮 | `.btn` | §4 | 高 28 | ✓ |\n")
        self.assertEqual(self.run_main(), 1)


class Selectors(Base):
    def test_unknown_selector_is_red(self) -> None:
        self.doc(control=self.row("`.ghost-btn`", "§4", name="幽灵按钮"))
        self.assertEqual(self.run_main(), 1)

    def test_prefix_lookalike_is_red(self) -> None:
        # `.drop-card` 存在不代表 `.drop` 存在
        self.doc(control=self.row("`.drop`", "§4", name="落区"))
        self.assertEqual(self.run_main(), 1)

    def test_id_selector_ok(self) -> None:
        (self.root / "ui" / "index.html").write_text(
            INDEX.replace('<section class="gate">', '<section class="gate" id="gate">'), encoding="utf-8"
        )
        self.doc(control=self.row("`#gate`", "§4", name="门厅"))
        self.assertEqual(self.run_main(), 0)

    def test_id_selector_unknown_is_red(self) -> None:
        self.doc(control=self.row("`#nowhere`", "§4", name="门厅"))
        self.assertEqual(self.run_main(), 1)


class Clauses(Base):
    def test_section_must_exist(self) -> None:
        self.doc(control=self.row("`.bar`", "§9", name="顶栏"))
        self.assertEqual(self.run_main(), 1)

    def test_missing_sect_mark_is_red(self) -> None:
        self.doc(control=self.row("`.bar`", "见规范", name="顶栏"))
        self.assertEqual(self.run_main(), 1)

    def test_bad_status_is_red(self) -> None:
        self.doc(control=self.row("`.bar`", "§4", status="好了", name="顶栏"))
        self.assertEqual(self.run_main(), 1)

    def test_warn_status_ok(self) -> None:
        self.doc(control=self.row("`.bar`", "§4", status="⚠", gap="窄窗未定", name="顶栏"))
        self.assertEqual(self.run_main(), 0)


class Reverse(Base):
    def test_unlisted_region_is_red(self) -> None:
        self.doc(region=self.row() + self.row("`.gate`", name="门厅"))  # 少 `.stage`
        self.assertEqual(self.run_main(), 1)

    def test_new_region_in_html_is_red(self) -> None:
        self.doc()
        (self.root / "ui" / "index.html").write_text(
            INDEX.replace("<script>", '<aside class="drawer">x</aside>\n<script>'), encoding="utf-8"
        )
        self.assertEqual(self.run_main(), 1)

    def test_script_is_not_region(self) -> None:
        self.doc()
        (self.root / "ui" / "index.html").write_text(
            INDEX.replace("</body>", '<script>2</script></body>'), encoding="utf-8"
        )
        self.assertEqual(self.run_main(), 0)

    def test_nested_child_is_not_region(self) -> None:
        # `.icon-btn` 是 `.bar` 的子元素，不该被要求单独登记
        self.doc()
        self.assertEqual(self.run_main(), 0)


class ExitCodes(Base):
    def test_no_doc_is_two(self) -> None:
        self.assertEqual(self.run_main(), 2)

    def test_no_index_is_two(self) -> None:
        self.doc()
        (self.root / "ui" / "index.html").unlink()
        self.assertEqual(self.run_main(), 2)


class RealRepo(unittest.TestCase):
    def test_repo_is_green(self) -> None:
        self.assertEqual(cv.main(root=cv.ROOT), 0)


if __name__ == "__main__":
    unittest.main()
