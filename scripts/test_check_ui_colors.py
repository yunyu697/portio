#!/usr/bin/env python3
"""`check_ui_colors.py`（A60）的单测：造小型界面文件，不碰真仓库。

钉的口径：
1. 界面文件里出现 `#hex` / `rgb(` / `rgba(` / `hsl(` 而没交代 → 红，点出文件:行号:色值；
2. 上一行或同行的 `token-ok: 理由` 算交代；理由为空或太短不算；
3. `token-ok-begin` / `token-ok-end` 之间整段算交代，出了块又恢复判据；
4. 注释里的色值不算（写「历史值是 #000000」是在解释，不是在画界面）；
5. 锚点 `#/hosts`、选择器 `#drag-test`、id `#fff-wrap` 这类不是色值；
6. CSS 令牌本体（`ui/skins/*.css`）不在扫描范围；
7. 真仓库这两个界面文件也得是绿的。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ui_colors as cc  # noqa: E402

HEAD = "<!doctype html>\n<html>\n<body>\n"
TAIL = "</body>\n</html>\n"
JS_HEAD = "const a = 1;\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "ui").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def put(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def html(self, body: str) -> None:
        self.put("ui/index.html", HEAD + body + TAIL)

    def js(self, body: str) -> None:
        self.put("ui/main.js", JS_HEAD + body)

    def both_clean(self) -> None:
        self.html('<div style="color: var(--text)"></div>\n')
        self.js('const c = t("--text");\n')

    def run_main(self) -> int:
        return cc.main(root=self.root)


class BareColor(Base):
    def test_hex_is_red(self) -> None:
        self.html('<i style="color:#1677ff"></i>\n')
        self.js("const c = 1;\n")
        self.assertEqual(self.run_main(), 1)

    def test_rgba_is_red(self) -> None:
        self.js('el.style.background = "rgba(0,0,0,.4)";\n')
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 1)

    def test_eight_digit_hex_counts(self) -> None:
        self.js('const c = "#11223344";\n')
        self.html("<p></p>\n")
        data = cc.survey(self.root)
        self.assertEqual(len(data["bare"]), 1)
        self.assertEqual(data["bare"][0][2], "#11223344")

    def test_hsl_counts(self) -> None:
        self.js('const c = "hsl(210 40% 50%)";\n')
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 1)

    def test_points_to_file_and_line(self) -> None:
        self.html("<p></p>\n<i style=\"color:#fff\"></i>\n")
        self.js("const c = 1;\n")
        data = cc.survey(self.root)
        self.assertEqual((data["bare"][0][0], data["bare"][0][1]), ("ui/index.html", 5))


class Markers(Base):
    def test_marker_on_previous_line_is_ok(self) -> None:
        self.js('// token-ok: 阴影材质，没有对应令牌\nconst s = "rgba(0,0,0,.2)";\n')
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 0)

    def test_marker_on_same_line_is_ok(self) -> None:
        self.html('<i style="color:#fff"></i> <!-- token-ok: 掩码底色 -->\n')
        self.js("const c = 1;\n")
        self.assertEqual(self.run_main(), 0)

    def test_marker_without_reason_is_red(self) -> None:
        self.js("// token-ok:\nconst s = \"#fff\";\n")
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 1)

    def test_marker_reason_too_short_is_red(self) -> None:
        self.js("// token-ok: 行\nconst s = \"#fff\";\n")
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 1)

    def test_marker_does_not_leak_downwards(self) -> None:
        self.js(
            '// token-ok: 只对下一行生效\nconst a = "#fff";\nconst b = "#000";\n'
        )
        self.html("<p></p>\n")
        data = cc.survey(self.root)
        self.assertEqual(len(data["bare"]), 1)
        self.assertEqual(data["bare"][0][2], "#000")

    def test_block_covers_range(self) -> None:
        self.js(
            "// token-ok-begin: xterm ANSI 16 色是语义色\n"
            'const A = { black: "#000000", red: "#cd0000" };\n'
            'const B = { green: "#00cd00" };\n'
            "// token-ok-end\n"
        )
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 0)

    def test_block_ends(self) -> None:
        self.js(
            "// token-ok-begin: 只有这一段\n"
            'const A = "#000";\n'
            "// token-ok-end\n"
            'const C = "#fff";\n'
        )
        self.html("<p></p>\n")
        data = cc.survey(self.root)
        self.assertEqual(len(data["bare"]), 1)
        self.assertEqual(data["bare"][0][2], "#fff")

    def test_block_begin_without_reason_does_not_open(self) -> None:
        self.js("// token-ok-begin:\nconst A = \"#000\";\n// token-ok-end\n")
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 1)


class NotColors(Base):
    def test_comment_mention_is_ignored(self) -> None:
        self.js('// 历史值是 #000000 / #ffffff，已改用令牌\nconst c = t("--term-bg");\n')
        self.html("<p></p>\n")
        self.assertEqual(self.run_main(), 0)

    def test_html_comment_mention_is_ignored(self) -> None:
        self.html('<!-- 旧写法 color:#fff 已废 -->\n<div></div>\n')
        self.js("const c = 1;\n")
        self.assertEqual(self.run_main(), 0)

    def test_hash_route_is_not_color(self) -> None:
        self.html('<a href="#/hosts">主机</a>\n')
        self.js('const id = "#drag-test";\nconst w = "#fff-wrap";\n')
        self.assertEqual(self.run_main(), 0)

    def test_token_css_not_scanned(self) -> None:
        self.put("ui/skins/hig.css", ":root { --bg: #ffffff; }\n")
        self.both_clean()
        self.assertEqual(self.run_main(), 0)


class ExitCodes(Base):
    def test_missing_files_is_two(self) -> None:
        self.assertEqual(self.run_main(), 2)

    def test_one_file_missing_still_scans_other(self) -> None:
        self.html('<i style="color:#fff"></i>\n')
        self.assertEqual(self.run_main(), 1)


class RealRepo(unittest.TestCase):
    def test_repo_is_green(self) -> None:
        self.assertEqual(cc.main(root=cc.ROOT), 0)


if __name__ == "__main__":
    unittest.main()
