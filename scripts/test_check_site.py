#!/usr/bin/env python3
"""check_site.py 的单元测试：说明页的判据必须真能拦住漂移，
而不是「两边都读一遍然后永远 OK」。

2026-12-05 判据改源之后，这里钉的是新的三条：版本串、目录与章节、越界承诺。
每条都喂一份「该红」的假页面，红了才算数。
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_site as cs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VER = "1.0.7-RC8"

PAGE = """<!doctype html><html><body>
<aside><span class="ver">1.0.7-RC8</span>
<nav id="toc"><a href="#install">安装</a><a href="#ver">版本</a></nav></aside>
<main>
<section id="install"><h2>安装</h2><p>装 <code>Portio_1.0.7-RC8_x64-setup.exe</code>。</p>
<p>页脚也是 1.0.7-RC8。</p></section>
<section id="ver"><h2>版本</h2>
<table><tr><td>1.0.6-RC1 及更早</td><td>旧界面</td></tr></table></section>
</main></body></html>"""


class VersionTest(unittest.TestCase):
    def test_aligned_page_is_clean(self):
        self.assertEqual(cs.check_versions(PAGE, VER), [])
        self.assertEqual(cs.check_versions(PAGE, cs.read_version('<span class="ver">1.0.7-RC8</span>')), [])

    def test_stale_version_is_named(self):
        page = PAGE.replace("装 <code>Portio_1.0.7-RC8", "装 <code>Portio_1.0.7-RC3")
        problems = cs.check_versions(page, VER)
        self.assertTrue(any("1.0.7-RC3" in p for p in problems), problems)

    def test_old_version_in_version_section_is_allowed(self):
        # 「版本与进度」那节本来就该提到上一版：只有别的节里留着旧号才算过期
        self.assertEqual(cs.check_versions(PAGE, VER), [])

    def test_too_few_mentions_is_red(self):
        page = PAGE.replace('<span class="ver">1.0.7-RC8</span>', "").replace("页脚也是 1.0.7-RC8。", "")
        problems = cs.check_versions(page, VER)
        self.assertTrue(any("只出现 1 次" in p for p in problems), problems)


class TocTest(unittest.TestCase):
    def test_aligned_toc_is_clean(self):
        self.assertEqual(cs.check_toc(PAGE), [])

    def test_missing_section_is_named(self):
        page = PAGE.replace('<section id="ver">', '<section id="version">')
        problems = cs.check_toc(page)
        self.assertTrue(any("#ver" in p for p in problems), problems)
        self.assertTrue(any("#version" in p for p in problems), problems)

    def test_wrong_order_is_named(self):
        page = PAGE.replace(
            '<a href="#install">安装</a><a href="#ver">版本</a>',
            '<a href="#ver">版本</a><a href="#install">安装</a>')
        problems = cs.check_toc(page)
        self.assertTrue(any("顺序" in p for p in problems), problems)


class ClaimTest(unittest.TestCase):
    def test_clean_page_has_no_claim_problem(self):
        self.assertEqual(cs.check_claims(PAGE), [])

    def test_claim_for_removed_capability_is_named(self):
        page = PAGE.replace("装 <code>Portio_1.0.7-RC8", "看指纹去 设置 → 已知主机；装 <code>Portio_1.0.7-RC8")
        problems = cs.check_claims(page)
        self.assertTrue(any("已知主机" in p for p in problems), problems)

    def test_missing_doc_path_is_named(self):
        page = PAGE.replace("装 <code>Portio_1.0.7-RC8", "见 <code>docs/nowhere.md</code> 再装 <code>Portio_1.0.7-RC8")
        problems = cs.check_claims(page)
        self.assertTrue(any("docs/nowhere.md" in p for p in problems), problems)


class RepoTest(unittest.TestCase):
    def test_repo_is_aligned(self):
        self.assertEqual(cs.main(), 0)


if __name__ == "__main__":
    unittest.main()
