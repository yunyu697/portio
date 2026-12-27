#!/usr/bin/env python3
"""`check_scripts.py`（A58）的单测：不碰真仓库，造小型目录树。

钉的口径：
1. 五类「有人用」各自能过账——测试 / 被 import / rc 里点名 / 流水里跑 / 台账登记；
2. 一样都不占 → 红，点名到文件；
3. 台账点到不存在的脚本 → 红（反向也查）；
4. 台账本身不在 → exit 2（不是「全过」，是没法判）；
5. 真仓库这一份也得过（对 `scripts/` 与 `docs/scripts.md` 做一次实跑）。
   这条以前没有：孤儿脚本不会报错，只会让人以为「这东西还在用」。
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_scripts as cs  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "scripts").mkdir()
        (self.root / ".github" / "workflows").mkdir(parents=True)
        (self.root / "docs").mkdir()
        self.doc = self.root / "docs" / "scripts.md"
        self.doc.write_text("# 台账\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def put(self, name: str, text: str = '"""x"""\n') -> Path:
        p = self.root / "scripts" / name
        p.write_text(text, encoding="utf-8")
        return p

    def run_main(self) -> int:
        return cs.main(root=self.root)


class Categories(Base):
    def test_all_five_kinds_pass(self) -> None:
        self.put("test_alpha.py")
        self.put("useful_lib.py")
        self.put("consumer.py", "import useful_lib\n")
        self.put("gated.py")
        (self.root / "scripts" / "rc.py").write_text('X = "gated.py"\n', encoding="utf-8")
        self.put("inflow.py")
        (self.root / ".github" / "workflows" / "ci.yml").write_text(
            "run: python scripts/inflow.py\n", encoding="utf-8")
        self.put("doced.py")
        self.doc.write_text("# 台账\n跑 `python scripts/doced.py`、`python scripts/consumer.py`。\n",
                            encoding="utf-8")
        self.assertEqual(self.run_main(), 0)

    def test_orphan_is_red(self) -> None:
        self.put("probe_icon_size.py")
        self.assertEqual(self.run_main(), 1)

    def test_test_prefix_only_counts_for_py(self) -> None:
        self.put("test_lookalike.ps1")
        self.assertEqual(self.run_main(), 1)

    def test_doc_mention_of_missing_file_is_red(self) -> None:
        self.doc.write_text("# 台账\n跑 `python scripts/gone.py`。\n", encoding="utf-8")
        self.assertEqual(self.run_main(), 1)

    def test_missing_doc_is_exit_two(self) -> None:
        self.doc.unlink()
        self.assertEqual(self.run_main(), 2)

    def test_string_mention_is_not_an_import(self) -> None:
        self.put("helper.py")
        self.put("talker.py", 'MSG = "helper.py"\n')
        self.assertEqual(self.run_main(), 1)   # helper 没人 import，还是孤儿


class RealRepo(unittest.TestCase):
    def test_real_repo_is_clean(self) -> None:
        """真仓库这一份得是绿的——孤儿脚本一旦混进去，这条会先炸。"""
        root = Path(__file__).resolve().parent.parent
        if not (root / "docs" / "scripts.md").is_file():
            self.skipTest("真仓库里还没有 docs/scripts.md")
        self.assertEqual(cs.main(root=root), 0)

    def test_real_rc_wiring_agrees(self) -> None:
        """真仓库的 rc.py：计划表 / 分发 / 首部三段得对得上（加门禁时最容易漏首部那行）。"""
        rc = Path(__file__).resolve().parent / "rc.py"
        self.assertEqual(cs.wiring_issues(rc.read_text(encoding="utf-8")), [])


RC_TMPL = """#!/usr/bin/env python3
\"\"\"回归总入口，覆盖 {header}。\"\"\"


def main() -> int:
    plan = [
{plan}
    ]


def run_one(code: str) -> int:
{dispatch}
    return 0
