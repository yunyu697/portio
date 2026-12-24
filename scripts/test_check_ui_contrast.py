#!/usr/bin/env python3
"""`check_ui_contrast.py`（A64）的单测：造小幅规范与假皮肤，不碰真仓库。

钉的口径：
1. 档位下限钉在脚本里：文档把 4.5 写成 4.0 或加第六档都红（文档只能引用，不能改数字）；
2. 带 alpha 的前景按 alpha 叠到底上再算，不按不透明算；
3. 不达标就得记账：没记账红，账里记的已经达标也红（不留过期货），记的一对不在登记表里也红；
4. 账里每行必须写计划（≥6 字）；
5. 反向：八支文字令牌一支都不许漏在登记表外；
6. 暗色块没定义的令牌按继承亮色算，并在结果里标出来；
7. 认不出的颜色值、缺失的令牌都红；规范或皮肤不在 → 退 2。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ui_contrast as ct  # noqa: E402

TICK = chr(96)

TIERS = """### 8.1 档位

| 档位 | 最小对比 |
| --- | --- |
| 正文 | 4.5 |
| 说明 | 4.5 |
| 提示 | 3.0 |
| 占位 | 3.0 |
| 禁用 | 1.6 |
"""

ROWS_HEAD = """### 8.2 登记表

| 角色 | 档位 | 前景令牌 | 底色令牌 |
| --- | --- | --- | --- |
"""

DEBT_HEAD = """### 8.3 已知不达标（只减不增）

| 前景 | 底色 | 档位 | 计划 |
| --- | --- | --- | --- |
"""


def row(role: str, tier: str, fg: str, bg: str) -> str:
    return f"| {role} | {tier} | {TICK}{fg}{TICK} | {TICK}{bg}{TICK} |\n"


def debt_row(fg: str, bg: str, tier: str, plan: str) -> str:
    return f"| {TICK}{fg}{TICK} | {TICK}{bg}{TICK} | {tier} | {plan} |\n"


# 一套刚好全部达标的登记：正文黑、底色白；提示 3.0 以上；禁用 1.6 以上
ALL_ROWS = (
    row("正文", "正文", "--text", "--bg-container")
    + row("说明", "说明", "--text-2", "--bg-container")
    + row("提示", "提示", "--text-3", "--bg-container")
    + row("占位", "占位", "--text-4", "--bg-container")
    + row("链接", "正文", "--primary-ink", "--bg-container")
    + row("危险", "正文", "--error", "--bg-container")
    + row("成功", "正文", "--success", "--bg-container")
    + row("警示", "正文", "--warning", "--bg-container")
)

CSS_OK = """:root {
  --bg-container: #ffffff;
  --text: #000000;
  --text-2: #595959;
  --text-3: #767676;
  --text-4: #8a8a8a;
  --primary-ink: #0060c8;
  --error: #c42222;
  --success: #1f7a2e;
  --warning: #8a5a00;
}
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "ui" / "skins").mkdir(parents=True)
        self.spec(ALL_ROWS)
        self.css(CSS_OK)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def spec(self, rows: str, debt: str = "") -> None:
        head = "# 规范\n\n## 8. 文字与底色的对比\n\n" + TIERS + "\n" + ROWS_HEAD + rows + "\n" + DEBT_HEAD
        (self.root / "docs" / "design-spec.md").write_text(head + debt, encoding="utf-8")

    def css(self, body: str) -> None:
        (self.root / "ui" / "skins" / "hig.css").write_text(body, encoding="utf-8")

    def run_main(self) -> int:
        return ct.main([], root=self.root)

    def errors(self) -> str:
        return "\n".join(ct.survey(self.root)[0])


class Colour(unittest.TestCase):
    def test_hex_and_rgb_parse(self) -> None:
        self.assertEqual(ct.parse_color("#fff"), (255.0, 255.0, 255.0, 1.0))
        self.assertEqual(ct.parse_color("#0088ff"), (0.0, 136.0, 255.0, 1.0))
        self.assertEqual(ct.parse_color("rgba(0,0,0,.5)"), (0.0, 0.0, 0.0, 0.5))
        self.assertEqual(ct.parse_color("rgb(255 255 255)"), (255.0, 255.0, 255.0, 1.0))

    def test_unknown_colour_raises(self) -> None:
        with self.assertRaises(ValueError):
            ct.parse_color("var(--text)")

    def test_black_on_white_is_21(self) -> None:
        self.assertAlmostEqual(ct.contrast((0, 0, 0, 1), (255, 255, 255, 1)), 21.0, places=1)

    def test_alpha_composites_instead_of_solid(self) -> None:
        # 半透明黑在白底上是灰，不该按纯黑算成 21
        half = ct.contrast((0, 0, 0, 0.5), (255, 255, 255, 1))
        self.assertLess(half, 6.0)
        self.assertGreater(half, 3.0)


