#!/usr/bin/env python3
"""`check_ui_scale.py`（A63）的单测：造小幅规范与假皮肤，不碰真仓库。

钉的口径：
1. 间距只认 0 / 1 / 偶数，奇数红；理由 ≥4 字才免，且只认同行或紧接的上一行；
2. 注释掉了的声明不算破格（注释里的 7px 不该报）；
3. 族表每个成员的选择器必须在皮肤 CSS 里有规则，没有就红；
4. 成员的有效高度 / 字号不在允许档位里就红；同尺族写死像素也红；
5. 反向：允许档位里没有成员在用的值，判红（防先铺空档位表）；
6. 表列数不对、同尺列乱写、一族只有一个成员都红；
7. 圆角：裸值等于某个 `--r-*` 令牌的值就红（同值不同源），只放光学小档 1/2/4/8、胶囊 100、
   圈 50%、0、`var()` 与 `calc(var(--r) …)`；
8. 规范或皮肤目录不在 → 退 2。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ui_scale as us  # noqa: E402

TICK = chr(96)

SPEC_HEAD = """# 规范

## 4. 尺度

没门禁的部分。

## 7. 控件尺寸族与间距栅格

| 族 | 成员选择器 | 允许高度 | 允许字号 | 同尺 |
| --- | --- | --- | --- | --- |
"""

ROWS_HEAD = """### 7.1 并排的行

