#!/usr/bin/env python3
"""`check_doc_refs.py`（A59）的单测：造小型目录树，不碰真仓库。

钉的口径：
1. 点到的路径在盘上 → 绿；不在 → 红，点名到「文件:行号 → 路径」；
2. 带 `*` 的按 glob 判：匹配到就绿，一个都匹配不上才红；
3. 记在历史里的事实不回改——`docs/progress.md` 这类不查，带日期 / 三段版本号的行不查，
   围栏代码块里的行不查，`docs/shots/` 的证据图不查；
4. `路径:行号` 这种带行标的后缀要能剥掉再判（文档里常写 `ui/index.html:68`）；
5. 占位串（带 `<>` / `…`）不算引用；
6. 真仓库这一份也得是绿的。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_doc_refs as cd  # noqa: E402

TICK = chr(96)


def ref(path: str) -> str:
    return f"见 {TICK}{path}{TICK}。\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "scripts").mkdir()
        (self.root / "ui").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def put(self, rel: str, text: str = "") -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def run_main(self) -> int:
        return cd.main(root=self.root)


class Refs(Base):
    def test_existing_path_is_green(self) -> None:
        self.put("scripts/thing.py", "x = 1\n")
        self.put("docs/a.md", ref("scripts/thing.py"))
        self.assertEqual(self.run_main(), 0)

    def test_missing_path_is_red(self) -> None:
        self.put("docs/a.md", ref("scripts/gone.py"))
        self.assertEqual(self.run_main(), 1)

    def test_glob_matching_is_green(self) -> None:
        self.put("scripts/test_one.py", "x = 1\n")
        self.put("docs/a.md", ref("scripts/test_*.py"))
        self.assertEqual(self.run_main(), 0)

    def test_glob_matching_nothing_is_red(self) -> None:
        self.put("docs/a.md", ref("scripts/test_*.py"))
        self.assertEqual(self.run_main(), 1)

    def test_line_suffix_is_stripped(self) -> None:
        self.put("ui/index.html", "\n" * 80)
        self.put("docs/a.md", ref("ui/index.html:68"))
        self.assertEqual(self.run_main(), 0)

    def test_readme_is_checked(self) -> None:
        self.put("README.md", ref("scripts/gone.py"))
        self.assertEqual(self.run_main(), 1)

    def test_placeholder_is_not_a_reference(self) -> None:
        self.put("docs/a.md", ref("scripts/<名>.py") + ref("docs/a…b.md"))
        self.assertEqual(self.run_main(), 0)


class History(Base):
    def test_history_doc_is_skipped(self) -> None:
        self.put("docs/progress.md", ref("scripts/gone.py"))
        self.put("docs/release-notes.md", ref("scripts/gone.py"))
        self.assertEqual(self.run_main(), 0)

    def test_record_line_with_date_is_skipped(self) -> None:
        self.put("docs/a.md", "2026-11-21 那天跑 " + ref("scripts/gone.py"))
        self.assertEqual(self.run_main(), 0)

    def test_record_line_with_version_is_skipped(self) -> None:
        self.put("docs/a.md", "v1.0.10-RC3 时，" + ref("scripts/gone.py"))
        self.assertEqual(self.run_main(), 0)

    def test_fenced_block_is_skipped(self) -> None:
        self.put("docs/a.md", f"```\n{TICK}scripts/gone.py{TICK}\n```\n")
        self.assertEqual(self.run_main(), 0)

    def test_shots_are_skipped(self) -> None:
        self.put("docs/a.md", ref("docs/shots/nope.png"))
        self.assertEqual(self.run_main(), 0)


class MissingDocs(unittest.TestCase):
    def test_no_docs_dir_is_exit_two(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(cd.main(root=Path(tmp)), 2)


class RealRepo(unittest.TestCase):
    def test_real_repo_is_clean(self) -> None:
        root = Path(__file__).resolve().parent.parent
        self.assertEqual(cd.main(root=root), 0)


if __name__ == "__main__":
    unittest.main()