class Tiers(Base):
    def test_all_pass_is_green(self) -> None:
        self.assertEqual(self.run_main(), 0)

    def test_lowered_threshold_in_doc_is_red(self) -> None:
        text = (self.root / "docs" / "design-spec.md").read_text(encoding="utf-8")
        (self.root / "docs" / "design-spec.md").write_text(
            text.replace("| 正文 | 4.5 |", "| 正文 | 4.0 |", 1), encoding="utf-8")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("档位下限不许在文档里改", self.errors())

    def test_extra_tier_is_red(self) -> None:
        text = (self.root / "docs" / "design-spec.md").read_text(encoding="utf-8")
        (self.root / "docs" / "design-spec.md").write_text(
            text.replace("| 禁用 | 1.6 |", "| 禁用 | 1.6 |\n| 微光 | 1.2 |"), encoding="utf-8")
        self.assertEqual(self.run_main(), 1)

    def test_missing_tier_is_red(self) -> None:
        text = (self.root / "docs" / "design-spec.md").read_text(encoding="utf-8")
        (self.root / "docs" / "design-spec.md").write_text(
            text.replace("| 占位 | 3.0 |\n", ""), encoding="utf-8")
        self.assertEqual(self.run_main(), 1)


class Pairs(Base):
    def test_token_missing_in_root_is_red(self) -> None:
        self.css(CSS_OK.replace("  --error: #c42222;\n", ""))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("没有定义", self.errors())

    def test_unparsable_colour_is_red(self) -> None:
        self.css(CSS_OK.replace("--text-2: #595959;", "--text-2: var(--other);"))
        self.assertEqual(self.run_main(), 1)

    def test_failing_pair_without_debt_is_red(self) -> None:
        self.css(CSS_OK.replace("--text-3: #767676;", "--text-3: #b0b0b0;"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("要么改色，要么在 §8.3 记账", self.errors())

    def test_failing_pair_with_debt_is_green(self) -> None:
        self.css(CSS_OK.replace("--text-3: #767676;", "--text-3: #b0b0b0;"))
        self.spec(ALL_ROWS, debt_row("--text-3", "--bg-container", "提示", "下一轮提明度到 .48"))
        self.assertEqual(self.run_main(), 0)

    def test_debt_that_already_passes_is_red(self) -> None:
        self.spec(ALL_ROWS, debt_row("--text-3", "--bg-container", "提示", "下一轮提明度到 .48"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("请销账", self.errors())

    def test_debt_not_in_registry_is_red(self) -> None:
        self.spec(ALL_ROWS, debt_row("--text-9", "--bg-container", "提示", "写一条不存在的令牌"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("不在 §8.2 登记表里", self.errors())

    def test_debt_without_plan_is_red(self) -> None:
        self.css(CSS_OK.replace("--text-3: #767676;", "--text-3: #b0b0b0;"))
        self.spec(ALL_ROWS, debt_row("--text-3", "--bg-container", "提示", "待定"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("没写计划", self.errors())


class Reverse(Base):
    def test_text_token_outside_registry_is_red(self) -> None:
        # 把警示那行去掉：它就不在秤上了
        rows = ALL_ROWS.replace(row("警示", "正文", "--warning", "--bg-container"), "")
        self.spec(rows)
        self.assertEqual(self.run_main(), 1)
        self.assertIn("--warning 是文字令牌", self.errors())

    def test_dark_inherit_is_flagged_not_failed(self) -> None:
        errors, stat, _ = ct.survey(self.root)
        self.assertEqual(errors, [])
        self.assertIn("--error", stat["inherit"])

    def test_dark_override_changes_dark_number(self) -> None:
        # 暗色块把正文换成白、底换成黑：暗侧应接近 21，亮侧不变
        self.css(CSS_OK + "\n@media (prefers-color-scheme: dark) {\n  :root {\n"
                 "    --bg-container: #000000;\n    --text: #ffffff;\n  }\n}\n")
        _, _, results = ct.survey(self.root)
        body = [r for r in results if r["fg"] == "--text" and r["bg"] == "--bg-container"][0]
        self.assertAlmostEqual(body["light"], 21.0, places=1)
        self.assertAlmostEqual(body["dark"], 21.0, places=1)
        self.assertFalse(body["inherit"])

    def test_missing_section_is_exit_2(self) -> None:
        (self.root / "docs" / "design-spec.md").write_text("# 规范\n\n没有第八节\n", encoding="utf-8")
        self.assertEqual(self.run_main(), 2)

    def test_missing_skin_is_exit_2(self) -> None:
        (self.root / "ui" / "skins" / "hig.css").unlink()
        self.assertEqual(self.run_main(), 2)


if __name__ == "__main__":
    unittest.main()