| 族 | 成员选择器 | 走密度 |
| --- | --- | --- |
| 文件双栏行 | `.list li`、`.files li` | 三档都跟 |
"""

BUTTON_ROW = (
    f"| 按钮 | {TICK}.btn{TICK}、{TICK}.btn-sm{TICK} | 22 / 28 | 12 / 13 | — |\n"
)
INPUT_ROW = (
    f"| 输入 | {TICK}.field input{TICK}、{TICK}.find input{TICK} | {TICK}--h{TICK} / {TICK}--h - 2{TICK} | 13 | ✓ |\n"
)

CSS_OK = """.btn { height: 28px; font-size: 13px; }
.btn-sm { height: 22px; font-size: 12px; }
.field input { height: var(--h); font-size: 13px; }
.find input { height: calc(var(--h) - 2px); font-size: 13px; }
.list li { height: 32px; }
.files li { height: 32px; }
:root[data-density="compact"] .list li, :root[data-density="compact"] .files li { height: 28px; }
.bar { padding: 0 8px; gap: 6px; }
.hair { border-bottom: 1px solid var(--border); margin-bottom: 1px; }
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "ui" / "skins").mkdir(parents=True)
        (self.root / "ui" / "index.html").write_text("<html><body><div class='bar'></div></body></html>", encoding="utf-8")
        (self.root / "ui" / "main.js").write_text("var a = 1;\n", encoding="utf-8")
        self.spec(rows=BUTTON_ROW + INPUT_ROW)
        self.css(CSS_OK)
        # 字号分档的成员清单：`.btn-sm` 在 CSS 里是 12（说明族成员），`.btn` 是正文档核心
        self.spec_json({"captionSelectors": [".btn-sm"], "bodyCoreSelectors": [".btn"]})

    def spec_json(self, payload: dict) -> None:
        (self.root / "ui" / "skins" / "hig.spec.json").write_text(json.dumps(payload), encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def spec(self, rows: str) -> None:
        (self.root / "docs" / "design-spec.md").write_text(SPEC_HEAD + rows + "\n" + ROWS_HEAD, encoding="utf-8")

    def css(self, body: str) -> None:
        (self.root / "ui" / "skins" / "hig.css").write_text(body, encoding="utf-8")

    def run_main(self) -> int:
        return us.main(root=self.root)

    def bad(self) -> str:
        return "\n".join(us.survey(self.root)["bad"])


class Space(Base):
    def test_even_and_hairline_ok(self) -> None:
        self.assertEqual(self.run_main(), 0)

    def test_odd_padding_is_red(self) -> None:
        self.css(CSS_OK + ".chip { padding: 0 7px; }\n")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("奇数间距", self.bad())

    def test_odd_gap_is_red(self) -> None:
        self.css(CSS_OK + ".lights { gap: 9px; }\n")
        self.assertEqual(self.run_main(), 1)

    def test_odd_margin_is_red(self) -> None:
        self.css(CSS_OK + ".x { margin-top: 3px; }\n")
        self.assertEqual(self.run_main(), 1)

    def test_negative_even_margin_ok(self) -> None:
        self.css(CSS_OK + ".x { margin: 0 -8px; }\n")
        self.assertEqual(self.run_main(), 0)

    def test_comment_reason_frees_it(self) -> None:
        self.css(CSS_OK + "/* scale-ok: 徽标内距跟着行高走 */\n.chip { padding: 0 7px; }\n")
        self.assertEqual(self.run_main(), 0)

    def test_same_line_reason_frees_it(self) -> None:
        self.css(CSS_OK + ".chip { padding: 0 7px; } /* scale-ok: 徽标内距 */\n")
        self.assertEqual(self.run_main(), 0)

    def test_short_reason_is_red(self) -> None:
        self.css(CSS_OK + "/* scale-ok: 好看 */\n.chip { padding: 0 7px; }\n")
        self.assertEqual(self.run_main(), 1)

    def test_reason_two_lines_above_does_not_count(self) -> None:
        self.css(CSS_OK + "/* scale-ok: 徽标内距 */\n\n.chip { padding: 0 7px; }\n")
        self.assertEqual(self.run_main(), 1)

    def test_commented_out_decl_is_ignored(self) -> None:
        self.css(CSS_OK + "/* .chip { padding: 0 7px; } */\n")
        self.assertEqual(self.run_main(), 0)

    def test_last_value_wins(self) -> None:
        # 先写 7 再写 8：有效的那个是 8，不该红
        self.css(CSS_OK + ".chip { padding: 0 7px; padding: 0 8px; }\n")
        self.assertEqual(self.run_main(), 0)

    def test_inline_style_is_checked(self) -> None:
        (self.root / "ui" / "index.html").write_text(
            '<html><body><div class="bar" style="padding: 0 9px"></div></body></html>', encoding="utf-8"
        )
        self.assertEqual(self.run_main(), 1)

    def test_js_style_is_checked(self) -> None:
        (self.root / "ui" / "main.js").write_text("el.style.paddingLeft = '9px';\n", encoding="utf-8")
        self.assertEqual(self.run_main(), 1)


class Families(Base):
    def test_member_missing_rule_is_red(self) -> None:
        self.spec(rows=BUTTON_ROW.replace(f"{TICK}.btn-sm{TICK}", f"{TICK}.btn-ghost{TICK}") + INPUT_ROW)
        self.assertEqual(self.run_main(), 1)
        self.assertIn("没有规则", self.bad())

    def test_height_out_of_tier_is_red(self) -> None:
        self.css(CSS_OK.replace(".btn-sm { height: 22px;", ".btn-sm { height: 26px;"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("不在允许档位", self.bad())

    def test_font_out_of_tier_is_red(self) -> None:
        self.css(CSS_OK.replace(".btn-sm { height: 22px; font-size: 12px; }",
                                ".btn-sm { height: 22px; font-size: 14px; }"))
        self.assertEqual(self.run_main(), 1)

    def test_same_scale_rejects_hardcoded_px(self) -> None:
        self.css(CSS_OK.replace("height: calc(var(--h) - 2px);", "height: 26px;"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("写死", self.bad())

    def test_unused_tier_is_red(self) -> None:
        self.spec(rows=BUTTON_ROW.replace("22 / 28", "22 / 28 / 34") + INPUT_ROW)
        self.assertEqual(self.run_main(), 1)
        self.assertIn("没有任何成员在用", self.bad())

    def test_single_member_family_is_red(self) -> None:
        self.spec(rows=f"| 按钮 | {TICK}.btn{TICK} | 28 | 13 | — |\n" + INPUT_ROW)
        self.assertEqual(self.run_main(), 1)

    def test_bad_cell_count_is_red(self) -> None:
        self.spec(rows=f"| 按钮 | {TICK}.btn{TICK}、{TICK}.btn-sm{TICK} | 22 / 28 |\n" + INPUT_ROW)
        self.assertEqual(self.run_main(), 1)

    def test_bad_same_flag_is_red(self) -> None:
        self.spec(rows=BUTTON_ROW.replace("— |", "算了吧 |") + INPUT_ROW)
        self.assertEqual(self.run_main(), 1)

    def test_no_family_table_is_red(self) -> None:
        (self.root / "docs" / "design-spec.md").write_text("# 规范\n\n## 7. 控件尺寸族与间距栅格\n\n没表。\n",
                                                          encoding="utf-8")
        self.assertEqual(self.run_main(), 1)

    def test_font_token_is_resolved_and_checked(self) -> None:
        # 字号令牌化之后仍要核档位：解析回真值，档里就绿
        tokened = CSS_OK.replace(".btn-sm { height: 22px; font-size: 12px; }",
                                 ".btn-sm { height: 22px; font-size: var(--fs-12); }")
        self.css(":root { --fs-12: 12px; --fs-13: 13px; }\n" + tokened)
        self.assertEqual(self.run_main(), 0)

        # 令牌值一改出档，门禁必须红——否则令牌化就等于把档位表废掉了
        self.css(":root { --fs-12: 14px; --fs-13: 13px; }\n" + tokened)
        self.assertEqual(self.run_main(), 1)
        self.assertIn("不在允许档位", self.bad())

    def test_unknown_font_token_is_red(self) -> None:
        # `var(--fs)` 没定义 = 这句字号根本不生效，不能当「跳过」放过去
        self.css(CSS_OK.replace(".btn-sm { height: 22px; font-size: 12px; }",
                                ".btn-sm { height: 22px; font-size: var(--fs); }"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("解析不出档位", self.bad())


class Radius(Base):
    ROOT = ":root { --r-sm: 5px; --r: 6px; --r-lg: 10px; }\n"

    def css(self, body: str) -> None:
        super().css(self.ROOT + body)

    def test_same_value_bare_is_red(self) -> None:
        # 值一样≠来源一样：令牌哪天变，写死的那处不掉队
        self.css(CSS_OK + ".card { border-radius: 6px; }\n")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("同值却写成裸值", self.bad())

    def test_token_form_ok(self) -> None:
        self.css(CSS_OK + ".card { border-radius: var(--r); }\n")
        self.assertEqual(self.run_main(), 0)

    def test_calc_off_token_ok(self) -> None:
        self.css(CSS_OK + ".palette { border-radius: calc(var(--r) + 2px); }\n")
        self.assertEqual(self.run_main(), 0)

    def test_off_tier_is_red(self) -> None:
        self.css(CSS_OK + ".badge { border-radius: 7px; }\n")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("不在圆角档上", self.bad())

    def test_optical_small_ok(self) -> None:
        self.css(CSS_OK + ".seg button { border-radius: 4px; }\n.x { border-radius: 2px; }\n")
        self.assertEqual(self.run_main(), 0)

    def test_pill_circle_zero_ok(self) -> None:
        self.css(CSS_OK + ".tab { border-radius: 100px; }\n.avatar { border-radius: 50%; }\n"
                       ".flat { border-radius: 0; }\n")
        self.assertEqual(self.run_main(), 0)

    def test_corner_prop_is_checked(self) -> None:
        self.css(CSS_OK + ".card { border-top-left-radius: 6px; }\n")
        self.assertEqual(self.run_main(), 1)

    def test_reason_frees_same_value(self) -> None:
        self.css(CSS_OK + ".card { border-radius: 6px; } /* scale-ok: 跟随外框圆角 */\n")
        self.assertEqual(self.run_main(), 0)

    def test_short_reason_is_red(self) -> None:
        self.css(CSS_OK + "/* scale-ok: 好看 */\n.card { border-radius: 6px; }\n")
        self.assertEqual(self.run_main(), 1)

    def test_last_radius_wins(self) -> None:
        self.css(CSS_OK + ".card { border-radius: 8px; border-radius: var(--r); }\n")
        self.assertEqual(self.run_main(), 0)


class Pairs(Base):
    def test_same_in_all_densities_ok(self) -> None:
        self.assertEqual(self.run_main(), 0)

    def test_default_mismatch_is_red(self) -> None:
        self.css(CSS_OK.replace(".files li { height: 32px; }", ".files li { height: 34px; }"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("行高不一致", self.bad())

    def test_density_mismatch_is_red(self) -> None:
        # 默认档一样，紧凑档只有一列跟 —— 这正是「并排跑着看才发现」的那种
        self.css(CSS_OK.replace(
            ':root[data-density="compact"] .list li, :root[data-density="compact"] .files li { height: 28px; }',
            ':root[data-density="compact"] .list li { height: 28px; }'))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("compact", self.bad())

    def test_missing_height_is_red(self) -> None:
        self.css(CSS_OK.replace(".files li { height: 32px; }", ".files li { padding: 0 6px; }"))
        self.assertEqual(self.run_main(), 1)
        self.assertIn("没有 height 规则", self.bad())

    def test_single_member_is_red(self) -> None:
        (self.root / "docs" / "design-spec.md").write_text(
            SPEC_HEAD + BUTTON_ROW + INPUT_ROW + "\n### 7.1 并排的行\n\n"
            "| 族 | 成员选择器 | 走密度 |\n| --- | --- | --- |\n"
            f"| 文件双栏行 | {TICK}.list li{TICK} | 三档都跟 |\n", encoding="utf-8")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("并排至少两个", self.bad())

    def test_bad_cell_count_is_red(self) -> None:
        (self.root / "docs" / "design-spec.md").write_text(
            SPEC_HEAD + BUTTON_ROW + INPUT_ROW + "\n### 7.1 并排的行\n\n"
            "| 族 | 成员选择器 | 走密度 |\n| --- | --- | --- |\n"
            f"| 文件双栏行 | {TICK}.list li{TICK}、{TICK}.files li{TICK} |\n", encoding="utf-8")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("应为 3 个", self.bad())

    def test_no_pair_table_is_red(self) -> None:
        (self.root / "docs" / "design-spec.md").write_text(SPEC_HEAD + BUTTON_ROW + INPUT_ROW, encoding="utf-8")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("§7.1", self.bad())

    def test_family_table_does_not_swallow_pair_table(self) -> None:
        # §7.1 那张三格表不能被 §7 的五格判据串进去（串了会报「应为 5 个」）
        self.assertEqual(self.run_main(), 0)
        self.assertNotIn("应为 5 个", self.bad())


class TypeScale(Base):
    """字号分档：12 只许说明族，正文族核心成员必须在 13。"""

    def test_declared_caption_is_ok(self) -> None:
        self.assertEqual(self.run_main(), 0)

    def test_undeclared_12_is_red(self) -> None:
        self.css(":root { --fs-12: 12px; --fs-13: 13px; }\n" + CSS_OK
                 + ".chip { height: 26px; font-size: var(--fs-12); }\n")
        self.assertEqual(self.run_main(), 1)
        self.assertIn("不在说明族清单里", self.bad())

    def test_stale_caption_is_red(self) -> None:
        self.spec_json({"captionSelectors": [".btn-sm", ".ghost"], "bodyCoreSelectors": [".btn"]})
        self.assertEqual(self.run_main(), 1)
        self.assertIn("清单过期", self.bad())

    def test_caption_with_wrong_value_is_red(self) -> None:
        # 清单说它是注（12），CSS 却给了 13：表与实现不一致
        self.css(CSS_OK.replace(".btn-sm { height: 22px; font-size: 12px; }",
                                ".btn-sm { height: 22px; font-size: 13px; }"))
        self.spec_json({"captionSelectors": [".btn-sm"], "bodyCoreSelectors": [".field input"]})
        self.assertEqual(self.run_main(), 1)
        self.assertIn("清单与实现不一致", self.bad())

    def test_core_body_must_be_13(self) -> None:
        self.spec_json({"captionSelectors": [".btn-sm"], "bodyCoreSelectors": [".btn-sm"]})
        self.assertEqual(self.run_main(), 1)
        self.assertIn("不是 13 档", self.bad())

    def test_core_body_missing_rule_is_red(self) -> None:
        self.spec_json({"captionSelectors": [".btn-sm"], "bodyCoreSelectors": [".nope"]})
        self.assertEqual(self.run_main(), 1)
        self.assertIn("不是 13 档", self.bad())

    def test_ui_size_block_is_exempt(self) -> None:
        # 档位覆盖块是整档缩放，不按分档判
        self.css(CSS_OK + ':root[data-ui-size="13"] .tab { font-size: var(--fs-12); }\n')
        self.assertEqual(self.run_main(), 0)

    def test_missing_spec_json_is_red(self) -> None:
        (self.root / "ui" / "skins" / "hig.spec.json").unlink()
        self.assertEqual(self.run_main(), 1)
        self.assertIn("hig.spec.json 不在", self.bad())

    def test_empty_lists_are_red(self) -> None:
        self.spec_json({"captionSelectors": [], "bodyCoreSelectors": []})
        self.assertEqual(self.run_main(), 1)
        self.assertIn("captionSelectors 是空的", self.bad())
        self.assertIn("bodyCoreSelectors 是空的", self.bad())


class ExitCodes(Base):
    def test_no_spec_is_two(self) -> None:
        (self.root / "docs" / "design-spec.md").unlink()
        self.assertEqual(self.run_main(), 2)

    def test_no_skins_is_two(self) -> None:
        (self.root / "ui" / "skins" / "hig.css").unlink()
        (self.root / "ui" / "skins" / "hig.spec.json").unlink()
        (self.root / "ui" / "skins").rmdir()
        self.assertEqual(self.run_main(), 2)


class RealRepo(unittest.TestCase):
    def test_repo_is_green(self) -> None:
        self.assertEqual(us.main(root=us.ROOT), 0)


if __name__ == "__main__":
    unittest.main()
