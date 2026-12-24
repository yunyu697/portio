#!/usr/bin/env python3
"""`check_doc_tokens.py`（A61）的单测：造小型文档与皮肤 CSS，不碰真仓库。

钉的口径：
1. 纯令牌 `` `--bg-container` `` 在 CSS 里定义过 → 绿；没有 → 红，点出 文件:行号 → 令牌名；
2. `` `var(--x)` `` 取 `var()` 里的名字判，同样要有定义；
3. 家族 `` `--accent-*` `` 只要有一支存在就绿，一支都没有才红；
4. 围栏代码块、带日期或三段版本号的行不查；
5. `<!-- token-ok: 理由 -->`（同行或上一行）算交代，理由不足 4 字不算；
6. 历史文档（`progress.md` 等）不查——那是当时的事实；
7. 真仓库这套文档也得是绿的。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_doc_tokens as ct  # noqa: E402

TICK = chr(96)


def t(name: str) -> str:
    return "见 " + TICK + name + TICK + "。\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "ui" / "skins").mkdir(parents=True)
        self.skin(":root { --bg-container: #fff; --accent-blue: #08f; }\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def skin(self, text: str) -> None:
        (self.root / "ui" / "skins" / "hig.css").write_text(text, encoding="utf-8")

    def doc(self, text: str, name: str = "design-spec.md") -> None:
        (self.root / "docs" / name).write_text(text, encoding="utf-8")

    def run_main(self) -> int:
        return ct.main(root=self.root)


class PureToken(Base):
    def test_defined_token_is_ok(self) -> None:
        self.doc(t("--bg-container"))
        self.assertEqual(self.run_main(), 0)

    def test_missing_token_is_red(self) -> None:
        self.doc(t("--surface"))
        self.assertEqual(self.run_main(), 1)

    def test_points_to_file_and_line(self) -> None:
        self.doc("# 标题\n\n" + t("--surface"))
        got = ct.missing(self.root)["bad"]
        self.assertEqual(got["docs/design-spec.md"][0][0], 3)
        self.assertEqual(got["docs/design-spec.md"][0][1], "--surface")

    def test_definition_without_semicolon_still_counts(self) -> None:
        self.skin(":root { --pane-a: 50% ; }\n")
        self.doc(t("--pane-a"))
        self.assertEqual(self.run_main(), 0)


class VarAndFamily(Base):
    def test_var_usage_checked(self) -> None:
        self.doc("盒子里是 " + TICK + "padding: var(--ghost)" + TICK + "。\n")
        self.assertEqual(self.run_main(), 1)

    def test_var_usage_ok(self) -> None:
        self.doc("盒子里是 " + TICK + "height: var(--bg-container)" + TICK + "。\n")
        self.assertEqual(self.run_main(), 0)

    def test_family_with_one_member_is_ok(self) -> None:
        self.doc(t("--accent-*"))
        self.assertEqual(self.run_main(), 0)

    def test_family_with_no_member_is_red(self) -> None:
        self.doc(t("--gsp-*"))
        self.assertEqual(self.run_main(), 1)


class Skips(Base):
    def test_fenced_block_skipped(self) -> None:
        self.doc("```\n" + t("--surface") + "```\n")
        self.assertEqual(self.run_main(), 0)

    def test_dated_line_skipped(self) -> None:
        self.doc("2026-12-24 那版用过 " + TICK + "--surface" + TICK + "。\n")
        self.assertEqual(self.run_main(), 0)

    def test_version_line_skipped(self) -> None:
        self.doc("v1.0.10-RC3 改用 " + TICK + "--surface" + TICK + "。\n")
        self.assertEqual(self.run_main(), 0)

    def test_history_doc_skipped(self) -> None:
        self.doc(t("--surface"), name="progress.md")
        self.assertEqual(self.run_main(), 0)


class Exemption(Base):
    def test_mark_same_line_ok(self) -> None:
        self.doc(
            "无头 " + TICK + "--dump-dom" + TICK + " 读 DOM。 <!-- token-ok: 命令行开关 -->\n"
        )
        self.assertEqual(self.run_main(), 0)

    def test_mark_previous_line_ok(self) -> None:
        self.doc("<!-- token-ok: 命令行开关 -->\n无头 " + TICK + "--dump-dom" + TICK + " 读 DOM。\n")
        self.assertEqual(self.run_main(), 0)

    def test_mark_without_reason_is_red(self) -> None:
        self.doc("无头 " + TICK + "--dump-dom" + TICK + " 读 DOM。 <!-- token-ok: -->\n")
        self.assertEqual(self.run_main(), 1)

    def test_mark_does_not_leak_downwards(self) -> None:
        # 标记只管到紧接的下一行（Markdown 里一句会折行），空一行就断
        self.doc(
            "无头 " + TICK + "--dump-dom" + TICK + " 读 DOM。 <!-- token-ok: 命令行开关 -->\n"
            "\n"
            + t("--surface")
        )
        self.assertEqual(self.run_main(), 1)

    def test_mark_covers_wrapped_next_line(self) -> None:
        # 一句话折成两行、令牌落在第二行，上一行的标记要能兜住
        self.doc(
            "无头 " + TICK + "--dump-dom" + TICK + " 读 DOM。 <!-- token-ok: 命令行开关 -->\n"
            "这一行也还是那句话。\n"
        )
        self.assertEqual(self.run_main(), 0)


class ExitCodes(Base):
    def test_missing_dirs_is_two(self) -> None:
        import shutil

        shutil.rmtree(self.root / "ui" / "skins")
        self.assertEqual(self.run_main(), 2)

    def test_no_docs_dir_is_two(self) -> None:
        import shutil

        shutil.rmtree(self.root / "docs")
        self.assertEqual(self.run_main(), 2)


class RealRepo(unittest.TestCase):
    def test_repo_is_green(self) -> None:
        self.assertEqual(ct.main(root=ct.ROOT), 0)


if __name__ == "__main__":
    unittest.main()
