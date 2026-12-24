"""把「macOS 编译在哪验、验的是哪一种」钉在流水文件里。

背景：macOS 不进 main 的必过矩阵（arm64 托管池常年排队拿不到机器，红的是队列不是代码），
于是只剩两处会编 macOS——发版流水的 `macos-universal`，和 `ci.yml` 里那条夜间/手动作业。
这两处一旦漂了，日常推 main 就再也没人编 macOS，直到打 tag 才发现编不过：

- 夜间作业如果只编宿主架构，Intel 侧那一半（链接 + 两个 .app 合并成 dmg）永远没人验；
- 夜间作业如果没有 `schedule`，它就退化成「只有人记得手动点才跑」，等于没有提前量；
- 发版作业如果掉了 `universal-apple-darwin`，出的 dmg 只盖一半机器，而没人看得出来。

这里只读文本不装 YAML 解析器：CI 那个作业只装 pip 包，多一个依赖就是多一处会红的理由。
"""

from __future__ import annotations

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CI = ROOT / ".github" / "workflows" / "ci.yml"
RELEASE = ROOT / ".github" / "workflows" / "release.yml"


def _read(path: pathlib.Path) -> str:
    if not path.exists():
        raise unittest.SkipTest(f"流水文件不在：{path}")
    return path.read_text(encoding="utf-8")


def _job_block(text: str, job: str) -> str:
    """切出某个 job 的正文：从 `  <job>:` 起，到下一个顶格两空格的 job 或文件尾。"""
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.rstrip() == f"  {job}:":
            start = i
            break
    if start is None:
        raise AssertionError(f"没有名为 {job} 的作业")
    out = [lines[start]]
    for line in lines[start + 1:]:
        if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(":"):
            break
        out.append(line)
    return "\n".join(out)


class MacosNightly(unittest.TestCase):
    def test_ci_has_schedule(self):
        text = _read(CI)
        self.assertIn("schedule:", text, "ci.yml 没有定时触发，夜间 macOS 编译不会自己跑")
        self.assertIn("cron:", text, "schedule 下面没有 cron")

    def test_nightly_job_runs_on_schedule_and_manual(self):
        block = _job_block(_read(CI), "build-macos")
        self.assertIn("schedule", block, "build-macos 的 if 没带上 schedule，定时触发时会被跳过")
        self.assertIn("workflow_dispatch", block, "build-macos 的 if 没带上手动触发")

    def test_nightly_builds_universal_like_the_release(self):
        block = _job_block(_read(CI), "build-macos")
        self.assertIn(
            "--target universal-apple-darwin",
            block,
            "夜间作业编的不是 universal，只验到宿主架构那一半",
        )
        for target in ("aarch64-apple-darwin", "x86_64-apple-darwin"):
            self.assertIn(target, block, f"没有 rustup target add {target}，universal 编不出来")

    def test_release_macos_is_universal(self):
        text = _read(RELEASE)
        block = _job_block(text, "build")
        self.assertIn("universal-apple-darwin", block, "发版流水的 macOS 包掉了 universal 目标")
        self.assertIn("macos-latest", block, "发版流水的 macOS 作业不见了")


if __name__ == "__main__":
    unittest.main()