"""


def rc_text(codes: list[int], header: int | None = None, dispatch: list[int] | None = None) -> str:
    disp = codes if dispatch is None else dispatch
    plan = "\n".join(f'        ("A{c}", "说明 {c}", True),' for c in codes)
    body = "\n".join(
        f'    {"if" if i == 0 else "elif"} code == "A{c}":\n        pass'
        for i, c in enumerate(disp)) or "    pass"
    head = f"A1–A{header if header is not None else codes[-1]}"
    return RC_TMPL.format(header=head, plan=plan, dispatch=body)


class Wiring(unittest.TestCase):
    """rc.py 三段接线：计划表 / 分发处 / 首部编号。"""

    def test_three_parts_agree_is_green(self) -> None:
        self.assertEqual(cs.wiring_issues(rc_text([1, 2, 3])), [])

    def test_header_not_advanced_is_red(self) -> None:
        """1.4.9-Alpha6 的真身事故：加 A58 时计划表进了、首部还写 A57。"""
        got = cs.wiring_issues(rc_text([1, 2, 3], header=2))
        self.assertEqual(len(got), 1)
        self.assertIn("首部写 A1–A2", got[0])
        self.assertIn("A3", got[0])

    def test_missing_dispatch_is_red(self) -> None:
        got = cs.wiring_issues(rc_text([1, 2, 3], dispatch=[1, 2]))
        self.assertEqual(len(got), 1)
        self.assertIn("A3", got[0])

    def test_dispatch_without_plan_item_is_red(self) -> None:
        got = cs.wiring_issues(rc_text([1, 2], dispatch=[1, 2, 9]))
        self.assertEqual(len(got), 1)
        self.assertIn("A9", got[0])

    def test_duplicate_plan_code_is_red(self) -> None:
        got = cs.wiring_issues(rc_text([1, 2, 2]))
        self.assertTrue(any("重号" in s and "A2" in s for s in got))

    def test_text_without_plan_is_not_judged(self) -> None:
        """夹具里那种小 rc 文件（没有计划表）不掺和接线判定。"""
        self.assertEqual(cs.wiring_issues('X = "gated.py"\n'), [])

    def test_result_tuples_do_not_count_as_plan_items(self) -> None:
        """后面的 `results.append(("A3", …))` 不是计划表项，不许因此报假重号。"""
        text = rc_text([1, 2, 3]) + '\nresults.append(("A3", label, status, detail))\n'
        self.assertEqual(cs.wiring_issues(text), [])


class ShotStamp(Base):
    """自己往 docs/shots/ 写图的脚本必须把界面指纹烙进清单（multwin_e2e 的真身事故）。"""

    def test_self_shooter_without_stamp_is_red(self) -> None:
        self.put("custom_e2e.py",
                 'SHOTS = "docs/shots"\nwith open(os.path.join(SHOTS, "a.png"), "wb") as f:\n    f.write(b"")\n')
        self.assertEqual(len(cs.shot_stamp_issues(self.root)), 1)

    def test_self_shooter_with_stamp_is_green(self) -> None:
        self.put("custom_e2e.py",
                 'SHOTS = "docs/shots"\nfrom shots_manifest import sync_manifest_bytes\n'
                 'with open(os.path.join(SHOTS, "a.png"), "wb") as f:\n    f.write(b"")\n')
        self.assertEqual(cs.shot_stamp_issues(self.root), [])

    def test_manifest_owners_are_exempt(self) -> None:
        """shots.py / shots_round.py / shots_manifest.py 本身是清单的出入口，不在判据里。"""
        for name in ("shots.py", "shots_round.py", "shots_manifest.py"):
            self.put(name, 'SHOTS = "docs/shots"\nopen("x.png", "wb")\n')
        self.assertEqual(cs.shot_stamp_issues(self.root), [])

    def test_scripts_that_delegate_are_green(self) -> None:
        """走 App.shot() 的脚本不自己开文件，不该被这条判据误伤。"""
        self.put("alpha4_e2e.py", 'app.shot("alpha4-split-light.png")\n')
        self.assertEqual(cs.shot_stamp_issues(self.root), [])

    def test_take_shots_word_is_not_a_path(self) -> None:
        """`TAKE_SHOTS` / `--no-shots` 里的 SHOTS 不是出图路径，别拿它报假红。"""
        self.put("auth_e2e.py",
                 'TAKE_SHOTS = True\nif "--no-shots" in args:\n    pass\n'
                 'with open(ck, "wb") as f:\n    f.write(key)\napp.shot("x.png")\n')
        self.assertEqual(cs.shot_stamp_issues(self.root), [])


if __name__ == "__main__":
    unittest.main()
